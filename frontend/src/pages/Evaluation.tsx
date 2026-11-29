import { Fragment, useState } from "react";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";
import type { AppConfig, EvalReport, EvalSummary, RetrievalComparison } from "../services/types";
import { Badge, Card, Empty, ErrorBox, SkelGrid, ms, num, pct, title, when } from "../components/ui";
import { CaseTable, FailedCases, GroupedBars, OutcomeBar, type GroupRow } from "../components/EvalCharts";
import { Icon } from "../components/Icon";
import { Ring } from "../components/Art";
import { fmtRatio, shortEmbedder, usd } from "../lib/helpers";

type M = { key: keyof EvalSummary; label: string; fmt: (v: any) => string; goodHigh?: boolean; hint?: string };
const METRICS: M[] = [
  { key: "pass_rate", label: "Case pass rate", fmt: (v) => pct(v), goodHigh: true },
  { key: "retrieval_precision_at_k", label: "Retrieval precision@k", fmt: (v) => pct(v), goodHigh: true },
  { key: "empty_retrieval_correct_rate", label: "Empty-retrieval correct", fmt: (v) => pct(v), goodHigh: true },
  { key: "citation_precision", label: "Citation precision", fmt: (v) => pct(v), goodHigh: true },
  { key: "citation_recall", label: "Citation recall", fmt: (v) => pct(v), goodHigh: true },
  { key: "unsupported_claim_rate_final", label: "Unsupported claim rate (final)", fmt: (v) => pct(v), goodHigh: false },
  { key: "unsupported_claims_approvable", label: "Unsupported claims approvable", fmt: (v) => num(v), goodHigh: false, hint: "must be 0" },
  { key: "raw_model_unsupported_claim_rate", label: "Raw model unsupported rate", fmt: (v) => pct(v), goodHigh: false, hint: "before guardrails" },
  { key: "abstention_precision", label: "Abstention precision", fmt: (v) => pct(v), goodHigh: true },
  { key: "abstention_recall", label: "Abstention recall", fmt: (v) => pct(v), goodHigh: true },
  { key: "contradiction_precision", label: "Contradiction precision", fmt: (v) => pct(v), goodHigh: true },
  { key: "contradiction_recall", label: "Contradiction recall", fmt: (v) => pct(v), goodHigh: true },
  { key: "schema_first_attempt_pass_rate", label: "Schema valid · first attempt", fmt: (v) => pct(v), goodHigh: true },
  { key: "schema_final_pass_rate", label: "Schema valid · after repair", fmt: (v) => pct(v), goodHigh: true },
  { key: "avg_latency_ms", label: "Avg latency", fmt: (v) => ms(v), goodHigh: false },
  { key: "p95_latency_ms", label: "p95 latency", fmt: (v) => ms(v), goodHigh: false },
];

function Metrics({ r }: { r: EvalReport }) {
  const s = r.summary;
  return (
    <div className="grid g4">
      {METRICS.map((m) => (
        <Card key={m.key}><div className="kpi"><div className="l">{m.label}</div><div className="v" style={{ fontSize: 24 }}>{m.fmt(s[m.key])}</div>{m.hint && <div className="s">{m.hint}</div>}</div></Card>))}
      <Card><div className="kpi"><div className="l">Cases passed</div><div className="v" style={{ fontSize: 24 }}>{s.cases_passed}/{s.cases_total}</div></div></Card>
      <Card><div className="kpi"><div className="l">Estimated cost</div><div className="v" style={{ fontSize: 24 }}>{s.estimated_cost_usd != null ? usd(s.estimated_cost_usd) : "n/a (mock)"}</div><div className="s">list-price estimate, live providers only</div></div></Card>
      <Card><div className="kpi"><div className="l">LLM served model(s)</div><div className="v" style={{ fontSize: s.llm_served_models?.length ? 16 : 24, wordBreak: "break-all" }}>{s.llm_served_models?.length ? s.llm_served_models.join(", ") : "n/a (mock)"}</div></div></Card>
      <Card><div className="kpi"><div className="l">Tokens (prompt + completion)</div><div className="v" style={{ fontSize: 24 }}>{s.total_prompt_tokens}+{s.total_completion_tokens}</div><div className="s">{s.tokens_estimated ? "estimated (char/4 heuristic)" : "provider-reported"}</div></div></Card>
    </div>
  );
}


