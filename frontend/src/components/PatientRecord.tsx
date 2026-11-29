import { useState } from "react";
import { useAsync } from "../hooks/useAsync";
import { go } from "../hooks/useRoute";
import { api } from "../services/api";
import type { ConditionGroup, PatientContradiction, PatientFinding, PatientEvidenceRef, PatientStatement, TimelineEvent } from "../services/types";
import { Badge, Empty, ErrorBox, ReviewBadge, Skel, title } from "./ui";
import { Icon } from "./Icon";
import { GapPanel } from "./GapPanel";
import { CodeRecommendationPanel } from "./CodeRecommendationPanel";
import { patientCaseGapViews, patientCodeViews, patientGapViews } from "../lib/caseViews";
import {
  CATEGORY_LABEL, COVERAGE_LABEL, dateNote, filterEvents, handoffLine, STATUS_LABEL, STATUS_TONE, type TimelineFilter,
} from "../lib/patient";

const ASSERTION = (a: string) => title(a);

/** One excerpt, always shown with its source document and character span. Deleted sources are labelled, never linked. */
function Excerpt({ quote, docId, docDate, chunkId, start, end, verified, sourceAvailable }: {
  quote: string; docId: string; docDate: string; chunkId?: string; start?: number; end?: number; verified?: boolean; sourceAvailable: boolean;
}) {
  return (
    <div className="pr-excerpt">
      <div className={"quote " + (verified === false ? "bad" : "")}>“{quote}”</div>
      <div className="small muted pr-excerpt-meta">
        <span>{docId} · {dateNote({ date: docDate } as TimelineEvent)}</span>
        {chunkId && <span className="mono">{chunkId}</span>}
        {start !== undefined && end !== undefined && <span className="mono">chars {start}–{end}</span>}
        {verified !== undefined && (verified ? <Badge tone="green" icon="check">Verbatim quote</Badge> : <Badge tone="red" icon="ban">Not verified</Badge>)}
        {sourceAvailable
          ? <button type="button" className="btn sm" onClick={() => go("documents", docId)}>Open source</button>
          : <Badge tone="slate" icon="alert">Source deleted: kept for audit only</Badge>}
      </div>
    </div>
  );
}

function EvidenceRefs({ refs }: { refs: PatientEvidenceRef[] }) {
  if (refs.length === 0) return <div className="small muted">No evidence is linked to this finding.</div>;
  return <div className="col" style={{ gap: 10 }}>{refs.map((e) => (
    <Excerpt key={e.evidence_id} quote={e.quote} docId={e.doc_id} docDate={e.doc_date} chunkId={e.chunk_id} start={e.char_start} end={e.char_end}
      verified={e.verified} sourceAvailable={e.source_available} />))}</div>;
}

