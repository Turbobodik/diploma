import hashlib
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.cache import project_cache
from app.core.config import settings
from app.core.constants import ALLOWED_MEDIA_EXTENSIONS, DocumentStatus, ErrorCode, JobKind, JobStatus, MediaType
from app.core.exceptions import (
    AppError,
    ConflictError,
    NotFoundError,
    PayloadTooLargeError,
    UnprocessableError,
    UnsupportedMediaError,
)
from app.extraction import extract_document_text, page_number_at
from app.models.orm import AnalysisJob, Document
from app.models.schemas import (
    DeleteOut,
    DocumentBatchOut,
    DocumentContextOut,
    DocumentListOut,
    DocumentOut,
    DocumentUploadErrorOut,
)
from app.repositories.documents import DocumentRepository
from app.repositories.projects import ProjectRepository


def _resolve_media_type(filename: str, media_type: str) -> str:
    """Resolve explicit MIME type or infer PDF/TXT when browser sends empty/octet-stream."""
    normalized = (media_type or "").split(";", 1)[0].strip().lower()
    if normalized in ALLOWED_MEDIA_EXTENSIONS:
        return normalized
    if normalized == "application/x-pdf":
        return MediaType.PDF.value
    if normalized in ("", "application/octet-stream"):
        lower = (filename or "").lower()
        if lower.endswith(".pdf"):
            return MediaType.PDF.value
        if lower.endswith(".txt"):
            return MediaType.TEXT.value
    raise UnsupportedMediaError()


def _to_doc_out(doc: Document) -> DocumentOut:
    return DocumentOut(
        id=doc.id,
        original_name=doc.original_name,
        media_type=doc.media_type,
        size_bytes=doc.size_bytes,
        status=doc.status,
        error_message=doc.error_message,
        page_count=doc.page_count,
        created_at=doc.created_at.isoformat(),
    )


