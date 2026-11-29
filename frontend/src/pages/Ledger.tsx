import { useState } from "react";
import { useAsync } from "../hooks/useAsync";
import { go } from "../hooks/useRoute";
import { api } from "../services/api";
import { ConflictSide, EvidenceCard } from "../components/Evidence";
import { AssertBadge, Badge, CoverageBadge, Empty, ErrorBox, ReviewBadge, Skel } from "../components/ui";
import { Icon } from "../components/Icon";
import { EvidenceGraph, EvidenceTimeline } from "../components/EvidenceGraph";

export default function Ledger() {
  const [patient, setPatient] = useState(""), [coverage, setCoverage] = useState(""), [conf, setConf] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const focusTarget = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "center" });
  const patients = useAsync(() => api.patients(), []);
  const { data, error, loading, reload } = useAsync(() => api.ledger({ patient_id: patient, coverage, conflicts_only: conf }), [patient, coverage, conf]);
  const rows = data ?? [];
  const selKey = rows.find((e) => e.case_id + e.finding.finding_id === open) ? open : rows[0] ? rows[0].case_id + rows[0].finding.finding_id : null;
  const sel = rows.find((e) => e.case_id + e.finding.finding_id === selKey) ?? null;
  const sup = rows.filter((e) => e.finding.coverage === "SUPPORTED").length;
  const conflicts = rows.filter((e) => e.conflicts.length > 0).length;
  return (
    <main className="page ledger">
      <header className="pg-hero pg-hero-orchid">
        <div><div className="eyebrow">Traceability</div>
          <h1 className="pg-title">Evidence Ledger</h1>
          <p className="pg-sub">Every finding traced to the document, chunk, character offsets and verbatim quotation that support it.</p></div>
        <div className="pg-stats" aria-label="Ledger summary">
          <div><span>{rows.length}</span><small>entries</small></div>
          <div><span>{sup}</span><small>supported</small></div>
          <div><span>{conflicts}</span><small>with conflicts</small></div>
        </div>
      </header>
      <div className="ledger-filters">
        <div className="field" style={{ minWidth: 180 }}><label>Patient</label><select className="input" value={patient} onChange={(e) => setPatient(e.target.value)}><option value="">All</option>{patients.data?.map((p) => <option key={p.patient_id} value={p.patient_id}>{p.patient_id}</option>)}</select></div>
        <div className="field" style={{ minWidth: 200 }}><label>Coverage</label><select className="input" value={coverage} onChange={(e) => setCoverage(e.target.value)}><option value="">All</option><option value="SUPPORTED">Supported</option><option value="PARTIALLY_SUPPORTED">Partially supported</option><option value="UNSUPPORTED">Unsupported</option></select></div>
        <label className="row small" style={{ gap: 8, alignSelf: "flex-end", paddingBottom: 10 }}><input type="checkbox" checked={conf} onChange={(e) => setConf(e.target.checked)} />Conflicts only</label>
      </div>
      {error && <ErrorBox error={error} onRetry={reload} />}
      {loading && <Skel h={260} />}
      {data && rows.length === 0 && <Empty>No ledger entries match. Run cases in the <a href="#/case-analysis">Case Analysis</a> to populate the ledger.</Empty>}
      {rows.length > 0 && (
        <div className="split-ledger">
          <ol className="ledger-list" aria-label="Findings">
            {rows.map((e) => {
              const key = e.case_id + e.finding.finding_id; const active = key === selKey;
              return (
                <li key={key}>
                  <button type="button" className={"ledger-item" + (active ? " on" : "")} aria-current={active ? "true" : undefined} onClick={() => setOpen(key)}>
                    <span className="ledger-bar" data-cov={e.finding.coverage} aria-hidden="true" />
                    <span className="ledger-main"><b>{e.finding.label}</b><span className="small muted">{e.query}</span></span>
                    <span className="ledger-meta"><CoverageBadge c={e.finding.coverage} />{e.conflicts.length > 0 && <Badge tone="violet" icon="split">{e.conflicts.length}</Badge>}</span>
                  </button>
                </li>
              );
            })}
          </ol>
          {sel && (
            <section className="ledger-detail" aria-label="Selected finding">
              <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
                <div className="col" style={{ gap: 6 }}><div className="eyebrow">Finding · {sel.patient_id ?? "policy"}</div>
                  <h2 className="ld-title">{sel.finding.label}</h2>
                  <div className="row" style={{ gap: 8 }}><AssertBadge a={sel.finding.assertion} /><ReviewBadge s={sel.review_state} /><span className="mono small">{sel.case_id}</span></div></div>
                <button className="btn sm" onClick={() => go("case-analysis", sel.case_id)}>Open case</button>
              </div>
              {sel.finding.blocked_reason && <div className="notice warn"><Icon name="ban" size={16} />{sel.finding.blocked_reason}</div>}
              {sel.evidence.length === 0 && <div className="notice warn"><Icon name="alert" size={16} />No evidence linked to this finding.</div>}
              <EvidenceGraph label={sel.finding.label} coverage={sel.finding.coverage} evidence={sel.evidence} conflicts={sel.conflicts} onPick={focusTarget} />
              <EvidenceTimeline evidence={sel.evidence} onPick={focusTarget} />
              <div className="col" style={{ gap: 12 }}>
                <span className="eyebrow">Verbatim evidence · {sel.evidence.length}</span>
                {sel.evidence.map((ev) => <div key={ev.evidence_id} id={"ev-" + ev.evidence_id} className="ev-anchor"><EvidenceCard ev={ev} /></div>)}
              </div>
              {sel.conflicts.map((c) => (
                <div key={c.flag_id} id={"cf-" + c.flag_id} className="ld-conflict ev-anchor">
                  <div className="row" style={{ gap: 8, marginBottom: 10 }}><Icon name="split" /><b>Conflicting evidence · {c.concept_label}</b><Badge tone="violet">{c.category.replace(/_/g, " ").toLowerCase()}</Badge></div>
                  <div className="grid g2">{c.statements.map((st, i) => <ConflictSide key={i} s={st} />)}</div>
                </div>
              ))}
            </section>
          )}
        </div>
      )}
    </main>
  );
}