function FindingRow({ f }: { f: PatientFinding }) {
  const unsupported = f.coverage === "UNSUPPORTED";
  return (
    <li className="pr-finding">
      <div className="row" style={{ justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
        <span className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <Badge tone={unsupported ? "red" : f.coverage === "SUPPORTED" ? "green" : "amber"}>{COVERAGE_LABEL[f.coverage] ?? f.coverage}</Badge>
          <Badge tone="slate">{ASSERTION(f.assertion)}</Badge>
          <ReviewBadge s={f.review_state as never} />
          {f.has_conflict && <Badge tone="violet" icon="split">Conflict flagged</Badge>}
        </span>
        <a className="small" href={"#/case-analysis/" + f.case_id}>Analysis {f.case_id}</a>
      </div>
      {unsupported && <div className="notice warn" style={{ marginTop: 8 }}><Icon name="alert" size={16} />No verified evidence supports this finding, so it is not treated as established.</div>}
      <div style={{ marginTop: 10 }}><EvidenceRefs refs={f.evidence} /></div>
    </li>
  );
}

function ConditionCard({ g }: { g: ConditionGroup }) {
  return (
    <article className={"pr-cond " + STATUS_TONE[g.status]}>
      <header className="row" style={{ justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
        <div className="col" style={{ gap: 4 }}>
          <h3 className="pr-cond-title">{g.label}</h3>
          <span className="small muted">Documented in the record. This is not a confirmed diagnosis.</span>
        </div>
        <Badge tone={STATUS_TONE[g.status]}>{STATUS_LABEL[g.status]}</Badge>
      </header>
      <div className="pr-cond-counts small">
        <span><b className="ev-num">{g.counts.supported}</b> supported</span>
        <span><b className="ev-num">{g.counts.partially_supported}</b> partially supported</span>
        <span><b className="ev-num">{g.counts.not_established}</b> not established</span>
        <span><b className="ev-num">{g.contradictions.length}</b> conflict{g.contradictions.length === 1 ? "" : "s"}</span>
      </div>
      <details className="pr-more pr-gaps">
        <summary>Documentation gaps ({g.gap_count}) · candidate codes ({g.codes.length})</summary>
        {g.gap_count === 0 && g.codes.length === 0 && <div className="small muted" style={{ padding: "8px 0" }}>No documentation gaps or lookup candidates recorded for this condition.</div>}
        <GapPanel gaps={patientGapViews(g.gaps, g.label)} compact />
        <CodeRecommendationPanel items={patientCodeViews(g.codes)} compact />
      </details>
      <details className="pr-more">
        <summary>Findings and evidence ({g.findings.length})</summary>
        {g.findings.length === 0
          ? <div className="small muted" style={{ padding: "8px 0" }}>No analysed findings for this condition.</div>
          : <ul className="pr-findings">{g.findings.map((f, i) => <FindingRow key={f.case_id + i} f={f} />)}</ul>}
      </details>
    </article>
  );
}

function ContradictionCard({ c, label }: { c: PatientContradiction; label: string }) {
  return (
    <article className="pr-conflict">
      <div className="row" style={{ justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
        <b>{label}</b>
        <Badge tone="violet" icon="split">{CATEGORY_LABEL[c.category] ?? title(c.category)}</Badge>
      </div>
      <p className="small" style={{ margin: "8px 0" }}>{c.summary}</p>
      {c.temporal_note && <p className="small muted" style={{ margin: "0 0 10px" }}>{c.temporal_note}</p>}
      <div className="pr-conflict-grid">
        {c.statements.map((s: PatientStatement, i) => (
          <div key={i} className="pr-side">
            <div className="small muted">{s.doc_id} · {dateNote({ date: s.doc_date } as TimelineEvent)}</div>
            <div className="small"><b>Recorded as:</b> {ASSERTION(s.status)}</div>
            <div className={"quote"}>“{s.quote}”</div>
            <div className="small muted mono">chars {s.char_start}–{s.char_end}</div>
            {s.source_available
              ? <button type="button" className="btn sm" onClick={() => go("documents", s.doc_id)}>Open source</button>
              : <Badge tone="slate" icon="alert">Source deleted</Badge>}
          </div>))}
      </div>
      <p className="small muted" style={{ marginTop: 10 }}>
        {c.requires_human_review ? "The system does not decide which statement is current. A reviewer must read both." : "Recorded for context."}
      </p>
    </article>
  );
}

function Timeline({ events, note }: { events: TimelineEvent[]; note: string }) {
  const [f, setF] = useState<TimelineFilter>("all");
  const list = filterEvents(events, f);
  const filters: [TimelineFilter, string][] = [["all", "All"], ["documents", "Documents"], ["evidence", "Evidence"], ["verified", "Verified quotes"]];
  return (
    <section className="pr-timeline" aria-label="Clinical timeline">
      <div className="row" style={{ justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
        <h2>Timeline</h2>
        <div className="ct-filters" role="group" aria-label="Filter timeline">
          {filters.map(([k, label]) => <button key={k} type="button" className={"ct-chip" + (f === k ? " on" : "")} aria-pressed={f === k} onClick={() => setF(k)}>{label}</button>)}
        </div>
      </div>
      <p className="small muted pr-disclose"><Icon name="alert" size={14} /> {note} Dates shown are document dates. The system does not infer clinical event dates.</p>
      {list.length === 0 && <Empty>No events match this filter.</Empty>}
      <ol className="pr-tl">
        {list.map((e, i) => (
          <li key={e.kind + e.doc_id + (e.char_start ?? "") + i} className={"pr-tl-item " + e.kind + (e.verified === false ? " bad" : "")}>
            <div className="pr-tl-date small"><span className="mono">{e.date || "undated"}</span><span className="muted">document date</span></div>
            <span className="pr-tl-dot" aria-hidden="true" />
            <div className="pr-tl-body">
              {e.kind === "document" ? (
                <div className="row" style={{ justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
                  <span className="row" style={{ gap: 8, flexWrap: "wrap" }}><Icon name="docs" size={16} /><b>{e.title}</b><span className="mono small muted">{e.doc_id}</span><Badge tone="teal">{title(e.doc_type)}</Badge></span>
                  {e.source_available ? <button type="button" className="btn sm" onClick={() => go("documents", e.doc_id)}>Open document</button> : <Badge tone="slate">Source deleted</Badge>}
                </div>
              ) : (
                <>
                  <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                    <Icon name="link" size={16} /><b>{e.concept_label}</b>
                    <Badge tone="slate">{ASSERTION(e.assertion ?? "")}</Badge>
                    <Badge tone={e.basis === "verbatim_quote" ? "green" : "red"}>{e.basis === "verbatim_quote" ? "Verbatim quote" : "Not verified"}</Badge>
                  </div>
                  <Excerpt quote={e.quote ?? ""} docId={e.doc_id} docDate={e.date} chunkId={e.chunk_id} start={e.char_start} end={e.char_end}
                    sourceAvailable={e.source_available} />
                </>
              )}
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** The main patient-level view. Every count and date is read from the API; nothing is inferred on the client. */
export function PatientRecord({ patients, pid, onPick, onAsk }: {
  patients: { patient_id: string }[]; pid: string; onPick: (id: string) => void; onAsk: () => void;
}) {
  const ov = useAsync(() => api.patientOverview(pid), [pid]);
  const tl = useAsync(() => api.patientTimeline(pid), [pid]);
  // A patient whose only documents were deleted still has stored analyses; they stay reachable from the picker.
  const analysed = useAsync(() => api.cases(undefined, 500), []);
  const options = Array.from(new Set([...patients.map((p) => p.patient_id), ...(analysed.data ?? []).map((c) => c.patient_id).filter((x): x is string => !!x), pid])).sort();
  const picker = (
    <div className="field" style={{ minWidth: 200 }}>
      <label htmlFor="pr-patient">Patient</label>
      <select id="pr-patient" className="input" value={pid} onChange={(e) => onPick(e.target.value)}>
        {options.map((id) => <option key={id} value={id}>{id}</option>)}
      </select>
    </div>
  );
  const o = ov.data;
  return (
    <div className="col" style={{ gap: 22 }}>
      <section className="pr-head" aria-label="Patient summary">
        <div className="row" style={{ justifyContent: "space-between", gap: 16, flexWrap: "wrap", alignItems: "flex-end" }}>
          <div className="col" style={{ gap: 4 }}>
            <div className="eyebrow">Patient record · synthetic</div>
            <h2 className="pr-pid">{pid}</h2>
          </div>
          {picker}
        </div>
        {ov.loading && <Skel h={120} />}
        {ov.error && <ErrorBox error={ov.error} onRetry={ov.reload} />}
        {o && (
          <>
            <div className="pr-tiles">
              <div><span>Documents</span><b className="ev-num">{o.documents}</b></div>
              <div><span>Most recent document date</span><b className="mono">{o.date_range ? o.date_range[1] : "n/a"}</b></div>
              <div><span>Conditions in record</span><b className="ev-num">{o.conditions}</b></div>
              <div><span>Supported</span><b className="ev-num">{o.status_counts.SUPPORTED ?? 0}</b></div>
              <div className="warn"><span>Conflicting</span><b className="ev-num">{o.status_counts.CONFLICTING ?? 0}</b></div>
              <div className="muted"><span>Not established</span><b className="ev-num">{o.status_counts.NOT_ESTABLISHED ?? 0}</b></div>
            </div>
            <p className="small muted">{o.disclaimer}</p>
            {o.deleted_source_citations > 0 && (
              <div className="notice warn"><Icon name="alert" size={16} />{o.deleted_source_citations} citation(s) point to a deleted document. They are kept for the audit trail and cannot be opened.</div>
            )}
          </>
        )}
      </section>

      {o && o.conditions === 0 && o.documents > 0 && (
        <Empty>No analysis has been run for this patient yet. The timeline below shows the documents on file. <button type="button" className="btn sm" onClick={onAsk}>Ask a question about this patient</button></Empty>
      )}

      {tl.loading && <Skel h={260} />}
      {tl.error && <ErrorBox error={tl.error} onRetry={tl.reload} />}

      <div className="pr-grid">
        <div>{tl.data && <Timeline events={tl.data.events} note={tl.data.coverage_note} />}</div>
        <section className="col" style={{ gap: 14 }} aria-label="Conditions">
          <h2>Conditions</h2>
          <p className="small muted">Grouped by condition. Each finding keeps its own citations and states. Grouping does not establish a diagnosis.</p>
          {o && o.condition_groups.length === 0 && <Empty>No conditions have been analysed for this patient.</Empty>}
          {o?.condition_groups.map((g) => <ConditionCard key={g.concept_key} g={g} />)}
        </section>
      </div>

      {o && o.case_gaps.length > 0 && (
        <section className="col" style={{ gap: 12 }} aria-label="Case-level documentation gaps">
          <h2>Documentation gaps not tied to a documented condition</h2>
          <p className="small muted">These come from individual analyses. They are not attached to a condition, either because that analysis produced no finding for the condition or because the text was written by the model. They never create or change a condition.</p>
          <GapPanel gaps={patientCaseGapViews(o.case_gaps)} compact />
        </section>
      )}

      {o && o.contradictions > 0 && (
        <section className="col" style={{ gap: 12 }} aria-label="Contradictions">
          <h2>Conflicting statements</h2>
          <p className="small muted">Shown side by side with their document dates and sources. Neither statement is treated as correct.</p>
          {o.condition_groups.flatMap((g) => g.contradictions.map((c) => ({ c, label: g.label, key: g.concept_key + c.flag_id })))
            .map(({ c, label, key }) => <ContradictionCard key={key} c={c} label={label} />)}
        </section>
      )}

      {o && (
        <section className="pr-handoff" aria-label="Reviewer handoff">
          <div className="row" style={{ justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
            <h2>Reviewer handoff</h2>
            <Badge tone="teal" icon="shield">Human decision required</Badge>
          </div>
          <p className="pr-handoff-line">{handoffLine(o)}</p>
          {o.unresolved.length > 0 && (
            <div className="col" style={{ gap: 6 }}>
              <span className="eyebrow">Unresolved in this record</span>
              <ul className="pr-unresolved">{o.unresolved.map((u) => <li key={u.concept_key}><Badge tone={STATUS_TONE[u.status]}>{STATUS_LABEL[u.status]}</Badge> {u.label}</li>)}</ul>
            </div>
          )}
          {o.pending_reviews.length > 0 ? (() => {
            // Same question analysed many times: group it, so the handoff stays readable. Counts are real.
            const groups = Array.from(o.pending_reviews.reduce((m, p) => {
              const g = m.get(p.query) ?? { query: p.query, cases: [] as string[], states: new Set<string>() };
              g.cases.push(p.case_id); g.states.add(p.review_state); m.set(p.query, g); return m;
            }, new Map<string, { query: string; cases: string[]; states: Set<string> }>()).values());
            const shown = groups.slice(0, 5);
            return (
              <div className="col" style={{ gap: 6 }}>
                <span className="eyebrow">Awaiting a reviewer · {o.pending_reviews.length} analyses in {groups.length} question{groups.length === 1 ? "" : "s"}</span>
                {shown.map((g) => (
                  <div key={g.query} className="row" style={{ justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
                    <span className="small">{g.query} <span className="muted">· {g.cases.length} analys{g.cases.length === 1 ? "is" : "es"}</span> {[...g.states].map((st) => <ReviewBadge key={st} s={st as never} />)}</span>
                    <button type="button" className="btn sm" onClick={() => go("human-review", g.cases[0])}>Open latest in Human Review</button>
                  </div>))}
                {groups.length > shown.length && <div className="small muted">+{groups.length - shown.length} more question(s). See Human Review for the full queue.</div>}
                <button type="button" className="btn sm" style={{ justifySelf: "start" }} onClick={() => go("human-review")}>Open Human Review queue</button>
              </div>
            );
          })() : <div className="small muted">No analysis is waiting for review.</div>}
          <p className="small muted">Approval is only ever made by a reviewer in Human Review. Nothing on this page approves a finding.</p>
        </section>
      )}
    </div>
  );
}
