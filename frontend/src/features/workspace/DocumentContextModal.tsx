import { AlertCircle, BookOpen, Expand, ExternalLink, FileText, Upload } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

import { Button } from '../../components/common/Button';
import { Modal } from '../../components/common/Modal';
import { Skeleton } from '../../components/common/Skeleton';
import type { DocumentContextResponse } from '../../models/api';
import { normalizeAxiosError } from '../../services/httpClient';
import { workspaceService } from '../../services/workspaceService';

export interface DocumentContextTarget {
  documentId: string;
  documentName: string;
  charStart: number;
  charEnd: number;
  pageNo?: number | null;
  heading?: string;
}

export interface DocumentContextModalProps {
  projectId: string;
  target: DocumentContextTarget | null;
  onClose: () => void;
}

const DEFAULT_WINDOW = 900;
const MAX_WINDOW = 5000;

interface FetchState {
  windowSize: number;
  context: DocumentContextResponse | null;
  error: string | null;
}

interface PdfState {
  status: 'idle' | 'loading' | 'ready' | 'missing' | 'error';
  blobUrl: string | null;
  error: string | null;
}

async function extractBlobErrorMessage(err: unknown): Promise<{ status: number; message: string }> {
  const normalized = normalizeAxiosError(err);
  const maybeResponse = (err as { response?: { status?: number; data?: unknown } } | null)?.response;
  const status = maybeResponse?.status ?? normalized.status ?? 0;
  const rawData = maybeResponse?.data;
  if (rawData instanceof Blob) {
    try {
      const text = await rawData.text();
      const parsed = JSON.parse(text) as { message?: string; detail?: string };
      if (parsed.message || parsed.detail) {
        return { status, message: parsed.message ?? parsed.detail ?? normalized.message };
      }
    } catch {
      // Fall back to normalized message below
    }
  }
  return { status, message: normalized.message };
}