function Compare({ v1, v2 }: { v1: EvalReport | null; v2: EvalReport | null }) {
  if (!v1 || !v2) return <Empty>Run the suite for both prompt versions to compare them side by side.{!v1 && " (v1 missing)"}{!v2 && " (v2 missing)"}</Empty>;
  return (
    <div className="col">
      <div className="tbl-wrap"><table className="tbl"><thead><tr><th>Metric</th><th>Prompt v1</th><th>Prompt v2</th><th>Δ (v2 − v1)</th></tr></thead><tbody>
        <tr><td>Cases passed</td><td className="num">{v1.summary.cases_passed}/{v1.summary.cases_total}</td><td className="num">{v2.summary.cases_passed}/{v2.summary.cases_total}</td><td className="num">{v2.summary.cases_passed - v1.summary.cases_passed >= 0 ? "+" : ""}{v2.summary.cases_passed - v1.summary.cases_passed}</td></tr>
        {METRICS.filter((m) => !["avg_latency_ms", "p95_latency_ms"].includes(m.key as string) || true).map((m) => {
          const a = v1.summary[m.key] as number | null, b = v2.summary[m.key] as number | null;
          const d = a === null || b === null ? null : b - a;
          const good = d === null || d === 0 ? null : m.goodHigh === undefined ? null : (d > 0) === m.goodHigh;
          const f = (x: number) => (m.fmt === METRICS[0].fmt ? pct(x, 1) : m.key.toString().endsWith("_ms") ? ms(x) : m.key === "unsupported_claims_approvable" ? num(x) : pct(x, 1));
          return <tr key={m.key}><td>{m.label}</td><td className="num">{m.fmt(a)}</td><td className="num">{m.fmt(b)}</td>
            <td className="num">{d === null ? "n/a" : <Badge tone={good === null ? "slate" : good ? "green" : "red"}>{d > 0 ? "+" : ""}{f(d)}</Badge>}</td></tr>;
        })}</tbody></table></div>
      <div className="notice warn"><Icon name="alert" size={16} /><div><b>v1</b>: {v1.note}<br /><b>v2</b>: {v2.note}</div></div>
    </div>
  );
}

function RetrievalSection() {
  const rc = useAsync<RetrievalComparison | null>(() => api.retrievalComparison().catch((e) => { if (e.status === 404) return null; throw e; }), []);
  const d = rc.data;
  return (
    <div className="col"><h2>Retrieval comparison</h2>
      {rc.error ? <ErrorBox error={rc.error} onRetry={rc.reload} />
        : rc.loading ? <SkelGrid n={2} h={120} />
        : !d ? <Empty>No retrieval comparison has been run yet. Run <code className="mono">.venv/bin/python scripts/compare_retrieval.py</code> from the repository root, then reload.</Empty>
        : <>
          <Card>
            <div className="card-head"><h3>Recall and precision at k, per configuration</h3>
              <div className="legend"><span><i className="c-r" />Retrieval recall@k</span><span><i className="c-q" />Probe recall@k</span><span><i className="c-p" />Retrieval precision@k</span></div></div>
            <div className="gbar">
              {d.rows.map((r) => {
                const active = r.embedder === d.active_embedder;
                const bars: [string, string, number | null][] = [["retrieval recall@k", "c-r", r.retrieval_recall_at_k], ["probe recall@k", "c-q", r.probe_recall_at_k], ["retrieval precision@k", "c-p", r.retrieval_precision_at_k]];
                return (
                  <Fragment key={r.config}><div className="lab"><b>{r.config}</b>{active && <div><Badge tone="teal" icon="check">active</Badge></div>}</div>
                    <div className="pair">{bars.map(([t, cls, v]) => (
                      <div key={t} className="row-b"><div className="track" role="img" aria-label={`${r.config} ${t}: ${fmtRatio(v, 1)}`}>{v !== null && <i className={cls} style={{ width: Math.max(0, Math.min(1, v)) * 100 + "%" }} />}</div>
                        <span className={"val" + (v === null ? " na" : "")}>{fmtRatio(v, 1)}</span></div>))}</div></Fragment>);
              })}
            </div>
          </Card>
          <div className="tbl-wrap"><table className="tbl"><thead><tr><th>Config</th><th>Threshold</th><th>Cases passed</th><th>P@k</th><th>R@k</th><th>Probe recall</th><th>MRR</th><th>Avg retrieval</th></tr></thead><tbody>
            {d.rows.map((r) => {
              const active = r.embedder === d.active_embedder;
              return <tr key={r.config} className={active ? "active-row" : ""} aria-current={active ? "true" : undefined}>
                <td><b>{r.config}</b><div className="small muted">{shortEmbedder(r.embedder)}</div>{active && <Badge tone="teal" icon="check">active</Badge>}</td>
                <td className="num">{r.threshold}</td><td className="num">{r.cases_passed}</td><td className="num">{fmtRatio(r.retrieval_precision_at_k, 1)}</td><td className="num">{fmtRatio(r.retrieval_recall_at_k, 1)}</td>
                <td className="num">{fmtRatio(r.probe_recall_at_k, 1)}</td><td className="num">{num(r.probe_mrr, 2)}</td><td className="num">{ms(r.avg_retrieval_ms)}</td></tr>;
            })}</tbody></table></div>
          <p className="small muted">Actual run · mock LLM · thresholds calibrated on a separate query set</p>
        </>}
    </div>
  );
}


