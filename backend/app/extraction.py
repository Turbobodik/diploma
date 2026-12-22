import re
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader

PAGE_SEPARATOR = "\f"

_SOFT_HYPHEN = "\u00ad"
# Rejoin words split across PDF line breaks ("циф-\nровым" or "циф- \n ровым")
_LINEBREAK_HYPHEN_RE = re.compile(
    r"([A-Za-zА-Яа-яЁё])-[ \t]*\n[ \t]*(?!(?:то|либо|нибудь|таки|ка|и|или|а|но|and|or)\b)([a-zа-яё])"
)
# Rejoin inline PDF justified-text hyphenation artifacts ("циф- ровым", "нейро- сеть", "ин- теллектом")
_INLINE_HYPHEN_RE = re.compile(
    r"([A-Za-zА-Яа-яЁё]{2,})-[ \t]+(?!(?:то|либо|нибудь|таки|ка|и|или|а|но|and|or)\b)([a-zа-яё]{2,})"
)
_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")
_MULTI_BLANK_RE = re.compile(r"\n{3,}")
_HEADING_OR_LIST_RE = re.compile(
    r"^(?:\[\d+\]\s+|\d+\.\s+|[-•●▪]\s+|"
    r"(?:\d+\.?\s+)?(?:abstract|introduction|methods?|results?|discussion|conclusions?|"
    r"references|bibliography|acknowledg(?:e)?ments?|"
    r"аннотация|введение|методы|методология|результаты|обсуждение|выводы|заключение|"
    r"список\s+(?:использованной\s+)?литературы|библиография|литература|благодарности)\b)",
    re.IGNORECASE,
)


def clean_pdf_page_text(raw: str) -> str:
    """Normalize raw `pypdf` page text before indexing so claims and passages are readable.

    Fixes broken word hyphenations (`циф- ровым` -> `цифровым`), removes soft hyphens and NUL
    bytes, and unwraps mid-paragraph PDF line wraps while preserving paragraph breaks and
    standalone section headings (such as References / Список литературы).
    """
    text = (
        raw.replace("\x00", "")
        .replace(_SOFT_HYPHEN, "")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace(PAGE_SEPARATOR, "\n")
    )
    # 1. Rejoin hyphenated line breaks first
    text = _LINEBREAK_HYPHEN_RE.sub(r"\1\2", text)

    # 2. Unwrap wrapped prose lines while keeping blank lines, headings, and citation items intact
    lines = [line.strip() for line in text.split("\n")]
    # Drop standalone page-number lines at top/bottom of a PDF page (e.g. "100", "- 12 -")
    while lines and (not lines[0] or re.fullmatch(r"[-–—\s]*\d{1,4}[-–—\s]*", lines[0])):
        lines.pop(0)
    while lines and (not lines[-1] or re.fullmatch(r"[-–—\s]*\d{1,4}[-–—\s]*", lines[-1])):
        lines.pop()

    merged: list[str] = []
    for line in lines:
        if not line:
            if merged and merged[-1] != "":
                merged.append("")
            continue
        if not merged or merged[-1] == "":
            merged.append(line)
            continue

        prev = merged[-1]
        prev_is_short_heading = (
            len(prev) < 60
            and not prev.endswith((".", ",", ";", ":", "!", "?", "—", "–"))
            and (prev.isupper() or bool(_HEADING_OR_LIST_RE.match(prev)))
        )
        curr_starts_block = bool(_HEADING_OR_LIST_RE.match(line))

        if prev_is_short_heading or curr_starts_block:
            merged.append(line)
        else:
            merged[-1] = f"{prev} {line}"

    text = "\n".join(merged)
    # 3. Rejoin inline PDF hyphenation artifacts ("нейро- сеть" -> "нейросеть")
    text = _INLINE_HYPHEN_RE.sub(r"\1\2", text)
    text = _MULTI_SPACE_RE.sub(" ", text)
    text = _MULTI_BLANK_RE.sub("\n\n", text)
    return text.strip()


@dataclass(frozen=True)
class ExtractedDocument:
    text: str
    page_count: int | None


def extract_document_text(path: Path, media_type: str) -> ExtractedDocument:
    """Extract UTF-8 text from TXT or PDF.

    For PDFs, pages are cleaned and joined with form-feed (`\\f`) so downstream chunking and
    claim extraction can compute exact `page_no` from `char_start` without extra
    schema columns, while keeping `text[char_start:char_end]` exact.
    """
    if media_type == "text/plain":
        raw = path.read_text(encoding="utf-8", errors="replace")
        cleaned = (
            raw.replace("\x00", "")
            .replace(_SOFT_HYPHEN, "")
            .replace("\r\n", "\n")
            .replace("\r", "\n")
            .replace(PAGE_SEPARATOR, "\n")
        )
        return ExtractedDocument(text=cleaned, page_count=None)

    reader = PdfReader(str(path))
    pages = [clean_pdf_page_text(page.extract_text() or "") for page in reader.pages]
    page_count = len(pages) if pages else None
    return ExtractedDocument(text=PAGE_SEPARATOR.join(pages), page_count=page_count)


def page_number_at(extracted_text: str, char_start: int, is_pdf: bool) -> int | None:
    if not is_pdf:
        return None
    return extracted_text.count(PAGE_SEPARATOR, 0, char_start) + 1
