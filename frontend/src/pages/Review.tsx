import { useEffect, useState } from "react";
import { ConflictCard } from "../components/CaseView";
import { CodeRecommendationPanel } from "../components/CodeRecommendationPanel";
import { GapPanel } from "../components/GapPanel";
import { ReasoningPanel } from "../components/ReasoningPanel";
import { caseCodeViews, caseGapViews, caseLookupErrors } from "../lib/caseViews";
import { useDocumentIds } from "../hooks/useDocumentIds";
import { EvidenceCard } from "../components/Evidence";
import { Icon } from "../components/Icon";
import { AssertBadge, Badge, Card, CoverageBadge, Empty, ErrorBox, ReviewBadge, Skel, ms, title, when } from "../components/ui";
import { useAsync } from "../hooks/useAsync";
import { go } from "../hooks/useRoute";
import { api, ApiError } from "../services/api";
import type { CaseResult } from "../services/types";
import { APPROVAL_CONFIRMATION, isCodingGap, reviewProgress, reviewStatusNote, sourceNotice } from "../lib/helpers";

function Detail({ id, onChanged }: { id: string; onChanged: () => void }) {
  const { data, error, loading, reload } = useAsync(() => api.caseById(id), [id]);
  const [local, setLocal] = useState<CaseResult | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [reviewer, setReviewer] = useState("reviewer_01");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const docs = useDocumentIds();
  useEffect(() => { setLocal(null); setPicked([]); setNote(""); setErr(null); }, [id]);
  const r = local ?? data;
  if (loading && !r) return <Skel h={360} />;
  if (error && !r) return <ErrorBox error={error} onRetry={reload} />;
  if (!r) return null;

  const final = r.review_state === "APPROVED_BY_REVIEWER" || r.review_state === "REJECTED_BY_REVIEWER";
  const canApprove = ["READY_FOR_REVIEW", "NEEDS_MORE_EVIDENCE", "CONFLICT_DETECTED"].includes(r.review_state) && r.processing_status !== "FAILED";
  const conflictPicked = r.suggested_findings.some((f) => picked.includes(f.finding_id) && f.conflict_flag_ids.length > 0);
  const toggle = (fid: string) => setPicked((p) => (p.includes(fid) ? p.filter((x) => x !== fid) : [...p, fid]));
  const submit = async (decision: "APPROVE" | "REJECT") => {
    setBusy(true); setErr(null);
    try { setLocal(await api.review(r.case_id, { decision, reviewer_id: reviewer.trim(), note: note.trim(), approved_finding_ids: decision === "APPROVE" ? picked : [] })); setPicked([]); setNote(""); onChanged(); }
    catch (e) { setErr(e as ApiError); }
    setBusy(false);
  };
  const approveWhy = !canApprove ? "This case cannot be approved in its current state." : picked.length === 0 ? "Select at least one approvable finding." : conflictPicked && note.trim().length < 20 ? "A selected finding has an unresolved conflict: explain your resolution in ≥ 20 characters." : "";

  return (
    <div className="col" style={{ gap: 20 }}>
      <Card>
        <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
          <div className="col" style={{ gap: 8, flex: 1 }}><div className="eyebrow">Case <span className="mono" style={{ textTransform: "none", letterSpacing: 0 }}>{r.case_id}</span></div><h2 style={{ fontSize: 18 }}>“{r.query}”</h2>
            <div className="row" style={{ gap: 8 }}><ReviewBadge s={r.review_state} />{reviewStatusNote(r.review_state) && <span className="small muted">{reviewStatusNote(r.review_state)}</span>}{r.patient_id && <span className="chip">{r.patient_id}</span>}{r.processing_metadata.llm_is_mock && <span className="mock-badge">MOCK LLM</span>}</div></div>
          <div className="row" style={{ gap: 8 }}>
            <button className="btn sm" disabled title="Not connected in this prototype: a request-review action needs a backend endpoint.">Request review</button>
            <button className="btn sm" onClick={() => go("case-analysis", r.case_id)}>Open full analysis</button></div></div>
        {r.abstention_reason && <div className="notice slate" style={{ marginTop: 14 }}><Icon name="pause" size={16} /><span><b>{r.abstention_reason.code}</b> — {r.abstention_reason.message}</span></div>}
        {r.missing_information.length > 0 && <ul className="small" style={{ margin: "12px 0 0", paddingLeft: 18 }}>{r.missing_information.map((m, i) => <li key={i}>{isCodingGap(m) && <span className="chip" style={{ color: "var(--amber)", marginRight: 6 }}>Coding gap</span>}{m}</li>)}</ul>}
      </Card>

      {sourceNotice(r.source_status, r.unavailable_source_doc_ids, r.review_state) && <div className="notice warn" role="status"><Icon name="alert" size={16} /><span><b>Source unavailable.</b> {sourceNotice(r.source_status, r.unavailable_source_doc_ids, r.review_state)}</span></div>}

      {(r.gaps ?? []).length > 0 && <GapPanel gaps={caseGapViews(r, docs.available)} />}

      {r.contradiction_flags.length > 0 && <div className="col"><h2>Conflicting evidence</h2>{r.contradiction_flags.map((c) => <ConflictCard key={c.flag_id} f={c} />)}</div>}

      <CodeRecommendationPanel items={[]} lookups={caseLookupErrors(r)} compact />

      <div className="col"><h2>Findings & supporting evidence</h2>
        {r.suggested_findings.length === 0 && <Empty>No findings to review.</Empty>}
        {r.suggested_findings.map((f) => {
          const ev = r.evidence.filter((e) => f.evidence_ids.includes(e.evidence_id));
          const codeItems = caseCodeViews(r, docs.available).filter((v) => v.finding_ids.includes(f.finding_id));
          const disabled = final || !f.approvable || !canApprove;
          const why = !f.approvable ? (f.blocked_reason ?? "Unsupported suggestions are blocked from approval.") : final ? "Case already decided." : !canApprove ? "Case state does not permit approval." : "";
          return (
            <Card key={f.finding_id} className={f.coverage === "UNSUPPORTED" ? "finding blocked" : ""}>
              <div className="col" style={{ gap: 12, width: "100%" }}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <label className="row" style={{ gap: 10, cursor: disabled ? "not-allowed" : "pointer" }} title={why}>
                    <input type="checkbox" disabled={disabled} checked={picked.includes(f.finding_id)} onChange={() => toggle(f.finding_id)} aria-label={`Approve finding ${f.label}`} />
                    <h3 style={{ fontSize: 15 }}>{f.label}</h3></label>
                  <div className="row" style={{ gap: 8 }}><AssertBadge a={f.assertion} /><CoverageBadge c={f.coverage} />{f.coverage === "UNSUPPORTED" && <Badge tone="red" icon="ban">Blocked – cannot be approved</Badge>}</div></div>
                {disabled && why && <div className="small muted">{why}</div>}
                <div className="interp small">Model interpretation: {f.interpretation || "—"}</div>
                <div className="grid g2">{ev.map((e) => <div key={e.evidence_id} className="card" style={{ boxShadow: "none", padding: 14 }}><EvidenceCard ev={e} showContext={false} /></div>)}</div>
                {codeItems.length > 0 && <CodeRecommendationPanel items={codeItems} compact />}
                {(() => { const rs = r.reasoning?.find((x) => x.finding_id === f.finding_id); return rs ? <ReasoningPanel r={rs} available={docs.available} compact /> : null; })()}
              </div>
            </Card>);
        })}</div>

      {final || r.review_decisions.length > 0 ? (
        <Card><h2 style={{ marginBottom: 12 }}>Recorded reviewer decisions</h2>
          <div className="col">{r.review_decisions.map((d) => <div key={d.decision_id} className="row" style={{ gap: 12, alignItems: "flex-start" }}>
            {d.decision === "APPROVE" ? <Badge tone="green" icon="shield">Approved</Badge> : <Badge tone="red" icon="x">Rejected</Badge>}
            <div><div className="small"><b>{d.reviewer_id}</b> · {when(d.decided_at)}{d.simulated && " · simulated"}</div>{d.note && <div>{d.note}</div>}{d.approved_finding_ids.length > 0 && <div className="small muted mono">approved: {d.approved_finding_ids.join(", ")}</div>}</div></div>)}</div></Card>) : null}

      {!final && (
        <Card>
          <div className="card-head"><h2>Reviewer decision</h2><span className="chip"><Icon name="shield" size={12} />Simulated reviewer</span></div>
          <div className="notice slate" style={{ marginBottom: 16 }}><Icon name="shield" size={16} /><span>Simulated reviewer — nothing is submitted anywhere. This prototype is not connected to patient records or payers.</span></div>
          <div className="grid g2">
            <div className="field"><label htmlFor="rv">Reviewer ID</label><input id="rv" className="input" value={reviewer} onChange={(e) => setReviewer(e.target.value)} /></div>
            <div className="field"><label htmlFor="nt">Note {conflictPicked && <span style={{ color: "var(--violet)" }}>(required ≥ 20 chars: conflict resolution)</span>}</label><textarea id="nt" className="input" style={{ minHeight: 44 }} value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} /></div>
          </div>
          {err && <div style={{ marginTop: 14 }}><ErrorBox error={err} /></div>}
          <div className="row" style={{ marginTop: 16, gap: 12 }}>
            <button className="btn good" disabled={busy || !!approveWhy || reviewer.trim().length < 2} onClick={() => submit("APPROVE")} title={approveWhy}><Icon name="check" size={16} />Approve selected ({picked.length})</button>
            <button className="btn danger" disabled={busy || note.trim().length < 5 || reviewer.trim().length < 2} onClick={() => submit("REJECT")} title={note.trim().length < 5 ? "A note of at least 5 characters is required to reject." : ""}><Icon name="x" size={16} />Reject case</button>
            {approveWhy && <span className="small muted">{approveWhy}</span>}
          </div>
          <p className="small muted" style={{ marginTop: 10 }}>{APPROVAL_CONFIRMATION}</p>
        </Card>)}
    </div>
  );
}