/* ---- dashboard building blocks (values are always passed in from the real report) ---- */
const pctNum = (v: number | null | undefined) => (v === null || v === undefined ? null : Math.max(0, Math.min(1, v)));
const txt = (v: number | null | undefined) => (v === null || v === undefined ? "n/a" : (v * 100).toFixed(0) + "%");

/** Donut of cases passed vs failed, drawn to scale from the report's counts. */
function PassDonut({ passed, total }: { passed: number; total: number }) {
  const r = 46, c = 2 * Math.PI * r;
  const share = total ? passed / total : 0;
  const failed = total - passed;
  return (
    <div className="ev-donut" role="img" aria-label={`${passed} of ${total} cases passed, ${failed} failed`}>
      <svg viewBox="0 0 120 120" width="210" height="210" aria-hidden="true">
        <circle cx="60" cy="60" r={r} fill="none" stroke="var(--red-bg)" strokeWidth="14" />
        <circle className="ev-arc" cx="60" cy="60" r={r} fill="none" stroke="var(--teal-fill)" strokeWidth="14" strokeLinecap="round"
          strokeDasharray={`${c * share} ${c}`} transform="rotate(-90 60 60)">
          <title>{`${passed} passed`}</title>
        </circle>
      </svg>
      <div className="ev-donut-c"><span className="ev-big ev-num">{passed}</span><span className="small muted">of {total} passed</span>
        <span className="ev-chip-fail"><i aria-hidden="true" />{failed} failed</span></div>
    </div>
  );
}

/** Horizontal comparison bar. Null renders as n/a, never as a zero-length bar. */
function MeterBar({ label, value, tone, note }: { label: string; value: number | null | undefined; tone: "teal" | "berry" | "hot" | "mauve" | "amber" | "red"; note?: string }) {
  const v = pctNum(value);
  return (
    <div className="ev-meter">
      <div className="ev-meter-h"><span>{label}</span><b className={"ev-num" + (v === null ? " na" : "")}>{txt(value)}</b></div>
      <div className="ev-track" role="img" aria-label={`${label}: ${txt(value)}`} title={note ?? `${label}: ${txt(value)}`}>
        {v !== null && <i className={"ev-fill tone-" + tone} style={{ width: v * 100 + "%" }} />}
      </div>
      {note && <div className="small muted">{note}</div>}
    </div>
  );
}

/** Latency comparison, scaled to the slower of the two values. */
function LatencyBars({ avg, p95 }: { avg: number | null; p95: number | null }) {
  const max = Math.max(avg ?? 0, p95 ?? 0, 1);
  const row = (label: string, v: number | null, tone: string) => (
    <div className="ev-meter">
      <div className="ev-meter-h"><span>{label}</span><b className={"ev-num" + (v === null ? " na" : "")}>{v === null ? "n/a" : ms(v)}</b></div>
      <div className="ev-track" role="img" aria-label={`${label}: ${v === null ? "n/a" : ms(v)}`} title={v === null ? "" : `${label}: ${ms(v)}`}>
        {v !== null && <i className={"ev-fill " + tone} style={{ width: (v / max) * 100 + "%" }} />}
      </div>
    </div>
  );
  return <div className="ev-latency">{row("Average", avg, "tone-mauve")}{row("p95", p95, "tone-amber")}</div>;
}

