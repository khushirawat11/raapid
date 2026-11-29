import { ReactNode, useEffect, useRef, useState } from "react";
import type { CaseResult, ContradictionFlag, Finding, ToolResult } from "../services/types";
import { EvidenceCard } from "./Evidence";
import { Icon } from "./Icon";
import { AssertBadge, Badge, Card, CoverageBadge, EmbedderBadge, ReviewBadge, StatusBadge, ToolBadge, Bar, ms, num, pct, title } from "./ui";
import { isCodingGap, reviewStatusNote } from "../lib/helpers";
import { useConfig } from "../hooks/useConfig";
import { useDocumentIds } from "../hooks/useDocumentIds";
import { CodeRecommendationPanel } from "./CodeRecommendationPanel";
import { GapPanel } from "./GapPanel";
import { ReasoningPanel } from "./ReasoningPanel";
import { STRENGTH_LABEL, STRENGTH_TONE } from "../lib/reasoning";
import { caseCodeViews, caseGapViews, caseLookupErrors } from "../lib/caseViews";
import { abstentionTitle, timelineLayout, usd } from "../lib/helpers";
import type { AssertionStatus } from "../services/types";

export function Scorecard({ r }: { r: CaseResult }) {
  const c = r.confidence;
  const lvl = c.retrieval_relevance.level;
  const Tile = ({ t, children, sub }: { t: string; children: ReactNode; sub?: ReactNode }) => (
    <Card className="sc-tile"><h3>{t}</h3>{children}{sub && <div className="small muted" style={{ marginTop: 8 }}>{sub}</div>}</Card>
  );
  return (
    <div className="col">
      <div className="row" style={{ justifyContent: "space-between" }}><h2>Evidence Integrity Scorecard</h2><span className="chip">six independent measurements · no combined score</span></div>
      <div className="grid g6">
        <Tile t="1 · Retrieval relevance" sub={`${c.retrieval_relevance.chunks_above_threshold} chunk(s) ≥ threshold ${c.retrieval_relevance.threshold} · mean ${num(c.retrieval_relevance.mean_score_above_threshold, 3)}`}>
          <div className="big">{num(c.retrieval_relevance.top_score, 3)} <span className="small muted">top cosine</span></div>
          <Bar value={c.retrieval_relevance.top_score} threshold={c.retrieval_relevance.threshold} />
          <div style={{ marginTop: 8 }}><Badge tone={lvl === "HIGH" ? "green" : lvl === "MEDIUM" ? "blue" : lvl === "LOW" ? "amber" : "slate"}>{lvl} similarity band</Badge></div></Tile>
        <Tile t="2 · Evidence coverage" sub={`${c.evidence_coverage.total_findings} finding(s) assessed`}>
          <div className="row" style={{ gap: 8 }}>
            <Badge tone="green" icon="check">{c.evidence_coverage.supported} supported</Badge>
            <Badge tone="amber" icon="alert">{c.evidence_coverage.partially_supported} partial</Badge>
            <Badge tone="red" icon="ban">{c.evidence_coverage.unsupported} unsupported</Badge></div></Tile>
        <Tile t="3 · Citation completeness" sub={`${c.citation_completeness.findings_with_verified_citation}/${c.citation_completeness.total_findings} findings have ≥1 verified citation`}>
          <div className="big">{c.citation_completeness.verified_citations}<span className="muted">/{c.citation_completeness.total_citations}</span> <span className="small muted">citations verified</span></div></Tile>
        <Tile t="4 · Contradiction status" sub={c.contradiction_status.categories.map(title).join(", ") || "No conflicting statements found"}>
          {c.contradiction_status.count > 0 ? <Badge tone="violet" icon="split">{c.contradiction_status.count} detected · not resolved</Badge> : <Badge tone="slate" icon="check">None detected</Badge>}</Tile>
        <Tile t="5 · Schema validity" sub={`${c.schema_validity.attempts} LLM attempt(s)${c.schema_validity.repaired ? " · repaired after retry" : ""}`}>
          {!c.schema_validity.llm_called ? <Badge tone="slate">LLM not called</Badge>
            : c.schema_validity.valid ? <Badge tone="green" icon="check">{c.schema_validity.first_attempt_valid ? "Valid on first attempt" : "Valid after repair"}</Badge>
            : <Badge tone="red" icon="x">Invalid — rejected</Badge>}</Tile>
        <Tile t="6 · Abstention status" sub={c.abstention_status.code ? title(c.abstention_status.code) : "System produced suggestions"}>
          {c.abstention_status.abstained ? <Badge tone="slate" icon="pause">Abstained</Badge> : <Badge tone="teal" icon="check">Did not abstain</Badge>}</Tile>
      </div>
      <p className="small muted">{c.disclaimer}</p>
    </div>
  );
}