/** Queue priority is derived from real review state and conflict count; it never changes a decision. */
function priority(state: string, conflicts: number): { label: string; tone: string } {
  if (state === "ABSTAINED" || state === "FAILED") return { label: "Attention", tone: "red" };
  if (conflicts > 0) return { label: "High", tone: "violet" };
  if (state === "NEEDS_MORE_EVIDENCE") return { label: "Medium", tone: "amber" };
  return { label: "Standard", tone: "teal" };
}

export default function Review({ param }: { param: string }) {
  const q = useAsync(() => api.reviewQueue(), []);
  const sel = param || q.data?.[0]?.case_id || "";
  // Decided cases leave the pending queue, so their count comes from the existing /cases endpoint, not the queue.
  const approved = useAsync(() => api.cases("APPROVED_BY_REVIEWER", 500), []);
  const rejected = useAsync(() => api.cases("REJECTED_BY_REVIEWER", 500), []);
  const refreshAll = () => { q.reload(); approved.reload(); rejected.reload(); };
  const progress = reviewProgress(q.data?.length ?? null, (approved.data?.length ?? 0) + (rejected.data?.length ?? 0));
  return (
    <main className="page">
      <header className="pg-hero pg-hero-plum"><div><div className="eyebrow">Human-in-the-loop</div><h1 className="pg-title">Human Review</h1><p className="pg-sub">The AI never approves or submits anything. A human reviewer decides; every decision is recorded.</p></div><div className="pg-stats" aria-label="Summary"><div><span>{q.data?.length ?? 0}</span><small>in queue</small></div><div><span>{(q.data ?? []).filter((c) => c.n_conflicts > 0).length}</span><small>with conflicts</small></div><div><span>{(q.data ?? []).filter((c) => c.review_state === "ABSTAINED").length}</span><small>abstained</small></div></div></header>
      {q.error && <ErrorBox error={q.error} onRetry={q.reload} />}
      <div className="split">
        <div className="col" style={{ gap: 10 }}>
          {q.loading && [0, 1, 2].map((i) => <Skel key={i} h={96} />)}
          {q.data?.length === 0 && <Empty>The queue is empty. Run a case in the <a href="#/case-analysis">Case Workspace</a>.</Empty>}
          {progress && (
            <div className="rv-progress" aria-label="Review progress">
              <svg width="44" height="44" viewBox="0 0 44 44" aria-hidden="true">
                <circle cx="22" cy="22" r="18" className="rv-track" />
                <circle cx="22" cy="22" r="18" className="rv-fill" pathLength={100} strokeDasharray={`${progress.pct} 100`} transform="rotate(-90 22 22)" />
              </svg>
              <div><b>{progress.decided} of {progress.total} decided</b><div className="small muted">{progress.pending} pending · decisions are recorded by a human reviewer only.</div></div>
            </div>
          )}
          {q.data?.map((c) => {
            const p = priority(c.review_state, c.n_conflicts);
            return (
            <Card key={c.case_id} onClick={() => go("human-review", c.case_id)} selected={sel === c.case_id}>
              <div className="row" style={{ justifyContent: "space-between" }}><span className="mono small">{c.case_id}</span><span className="row" style={{ gap: 6 }}><span className={"rv-prio " + p.tone}><span className="rv-prio-dot" aria-hidden="true" />{p.label}</span>{c.source_status === "SOURCE_UNAVAILABLE" && <span className="chip" style={{ color: "var(--amber)" }}>Source unavailable</span>}<ReviewBadge s={c.review_state} /></span></div>
              <div style={{ margin: "8px 0", fontWeight: 550 }}>{c.query}</div>
              <div className="small muted row" style={{ gap: 10 }}><span>{c.patient_id ?? "policy"}</span><span>{c.n_findings} finding(s)</span>{c.n_conflicts > 0 && <span>{c.n_conflicts} conflict(s)</span>}<span>{ms(c.latency_ms)}</span><span>{when(c.created_at)}</span></div>
            </Card>);
          })}
        </div>
        <div>{sel ? <Detail key={sel} id={sel} onChanged={refreshAll} /> : !q.loading && <Empty>Select a case to review.</Empty>}</div>
      </div>
    </main>
  );
}