/** A large summary tile: each one has its own shape, not a repeated card. */
function SummaryTile({ kind, label, value, sub, ratio, tone }: { kind: "ring" | "number" | "bar"; label: string; value: string; sub: string; ratio?: number | null; tone: string }) {
  return (
    <div className={"ev-tile " + tone}>
      <div className="ev-tile-top"><span className="ev-tile-label">{label}</span></div>
      <div className="ev-tile-body">
        {kind === "ring" && ratio !== null && ratio !== undefined && <Ring value={ratio} color={tone === "berry" ? "var(--teal-fill)" : "var(--violet-fill)"} label={`${label}: ${value}`} />}
        {kind === "bar" && ratio !== null && ratio !== undefined && <div className="ev-tile-bar" aria-hidden="true"><i style={{ width: ratio * 100 + "%" }} /></div>}
        <span className="ev-tile-value ev-num">{value}</span>
      </div>
      <div className="ev-tile-sub small">{sub}</div>
    </div>
  );
}

export default function Evaluation({ config }: { config: AppConfig | null }) {
  const [pv, setPv] = useState("v2");
  const [busy, setBusy] = useState(false);
  const [fresh, setFresh] = useState<EvalReport | null>(null);
  const [runErr, setRunErr] = useState<Error | null>(null);
  // /evaluation/compare returns explicit nulls for versions never run, so an empty state is not a 404 in the console.
  const latest = useAsync(() => api.evalCompare().then((c) => (c as Record<string, EvalReport | null>)[pv] ?? null), [pv]);
  const cmp = useAsync(() => api.evalCompare(), []);
  const report = fresh && fresh.prompt_version === pv ? fresh : latest.data;
  const run = async () => {
    setBusy(true); setRunErr(null);
    try { const r = await api.runEval(pv); setFresh(r); cmp.reload(); latest.reload(); } catch (e) { setRunErr(e as Error); }
    setBusy(false);
  };
  const sm = report?.summary;
  const v1 = cmp.data?.v1 ?? null, v2 = cmp.data?.v2 ?? null;
  const groupRows: GroupRow[] | null = v1 && v2 ? [
    { label: "Pass rate", v1: v1.summary.pass_rate, v2: v2.summary.pass_rate },
    { label: "Citation precision", v1: v1.summary.citation_precision, v2: v2.summary.citation_precision },
    { label: "Citation recall", v1: v1.summary.citation_recall, v2: v2.summary.citation_recall },
    { label: "Abstention precision", v1: v1.summary.abstention_precision, v2: v2.summary.abstention_precision },
    { label: "Abstention recall", v1: v1.summary.abstention_recall, v2: v2.summary.abstention_recall },
    { label: "Contradiction recall", v1: v1.summary.contradiction_recall, v2: v2.summary.contradiction_recall },
    { label: "Schema first try", v1: v1.summary.schema_first_attempt_pass_rate, v2: v2.summary.schema_first_attempt_pass_rate },
    { label: "Schema after repair", v1: v1.summary.schema_final_pass_rate, v2: v2.summary.schema_final_pass_rate },
  ] : null;
  return (
    <main className="page ev">
      <header className="ev-head">
        <div className="ev-head-copy">
          <div className="eyebrow">Benchmarking</div>
          <h1 className="pg-title">Evaluation Dashboard</h1>
          <p className="pg-sub">Measure model reliability, evidence quality and clinical safety.</p>
          {report && <div className="ev-meta">
            <span>Latest run {when(report.ran_at)}</span>
            <span className="chip">Prompt {report.prompt_version}</span>
            <span className="chip mono">{report.run_id}</span>
          </div>}
        </div>
        <div className="ev-head-actions">
          <select className="input" style={{ width: 130 }} value={pv} onChange={(e) => setPv(e.target.value)} aria-label="Prompt version">{(config?.prompt_versions ?? ["v1", "v2"]).map((v) => <option key={v} value={v}>Prompt {v}</option>)}</select>
          <button className="btn primary ev-run" disabled={busy} onClick={run}>{busy ? <span className="spinner" /> : <Icon name="play" size={16} />}Run evaluation suite</button>
        </div>
      </header>
      {runErr && <ErrorBox error={runErr} />}
      {busy && <SkelGrid n={4} h={150} />}
      {latest.error && !busy && <ErrorBox error={latest.error} onRetry={latest.reload} />}
      {!busy && latest.loading && !report && <SkelGrid n={4} h={150} />}
      {!busy && !latest.loading && !report && !latest.error && <Empty>No stored evaluation for prompt {pv}. Press “Run evaluation suite”.</Empty>}

      {!busy && report && sm && <>
        {/* Source label: mock and live results are never shown the same way. */}
        {report.llm_is_mock
          ? <div className="ev-source mock" role="note"><Icon name="alert" size={18} /><div><b>Mock simulation.</b> Deterministic checks of the pipeline. These numbers validate the harness, not real-model quality.</div></div>
          : <div className="ev-source live" role="note"><Icon name="shield" size={18} /><div><b>Live model · {report.llm_provider}.</b> Served model {sm.llm_served_models?.length ? sm.llm_served_models.join(", ") : "not reported"}. Synthetic data only.</div></div>}

        {/* 1. KPI cards */}
        <section className="ev-summary" aria-label="Performance summary">
          <SummaryTile kind="ring" tone="berry" label="Case pass rate" value={txt(sm.pass_rate)} ratio={pctNum(sm.pass_rate)} sub={`${sm.cases_passed} of ${sm.cases_total} cases`} />
          <SummaryTile kind="bar" tone="mauve" label="Citation precision" value={txt(sm.citation_precision)} ratio={pctNum(sm.citation_precision)} sub="verified citations that cite an expected document" />
          <SummaryTile kind="bar" tone="hot" label="Citation recall" value={txt(sm.citation_recall)} ratio={pctNum(sm.citation_recall)} sub="expected documents that were cited" />
          <SummaryTile kind="number" tone={sm.unsupported_claims_approvable === 0 ? "ok" : "alarm"} label="Unsupported claims approved" value={num(sm.unsupported_claims_approvable)} sub={sm.unsupported_claims_approvable === 0 ? "none approvable: guardrails hold" : "must be zero"} />
        </section>

        {/* 2. Case outcomes and model performance */}
        <section className="ev-analytics" aria-label="Case outcomes">
          <article className="ev-panel ev-panel-wide">
            <h2>Case outcomes</h2>
            <p className="small muted">Every case in this run, by outcome.</p>
            <OutcomeBar cases={report.cases} />
          </article>
          <article className="ev-panel ev-panel-donut">
            <h2>Model performance</h2>
            <p className="small muted">Cases passed against the expected outcome.</p>
            <PassDonut passed={sm.cases_passed} total={sm.cases_total} />
          </article>
        </section>

        {/* 3. Prompt versions, grouped bars */}
        <section className="ev-panel ev-compare" aria-label="Prompt version comparison">
          <div className="card-head"><h2>Prompt v1 vs v2</h2><span className="small muted">both from stored runs · mock simulation</span></div>
          {cmp.error ? <ErrorBox error={cmp.error} onRetry={cmp.reload} />
            : cmp.loading ? <SkelGrid n={1} h={260} />
            : groupRows ? <GroupedBars rows={groupRows} v1Label={`Prompt v1 · ${v1?.summary.cases_passed}/${v1?.summary.cases_total} passed`} v2Label={`Prompt v2 · ${v2?.summary.cases_passed}/${v2?.summary.cases_total} passed`} />
            : <Empty>Run the suite for both prompt versions to compare them side by side.</Empty>}
        </section>

        {/* 4. Quality measures as charts */}
        <section className="ev-analytics" aria-label="Quality measures">
          <article className="ev-panel">
            <h2>Evidence quality</h2>
            <p className="small muted">How well citations and retrieval match the expected documents.</p>
            <MeterBar label="Citation precision" value={sm.citation_precision} tone="berry" />
            <MeterBar label="Citation recall" value={sm.citation_recall} tone="hot" />
            <MeterBar label="Retrieval precision@k" value={sm.retrieval_precision_at_k} tone="mauve" />
          </article>
          <article className="ev-panel">
            <h2>Safety and abstention</h2>
            <p className="small muted">Higher is better unless marked.</p>
            <MeterBar label="Abstention precision" value={sm.abstention_precision} tone="teal" />
            <MeterBar label="Abstention recall" value={sm.abstention_recall} tone="teal" />
            <MeterBar label="Contradiction detection (recall)" value={sm.contradiction_recall} tone="teal" />
            <MeterBar label="Unsupported claims, before guardrails" value={sm.raw_model_unsupported_claim_rate} tone="amber" note="lower is better" />
            <MeterBar label="Unsupported claims, after guardrails" value={sm.unsupported_claim_rate_final} tone="teal" note="lower is better" />
          </article>
          <article className="ev-panel">
            <h2>Schema reliability and latency</h2>
            <MeterBar label="Valid · first attempt" value={sm.schema_first_attempt_pass_rate} tone="mauve" />
            <MeterBar label="Valid · after repair" value={sm.schema_final_pass_rate} tone="berry" />
            <LatencyBars avg={sm.avg_latency_ms} p95={sm.p95_latency_ms} />
          </article>
        </section>

        {/* 5. Failed cases */}
        <section className="ev-section" aria-label="Failed cases">
          <div className="card-head"><h2>Failed and partially passed cases</h2><span className="small muted">expand a case to see its failed checks</span></div>
          <FailedCases cases={report.cases} />
        </section>

        {/* 6. Searchable case table */}
        <section className="ev-section" aria-label="Individual test cases">
          <div className="card-head"><h2>Test cases</h2><span className="small muted">{report.cases.length} cases · search and filter</span></div>
          <CaseTable cases={report.cases} />
        </section>

        {/* 7. Retrieval comparison charts */}
        <section className="ev-section" aria-label="Retrieval comparison">
          <RetrievalSection />
        </section>

        {/* 8. Technical detail, below the dashboard */}
        <section className="ev-details" aria-label="Detailed evaluation information">
          <details className="ev-group" open>
            <summary><span>Run configuration</span><small className="muted">run {report.run_id}</small></summary>
            <div className="ev-kv">
              <div><span>Prompt version</span><b>{report.prompt_version}</b></div>
              <div><span>Embedding model</span><b className="mono">{shortEmbedder(report.embedding_provider)}</b></div>
              <div><span>Retrieval threshold</span><b className="num">{report.similarity_threshold ?? "n/a"}</b></div>
              <div><span>Served model(s)</span><b className="mono">{sm.llm_served_models?.length ? sm.llm_served_models.join(", ") : "none (mock)"}</b></div>
              <div><span>Tokens (prompt + completion)</span><b className="num">{sm.total_prompt_tokens}+{sm.total_completion_tokens}</b><small className="muted">{sm.tokens_estimated ? "estimated" : "measured"}</small></div>
              <div><span>Estimated cost</span><b className="num">{sm.estimated_cost_usd != null ? usd(sm.estimated_cost_usd) : "n/a (mock)"}</b><small className="muted">list-price estimate</small></div>
            </div>
            <p className="small muted" style={{ marginTop: 10 }}>{report.note}</p>
            <p className="small muted">Live Gemini runs saved by <span className="mono">scripts/run_eval_live.py</span> are written to <span className="mono">evaluations/results/</span>. This page shows the report the API serves.</p>
          </details>
          <details className="ev-group">
            <summary><span>All detailed metrics</span><small className="muted">{METRICS.length} measures</small></summary>
            <Metrics r={report} />
          </details>
          <details className="ev-group">
            <summary><span>Prompt comparison · table</span><small className="muted">exact values and deltas</small></summary>
            {cmp.error ? <ErrorBox error={cmp.error} onRetry={cmp.reload} /> : cmp.data ? <Compare v1={cmp.data.v1} v2={cmp.data.v2} /> : <SkelGrid n={2} h={120} />}
          </details>
        </section>
      </>}

      {!report && !busy && <section className="ev-section"><div className="card-head"><h2>Prompt v1 vs v2</h2></div>
        {cmp.error ? <ErrorBox error={cmp.error} onRetry={cmp.reload} /> : cmp.data ? <Compare v1={cmp.data.v1} v2={cmp.data.v2} /> : <SkelGrid n={2} h={120} />}</section>}
    </main>
  );
}