class DocumentService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._projects = ProjectRepository(db)
        self._docs = DocumentRepository(db)

    def list_documents(self, user_id: str, project_id: str, *, limit: int, offset: int) -> DocumentListOut:
        if self._projects.get_owned(project_id, user_id) is None:
            raise NotFoundError("Project not found")
        docs, total = self._docs.list_by_project(project_id, limit=limit, offset=offset)
        return DocumentListOut(documents=[_to_doc_out(d) for d in docs], total=total, limit=limit, offset=offset)

    def get_document_context(
        self,
        user_id: str,
        project_id: str,
        document_id: str,
        *,
        char_start: int,
        char_end: int,
        window: int = 900,
    ) -> DocumentContextOut:
        if self._projects.get_owned(project_id, user_id) is None:
            raise NotFoundError("Project not found")
        doc = self._docs.get_in_project(project_id, document_id)
        if doc is None:
            raise NotFoundError("Document not found")

        text = doc.extracted_text or ""
        total = len(text)
        safe_start = max(0, min(char_start, total))
        safe_end = max(safe_start, min(char_end, total))

        win_start = max(0, safe_start - window)
        win_end = min(total, safe_end + window)

        # Snap outward/inward to whitespace boundaries so words aren't sliced mid-token.
        if win_start > 0:
            ws = text.rfind(" ", max(0, win_start - 40), win_start + 1)
            nl = text.rfind("\n", max(0, win_start - 40), win_start + 1)
            snap = max(ws, nl)
            if snap != -1 and snap < safe_start:
                win_start = snap + 1
        if win_end < total:
            ws = text.find(" ", win_end, min(total, win_end + 40))
            nl = text.find("\n", win_end, min(total, win_end + 40))
            candidates = [pos for pos in (ws, nl) if pos != -1]
            if candidates:
                win_end = min(candidates)

        is_pdf = doc.media_type == MediaType.PDF.value
        return DocumentContextOut(
            document_id=doc.id,
            document_name=doc.original_name,
            page_no=page_number_at(text, safe_start, is_pdf=is_pdf) if total > 0 else None,
            total_chars=total,
            window_start=win_start,
            window_end=win_end,
            highlight_start=safe_start - win_start,
            highlight_end=safe_end - win_start,
            excerpt=text[win_start:win_end],
            has_before=win_start > 0,
            has_after=win_end < total,
        )

    def get_document_file(
        self,
        user_id: str,
        project_id: str,
        document_id: str,
    ) -> tuple[str, str, bytes]:
        if self._projects.get_owned(project_id, user_id) is None:
            raise NotFoundError("Project not found")
        doc = self._docs.get_in_project(project_id, document_id)
        if doc is None:
            raise NotFoundError("Document not found")

        payload = doc.raw_content
        if payload is None:
            target = settings.storage_dir / doc.object_key
            if target.is_file():
                payload = target.read_bytes()
        if payload is None:
            raise NotFoundError(
                "Original file binary is unavailable for this older upload. Re-attach the PDF below to view it without re-running analysis."
            )
        return doc.original_name, doc.media_type, payload

    def attach_document_file(
        self,
        user_id: str,
        project_id: str,
        document_id: str,
        *,
        filename: str,
        media_type: str,
        payload: bytes,
    ) -> DocumentOut:
        resolved_media_type = _resolve_media_type(filename, media_type)
        if not payload or len(payload) > settings.max_upload_bytes:
            raise PayloadTooLargeError()
        if self._projects.get_owned(project_id, user_id) is None:
            raise NotFoundError("Project not found")
        doc = self._docs.get_in_project(project_id, document_id)
        if doc is None:
            raise NotFoundError("Document not found")

        digest = hashlib.sha256(payload).hexdigest()
        if digest != doc.sha256:
            raise UnprocessableError(
                ErrorCode.VALIDATION_ERROR,
                f"Selected file does not match the original '{doc.original_name}' (different file contents).",
            )
        if resolved_media_type != doc.media_type:
            raise UnsupportedMediaError()

        doc.raw_content = payload
        target = settings.storage_dir / doc.object_key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
        self._db.commit()
        self._db.refresh(doc)
        return _to_doc_out(doc)

    def upload_document(
        self,
        user_id: str,
        project_id: str,
        *,
        filename: str,
        media_type: str,
        payload: bytes,
    ) -> DocumentOut:
        resolved_media_type = _resolve_media_type(filename, media_type)
        if not payload or len(payload) > settings.max_upload_bytes:
            raise PayloadTooLargeError()
        if self._projects.get_owned(project_id, user_id) is None:
            raise NotFoundError("Project not found")

        digest = hashlib.sha256(payload).hexdigest()
        existing = self._docs.get_by_sha256(project_id, digest)
        if existing is not None:
            if existing.raw_content is None:
                existing.raw_content = payload
                target = settings.storage_dir / existing.object_key
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
                self._db.commit()
                self._db.refresh(existing)
                return _to_doc_out(existing)
            raise ConflictError(ErrorCode.DUPLICATE_FILE, "This file is already in the project")

        doc_id = str(uuid4())
        object_key = f"{project_id}/{doc_id}{ALLOWED_MEDIA_EXTENSIONS[resolved_media_type]}"
        now = datetime.now(UTC)

        job = AnalysisJob(
            project_id=project_id,
            kind=JobKind.EXTRACT_TEXT.value,
            status=JobStatus.RUNNING.value,
            progress_pct=10,
            created_at=now,
            started_at=now,
        )
        self._db.add(job)

        doc = Document(
            id=doc_id,
            project_id=project_id,
            original_name=Path(filename or "upload").name[:500],
            media_type=resolved_media_type,
            size_bytes=len(payload),
            sha256=digest,
            object_key=object_key,
            raw_content=payload,
            status=DocumentStatus.PROCESSING.value,
        )
        self._docs.create(doc)

        target = settings.storage_dir / object_key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)

        try:
            extracted = extract_document_text(target, resolved_media_type)
        except Exception as exc:
            msg = str(exc).replace("\x00", "")[:500] or "Document text extraction failed"
            doc.status = DocumentStatus.FAILED.value
            doc.error_message = msg
            job.status = JobStatus.FAILED.value
            job.progress_pct = 100
            job.error_message = msg
            job.finished_at = max(datetime.now(UTC), now)
            self._db.commit()
            raise UnprocessableError(ErrorCode.EXTRACT_FAILED, msg) from exc

        if not extracted.text.strip():
            msg = "No text could be extracted from this file"
            doc.status = DocumentStatus.FAILED.value
            doc.error_message = msg
            job.status = JobStatus.FAILED.value
            job.progress_pct = 100
            job.error_message = msg
            job.finished_at = max(datetime.now(UTC), now)
            self._db.commit()
            raise UnprocessableError(ErrorCode.EXTRACT_FAILED, msg)

        doc.status = DocumentStatus.READY.value
        doc.extracted_text = extracted.text
        doc.page_count = extracted.page_count
        job.status = JobStatus.SUCCEEDED.value
        job.progress_pct = 100
        job.finished_at = max(datetime.now(UTC), now)
        self._db.commit()
        self._db.refresh(doc)
        project_cache.invalidate_prefix(f"project:{project_id}:")
        return _to_doc_out(doc)

    def upload_documents_batch(
        self,
        user_id: str,
        project_id: str,
        *,
        files: list[tuple[str, str, bytes]],
    ) -> DocumentBatchOut:
        if self._projects.get_owned(project_id, user_id) is None:
            raise NotFoundError("Project not found")
        if not files:
            raise UnprocessableError(ErrorCode.VALIDATION_ERROR, "At least one file is required")

        uploaded: list[DocumentOut] = []
        failed: list[DocumentUploadErrorOut] = []
        for filename, media_type, payload in files:
            safe_name = Path(filename or "upload").name[:500]
            try:
                doc_out = self.upload_document(
                    user_id,
                    project_id,
                    filename=filename,
                    media_type=media_type,
                    payload=payload,
                )
                uploaded.append(doc_out)
            except AppError as exc:
                failed.append(
                    DocumentUploadErrorOut(
                        filename=safe_name,
                        code=exc.code.value,
                        message=exc.message,
                    )
                )
        return DocumentBatchOut(
            uploaded=uploaded,
            failed=failed,
            total=len(files),
            succeeded_count=len(uploaded),
            failed_count=len(failed),
        )

    def delete_document(self, user_id: str, project_id: str, document_id: str) -> DeleteOut:
        if self._projects.get_owned(project_id, user_id) is None:
            raise NotFoundError("Project not found")
        doc = self._docs.get_in_project(project_id, document_id)
        if doc is None:
            raise NotFoundError("Document not found")
        object_key = doc.object_key
        self._docs.delete(doc)
        project_cache.invalidate_prefix(f"project:{project_id}:")
        stored_file = settings.storage_dir / object_key
        if stored_file.exists():
            stored_file.unlink(missing_ok=True)
        return DeleteOut(deleted=document_id)