export function FindingCard({ f, r, onOpen }: { f: Finding; r: CaseResult; onOpen: () => void }) {
  const blocked = f.coverage === "UNSUPPORTED";
  const codes = r.candidate_codes.filter((c) => f.candidate_code_ids.includes(c.code) || c.finding_id === f.finding_id);
  return (
    <Card onClick={onOpen} className={"finding " + (blocked ? "blocked" : "")}>
      <div className="col" style={{ flex: 1, gap: 10 }}>
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h3 style={{ fontSize: 15 }}>{f.label}</h3>
          <div className="row" style={{ gap: 8 }}><AssertBadge a={f.assertion} /><CoverageBadge c={f.coverage} /></div>
        </div>
        <p className="small" style={{ color: "var(--ink-2)" }}>{f.rationale}</p>
        {(() => { const rs = r.reasoning?.find((x) => x.finding_id === f.finding_id); return rs ? <div className="row" style={{ gap: 8 }}><Badge tone={STRENGTH_TONE[rs.evidence_strength]}>{STRENGTH_LABEL[rs.evidence_strength]}</Badge></div> : null; })()}
        <div className="row" style={{ gap: 8 }}>
          <span className="chip"><Icon name="link" size={12} />{f.evidence_ids.length} evidence item(s)</span>
          {f.conflict_flag_ids.length > 0 && <Badge tone="violet" icon="split">{f.conflict_flag_ids.length} conflict flag(s)</Badge>}
          {codes.map((c) => <span key={c.code} className="chip mono">{c.code}</span>)}
          {blocked && <Badge tone="red" icon="ban">Blocked – cannot be approved</Badge>}
          <span className="small muted" style={{ marginLeft: "auto" }}>Open traceability <Icon name="chev" size={12} /></span>
        </div>
        {blocked && f.blocked_reason && <div className="small" style={{ color: "var(--red)" }}>{f.blocked_reason}</div>}
      </div>
    </Card>
  );
}