function DocumentContextModalBody({
  projectId,
  target,
  onClose,
}: {
  projectId: string;
  target: DocumentContextTarget;
  onClose: () => void;
}) {
  const isPdf = target.documentName.toLowerCase().endsWith('.pdf');
  const [viewMode, setViewMode] = useState<'text' | 'pdf'>('text');
  const [windowSize, setWindowSize] = useState(DEFAULT_WINDOW);
  const [fetched, setFetched] = useState<FetchState>({
    windowSize: 0,
    context: null,
    error: null,
  });
  const [pdfState, setPdfState] = useState<PdfState>({
    status: 'idle',
    blobUrl: null,
    error: null,
  });
  const [attaching, setAttaching] = useState(false);
  const [attachError, setAttachError] = useState<string | null>(null);
  const markRef = useRef<HTMLElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;

    workspaceService
      .getDocumentContext(projectId, target.documentId, {
        char_start: target.charStart,
        char_end: target.charEnd,
        window: windowSize,
      })
      .then((res) => {
        if (!cancelled) {
          setFetched({ windowSize, context: res, error: null });
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setFetched((prev) => ({
            windowSize,
            context: prev.context,
            error: normalizeAxiosError(err).message,
          }));
        }
      });

    return () => {
      cancelled = true;
    };
  }, [projectId, target.documentId, target.charStart, target.charEnd, windowSize]);

  useEffect(() => {
    const url = pdfState.blobUrl;
    return () => {
      if (url) {
        URL.revokeObjectURL(url);
      }
    };
  }, [pdfState.blobUrl]);

  const handleOpenPdfTab = () => {
    setViewMode('pdf');
    if (!isPdf || pdfState.status !== 'idle') return;
    setPdfState({ status: 'loading', blobUrl: null, error: null });

    workspaceService
      .getDocumentFileBlob(projectId, target.documentId)
      .then((blob) => {
        if (!mountedRef.current) return;
        const pdfBlob =
          blob.type === 'application/pdf' ? blob : new Blob([blob], { type: 'application/pdf' });
        const url = URL.createObjectURL(pdfBlob);
        setPdfState({ status: 'ready', blobUrl: url, error: null });
      })
      .catch(async (err) => {
        const { status, message } = await extractBlobErrorMessage(err);
        if (!mountedRef.current) return;
        setPdfState({
          status: status === 404 ? 'missing' : 'error',
          blobUrl: null,
          error: message,
        });
      });
  };

  const handleAttachPdf = async (file: File) => {
    setAttaching(true);
    setAttachError(null);
    try {
      await workspaceService.attachDocumentFile(projectId, target.documentId, file);
      const pdfBlob = new Blob([file], { type: 'application/pdf' });
      const url = URL.createObjectURL(pdfBlob);
      setPdfState({ status: 'ready', blobUrl: url, error: null });
    } catch (err) {
      setAttachError(normalizeAxiosError(err).message);
    } finally {
      setAttaching(false);
    }
  };

  const { context, error } = fetched;
  const loading = fetched.windowSize !== windowSize;
  const resolvedPageNo = context?.page_no ?? target.pageNo ?? null;

  useEffect(() => {
    if (
      viewMode === 'text' &&
      context &&
      markRef.current &&
      typeof markRef.current.scrollIntoView === 'function'
    ) {
      markRef.current.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }, [context, viewMode]);

  const title = `${target.heading ?? 'Document Context'} — ${target.documentName}`;
  const before = context ? context.excerpt.slice(0, context.highlight_start) : '';
  const highlighted = context
    ? context.excerpt.slice(context.highlight_start, context.highlight_end)
    : '';
  const after = context ? context.excerpt.slice(context.highlight_end) : '';
  const canExpand = Boolean(
    context && (context.has_before || context.has_after) && windowSize < MAX_WINDOW,
  );
  const pdfSrc = pdfState.blobUrl
    ? `${pdfState.blobUrl}${resolvedPageNo ? `#page=${resolvedPageNo}` : ''}`
    : null;

  return (
    <Modal open title={title} size={viewMode === 'pdf' ? 'wide' : 'default'} onClose={onClose}>
      <div className="stack-md">
        <div className="doc-context-bar">
          <div className="cluster text-muted">
            <BookOpen size={15} aria-hidden="true" />
            <span>{target.documentName}</span>
            {resolvedPageNo ? <span>· Page {resolvedPageNo}</span> : null}
            <span className="mono">
              · chars [{target.charStart}..{target.charEnd}]
            </span>
          </div>

          {isPdf ? (
            <div className="doc-view-tabs" role="tablist" aria-label="Document view mode">
              <button
                type="button"
                role="tab"
                aria-selected={viewMode === 'text'}
                className={`doc-view-tab${viewMode === 'text' ? ' is-active' : ''}`}
                onClick={() => setViewMode('text')}
              >
                Highlighted text
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={viewMode === 'pdf'}
                className={`doc-view-tab${viewMode === 'pdf' ? ' is-active' : ''}`}
                onClick={handleOpenPdfTab}
                id="doc-context-pdf-tab"
              >
                <FileText size={14} aria-hidden="true" />
                Original PDF
              </button>
            </div>
          ) : null}
        </div>

        {viewMode === 'text' ? (
          <>
            {error ? (
              <div className="alert-banner error" role="alert">
                <AlertCircle size={17} aria-hidden="true" />
                <span>{error}</span>
              </div>
            ) : null}

            {loading && !context ? (
              <div className="stack-sm">
                <Skeleton variant="line" count={5} />
              </div>
            ) : context ? (
              <div className="doc-context-viewer" aria-label="Document context excerpt">
                {context.has_before ? <span className="text-muted">… </span> : null}
                <span>{before}</span>
                {highlighted ? (
                  <mark ref={markRef} className="doc-context-highlight">
                    {highlighted}
                  </mark>
                ) : null}
                <span>{after}</span>
                {context.has_after ? <span className="text-muted"> …</span> : null}
              </div>
            ) : null}
          </>
        ) : (
          <>
            {pdfState.status === 'loading' ? (
              <div className="stack-sm">
                <Skeleton variant="line" count={6} />
              </div>
            ) : pdfState.status === 'missing' ? (
              <div className="surface-card surface-card-compact stack-sm">
                <p className="text-secondary">
                  This PDF was uploaded before persistent PDF storage was enabled. Attach the same
                  local file (<strong>{target.documentName}</strong>) once to open it in Chrome PDF
                  Viewer — existing claims and analysis stay untouched.
                </p>
                {attachError ? (
                  <div className="alert-banner error" role="alert">
                    <AlertCircle size={16} aria-hidden="true" />
                    <span>{attachError}</span>
                  </div>
                ) : null}
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="application/pdf,.pdf"
                  style={{ display: 'none' }}
                  onChange={(event) => {
                    const selected = event.target.files?.[0];
                    event.target.value = '';
                    if (selected) {
                      void handleAttachPdf(selected);
                    }
                  }}
                />
                <div>
                  <Button
                    variant="primary"
                    size="sm"
                    loading={attaching}
                    onClick={() => fileInputRef.current?.click()}
                    id="doc-context-attach-pdf-btn"
                  >
                    <Upload size={15} aria-hidden="true" />
                    Attach original PDF (no re-analysis)
                  </Button>
                </div>
              </div>
            ) : pdfState.status === 'error' ? (
              <div className="alert-banner error" role="alert">
                <AlertCircle size={17} aria-hidden="true" />
                <span>{pdfState.error}</span>
              </div>
            ) : pdfSrc ? (
              <iframe
                key={pdfSrc}
                className="doc-pdf-frame"
                src={pdfSrc}
                title={`Original PDF — ${target.documentName}`}
              />
            ) : null}
          </>
        )}

        <div className="cluster">
          {viewMode === 'text' && canExpand ? (
            <Button
              variant="secondary"
              size="sm"
              loading={loading}
              onClick={() => setWindowSize((prev) => Math.min(MAX_WINDOW, prev + 1600))}
              id="doc-context-expand-btn"
            >
              <Expand size={15} aria-hidden="true" />
              Load more surrounding text
            </Button>
          ) : null}
          {viewMode === 'pdf' && pdfSrc ? (
            <a
              href={pdfSrc}
              target="_blank"
              rel="noopener noreferrer"
              className="btn btn-secondary btn-sm"
            >
              <ExternalLink size={15} aria-hidden="true" />
              Open PDF in Chrome tab
            </a>
          ) : null}
          <Button variant="primary" size="sm" onClick={onClose}>
            Close
          </Button>
        </div>
      </div>
    </Modal>
  );
}

export function DocumentContextModal({ projectId, target, onClose }: DocumentContextModalProps) {
  if (!target) return null;
  const key = `${target.documentId}:${target.charStart}:${target.charEnd}`;
  return (
    <DocumentContextModalBody key={key} projectId={projectId} target={target} onClose={onClose} />
  );
}
