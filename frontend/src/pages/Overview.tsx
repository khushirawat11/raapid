import { go } from "../hooks/useRoute";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";
import { Icon } from "../components/Icon";
import { useConfig } from "../hooks/useConfig";
import { ErrorBox, ms, title, when } from "../components/ui";
import { HeroArt, KpiGlyph, Ring } from "../components/Art";
import type { CaseSummary, EvalReport, ReviewState } from "../services/types";

const STAGES = ["Query", "Retrieval", "Extraction", "Conflicts", "Tools", "Generation", "Validation", "Abstention", "Review"];
const STAGE_ICON = ["docs", "link", "ledger", "split", "bolt", "workspace", "check", "pause", "review"] as const;
const STATE_META: Record<ReviewState, { color: string; label: string }> = {
  READY_FOR_REVIEW: { color: "var(--teal-fill)", label: "Ready" },
  NEEDS_MORE_EVIDENCE: { color: "var(--amber-fill)", label: "Needs evidence" },
  CONFLICT_DETECTED: { color: "var(--violet-fill)", label: "Conflict" },
  ABSTAINED: { color: "var(--slate-fill)", label: "Abstained" },
  APPROVED_BY_REVIEWER: { color: "var(--green-fill)", label: "Approved" },
  REJECTED_BY_REVIEWER: { color: "var(--red-fill)", label: "Rejected" },
};
const TEXT_COLOR: Record<ReviewState, string> = {
  READY_FOR_REVIEW: "var(--teal-ink)", NEEDS_MORE_EVIDENCE: "var(--amber)", CONFLICT_DETECTED: "var(--violet)",
  ABSTAINED: "var(--slate)", APPROVED_BY_REVIEWER: "var(--green)", REJECTED_BY_REVIEWER: "var(--red)",
};
const ORDER: ReviewState[] = ["READY_FOR_REVIEW", "NEEDS_MORE_EVIDENCE", "CONFLICT_DETECTED", "ABSTAINED", "APPROVED_BY_REVIEWER", "REJECTED_BY_REVIEWER"];

const pct = (n: number, d: number) => (d ? Math.round((n / d) * 100) : 0);
const pctTxt = (v: number | null | undefined) => (v === null || v === undefined ? "n/a" : (v * 100).toFixed(0) + "%");

function Section({ n, title: t, note, children }: { n: number; title: string; note?: string; children: React.ReactNode }) {
  return (
    <section className="ov-section" aria-labelledby={"ov-s" + n}>
      <div className="ov-sec-h"><h2 id={"ov-s" + n}><span className="ov-idx">{String(n).padStart(2, "0")}</span>{t}</h2>{note && <span className="small muted">{note}</span>}</div>
      {children}
    </section>
  );
}

