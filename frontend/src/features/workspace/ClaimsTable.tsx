import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  BookOpen,
  ChevronDown,
  ChevronUp,
  FileSearch,
  RotateCcw,
  SlidersHorizontal,
  X,
} from 'lucide-react';
import { useMemo, useState } from 'react';

import { Badge } from '../../components/common/Badge';
import { Button } from '../../components/common/Button';
import { EmptyState } from '../../components/common/EmptyState';
import type { ClaimItem, EvidenceItem, NliLabel } from '../../models/api';
import type { ClaimSortField, SortDirection } from '../../models/ui';
import { extractKeySentence, labelRank, tokenizeForHighlight } from '../../utils/evidenceHighlight';
import type { DocumentContextTarget } from './DocumentContextModal';

export interface ClaimsTableProps {
  claims: ClaimItem[];
  selectedClaimId: string | null;
  sortField: ClaimSortField;
  sortDirection: SortDirection;
  includeNeutral?: boolean;
  hasActiveFilters?: boolean;
  overridingEvidenceId?: string | null;
  onSelectClaim: (claimId: string) => void;
  onOpenContext?: (target: DocumentContextTarget) => void;
  onOverrideLabel?: (evidenceId: string, userLabel: NliLabel | null) => void;
  onResetFilters?: () => void;
  onSort: (field: ClaimSortField) => void;
}

function SortIcon({ active, direction }: { active: boolean; direction: SortDirection }) {
  if (!active) return <ArrowUpDown size={13} aria-hidden="true" />;
  return direction === 'asc' ? (
    <ArrowUp size={13} aria-hidden="true" />
  ) : (
    <ArrowDown size={13} aria-hidden="true" />
  );
}

/** Shorten noisy academic filenames (e.g. CyberLeninka slugs) while keeping full name in tooltip. */
function formatSourceLabel(filename: string, maxLength = 42): string {
  const withoutExt = filename.replace(/\.(pdf|txt)$/i, '');
  // Strip random CyberLeninka-style trailing hash segment like "-5drqceodwsgi"
  const withoutSlugHash = withoutExt.replace(/-[a-z0-9]{8,}$/i, '');
  const readable = withoutSlugHash.includes('-') && !withoutSlugHash.includes(' ')
    ? withoutSlugHash.replace(/[-_]+/g, ' ').trim()
    : withoutSlugHash.trim();
  const base = readable || filename;
  if (base.length <= maxLength) return base;
  return `${base.slice(0, maxLength - 1).trimEnd()}…`;
}

function humanVerdictLabel(label: NliLabel): string {
  if (label === 'entailment') return 'Supports';
  if (label === 'contradiction') return 'Refutes';
  return 'Context';
}

function summarizeEvidence(claim: ClaimItem) {
  let entailment = 0;
  let contradiction = 0;
  let neutral = 0;
  for (const edge of claim.evidence) {
    if (edge.effective_label === 'entailment') entailment += 1;
    else if (edge.effective_label === 'contradiction') contradiction += 1;
    else neutral += 1;
  }
  return { entailment, contradiction, neutral };
}

function InlineQuoteText({ text, roots }: { text: string; roots: Set<string> }) {
  const segments = tokenizeForHighlight(text, roots);
  return (
    <>
      {segments.map((seg, idx) =>
        seg.highlight ? (
          <mark key={idx} className="evidence-keyword">
            {seg.text}
          </mark>
        ) : (
          <span key={idx}>{seg.text}</span>
        ),
      )}
    </>
  );
}

interface InlineEvidenceQuoteProps {
  edge: EvidenceItem;
  claimText: string;
  overriding: boolean;
  onOpenContext?: (target: DocumentContextTarget) => void;
  onOverrideLabel?: (evidenceId: string, userLabel: NliLabel | null) => void;
}