export function ToolCard({ t }: { t: ToolResult }) {
  return (
    <div className="card" style={{ padding: 14, boxShadow: "none" }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div className="row" style={{ gap: 8 }}><Icon name="tool" size={16} /><b className="mono">{t.tool_name}</b><ToolBadge s={t.status} /></div>
        <span className="small muted num">{ms(t.duration_ms)} · {t.attempts} attempt(s)</span>
      </div>
      <p className="small muted" style={{ margin: "8px 0" }}>{t.note}</p>
      {t.error && <div className="small" style={{ color: "var(--red)", marginBottom: 8 }}>Error: {t.error}</div>}
      <details className="acc"><summary className="small"><Icon name="chev" size={12} /> Inputs / output</summary>
        <pre className="json" style={{ marginTop: 8, maxHeight: 240 }}>{JSON.stringify({ inputs: t.inputs, output: t.output }, null, 2)}</pre></details>
    </div>
  );
}

const STATUS_LOOK: Record<string, [string, string]> = {
  ACTIVE: ["green", "check"], ALLOWS: ["green", "check"], RESOLVED: ["slate", "check"], NEGATED: ["red", "x"],
  DISALLOWS: ["red", "ban"], DISCONTINUED: ["red", "pause"], UNCERTAIN: ["amber", "help"], MENTIONED: ["amber", "alert"], CONFLICTING: ["violet", "split"],
};
const LABEL_H = 72, STEM = 8;

/** Date timeline of a flag's statements: marker per statement (colour + icon + text status), quotes listed below. */
export function ConflictTimeline({ f }: { f: ContradictionFlag }) {
  const pts = timelineLayout(f.statements.map((s) => s.doc_date));
  const look = (st: AssertionStatus) => STATUS_LOOK[st] ?? ["slate", "alert"];
  const depth = (lane: number) => Math.floor(lane / 2);
  const below = pts.filter((p) => p.lane % 2 === 0), above = pts.filter((p) => p.lane % 2 === 1);
  const areaH = (list: typeof pts) => list.length ? (Math.max(...list.map((p) => depth(p.lane))) + 1) * LABEL_H + STEM : 0;
  const dates = f.statements.map((s) => s.doc_date).sort();
  return (
    <div className="col" style={{ gap: 4 }}>
      <div className="tl" role="img" aria-label={`Timeline of ${f.statements.length} conflicting statements for ${f.concept_label}`}>
        <div style={{ height: areaH(above), position: "relative" }} className="tl-labels">
          {f.statements.map((s, i) => pts[i].lane % 2 === 1 && <TlLabel key={i} s={s} n={i + 1} p={pts[i]} up h={depth(pts[i].lane) * LABEL_H + STEM} look={look(s.status)} />)}
        </div>
        <div className="tl-axis">
          {f.statements.map((s, i) => { const [tone, ic] = look(s.status); return (
            <span key={i} className={"tl-mark tone-" + tone} style={{ left: pts[i].pos * 100 + "%" }} title={`${s.doc_id} · ${s.doc_date} · ${title(s.status)}`}><Icon name={ic} size={13} /></span>); })}
        </div>
        <div style={{ height: areaH(below), position: "relative" }} className="tl-labels">
          {f.statements.map((s, i) => pts[i].lane % 2 === 0 && <TlLabel key={i} s={s} n={i + 1} p={pts[i]} h={depth(pts[i].lane) * LABEL_H + STEM} look={look(s.status)} />)}
        </div>
      </div>
      {dates.length > 1 && <div className="tl-ends small muted mono" style={{ padding: "0 12px" }}><span>{dates[0]}</span><span>{f.date_gap_days !== null ? `${f.date_gap_days} days` : ""}</span><span>{dates[dates.length - 1]}</span></div>}
      <ol className="tl-list">
        {f.statements.map((s, i) => { const [tone] = look(s.status); return (
          <li key={i}><span className={"tl-num tone-" + tone}>{i + 1}</span>
            <div><div className="small muted mono">{s.doc_id} · {s.doc_date} · {title(s.status)}</div><div className={"quote " + (s.status === "ACTIVE" || s.status === "ALLOWS" ? "" : "res")}>“{s.quote}”</div></div></li>); })}
      </ol>
      {above.length + below.length === 0 && <div className="small muted">No statements.</div>}
    </div>
  );
}
function TlLabel({ s, n, p, up, h, look }: { s: ContradictionFlag["statements"][number]; n: number; p: { pos: number }; up?: boolean; h: number; look: [string, string] }) {
  const [tone, ic] = look;
  return (
    <div className={"tl-label" + (up ? " up" : "")} style={{ left: p.pos * 100 + "%" }}>
      <span className="stem" style={{ height: h }} />
      <span className="doc mono">{n} · {s.doc_id}</span><span className="muted mono">{s.doc_date}</span>
      <Badge tone={tone} icon={ic}>{title(s.status)}</Badge>
    </div>
  );
}

export function ConflictCard({ f }: { f: ContradictionFlag }) {
  return (
    <div className="card" style={{ borderColor: "var(--violet-bg)", background: "linear-gradient(180deg,var(--surface),var(--violet-bg))" }}>
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
        <div className="row" style={{ gap: 8 }}><Icon name="split" /><b>{f.concept_label}</b><Badge tone="violet">{title(f.category)}</Badge></div>
        <Badge tone="slate">Resolution: {title(f.resolution)}</Badge>
      </div>
      <p className="small" style={{ marginBottom: 12 }}>{f.summary}</p>
      <ConflictTimeline f={f} />
      {(f.temporal_note || f.date_gap_days !== null) && <div className="notice warn" style={{ marginTop: 12 }}><Icon name="clock" size={16} /><span>{f.temporal_note ?? `${f.date_gap_days} days apart.`}</span></div>}
    </div>
  );
}

export function TraceDrawer({ f, r, onClose, available }: { f: Finding; r: CaseResult; onClose: () => void; available: (docId: string) => boolean | null }) {
  // Keyboard accessibility: Escape closes the drawer and focus moves to its Close button when it opens.
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  const ev = r.evidence.filter((e) => f.evidence_ids.includes(e.evidence_id));
  const flags = r.contradiction_flags.filter((c) => f.conflict_flag_ids.includes(c.flag_id));
  const codes = r.candidate_codes.filter((c) => f.candidate_code_ids.includes(c.code) || c.finding_id === f.finding_id);
  const tools = r.tool_results.filter((t) => JSON.stringify(t.inputs).includes(f.concept_key) || t.tool_name.includes("policy") || codes.some((c) => c.source_tool_call_id === t.tool_call_id));
  const codeItems = caseCodeViews(r, available).filter((v) => v.finding_ids.includes(f.finding_id));
  const blocked = f.coverage === "UNSUPPORTED";
  return (
    <>
      <div className="drawer-bg" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-label="Evidence traceability">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div><div className="eyebrow">Evidence traceability</div><h2 style={{ fontSize: 20, marginTop: 4 }}>{f.label}</h2></div>
          <button ref={closeRef} className="btn sm" onClick={onClose} aria-label="Close (Esc)"><Icon name="x" size={14} /> Close</button>
        </div>
        <div className="row" style={{ gap: 8 }}><AssertBadge a={f.assertion} /><CoverageBadge c={f.coverage} />
          {blocked ? <Badge tone="red" icon="ban">Blocked – cannot be approved</Badge> : f.approvable ? <Badge tone="teal" icon="shield">Approvable by reviewer</Badge> : <Badge tone="amber" icon="alert">Not approvable</Badge>}</div>
        {f.coverage_reasons.length > 0 && <Card><h3 style={{ marginBottom: 8 }}>Coverage reasoning (rule-based)</h3><ul style={{ margin: 0, paddingLeft: 18 }}>{f.coverage_reasons.map((x, i) => <li key={i}>{x}</li>)}</ul></Card>}
        <section className="col"><h3>Why the system generated this suggestion</h3><p>{f.rationale}</p></section>
        <section className="col"><h3>Model interpretation <span className="small muted">(not evidence)</span></h3>
          <div className="interp">{f.interpretation || "—"}{f.model_claimed_assertion && <div className="small" style={{ marginTop: 6 }}>Model claimed assertion: {f.model_claimed_assertion} · system-derived: {f.assertion}</div>}</div></section>
        <section className="col"><h3>Direct evidence ({ev.length})</h3>
          {ev.length === 0 ? <div className="notice warn"><Icon name="alert" size={16} />No verified evidence is linked to this finding.</div> : ev.map((e) => <Card key={e.evidence_id}><EvidenceCard ev={e} /></Card>)}</section>
        {(() => { const rs = r.reasoning?.find((x) => x.finding_id === f.finding_id); return rs ? <section className="col"><h3>Clinical reasoning</h3><ReasoningPanel r={rs} available={available} /></section> : null; })()}
        {flags.length > 0 && <section className="col"><h3>Related conflicting evidence</h3>{flags.map((c) => <ConflictCard key={c.flag_id} f={c} />)}</section>}
        {codeItems.length > 0 && <section className="col"><h3>Candidate codes for this finding</h3><CodeRecommendationPanel items={codeItems} compact /></section>}
        {tools.length > 0 && <section className="col"><h3>Tool invocations</h3>{tools.map((t) => <ToolCard key={t.tool_call_id} t={t} />)}</section>}
      </aside>
    </>
  );
}

export function CaseView({ r }: { r: CaseResult }) {
  const [open, setOpen] = useState<Finding | null>(null);
  const docs = useDocumentIds();
  const [copied, setCopied] = useState(false);
  const m = r.processing_metadata;
  const cfg = useConfig();
  const copy = async () => { try { await navigator.clipboard.writeText(JSON.stringify(r, null, 2)); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* clipboard unavailable */ } };
  return (
    <div className="col" style={{ gap: 24 }}>
      <Card>
        <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
          <div className="col" style={{ gap: 8, flex: 1, minWidth: 260 }}>
            <div className="eyebrow">Case <span className="mono" style={{ textTransform: "none", letterSpacing: 0 }}>{r.case_id}</span></div><h2 style={{ fontSize: 18 }}>“{r.query}”</h2>
            <div className="row" style={{ gap: 8 }}><StatusBadge s={r.processing_status} /><ReviewBadge s={r.review_state} />{reviewStatusNote(r.review_state) && <span className="small muted">{reviewStatusNote(r.review_state)}</span>}
              {r.patient_id && <span className="chip">{r.patient_id}</span>}
              {m.llm_is_mock ? <span className="mock-badge" title="Output produced by a deterministic simulation, not a real LLM">MOCK LLM</span> : <Badge tone="blue">{m.llm_provider} · {m.llm_model}</Badge>}
              <EmbedderBadge provider={m.embedding_provider || cfg?.embedding_provider} threshold={r.retrieval?.threshold ?? r.confidence.retrieval_relevance.threshold} />
              {m.llm_served_model && m.llm_served_model !== m.llm_model && <Badge tone="amber" icon="alert">served by {m.llm_served_model}</Badge>}
              {m.fault_injected && <Badge tone="amber" icon="bolt">Fault injected: {title(m.fault_injected)}</Badge>}</div>
          </div>
          <div className="small muted col" style={{ gap: 2, textAlign: "right" }}>
            <span className="mono">{m.request_id}</span><span className="num"><Icon name="clock" size={12} /> {ms(m.latency_ms)} · prompt {m.prompt_version}</span>
            <span className="num">tokens {m.token_usage.prompt_tokens}+{m.token_usage.completion_tokens}{m.token_usage.estimated ? " (estimated)" : ""}</span>
            {m.llm_served_model && <span className="mono" title="Model that actually answered">model {m.llm_served_model}</span>}
            {m.token_usage.estimated_cost_usd != null && <span className="num" title="List-price estimate">est. cost {usd(m.token_usage.estimated_cost_usd)}</span>}
          </div>
        </div>
      </Card>

      {r.error && <div className="errbox"><Icon name="alert" /><div><b>{title(r.error.code)}</b>{r.error.stage && <span className="small"> · stage {r.error.stage}</span>}<div>{r.error.message}</div></div></div>}

      {r.abstention_reason && (
        <Card className="" ><div className="row" style={{ gap: 12, alignItems: "flex-start" }}>
          <div className="tile-ico slate"><Icon name="pause" /></div>
          <div className="col" style={{ flex: 1, gap: 8 }}><div className="row" style={{ gap: 8 }}><div><div className="eyebrow">System abstained</div><h2>{abstentionTitle(r.abstention_reason.code)}</h2></div><Badge tone="slate">{r.abstention_reason.code}</Badge></div>
            <p>{r.abstention_reason.message}</p>
            {!r.confidence.schema_validity.llm_called && <p className="small"><b>The language model was not called for this case.</b></p>}
            <p className="small muted">The system does not fill gaps with general medical knowledge. Retrieval confidence is not clinical correctness.</p></div></div></Card>
      )}

      {r.missing_information.length > 0 && (
        <Card><h2 style={{ marginBottom: 12 }}>Missing information</h2>
          <div className="col" style={{ gap: 8 }}>{r.missing_information.map((x, i) => <div key={i} className="row" style={{ gap: 10 }}><span style={{ color: "var(--amber)" }}><Icon name="alert" size={16} /></span>{isCodingGap(x) && <span className="chip" style={{ color: "var(--amber)" }}>Coding gap</span>}{x}</div>)}</div></Card>
      )}

      {(r.gaps ?? []).length > 0 && <GapPanel gaps={caseGapViews(r, docs.available)} />}

      <Scorecard r={r} />

      {r.contradiction_flags.length > 0 && <div className="col"><h2>Contradiction warnings</h2><div className="notice warn"><Icon name="split" size={16} />Conflicting statements were found. The system never resolves them automatically — a human reviewer must.</div>{r.contradiction_flags.map((c) => <ConflictCard key={c.flag_id} f={c} />)}</div>}

      <div className="col"><h2>Suggested findings ({r.suggested_findings.length})</h2>
        {r.suggested_findings.length === 0 ? <div className="empty">No findings were suggested for this query.</div>
          : r.suggested_findings.map((f) => <FindingCard key={f.finding_id} f={f} r={r} onOpen={() => setOpen(f)} />)}</div>

      <CodeRecommendationPanel items={caseCodeViews(r, docs.available)} lookups={caseLookupErrors(r)} />

      <div className="col"><h2>Tool calls ({r.tool_results.length})</h2>
        {r.tool_results.length === 0 ? <div className="empty">No tools were invoked (no evidence-supported finding to look up).</div>
          : <div className="grid g2">{r.tool_results.map((t) => <ToolCard key={t.tool_call_id} t={t} />)}</div>}</div>

      <Card><div className="card-head"><h2>Pipeline stage trace</h2><span className="small muted">LLM attempts {m.llm_attempts}/{m.max_llm_attempts} · transport retries {m.transport_retries} · repairs {m.repair_attempts}</span></div>
        <div className="tbl-wrap"><table className="tbl"><thead><tr><th>Stage</th><th>Status</th><th>Duration</th><th>Summary</th></tr></thead><tbody>
          {m.stage_trace.map((s, i) => <tr key={i}><td><b>{title(s.stage)}</b></td><td><Badge tone={s.status === "OK" ? "green" : s.status === "SKIPPED" ? "slate" : s.status === "DEGRADED" ? "amber" : "red"}>{s.status}</Badge></td><td className="num">{ms(s.duration_ms)}</td><td>{s.summary}</td></tr>)}</tbody></table></div>
        {m.guardrail_events.length > 0 && <div style={{ marginTop: 16 }}><h3 style={{ marginBottom: 8 }}>Guardrail events</h3><ul style={{ margin: 0, paddingLeft: 18 }}>{m.guardrail_events.map((g, i) => <li key={i} className="small">{g}</li>)}</ul></div>}</Card>

      <Card><details className="acc"><summary><Icon name="chev" size={14} /> Structured JSON response <span className="small muted">(validated against the CaseResult schema)</span>
        <button className="btn sm" style={{ marginLeft: "auto" }} onClick={(e) => { e.preventDefault(); copy(); }}><Icon name="copy" size={13} />{copied ? "Copied" : "Copy"}</button></summary>
        <pre className="json" style={{ marginTop: 12 }}>{JSON.stringify(r, null, 2)}</pre></details></Card>

      <p className="small muted">{r.disclaimer}</p>
      {open && <TraceDrawer f={open} r={r} onClose={() => setOpen(null)} available={docs.available} />}
    </div>
  );
}
