import type { CodingStatus, LookupSource, TerminologyInfo, ToolStatus } from "../services/types";
import { CODE_NOTE, CODING_STATUS_LABEL, LOOKUP_LABEL, LOOKUP_SOURCE_LABEL, REVIEW_STATUS_LABEL, TERMINOLOGY_NOTE, VALIDATION_LABEL,
  lookupLimitationLines, type CodeFindingView, type CodeView, type QuoteView } from "../lib/gaps";
import { Icon } from "./Icon";
import { Badge } from "./ui";

const VALIDATION_TONE: Record<string, string> = { KEYWORD_RULES_PASSED: "green", SPECIFICITY_NOT_SHOWN: "amber", EXCLUDED_BY_TERM: "amber",
  OFFICIAL_RULES_MET: "green", OFFICIAL_SPECIFICITY_INSUFFICIENT: "amber" };
const SOURCE_TONE: Record<string, string> = { OFFICIAL_SNAPSHOT: "teal", CURATED_FALLBACK: "amber", UNAVAILABLE: "red" };
const STATUS_TONE: Record<string, string> = { CANDIDATE_FOUND: "green", SPECIFICITY_INSUFFICIENT: "amber", NO_MATCHING_CANDIDATE: "slate",
  HUMAN_REVIEW_REQUIRED: "amber", DOCUMENTATION_GAP: "slate", LOOKUP_UNAVAILABLE: "red", OUTSIDE_OFFICIAL_SUBSET: "slate" };

/** P2D: lookup-level information from the server. Optional, so older responses still render. */
export interface LookupInfo {
  concept_label: string; lookup_status: ToolStatus; error: string | null;
  lookup_source?: LookupSource | null; coding_status?: CodingStatus | null; terminology?: TerminologyInfo | null;
  missing_elements?: string[]; missing_element_labels?: Record<string, string>; review_reasons?: string[]; notes?: string[];
}
const LOOKUP_TONE: Record<string, string> = { OK: "slate", ERROR: "red", TIMEOUT: "red" };
const REVIEW_TONE: Record<string, string> = { FINDING_APPROVED_BY_REVIEWER: "teal", NOT_APPROVED: "slate", CASE_REJECTED: "red" };

/** One verified excerpt. An excerpt whose source status is unknown or deleted is never shown as valid text. */
export function ExcerptView({ q }: { q: QuoteView }) {
  if (q.source_available === false) {
    return <div className="small cr-deleted"><Icon name="ban" size={13} /> Source document {q.doc_id} was deleted. This excerpt is not valid evidence and is hidden.</div>;
  }
  if (q.source_available === null) {
    return <div className="small muted"><Icon name="clock" size={13} /> Source availability for {q.doc_id} has not been checked, so the excerpt is hidden.</div>;
  }
  return <blockquote className="cr-quote"><span className="small muted mono">{q.doc_id} · {q.doc_date}</span><span>“{q.quote}”</span></blockquote>;
}

/** Why a candidate is not in candidate_codes, in plain words. Rejected candidates stay visible with this reason. */
function notListedReason(c: CodeView): string | null {
  if (c.listed_as_candidate) return null;
  if (c.validation === "KEYWORD_RULES_PASSED") return "Not listed: only the top two supported lookup candidates per finding are listed. Shown for transparency only.";
  return "Not listed as a candidate code. Shown for transparency only; the limitation is described above.";
}

interface Group { key: string; finding: CodeFindingView | null; candidates: CodeView[] }

/** Candidates grouped under the finding they relate to. A candidate appears under each finding it is linked to. */
export function groupByFinding(items: CodeView[]): Group[] {
  const groups = new Map<string, Group>();
  for (const c of items) {
    if (c.findings.length === 0) {
      const g = groups.get("__none") ?? { key: "__none", finding: null, candidates: [] };
      g.candidates.push(c); groups.set("__none", g); continue;
    }
    for (const f of c.findings) {
      const g = groups.get(f.finding_id) ?? { key: f.finding_id, finding: f, candidates: [] };
      if (!g.candidates.includes(c)) g.candidates.push(c);
      groups.set(f.finding_id, g);
    }
  }
  return [...groups.values()];
}

