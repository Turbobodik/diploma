import {
  ArrowUpRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Compass,
  XCircle,
} from 'lucide-react';
import { useMemo, useState } from 'react';

import type { ClaimItem, EvidenceItem } from '../../models/api';

export interface BigPictureSummaryProps {
  claims: ClaimItem[];
  documentCount: number;
  onFocusClaim: (claimId: string) => void;
}

function shortenDocName(filename: string, maxLen = 30): string {
  const base = filename
    .replace(/\.(pdf|txt)$/i, '')
    .replace(/-[a-z0-9]{8,}$/i, '')
    .replace(/[-_]+/g, ' ')
    .trim();
  const label = base || filename;
  return label.length <= maxLen ? label : `${label.slice(0, maxLen - 1).trimEnd()}…`;
}

interface SynthesisEntry {
  claim: ClaimItem;
  topEvidence: EvidenceItem;
  count: number;
}

export function BigPictureSummary({
  claims,
  documentCount,
  onFocusClaim,
}: BigPictureSummaryProps) {
  const [collapsed, setCollapsed] = useState(false);

  const { agreed, disputed, totalAgreed, totalDisputed, unverifiedCount } = useMemo(() => {
    const agreedList: SynthesisEntry[] = [];
    const disputedList: SynthesisEntry[] = [];
    let unverified = 0;

    for (const claim of claims) {
      const supports = claim.evidence
        .filter((e) => e.effective_label === 'entailment')
        .sort((a, b) => b.model_score - a.model_score);
      const refutes = claim.evidence
        .filter((e) => e.effective_label === 'contradiction')
        .sort((a, b) => b.model_score - a.model_score);

      if (supports.length === 0 && refutes.length === 0) {
        unverified += 1;
      }
      if (supports.length > 0) {
        agreedList.push({ claim, topEvidence: supports[0], count: supports.length });
      }
      if (refutes.length > 0) {
        disputedList.push({ claim, topEvidence: refutes[0], count: refutes.length });
      }
    }

    agreedList.sort(
      (a, b) => b.count - a.count || b.topEvidence.model_score - a.topEvidence.model_score,
    );
    disputedList.sort(
      (a, b) => b.count - a.count || b.topEvidence.model_score - a.topEvidence.model_score,
    );

    return {
      agreed: agreedList.slice(0, 4),
      disputed: disputedList.slice(0, 4),
      totalAgreed: agreedList.length,
      totalDisputed: disputedList.length,
      unverifiedCount: unverified,
    };
  }, [claims]);

  if (claims.length === 0) {
    return null;
  }

  return (
    <section
      className="surface-card surface-card-compact big-picture-card"
      aria-label="Big picture synthesis"
    >
      <div className="big-picture-header">
        <div className="big-picture-title-group">
          <Compass size={17} aria-hidden="true" className="big-picture-icon" />
          <div>
            <h2 className="big-picture-title">Big Picture</h2>
            <p className="big-picture-subtitle text-muted">
              {documentCount} {documentCount === 1 ? 'paper' : 'papers'} · {totalAgreed} confirmed
              {' · '}
              {totalDisputed} disputed · {unverifiedCount} standalone
            </p>
          </div>
        </div>
        <button
          type="button"
          className="claim-inline-action"
          onClick={() => setCollapsed((prev) => !prev)}
          aria-expanded={!collapsed}
        >
          {collapsed ? (
            <>
              <ChevronDown size={13} aria-hidden="true" />
              Show summary
            </>
          ) : (
            <>
              <ChevronUp size={13} aria-hidden="true" />
              Hide
            </>
          )}
        </button>
      </div>

      {!collapsed ? (
        <div className="big-picture-grid">
          <div className="big-picture-col">
            <h3 className="big-picture-col-title is-entailment">
              <CheckCircle2 size={15} aria-hidden="true" />
              Where papers agree ({totalAgreed})
            </h3>
            {agreed.length > 0 ? (
              <ul className="big-picture-list">
                {agreed.map(({ claim, topEvidence, count }) => (
                  <li key={claim.id}>
                    <button
                      type="button"
                      className="big-picture-item"
                      onClick={() => onFocusClaim(claim.id)}
                    >
                      <span className="big-picture-claim">{claim.text}</span>
                      <span className="big-picture-meta-row text-muted">
                        <span>
                          Confirmed by {shortenDocName(topEvidence.document_name)}
                          {count > 1 ? ` (+${count - 1})` : ''}
                        </span>
                        <span className="big-picture-open-hint">
                          Open
                          <ArrowUpRight size={13} aria-hidden="true" />
                        </span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="big-picture-empty text-muted">
                No direct cross-paper confirmations found above the confidence threshold yet.
              </p>
            )}
          </div>

          <div className="big-picture-col">
            <h3 className="big-picture-col-title is-contradiction">
              <XCircle size={15} aria-hidden="true" />
              Where papers disagree ({totalDisputed})
            </h3>
            {disputed.length > 0 ? (
              <ul className="big-picture-list">
                {disputed.map(({ claim, topEvidence, count }) => (
                  <li key={claim.id}>
                    <button
                      type="button"
                      className="big-picture-item"
                      onClick={() => onFocusClaim(claim.id)}
                    >
                      <span className="big-picture-claim">{claim.text}</span>
                      <span className="big-picture-meta-row text-muted">
                        <span>
                          Refuted by {shortenDocName(topEvidence.document_name)}
                          {count > 1 ? ` (+${count - 1})` : ''}
                        </span>
                        <span className="big-picture-open-hint">
                          Open
                          <ArrowUpRight size={13} aria-hidden="true" />
                        </span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="big-picture-empty text-muted">
                No direct contradictions detected across these papers.
              </p>
            )}
          </div>
        </div>
      ) : null}
    </section>
  );
}
