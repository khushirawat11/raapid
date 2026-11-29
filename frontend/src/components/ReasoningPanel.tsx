import type { FindingReasoning } from "../services/types";
import { ACTION_LABEL, REASONING_NOTE, STRENGTH_LABEL, STRENGTH_TONE, statementVisibility, temporalLine } from "../lib/reasoning";
import { Icon } from "./Icon";
import { Badge } from "./ui";

/** Structured reasoning for one finding. Every field is a fixed rule output; no model prose appears here. */
export function ReasoningPanel({ r, available, compact = false }: {
  r: FindingReasoning;
  available: (docId: string) => boolean | null;
  compact?: boolean;
}) {
  const status = r.contradicting_statements.map((s) => ({ ...s, vis: statementVisibility(s.source_available ?? available(s.doc_id)) }));
  return (
    <section className="rp-panel" aria-label="Clinical reasoning">
      <div className="rp-head">
        <Badge tone={STRENGTH_TONE[r.evidence_strength]}>{STRENGTH_LABEL[r.evidence_strength]}</Badge>
        <span className="small rp-temporal">{temporalLine(r)}</span>
      </div>
      {!compact && <p className="small muted rp-basis">{r.evidence_strength_basis}</p>}
      <div className="rp-action"><Icon name="chev" size={12} /><b>{ACTION_LABEL[r.next_review_action]}.</b> <span className="small">{r.next_review_text}</span></div>
      {!compact && (
        <>
          <dl className="rp-lines">
            <dt>Supporting evidence</dt><dd>{r.supporting_evidence_ids.length ? `${r.supporting_evidence_ids.length} verified quote(s) presented as active` : "None presented as active"}</dd>
            <dt>Historical or resolved</dt><dd>{r.historical_evidence_ids.length ? `${r.historical_evidence_ids.length} verified quote(s)` : "None"}</dd>
            <dt>Suspected or uncertain</dt><dd>{r.uncertain_evidence_ids.length ? `${r.uncertain_evidence_ids.length} verified quote(s)` : "None"}</dd>
          </dl>
          {status.length > 0 && (
            <div className="rp-statements">
              <h4>Contradicting statements</h4>
              {status.map((s, i) => (
                <div key={s.flag_id + i} className="rp-statement">
                  <div className="small muted mono">{s.doc_id} · {s.doc_date} · {s.status.toLowerCase()}</div>
                  {s.vis === "shown" && <blockquote className="cr-quote"><span className="small muted">chars {s.char_start}–{s.char_end}</span><span>“{s.quote}”</span></blockquote>}
                  {s.vis === "deleted" && <div className="small cr-deleted"><Icon name="ban" size={13} /> Source document {s.doc_id} was deleted. This statement is not valid evidence and is hidden.</div>}
                  {s.vis === "unchecked" && <div className="small muted"><Icon name="clock" size={13} /> Source availability for {s.doc_id} has not been checked, so the statement is hidden.</div>}
                </div>
              ))}
            </div>
          )}
          {r.unverified_citation_notes.length > 0 && (
            <div className="rp-list"><h4>Unverified model citations</h4><ul>{r.unverified_citation_notes.map((n, i) => <li key={i} className="small">{n}</li>)}</ul></div>
          )}
          {r.documentation_limitations.length > 0 && (
            <div className="rp-list"><h4>Documentation limitations</h4><ul>{r.documentation_limitations.map((n, i) => <li key={i} className="small">{n}</li>)}</ul></div>
          )}
          {r.uncertainty_notes.length > 0 && (
            <div className="rp-list"><h4>Uncertainty</h4><ul>{r.uncertainty_notes.map((n, i) => <li key={i} className="small">{n}</li>)}</ul></div>
          )}
          <p className="small muted rp-note">{REASONING_NOTE}</p>
        </>
      )}
    </section>
  );
}