function InlineEvidenceQuote({
  edge,
  claimText,
  overriding,
  onOpenContext,
  onOverrideLabel,
}: InlineEvidenceQuoteProps) {
  const analysis = useMemo(
    () => extractKeySentence(edge.passage_text, claimText, edge.effective_label),
    [edge.passage_text, claimText, edge.effective_label],
  );
  const label = edge.effective_label;

  return (
    <div className={`claim-evidence-quote is-${label}`}>
      <div className="claim-evidence-quote-head">
        <Badge variant={label}>{humanVerdictLabel(label)}</Badge>
        {edge.model_label !== 'neutral' ? (
          <span className="mono text-muted claim-evidence-score">
            {Math.round(edge.model_score * 100)}%
          </span>
        ) : null}
        {edge.user_label !== null ? <Badge variant="warning">Overridden</Badge> : null}
        <span className="claim-evidence-source text-muted" title={edge.document_name}>
          {formatSourceLabel(edge.document_name, 38)}
          {edge.page_no ? ` · p.${edge.page_no}` : ''}
        </span>
        {onOpenContext ? (
          <button
            type="button"
            className="claim-inline-action"
            onClick={(event) => {
              event.stopPropagation();
              onOpenContext({
                documentId: edge.document_id,
                documentName: edge.document_name,
                charStart: edge.char_start,
                charEnd: edge.char_end,
                pageNo: edge.page_no,
                heading: 'Evidence Passage Context',
              });
            }}
          >
            <BookOpen size={12} aria-hidden="true" />
            Read
          </button>
        ) : null}
        {onOverrideLabel && label !== 'neutral' ? (
          <button
            type="button"
            className="claim-inline-action"
            disabled={overriding}
            title="Dismiss false positive (mark as unrelated context)"
            onClick={(event) => {
              event.stopPropagation();
              onOverrideLabel(edge.id, 'neutral');
            }}
          >
            <X size={12} aria-hidden="true" />
            Not evidence
          </button>
        ) : null}
      </div>
      <p className="claim-evidence-quote-body">
        “<InlineQuoteText text={analysis.keySentence} roots={analysis.matchedRoots} />”
      </p>
    </div>
  );
}

interface ClaimCardProps {
  claim: ClaimItem;
  isSelected: boolean;
  includeNeutral: boolean;
  overridingEvidenceId?: string | null;
  onSelectClaim: (claimId: string) => void;
  onOpenContext?: (target: DocumentContextTarget) => void;
  onOverrideLabel?: (evidenceId: string, userLabel: NliLabel | null) => void;
}

function ClaimCard({
  claim,
  isSelected,
  includeNeutral,
  overridingEvidenceId,
  onSelectClaim,
  onOpenContext,
  onOverrideLabel,
}: ClaimCardProps) {
  const [expanded, setExpanded] = useState(false);
  const counts = useMemo(() => summarizeEvidence(claim), [claim]);

  const visibleEvidence = useMemo(() => {
    const filtered = includeNeutral
      ? claim.evidence
      : claim.evidence.filter((edge) => edge.effective_label !== 'neutral');
    return [...filtered].sort((a, b) => {
      const rankDiff = labelRank(a.effective_label) - labelRank(b.effective_label);
      if (rankDiff !== 0) return rankDiff;
      return b.model_score - a.model_score;
    });
  }, [claim.evidence, includeNeutral]);

  const displayedEvidence = expanded ? visibleEvidence : visibleEvidence.slice(0, 2);
  const hiddenCount = Math.max(0, visibleEvidence.length - displayedEvidence.length);

  return (
    <article className={`claim-card${isSelected ? ' is-selected' : ''}`}>
      <header className="claim-card-header">
        <div className="cluster">
          {counts.entailment > 0 ? (
            <Badge variant="entailment">
              {counts.entailment} {counts.entailment === 1 ? 'support' : 'supports'}
            </Badge>
          ) : null}
          {counts.contradiction > 0 ? (
            <Badge variant="contradiction">
              {counts.contradiction} {counts.contradiction === 1 ? 'refute' : 'refutes'}
            </Badge>
          ) : null}
          {counts.entailment === 0 && counts.contradiction === 0 ? (
            <Badge variant="neutral">No verdict</Badge>
          ) : null}
          {includeNeutral && counts.neutral > 0 ? (
            <Badge variant="neutral">{counts.neutral} context</Badge>
          ) : null}
        </div>

        <div className="claim-card-meta">
          <span className="claim-source-tag" title={claim.source_name}>
            {formatSourceLabel(claim.source_name, 36)}
            {claim.page_no ? ` · p.${claim.page_no}` : ''}
          </span>
          {onOpenContext ? (
            <button
              type="button"
              className="claim-inline-action"
              onClick={() =>
                onOpenContext({
                  documentId: claim.source_document_id,
                  documentName: claim.source_name,
                  charStart: claim.char_start,
                  charEnd: claim.char_end,
                  pageNo: claim.page_no,
                  heading: 'Claim Source Context',
                })
              }
            >
              <BookOpen size={12} aria-hidden="true" />
              Source
            </button>
          ) : null}
          <button
            type="button"
            className="claim-inline-action"
            onClick={() => onSelectClaim(claim.id)}
            aria-pressed={isSelected}
          >
            <SlidersHorizontal size={12} aria-hidden="true" />
            Inspect
          </button>
        </div>
      </header>

      <button
        type="button"
        className="claim-card-text-btn"
        onClick={() => onSelectClaim(claim.id)}
      >
        {claim.text}
      </button>

      {displayedEvidence.length > 0 ? (
        <div className="claim-evidence-list" aria-label="Supporting and refuting passages">
          {displayedEvidence.map((edge) => (
            <InlineEvidenceQuote
              key={edge.id}
              edge={edge}
              claimText={claim.text}
              overriding={overridingEvidenceId === edge.id}
              onOpenContext={onOpenContext}
              onOverrideLabel={onOverrideLabel}
            />
          ))}
          {hiddenCount > 0 ? (
            <button
              type="button"
              className="claim-more-btn"
              onClick={() => setExpanded(true)}
            >
              <ChevronDown size={13} aria-hidden="true" />
              Show {hiddenCount} more {hiddenCount === 1 ? 'passage' : 'passages'}
            </button>
          ) : expanded && visibleEvidence.length > 2 ? (
            <button
              type="button"
              className="claim-more-btn"
              onClick={() => setExpanded(false)}
            >
              <ChevronUp size={13} aria-hidden="true" />
              Show less
            </button>
          ) : null}
        </div>
      ) : (
        <p className="claim-no-evidence text-muted">
          No supporting or refuting passage matched above the confidence threshold.
        </p>
      )}
    </article>
  );
}