export default function Overview() {
  const { data: o, error, loading, reload } = useAsync(() => api.overview(), []);
  const queue = useAsync(() => api.reviewQueue().catch(() => [] as CaseSummary[]), []);
  const recent = useAsync(() => api.cases(undefined, 5).catch(() => [] as CaseSummary[]), []);
  const evals = useAsync(() => api.evalCompare().catch(() => ({ v1: null, v2: null })), []);
  const cfg = useConfig();
  const waiting = queue.data?.length ?? 0;

  return (
    <main className="page ov">
      {error && <ErrorBox error={error} onRetry={reload} />}
      {loading && <div className="ov-skel" aria-busy="true" />}

      {o && <>
        {/* First screen: identity, a concise status, four KPIs, one primary action */}
        <section className="ov-welcome ov-hero">
          <div className="ov-hero-copy">
            <div className="eyebrow">MedNexa · Clinical Intelligence</div>
            <h1 className="ov-headline">Every clinical insight, <em>backed by evidence.</em></h1>
            <p className="ov-lede">{o.documents} documents and {o.cases_processed} analysed cases, {waiting} awaiting a human reviewer. No finding is approved automatically.</p>
            <div className="ov-actions">
              <button type="button" className="btn primary ov-cta" onClick={() => go("case-analysis")}><Icon name="workspace" size={16} />Analyze a Case</button>
              <button type="button" className="btn sm" onClick={() => go("human-review")}>Open review queue</button>
            </div>
          </div>
          <div className="ov-hero-art"><HeroArt /></div>
          <div className="ov-status">
            <div className="ov-status-row"><span className={"ov-pulse" + (o.pipeline_failures ? " warn" : "")} aria-hidden="true" />
              <span>{o.pipeline_failures ? `${o.pipeline_failures} pipeline failure(s)` : "Pipeline healthy"}</span></div>
            <div className="ov-status-row">{o.mock_mode ? <span className="mock-badge">MOCK MODE</span> : <span className="small">Live LLM: {cfg?.llm_model}</span>}</div>
          </div>
        </section>

        <section className="ov-kpis" aria-label="Key figures">
          <div className="ov-kpi k1"><span className="ov-kpi-ico"><KpiGlyph kind="docs" /></span><span className="ov-label">Documents processed</span><span className="ov-big ov-num">{o.documents}</span><span className="ov-sub">{o.patients} synthetic patients</span></div>
          <div className="ov-kpi k2"><span className="ov-kpi-ico"><KpiGlyph kind="cases" /></span><span className="ov-label">Cases analysed</span><span className="ov-big ov-num">{o.cases_processed}</span><span className="ov-sub">{o.abstentions} abstained</span></div>
          <div className="ov-kpi k3"><span className="ov-kpi-ico"><KpiGlyph kind="evidence" /></span><span className="ov-label">Evidence-supported findings</span>
            <span className="ov-big ov-num">{o.findings_supported}</span>
            <span className="ov-sub">of {o.findings_total} · {o.findings_unsupported} blocked</span>
            <span className="ov-ring-slot"><Ring value={o.findings_total ? o.findings_supported / o.findings_total : 0} color="var(--green-fill)" label={`${pct(o.findings_supported, o.findings_total)}% of findings supported`} /><span className="small muted">{pct(o.findings_supported, o.findings_total)}% supported</span></span></div>
          <div className="ov-kpi k4"><span className="ov-kpi-ico"><KpiGlyph kind="review" /></span><span className="ov-label">Awaiting human review</span><span className="ov-big ov-num">{waiting}</span>
            <span className="ov-sub">{o.contradictions_detected} contradictions flagged</span>
            <span className="ov-ring-slot"><Ring value={o.cases_processed ? waiting / o.cases_processed : 0} color="var(--amber-fill)" label={`${waiting} of ${o.cases_processed} cases awaiting review`} /><span className="small muted">{waiting} of {o.cases_processed} cases</span></span></div>
        </section>

        <div className="ov-fold" aria-hidden="true"><span>Details</span></div>

        <Section n={1} title="Evidence pipeline" note="Each case passes nine typed stages">
          <div className="ov-tint ov-evidence">
            <ol className="flow" aria-label="Pipeline stages">
              {STAGES.map((st, i) => {
                const last = i === STAGES.length - 1;
                const ran = Math.max(0, o.cases_processed - o.pipeline_failures);
                const status = last ? "review" : "done";
                const note = last ? `${waiting} awaiting review` : `ran for ${ran} case${ran === 1 ? "" : "s"}`;
                return (
                  <li key={st} className={"flow-node " + status}>
                    <span className="flow-dot"><span>{i + 1}</span></span>
                    <span className="flow-ico"><Icon name={STAGE_ICON[i]} size={16} /></span>
                    <span className="flow-name">{st}</span>
                    <span className="flow-state">{last ? "Review" : "Completed"}</span>
                    <span className="flow-note small muted">{note}</span>
                  </li>
                );
              })}
            </ol>
            <p className="small muted" style={{ marginTop: 14 }}>Completed stages are counted from processed cases ({o.pipeline_failures} pipeline failure{o.pipeline_failures === 1 ? "" : "s"} not shown as completed). Review means cases waiting for a human. The API does not return per-stage counts, so no stage-level numbers are shown.</p>
          </div>
        </Section>

        <Section n={2} title="Review-state distribution" note={`${o.cases_processed} cases`}>
          <div className="ov-tint ov-evidence">
            {o.cases_processed === 0 ? <p className="small muted">No cases yet. <a href="#/case-analysis">Run one in Case Analysis.</a></p> : (
              <div className="ov-ring-wrap">
                <div className="ov-ring" role="img" aria-label={`Review-state distribution for ${o.cases_processed} cases`} style={{ background: conic(o.review_state_counts, o.cases_processed) }}>
                  <div className="ov-ring-c"><span className="ov-num" style={{ fontSize: 30 }}>{o.cases_processed}</span><span className="small muted">cases</span></div>
                </div>
                <ul className="ov-legend">
                  {ORDER.map((k) => (
                    <li key={k}><span className="ov-dot" style={{ background: STATE_META[k].color }} /><span style={{ flex: 1 }}>{title(k)}</span>
                      <b className="ov-num" style={{ color: TEXT_COLOR[k] }}>{o.review_state_counts[k]}</b></li>
                  ))}
                </ul>
              </div>)}
          </div>
        </Section>

        <Section n={3} title="Human review queue" note="Preview · full queue in Human Review">
          <div className="ov-coral ov-review">
            {queue.loading ? <p className="small muted">Loading queue…</p>
              : waiting === 0 ? <p className="small muted">The review queue is empty.</p>
              : <ul className="ov-queue">
                  {(queue.data ?? []).slice(0, 5).map((c) => (
                    <li key={c.case_id}><button type="button" className="ov-linkish" onClick={() => go("human-review", c.case_id)}><span>{c.query}</span></button>
                      <span className="small" style={{ color: TEXT_COLOR[c.review_state] }}>{STATE_META[c.review_state].label}{c.patient_id ? ` · ${c.patient_id}` : ""}</span></li>
                  ))}
                </ul>}
            <p className="small muted" style={{ marginTop: 10 }}>Approval happens only in Human Review. The AI never approves or submits anything.</p>
          </div>
        </Section>

        <Section n={4} title="Recent evaluation results" note="Mock results validate the harness; they are not real-model performance">
          <div className="ov-eval">
            <div>
              {o.last_eval ? <p className="small muted">Last run: {o.last_eval.passed}/{o.last_eval.total} cases · prompt {o.last_eval.prompt_version} · {when(o.last_eval.ran_at)}</p> : <p className="small muted">No evaluation has been run yet.</p>}
              <button type="button" className="btn sm" onClick={() => go("evaluation")} style={{ marginTop: 12 }}>Open Evaluation Center</button>
            </div>
            <div className="ov-mults">
              {!evals.data?.v1 && !evals.data?.v2 ? <p className="small muted">No stored evaluation to compare yet.</p> : <>
                <Mult label="Cases passed" get={(r) => (r ? r.summary.cases_passed / r.summary.cases_total : null)} txt={(r) => (r ? `${r.summary.cases_passed}/${r.summary.cases_total}` : "n/a")} v={evals.data} />
                <Mult label="Citation recall" get={(r) => (r ? r.summary.citation_recall : null)} txt={(r) => pctTxt(r?.summary.citation_recall)} v={evals.data} />
                <Mult label="Unsupported approvable" get={() => null} txt={(r) => (r ? String(r.summary.unsupported_claims_approvable) : "n/a")} v={evals.data} lowIsGood />
                <Mult label="Schema, first try" get={(r) => (r ? r.summary.schema_first_attempt_pass_rate : null)} txt={(r) => pctTxt(r?.summary.schema_first_attempt_pass_rate)} v={evals.data} />
              </>}
            </div>
          </div>
        </Section>

        <Section n={5} title="System performance and latency" note="Detailed figures for operators">
          <div className="ov-perf">
            <div><span className="ov-label">Latency avg</span><span className="ov-num">{o.latency_ms ? ms(o.latency_ms.avg) : "n/a"}</span><span className="ov-sub">p50 {o.latency_ms ? ms(o.latency_ms.p50) : "n/a"}</span></div>
            <div><span className="ov-label">Latency p95</span><span className="ov-num">{o.latency_ms ? ms(o.latency_ms.p95) : "n/a"}</span><span className="ov-sub">max {o.latency_ms ? ms(o.latency_ms.max) : "n/a"}</span></div>
            <div><span className="ov-label">Pipeline failures</span><span className="ov-num">{o.pipeline_failures}</span><span className="ov-sub">of {o.cases_processed} cases</span></div>
            <div><span className="ov-label">Schema failures</span><span className="ov-num">{o.schema_failures_first_attempt}</span><span className="ov-sub">first attempt · {o.schema_failures_final} unrecovered</span></div>
            <div><span className="ov-label">Contradictions</span><span className="ov-num">{o.contradictions_detected}</span><span className="ov-sub">flagged, never auto-resolved</span></div>
            <div><span className="ov-label">Abstentions</span><span className="ov-num">{o.abstentions}</span><span className="ov-sub">system said “I don’t know”</span></div>
          </div>
        </Section>

        <Section n={6} title="Retrieval and embeddings" note="How evidence is found">
          <div className="ov-perf">
            <div><span className="ov-label">Embedding model</span><span className="ov-num small">{cfg?.embedding_provider ?? "n/a"}</span><span className="ov-sub">local, no API</span></div>
            <div><span className="ov-label">Similarity threshold</span><span className="ov-num">{cfg?.threshold ?? "n/a"}</span><span className="ov-sub">calibrated per embedder</span></div>
            <div><span className="ov-label">Chunks indexed</span><span className="ov-num">{o.chunks}</span><span className="ov-sub">{cfg ? `${cfg.chunk_size}/${cfg.chunk_overlap} characters` : ""}</span></div>
            <div><span className="ov-label">Top-k</span><span className="ov-num">{cfg?.top_k ?? "n/a"}</span><span className="ov-sub">chunks per query</span></div>
          </div>
        </Section>

        <Section n={7} title="Recent cases" note="Latest analyses">
          {recent.loading ? <p className="small muted">Loading cases…</p>
            : !recent.data?.length ? <p className="small muted">No cases yet. <a href="#/case-analysis">Run a question in Case Analysis.</a></p>
            : <ol className="ov-rows">
                {recent.data.map((c) => (
                  <li key={c.case_id}>
                    <button type="button" className="ov-row" onClick={() => go("human-review", c.case_id)}>
                      <span className="ov-row-q">{c.query}</span>
                      <span className="ov-row-st" style={{ color: TEXT_COLOR[c.review_state] }}>{STATE_META[c.review_state].label}</span>
                      <span className="ov-row-meta small muted">{c.patient_id ?? "policy / no patient"} · {c.n_supported}/{c.n_findings} supported · {c.n_conflicts} conflict flag(s){c.abstention_code ? ` · ${c.abstention_code.replace(/_/g, " ").toLowerCase()}` : ""}</span>
                      <span className="ov-bar"><span style={{ width: "100%", background: STATE_META[c.review_state].color }} /></span>
                    </button>
                  </li>
                ))}
              </ol>}
        </Section>
      </>}
    </main>
  );
}

