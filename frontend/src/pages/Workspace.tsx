import { useEffect, useRef, useState } from "react";
import { CaseView } from "../components/CaseView";
import { Icon } from "../components/Icon";
import { Card, Empty, ErrorBox, Skel } from "../components/ui";
import { PatientRecord } from "../components/PatientRecord";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";
import type { AppConfig, CaseResult } from "../services/types";

const EXAMPLES: [string, string][] = [
  ["Does the patient have type 2 diabetes with diabetic chronic kidney disease? Suggest ICD-10 codes.", "P-1001"],
  ["Is heart failure an active condition for this patient?", "P-1001"],
  ["Is major depressive disorder documented?", "P-1002"],
  ["Is COPD documented, and which documents support it?", "P-1002"],
  ["Is the patient still taking lisinopril?", "P-1002"],
  ["Does the patient have pulmonary hypertension?", "P-1003"],
  ["Suggest an ICD-10 code for acute myocardial infarction.", "P-1003"],
  ["Does the payer policy accept problem-list-only documentation for HCC capture?", ""],
  ["What is the best pizza topping in Rome?", ""],
];
const STAGES = ["Query understanding", "Evidence retrieval", "Evidence extraction", "Contradiction detection", "Tool invocation", "Structured generation", "JSON validation", "Confidence & abstention", "Human-review decision"];

function Stepper({ active }: { active: number }) {
  return (
    <Card><div className="card-head"><h2>Running pipeline…</h2><span className="small muted">stages execute server-side; this is a progress indicator</span></div>
      <div className="stepper">{STAGES.map((s, i) => (
        <div key={s} className={"step " + (i < active ? "done" : i === active ? "act" : "")}>
          {i < active ? <Icon name="check" size={16} /> : i === active ? <span className="spinner" /> : <span style={{ width: 16 }} />}{String(i + 1).padStart(2, "0")} · {s}</div>))}</div></Card>
  );
}

export default function Workspace({ config, param }: { config: AppConfig | null; param: string }) {
  const patients = useAsync(() => api.patients(), []);
  const [query, setQuery] = useState(EXAMPLES[0][0]);
  const [patient, setPatient] = useState(EXAMPLES[0][1]);
  const [pv, setPv] = useState("");
  const [tab, setTab] = useState<"question" | "record">("question");
  const [recordPid, setRecordPid] = useState("");
  const [fault, setFault] = useState("");
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState(0);
  const [result, setResult] = useState<CaseResult | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const timer = useRef<number>();

  useEffect(() => { if (config && !pv) setPv(config.default_prompt_version); }, [config, pv]);
  // Deep link: #/workspace/<case_id> loads an existing stored case
  useEffect(() => { if (param) api.caseById(param).then(setResult).catch((e) => setError(e)); }, [param]);
  useEffect(() => () => window.clearInterval(timer.current), []);

  const run = async () => {
    setBusy(true); setError(null); setResult(null); setStep(0);
    timer.current = window.setInterval(() => setStep((s) => Math.min(s + 1, STAGES.length - 1)), 350);
    try {
      setResult(await api.analyze({ query: query.trim(), patient_id: patient || undefined, prompt_version: pv || undefined, fault: fault || undefined }));
    } catch (e) { setError(e as Error); }
    window.clearInterval(timer.current); setBusy(false);
  };

  return (
    <main className="page">
      <header className="pg-hero pg-hero-plum">
        <div><div className="eyebrow">Clinical analysis</div>
          <h1 className="pg-title">Case Analysis</h1>
          <p className="pg-sub">Ask a question about a synthetic patient or policy. The nine-stage pipeline runs on the backend and returns a validated, traceable result.</p></div>
        <div className="pg-stats" aria-label="Analysis state">
          <div><span>{config?.llm_is_mock ? "Mock" : "Live"}</span><small>model mode</small></div>
          <div><span>{result ? result.suggested_findings.length : 0}</span><small>findings</small></div>
        </div>
      </header>
      <div className="ws-tabs" role="tablist" aria-label="Case analysis views">
        <button role="tab" type="button" aria-selected={tab === "question"} className={"ws-tab" + (tab === "question" ? " on" : "")} onClick={() => setTab("question")}>Question analysis</button>
        <button role="tab" type="button" aria-selected={tab === "record"} className={"ws-tab" + (tab === "record" ? " on" : "")} onClick={() => setTab("record")}>Patient record</button>
      </div>
      {tab === "record" && (
        patients.data && patients.data.length > 0
          ? <PatientRecord patients={patients.data} pid={recordPid || patients.data[0].patient_id} onPick={setRecordPid}
              onAsk={() => { setPatient(recordPid || patients.data![0].patient_id); setTab("question"); }} />
          : <Empty>No synthetic patients are loaded yet.</Empty>
      )}
      {tab === "question" && <div className="ws-grid">
      <aside className="ws-compose">
      <Card>
        <div className="col" style={{ gap: 16 }}>
          <div className="field"><label htmlFor="q">Query</label>
            <textarea id="q" className="input" value={query} maxLength={500} onChange={(e) => setQuery(e.target.value)} /></div>
          <div className="col" style={{ gap: 8 }}><span className="eyebrow">Example queries</span>
            <div className="row" style={{ gap: 8 }}>{EXAMPLES.map(([q, p], i) => <button key={i} className="chip" onClick={() => { setQuery(q); setPatient(p); }} title={q}>{p || "policy"} · {q.length > 56 ? q.slice(0, 54) + "…" : q}</button>)}</div></div>
          <div className="grid g4">
            <div className="field"><label htmlFor="p">Synthetic patient</label>
              <select id="p" className="input" value={patient} onChange={(e) => setPatient(e.target.value)}>
                <option value="">None / policy documents</option>{patients.data?.map((p) => <option key={p.patient_id} value={p.patient_id}>{p.patient_id} ({p.doc_count} docs)</option>)}</select></div>
            <div className="field"><label htmlFor="v">Prompt version</label>
              <select id="v" className="input" value={pv} onChange={(e) => setPv(e.target.value)}>{(config?.prompt_versions ?? ["v1", "v2"]).map((v) => <option key={v}>{v}</option>)}</select></div>
            {config?.fault_injection_enabled && <div className="field"><label htmlFor="f">Simulate failure</label>
              <select id="f" className="input" value={fault} onChange={(e) => setFault(e.target.value)}><option value="">None</option>{config.fault_options.map((o) => <option key={o.key} value={o.key} title={o.description}>{o.label}</option>)}</select></div>}
            <div className="field" style={{ justifyContent: "flex-end" }}><button className="btn primary" disabled={busy || query.trim().length < 3} onClick={run}>{busy ? <span className="spinner" /> : <Icon name="play" size={16} />}Run pipeline</button></div>
          </div>
          {fault && config && <div className="notice warn"><Icon name="bolt" size={16} />{config.fault_options.find((o) => o.key === fault)?.description}</div>}
        </div>
      </Card>
      </aside>
      <section className="ws-results" aria-live="polite">
      {busy && <Stepper active={step} />}
      {error && <ErrorBox error={error} />}
      {!busy && result && <CaseView r={result} />}
      {!busy && !result && !error && <div className="empty">Run the pipeline to see findings, evidence citations, contradictions, tool calls and abstentions.</div>}
      {patients.loading && <Skel h={0} />}
      </section>
      </div>}
    </main>
  );
}