function Candidate({ c, finding }: { c: CodeView; finding: CodeFindingView | null }) {
  const reason = notListedReason(c);
  const official = c.lookup_source === "OFFICIAL_SNAPSHOT";
  const notSupported = c.role === "not_supported";
  return (
    <li className="cr-item">
      <div className="cr-title"><b className="mono">{c.code}</b><span>{c.description}</span></div>
      <div className="row cr-badges">
        {notSupported ? <Badge tone="amber" icon="alert">Not supported by the documentation</Badge>
          : c.listed_as_candidate ? <Badge tone="green" icon="check">Listed as a candidate code</Badge>
          : <Badge tone="slate">Lookup candidate, not listed</Badge>}
        {c.lookup_source && <Badge tone={SOURCE_TONE[c.lookup_source] ?? "slate"}>{LOOKUP_SOURCE_LABEL[c.lookup_source]}</Badge>}
        {c.suggested_by_model && <Badge tone="blue">Model suggested</Badge>}
      </div>
      <dl className="cr-lines">
        <dt>Why it was retrieved</dt>
        <dd>{c.why_retrieved}{c.matched_terms.length > 0 && <> · matched: {c.matched_terms.join(", ")}</>}</dd>
      </dl>
      <div className="row cr-status">
        <span className="cr-k">Lookup</span><Badge tone={LOOKUP_TONE[c.lookup_status]}>{LOOKUP_LABEL[c.lookup_status]}</Badge>
        <span className="cr-k">{official ? "Official rule" : "Keyword check"}</span><Badge tone={VALIDATION_TONE[c.validation]}>{VALIDATION_LABEL[c.validation]}</Badge>
        <span className="cr-k">Review</span>
        {finding ? <Badge tone={REVIEW_TONE[finding.review_status] ?? "slate"}>{REVIEW_STATUS_LABEL[finding.review_status] ?? finding.review_status}</Badge>
          : <Badge tone="slate">No related finding</Badge>}
      </div>
      {lookupLimitationLines(c).map((l, j) => <div key={j} className="small muted cr-limit">{l}</div>)}
      {reason && <div className="small muted cr-limit">{reason}</div>}
    </li>
  );
}

/** Candidate codes from the lookup table, grouped under their finding. Excerpts appear once per finding. */
export function CodeRecommendationPanel({ items, lookups = [], compact = false }: {
  items: CodeView[];
  lookups?: LookupInfo[];
  compact?: boolean;
}) {
  const failed = lookups.filter((l) => l.lookup_status !== "OK");
  const sourced = lookups.filter((l) => l.lookup_source);
  if (items.length === 0 && failed.length === 0 && sourced.length === 0) return null;
  const groups = groupByFinding(items);
  return (
    <section className="cr-panel" aria-label="Candidate codes from the lookup table">
      <div className="cr-head"><h3>Candidate codes from the lookup table</h3><span className="small muted">Lookup results for transparency. Not coding decisions.</span></div>
      {failed.map((l) => (
        <div key={l.concept_label} className="notice warn small"><Icon name="alert" size={14} />
          <span>{LOOKUP_LABEL[l.lookup_status]} for “{l.concept_label}”. No codes are available from it. This does not mean no code applies.</span></div>
      ))}
      {sourced.map((l) => (
        <div key={`src-${l.concept_label}`} className="cr-lookup">
          <div className="row cr-badges">
            <b>{l.concept_label}</b>
            <Badge tone={SOURCE_TONE[l.lookup_source ?? ""] ?? "slate"}>{LOOKUP_SOURCE_LABEL[l.lookup_source ?? "UNAVAILABLE"]}</Badge>
            {l.coding_status && <Badge tone={STATUS_TONE[l.coding_status] ?? "slate"}>{CODING_STATUS_LABEL[l.coding_status]}</Badge>}
          </div>
          {l.terminology && (
            <div className="small muted mono">ICD-10-CM {l.terminology.release} · rules {l.terminology.rules_version} · checksum {l.terminology.snapshot_sha256.slice(0, 12)}…</div>
          )}
          {l.lookup_source === "CURATED_FALLBACK" && <div className="small muted">Curated fallback table. These codes are not the official code set.</div>}
          {(l.missing_elements ?? []).map((k) => (
            <div key={k} className="small muted">Not documented: {l.missing_element_labels?.[k] ?? k}.</div>
          ))}
          {(l.review_reasons ?? []).map((r, j) => <div key={`r${j}`} className="notice warn small"><Icon name="alert" size={14} /><span>{r}</span></div>)}
          {(l.notes ?? []).map((n, j) => <div key={`n${j}`} className="small muted">{n}</div>)}
        </div>
      ))}
      {groups.map((g) => (
        <div key={g.key} className="cr-group">
          <div className="cr-group-head">
            {g.finding ? (
              <>
                <b>{g.finding.label}</b>
                <Badge tone={g.finding.coverage === "SUPPORTED" ? "green" : g.finding.coverage === "UNSUPPORTED" ? "red" : "amber"}>{g.finding.coverage.replace(/_/g, " ").toLowerCase()}</Badge>
                <span className="small muted">Finding {g.finding.finding_id}</span>
              </>
            ) : <b>No related finding in this analysis</b>}
          </div>
          {g.finding && (
            <div className="cr-evidence">
              <span className="cr-k">Supporting evidence for this finding</span>
              {g.finding.quotes.length ? g.finding.quotes.map((q, j) => <ExcerptView key={j} q={q} />)
                : <div className="small muted">No verified excerpt for this finding.</div>}
            </div>
          )}
          <ul className="cr-list">{g.candidates.map((c, i) => <Candidate key={c.code + i} c={c} finding={g.finding} />)}</ul>
        </div>
      ))}
      {!compact && <p className="small muted cr-note">{CODE_NOTE}</p>}
      {!compact && sourced.length > 0 && <p className="small muted cr-note">{TERMINOLOGY_NOTE}</p>}
    </section>
  );
}