function conic(counts: Record<ReviewState, number>, total: number): string {
  let acc = 0;
  const stops: string[] = [];
  for (const k of ORDER) {
    const share = pct(counts[k] ?? 0, total);
    if (!share) continue;
    stops.push(`${STATE_META[k].color} ${acc}% ${acc + share}%`);
    acc += share;
  }
  return stops.length ? `conic-gradient(${stops.join(", ")}, var(--border) ${acc}% 100%)` : "var(--border)";
}

function Mult({ label, get, txt, v, lowIsGood }: { label: string; get: (r: EvalReport | null) => number | null; txt: (r: EvalReport | null) => string; v: { v1: EvalReport | null; v2: EvalReport | null }; lowIsGood?: boolean }) {
  const ver: [string, EvalReport | null][] = [["v1", v.v1], ["v2", v.v2]];
  return (
    <div className="ov-mult">
      <span className="ov-label">{label}</span>
      <div className="ov-mult-bars">
        {ver.map(([name, r]) => {
          const val = get(r);
          // lowIsGood metrics (e.g. approvable unsupported claims) show text only: a bar would imply a score.
          const h = lowIsGood ? 4 : val === null ? 0 : Math.max(4, Math.round(val * 100));
          return <div key={name} className="ov-mult-col">
            <div className="ov-mult-track"><i style={{ height: h + "%", background: name === "v2" ? "var(--teal-fill)" : "var(--border-strong)" }} /></div>
            <span className="small muted">{name} · {txt(r)}</span>
          </div>;
        })}
      </div>
    </div>
  );
}
