import { AlertCircle, FileUp } from 'lucide-react';
import { useRef, useState, type ChangeEvent, type DragEvent } from 'react';

import { Button } from '../../components/common/Button';
import type { UploadBatchProgress, UploadFileFailure } from '../../store/workspaceSlice';

const MAX_BYTES = 20 * 1024 * 1024;
const ALLOWED_EXTENSIONS = ['.pdf', '.txt'];

export interface DocumentUploaderProps {
  uploading: boolean;
  uploadProgress?: UploadBatchProgress | null;
  onUpload: (files: File[]) => void | Promise<UploadFileFailure[] | void>;
}

function validateUploadFile(file: File): string | null {
  if (file.size === 0) {
    return 'File is empty. Select a non-empty PDF or TXT publication.';
  }
  if (file.size > MAX_BYTES) {
    return 'File exceeds the 20 MB limit.';
  }
  const lower = file.name.toLowerCase();
  const hasAllowedExt = ALLOWED_EXTENSIONS.some((ext) => lower.endsWith(ext));
  const mime = file.type.split(';', 1)[0].trim().toLowerCase();
  const hasAllowedMime =
    mime === '' ||
    mime === 'application/octet-stream' ||
    (lower.endsWith('.pdf') && (mime === 'application/pdf' || mime === 'application/x-pdf')) ||
    (lower.endsWith('.txt') && mime === 'text/plain');
  if (!hasAllowedExt || !hasAllowedMime) {
    return 'Unsupported format. Only PDF (.pdf) and plain text (.txt) files are allowed.';
  }
  return null;
}

export function DocumentUploader({ uploading, uploadProgress, onUpload }: DocumentUploaderProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);
  const [uploadErrors, setUploadErrors] = useState<UploadFileFailure[]>([]);

  const openFileDialog = () => {
    if (!uploading) {
      inputRef.current?.click();
    }
  };

  const processFiles = async (fileList: FileList | File[] | null | undefined) => {
    if (!fileList || fileList.length === 0 || uploading) return;
    const candidates = Array.from(fileList);
    const validFiles: File[] = [];
    const clientErrors: UploadFileFailure[] = [];

    for (const file of candidates) {
      const error = validateUploadFile(file);
      if (error) {
        clientErrors.push({ filename: file.name, message: error });
      } else {
        validFiles.push(file);
      }
    }

    setUploadErrors(clientErrors);
    if (validFiles.length === 0) {
      if (inputRef.current) {
        inputRef.current.value = '';
      }
      return;
    }

    try {
      const serverErrors = await onUpload(validFiles);
      if (serverErrors && serverErrors.length > 0) {
        setUploadErrors([...clientErrors, ...serverErrors]);
      }
    } finally {
      if (inputRef.current) {
        inputRef.current.value = '';
      }
    }
  };

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    void processFiles(event.target.files);
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    void processFiles(event.dataTransfer.files);
  };

  const progressPct =
    uploadProgress && uploadProgress.total > 0
      ? Math.round((uploadProgress.completed / uploadProgress.total) * 100)
      : 0;

  return (
    <div className="stack-sm">
      <div
        className={`dropzone ${dragging ? 'is-dragging' : ''} ${uploading ? 'is-uploading' : ''}`}
        onDragOver={(event) => {
          event.preventDefault();
          if (!uploading) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        onClick={openFileDialog}
        role="button"
        tabIndex={0}
        aria-label="Upload scientific PDF or TXT documents"
        aria-disabled={uploading}
        onKeyDown={(event) => {
          if (!uploading && (event.key === 'Enter' || event.key === ' ')) {
            event.preventDefault();
            openFileDialog();
          }
        }}
      >
        <FileUp size={24} aria-hidden="true" />
        <strong>Drop scientific PDF or TXT papers here</strong>
        <span className="text-muted">
          Single or multiple files · Max 20 MB each · SHA-256 deduplicated per project
        </span>
        <Button
          type="button"
          variant="secondary"
          size="sm"
          loading={uploading}
          onClick={(event) => {
            event.stopPropagation();
            openFileDialog();
          }}
          id="choose-file-btn"
        >
          {uploading ? 'Uploading…' : 'Choose files'}
        </Button>
      </div>

      <input
        ref={inputRef}
        id="document-file-input"
        type="file"
        multiple
        accept=".pdf,.txt,application/pdf,text/plain"
        className="sr-only"
        onChange={handleFileChange}
        disabled={uploading}
      />

      {uploading && uploadProgress ? (
        <div className="upload-progress-box" role="status" aria-live="polite" id="upload-progress">
          <div className="upload-progress-header">
            <span>
              {uploadProgress.total > 1 ? (
                <>
                  Uploading{' '}
                  <strong>
                    {Math.min(uploadProgress.completed + 1, uploadProgress.total)} of{' '}
                    {uploadProgress.total}
                  </strong>
                  {uploadProgress.currentFileName ? `: ${uploadProgress.currentFileName}` : ''}
                </>
              ) : (
                <>
                  Uploading <strong>{uploadProgress.currentFileName ?? 'document'}</strong>…
                </>
              )}
            </span>
            <span className="text-muted">{progressPct}%</span>
          </div>
          <div className="progress-track" aria-hidden="true">
            <div className="progress-fill" style={{ width: `${Math.max(progressPct, 8)}%` }} />
          </div>
        </div>
      ) : null}

      {uploadErrors.length > 0 ? (
        <div className="alert-banner error" role="alert" id="upload-validation-errors">
          <AlertCircle size={18} aria-hidden="true" />
          {uploadErrors.length === 1 ? (
            <span>
              <strong>{uploadErrors[0].filename}:</strong> {uploadErrors[0].message}
            </span>
          ) : (
            <div className="stack-xs">
              <strong>{uploadErrors.length} files could not be uploaded:</strong>
              <ul className="upload-error-list">
                {uploadErrors.map((err, idx) => (
                  <li key={`${err.filename}-${idx}`}>
                    <strong>{err.filename}:</strong> {err.message}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      ) : null}
    </div>
  );
}