export function ClaimsTable({
  claims,
  selectedClaimId,
  sortField,
  sortDirection,
  includeNeutral = false,
  hasActiveFilters = false,
  overridingEvidenceId = null,
  onSelectClaim,
  onOpenContext,
  onOverrideLabel,
  onResetFilters,
  onSort,
}: ClaimsTableProps) {
  if (claims.length === 0) {
    return (
      <EmptyState
        icon={<FileSearch size={22} />}
        title="No matching claims"
        description={
          hasActiveFilters
            ? 'No claims match your current search, document, or verdict filters.'
            : 'Run the analysis pipeline to extract key claims and verify them across your papers.'
        }
        action={
          hasActiveFilters && onResetFilters ? (
            <Button variant="secondary" size="sm" onClick={onResetFilters}>
              <RotateCcw size={14} aria-hidden="true" />
              Reset filters
            </Button>
          ) : undefined
        }
      />
    );
  }

  return (
    <div className="claims-feed" aria-label="Extracted claims">
      <div className="claims-sort-bar">
        <span className="text-muted">Sort by:</span>
        <button
          type="button"
          className={`claims-sort-chip${sortField === 'evidence_count' ? ' is-active' : ''}`}
          onClick={() => onSort('evidence_count')}
        >
          Verified first
          <SortIcon active={sortField === 'evidence_count'} direction={sortDirection} />
        </button>
        <button
          type="button"
          className={`claims-sort-chip${sortField === 'source_name' ? ' is-active' : ''}`}
          onClick={() => onSort('source_name')}
        >
          Document
          <SortIcon active={sortField === 'source_name'} direction={sortDirection} />
        </button>
        <button
          type="button"
          className={`claims-sort-chip${sortField === 'confidence' ? ' is-active' : ''}`}
          onClick={() => onSort('confidence')}
        >
          Relevance
          <SortIcon active={sortField === 'confidence'} direction={sortDirection} />
        </button>
      </div>

      <div className="claims-card-stack">
        {claims.map((claim) => (
          <ClaimCard
            key={claim.id}
            claim={claim}
            isSelected={claim.id === selectedClaimId}
            includeNeutral={includeNeutral}
            overridingEvidenceId={overridingEvidenceId}
            onSelectClaim={onSelectClaim}
            onOpenContext={onOpenContext}
            onOverrideLabel={onOverrideLabel}
          />
        ))}
      </div>
    </div>
  );
}
