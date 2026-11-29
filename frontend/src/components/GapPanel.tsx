import { GAP_KIND_LABEL, GAP_NOTE, gapSourceLabel, type GapView, type QuoteView } from "../lib/gaps";
import { ExcerptView } from "./CodeRecommendationPanel";
import { Badge } from "./ui";

function GapCard({ g }: { g: GapView }) {
  return (
    <li className="gp-item">
      <div className="row gp-title">
        <b>{g.derived_from_verified_text ? GAP_KIND_LABEL[g.kind] : "Model's draft wording"}</b>
        {g.concept_label && <span className="chip">{g.concept_label}</span>}
        <Badge tone={g.derived_from_verified_text ? "slate" : "amber"}>{gapSourceLabel(g)}</Badge>
        {g.seen_in_cases && g.seen_in_cases > 1 && <span className="small muted">seen in {g.seen_in_cases} analyses</span>}
      </div>
      {g.context && <div className="small muted">{g.context}</div>}
      <p className="gp-message">{g.message}</p>
      <dl className="gp-lines">
        <dt>Related finding</dt><dd>{g.finding_ids.length ? g.finding_ids.join(", ") : "Case-level, not tied to one finding"}</dd>
        <dt>Verified evidence held</dt>
        <dd>{g.evidence.length ? g.evidence.map((q, i) => <ExcerptView key={i} q={q} />) : "No verified quote for this concept."}</dd>
        <dt>Why it is insufficient</dt><dd>{g.insufficiency}</dd>
        {g.missing_elements.length > 0 && <><dt>Lexicon element not shown</dt><dd>{g.missing_elements.join(", ")}</dd></>}
        <dt>Documents examined</dt>
        <dd>{g.documents_examined.length ? `${g.documents_examined.join(", ")} (retrieved context)` : "None in the retrieved context"}</dd>
        {g.clarification && <><dt>What would clarify it</dt><dd>{g.clarification}</dd></>}
      </dl>
    </li>
  );
}

/** Documentation gaps for an analysis. Rule and system gaps are listed first; model-reported text is kept apart, unverified. */
export function GapPanel({ gaps, compact = false }: { gaps: GapView[]; compact?: boolean }) {
  if (gaps.length === 0) return null;
  const derived = gaps.filter((g) => g.derived_from_verified_text);
  const modelText = gaps.filter((g) => !g.derived_from_verified_text);
  return (
    <section className="gp-panel" aria-label="Documentation gaps">
      <div className="gp-head"><h3>Documentation gaps</h3>
        <span className="small muted">{derived.length} from verified text or system outcomes{modelText.length ? ` · ${modelText.length} reported by the model` : ""}</span></div>
      {!compact && <p className="small muted gp-note">{GAP_NOTE}</p>}
      {derived.length > 0 && <ul className="gp-list">{derived.map((g) => <GapCard key={g.gap_id + g.message} g={g} />)}</ul>}
      {modelText.length > 0 && (
        <div className="gp-model">
          <h4>Reported by the model (not verified)</h4>
          <p className="small muted">Free text from the model&apos;s draft. It was not checked against the source text and is not used for coverage.</p>
          <ul className="gp-list">{modelText.map((g) => <GapCard key={g.gap_id + g.message} g={g} />)}</ul>
        </div>
      )}
    </section>
  );
}
