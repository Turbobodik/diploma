import { AlertCircle, BookOpen, Expand, ExternalLink, FileText } from 'lucide-react';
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
  status: 'idle' | 'loading' | 'ready' | 'error';
  blobUrl: string | null;
  error: string | null;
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
  const markRef = useRef<HTMLElement | null>(null);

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
    if (!isPdf || viewMode !== 'pdf' || pdfState.status !== 'idle') return;
    let cancelled = false;
    setPdfState({ status: 'loading', blobUrl: null, error: null });

    workspaceService
      .getDocumentFileBlob(projectId, target.documentId)
      .then((blob) => {
        if (cancelled) return;
        const pdfBlob =
          blob.type === 'application/pdf' ? blob : new Blob([blob], { type: 'application/pdf' });
        const url = URL.createObjectURL(pdfBlob);
        setPdfState({ status: 'ready', blobUrl: url, error: null });
      })
      .catch((err) => {
        if (!cancelled) {
          setPdfState({
            status: 'error',
            blobUrl: null,
            error: normalizeAxiosError(err).message,
          });
        }
      });

    return () => {
      cancelled = true;
    };
  }, [isPdf, viewMode, pdfState.status, projectId, target.documentId]);

  useEffect(() => {
    const url = pdfState.blobUrl;
    return () => {
      if (url) {
        URL.revokeObjectURL(url);
      }
    };
  }, [pdfState.blobUrl]);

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
            <div className="segmented-control" role="tablist" aria-label="Document view mode">
              <button
                type="button"
                role="tab"
                aria-selected={viewMode === 'text'}
                className={viewMode === 'text' ? 'is-active' : undefined}
                onClick={() => setViewMode('text')}
              >
                Highlighted text
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={viewMode === 'pdf'}
                className={viewMode === 'pdf' ? 'is-active' : undefined}
                onClick={() => setViewMode('pdf')}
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
            ) : pdfState.status === 'error' ? (
              <div className="alert-banner error" role="alert">
                <AlertCircle size={17} aria-hidden="true" />
                <span>{pdfState.error}</span>
              </div>
            ) : pdfSrc ? (
              <iframe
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
