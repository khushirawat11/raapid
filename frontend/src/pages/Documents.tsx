import { useEffect, useRef, useState } from "react";
import { go } from "../hooks/useRoute";
import { useAsync } from "../hooks/useAsync";
import { api, ApiError } from "../services/api";
import type { AppConfig, Chunk, DocumentDetail, DocumentSummary, LedgerEntry, Patient, ReadyStatus, UploadRecord } from "../services/types";
import { hintFor, titleFromFilename, UPLOAD_STATUS_LABEL, validateUploadFile } from "../lib/uploads";
import { Icon } from "../components/Icon";
import { Bar, Badge, Card, Empty, ErrorBox, Skel, num, title } from "../components/ui";

function ChunkedText({ doc, chunks }: { doc: DocumentDetail; chunks: Chunk[] }) {
  // Build segments from chunk boundaries: each char gets (chunk idx parity, overlap flag)
  const pts = new Set<number>([0, doc.text.length]);
  chunks.forEach((c) => { pts.add(c.char_start); pts.add(c.char_end); });
  const cuts = [...pts].sort((a, b) => a - b);
  return (
    <div className="doc-text">
      {cuts.slice(0, -1).map((a, i) => {
        const b = cuts[i + 1];
        const cover = chunks.filter((c) => c.char_start <= a && c.char_end >= b);
        const cls = cover.length > 1 ? "ck ov" : cover.length === 1 ? "ck c" + (cover[0].index % 2) : "";
        const tip = cover.length ? cover.map((c) => c.chunk_id).join(" + ") : "not in any chunk";
        return <span key={i} className={cls} title={tip}>{doc.text.slice(a, b)}</span>;
      })}
    </div>
  );
}

function Retrieval({ docPatient }: { docPatient: string | null }) {
  const [q, setQ] = useState("heart failure ejection fraction");
  const [scoped, setScoped] = useState(true);
  const [res, setRes] = useState<Awaited<ReturnType<typeof api.retrieve>> | null>(null);
  const [err, setErr] = useState<Error | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true); setErr(null);
    try { setRes(await api.retrieve({ query: q, patient_id: scoped && docPatient ? docPatient : undefined })); } catch (e) { setErr(e as Error); setRes(null); }
    setBusy(false);
  };
  return (
    <Card>
      <div className="card-head"><h2>Try retrieval</h2><span className="small muted">Cosine similarity over the in-memory vector store</span></div>
      <div className="row"><input className="input" style={{ flex: 1, minWidth: 220 }} value={q} onChange={(e) => setQ(e.target.value)} aria-label="Retrieval query" onKeyDown={(e) => e.key === "Enter" && q.trim() && run()} />
        <button className="btn primary" disabled={busy || !q.trim()} onClick={run}>{busy ? <span className="spinner" /> : <Icon name="search" size={16} />}Retrieve</button></div>
      {docPatient && <label className="small row" style={{ marginTop: 10, gap: 8 }}><input type="checkbox" checked={scoped} onChange={(e) => setScoped(e.target.checked)} />Restrict to patient {docPatient} (plus policy documents)</label>}
      {err && <div style={{ marginTop: 12 }}><ErrorBox error={err} /></div>}
      {res && <div className="col" style={{ marginTop: 16 }}>
        <div className="small muted">top_k {res.top_k} · threshold {res.threshold} · {res.num_above_threshold} above threshold · embeddings: {res.embedding_provider}</div>
        {res.hits.length === 0 ? <Empty>No chunks returned.</Empty> : res.hits.map((h) => (
          <div key={h.chunk.chunk_id} className="card" style={{ padding: 14, boxShadow: "none", opacity: h.above_threshold ? 1 : .55 }}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <div className="row" style={{ gap: 8 }}><Badge tone="blue" icon="link">{h.chunk.doc_id}</Badge><span className="chip mono">{h.chunk.chunk_id}</span>{h.chunk.patient_id && <span className="chip">{h.chunk.patient_id}</span>}{h.chunk.section && <span className="chip">{h.chunk.section}</span>}</div>
              <div className="row" style={{ gap: 8 }}>{h.above_threshold ? <Badge tone="green" icon="check">Above threshold</Badge> : <Badge tone="slate" icon="ban">Below threshold — ignored</Badge>}<b className="num">{num(h.score, 3)}</b></div></div>
            <div style={{ margin: "10px 0" }}><Bar value={h.score} threshold={res.threshold} dim={!h.above_threshold} /></div>
            <div className="small" style={{ color: "var(--ink-2)", whiteSpace: "pre-wrap" }}>{h.chunk.text}</div>
            <div className="small muted mono" style={{ marginTop: 6 }}>{h.chunk.doc_type} · {h.chunk.doc_date} · chars {h.chunk.char_start}–{h.chunk.char_end}</div>
          </div>))}
      </div>}
    </Card>
  );
}

function Detail({ id, cfg }: { id: string; cfg: { size: number; overlap: number } }) {
  const doc = useAsync(() => api.document(id), [id]);
  const [size, setSize] = useState(cfg.size), [ov, setOv] = useState(cfg.overlap);
  const [dsize, setDsize] = useState(size), [dov, setDov] = useState(ov);
  const prev = useAsync(() => api.chunkPreview(id, dsize, Math.min(dov, dsize - 1)), [id, dsize, dov]);
  const chunks = prev.data?.chunks ?? doc.data?.chunks ?? [];
  if (doc.loading) return <Skel h={300} />;
  if (doc.error || !doc.data) return <ErrorBox error={doc.error!} onRetry={doc.reload} />;
  const d = doc.data;
  return (
    <div className="col" style={{ gap: 20 }}>
      <Card>
        <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
          <div><div className="eyebrow">{d.doc_id}</div><h2 style={{ fontSize: 18, marginTop: 4 }}>{d.title}</h2></div>
          <div className="row" style={{ gap: 8 }}><Badge tone="teal">{title(d.doc_type)}</Badge>{d.patient_id ? <span className="chip">{d.patient_id}</span> : <span className="chip">No patient (policy)</span>}<span className="chip">{d.date}</span></div></div>
        <hr />
        <div className="row" style={{ gap: 8 }}>{Object.entries(d.source_metadata).map(([k, v]) => <span key={k} className="chip"><b>{k.replace(/_/g, " ")}:</b> {v}</span>)}<span className="chip">{d.char_count} chars</span></div>
      </Card>
      <Card>
        <div className="card-head"><h2>Chunking</h2><span className="small muted">{chunks.length} chunk(s) at size {dsize} / overlap {dov} · preview only, store unchanged</span></div>
        <div className="grid g2">
          <div className="field"><label>Chunk size: {size} chars</label><input type="range" min={120} max={1500} step={10} value={size} onChange={(e) => setSize(+e.target.value)} onMouseUp={() => setDsize(size)} onTouchEnd={() => setDsize(size)} onKeyUp={() => setDsize(size)} aria-label="Chunk size" /></div>
          <div className="field"><label>Overlap: {ov} chars</label><input type="range" min={0} max={400} step={10} value={ov} onChange={(e) => setOv(+e.target.value)} onMouseUp={() => setDov(ov)} onTouchEnd={() => setDov(ov)} onKeyUp={() => setDov(ov)} aria-label="Chunk overlap" /></div>
        </div>
        {prev.error && <div style={{ marginTop: 12 }}><ErrorBox error={prev.error} onRetry={prev.reload} /></div>}
        <div className="row small muted" style={{ margin: "14px 0 10px", gap: 16 }}>
          <span><span className="ck c0" style={{ padding: "0 8px" }}>&nbsp;</span> even chunk</span><span><span className="ck c1" style={{ padding: "0 8px" }}>&nbsp;</span> odd chunk</span><span><span className="ck ov" style={{ padding: "0 8px" }}>&nbsp;</span> overlap region</span></div>
        <ChunkedText doc={d} chunks={chunks} />
        <div className="tbl-wrap" style={{ marginTop: 16 }}><table className="tbl"><thead><tr><th>Chunk</th><th>Section</th><th>Chars</th><th>Sentences</th><th>Overlaps prev.</th></tr></thead><tbody>
          {chunks.map((c) => <tr key={c.chunk_id}><td className="mono">{c.chunk_id}</td><td>{c.section ?? "—"}</td><td className="mono">{c.char_start}–{c.char_end} ({c.char_end - c.char_start})</td><td className="num">{c.sentence_count}</td><td>{c.overlaps_previous ? "yes" : "no"}</td></tr>)}</tbody></table></div>
      </Card>
      <Retrieval docPatient={d.patient_id} />
    </div>
  );
}

const TYPE_ICON: Record<string, string> = {
  progress_note: "note", encounter_summary: "docs", discharge_summary: "discharge",
  medication_note: "pill", payer_policy: "policy", coding_guideline: "book",
};

/** Stylised page thumbnail. Colour and header bar come from the real document type; no document text is drawn. */
function DocThumb({ type }: { type: string }) {
  return (
    <svg className={"doc-thumb t-" + type} viewBox="0 0 44 56" aria-hidden="true" focusable="false">
      <rect x="1" y="1" width="42" height="54" rx="4" className="paper" />
      <rect x="6" y="8" width="22" height="4" rx="2" className="bar" />
      {[18, 23, 28, 33, 38, 43].map((y, i) => <rect key={y} x="6" y={y} width={i === 2 ? 20 : 32} height="2.5" rx="1.25" className="line" />)}
    </svg>
  );
}


/* ---- Document Intelligence: library, upload state, preview workspace, extraction and insights ---- */

type Status = "all" | "indexed" | "not_indexed";
type Sort = "date_desc" | "date_asc" | "name_asc" | "name_desc";
type Tab = "text" | "extraction" | "chunking";
type EvRef = { evidence_id: string; doc_id: string; chunk_id: string; quote: string; char_start: number; char_end: number; verified: boolean; assertion: string; doc_date: string; section: string | null; doc_type: string; };
type FindingRef = { key: string; label: string; caseId: string; reviewState: string; coverage: string };

/** Evidence grouped per document from the real ledger. Each evidence item lists only the findings whose
 *  evidence_ids include it, so a reference is never linked to a finding that does not cite it. */
type DocBucket = { ev: EvRef[]; findings: FindingRef[]; byEv: Record<string, FindingRef[]> };
function evidenceByDoc(rows: LedgerEntry[]): Map<string, DocBucket> {
  const out = new Map<string, DocBucket>();
  const get = (doc: string) => { let b = out.get(doc); if (!b) { b = { ev: [], findings: [], byEv: {} }; out.set(doc, b); } return b; };
  for (const row of rows) {
    const ref: FindingRef = { key: row.case_id + ":" + row.finding.finding_id, label: row.finding.label, caseId: row.case_id, reviewState: row.review_state, coverage: row.finding.coverage };
    for (const e of row.evidence) {
      const b = get(e.doc_id);
      if (!b.ev.some((x) => x.evidence_id === e.evidence_id)) b.ev.push(e as EvRef);
      if (row.finding.evidence_ids.includes(e.evidence_id)) {
        (b.byEv[e.evidence_id] ??= []).some((f) => f.key === ref.key) || b.byEv[e.evidence_id].push(ref);
        if (!b.findings.some((f) => f.key === ref.key)) b.findings.push(ref);
      }
    }
  }
  return out;
}

/** Highlight segments for a document's evidence. Ranges come from the backend (offsets into the document text).
 *  Evidence items that share an exact span (the same sentence cited for two findings) share one highlight. */
function segments(text: string, ev: EvRef[], activeId: string | null) {
  const bySpan = new Map<string, { start: number; end: number; ids: string[] }>();
  for (const e of ev) {
    if (!(e.char_end > e.char_start && e.char_start >= 0 && e.char_end <= text.length)) continue;
    const k = e.char_start + ":" + e.char_end;
    const g = bySpan.get(k) ?? { start: e.char_start, end: e.char_end, ids: [] };
    g.ids.push(e.evidence_id);
    bySpan.set(k, g);
  }
  const spans = [...bySpan.values()].sort((a, b) => a.start - b.start);
  const out: JSX.Element[] = [];
  let pos = 0;
  for (const g of spans) {
    if (g.start < pos) continue; // partially overlapping different spans: keep the first; none exist in the current corpus
    if (g.start > pos) out.push(<span key={"t" + pos}>{text.slice(pos, g.start)}</span>);
    const on = activeId !== null && g.ids.includes(activeId);
    out.push(<mark key={g.ids[0]} data-ids={g.ids.join(" ")} className={"dx-hl" + (g.ids.every((id) => ev.find((e) => e.evidence_id === id)?.verified) ? "" : " bad") + (on ? " on" : "")}>{text.slice(g.start, g.end)}</mark>);
    pos = g.end;
  }
  if (pos < text.length) out.push(<span key={"t" + pos}>{text.slice(pos)}</span>);
  return out;
}

function StatusBadge({ indexed }: { indexed: boolean }) {
  return indexed
    ? <Badge tone="green" icon="check">Indexed</Badge>
    : <Badge tone="red" icon="alert">Not indexed</Badge>;
}

const ALLOWED_TYPES: [string, string][] = [
  ["progress_note", "Progress note"], ["encounter_summary", "Encounter summary"], ["discharge_summary", "Discharge summary"],
  ["medication_note", "Medication note"], ["payer_policy", "Payer policy"], ["coding_guideline", "Coding guideline"],
];
const MAX_UPLOAD_FALLBACK = 5 * 1024 * 1024;

type UPhase = "idle" | "uploading" | "processing" | "done";

/** A real upload: the file and metadata go to POST /api/documents/upload. Status comes only from the server's record. */
function UploadPanel({ config, patients, onIndexed, onOpen }: {
  config: AppConfig | null; patients: string[]; onIndexed: () => void; onOpen: (docId: string) => void;
}) {
  const enabled = config?.uploads_enabled === true;
  const maxBytes = config?.upload_max_bytes ?? MAX_UPLOAD_FALLBACK;
  const [file, setFile] = useState<File | null>(null);
  const [fileErr, setFileErr] = useState<string | null>(null);
  const [form, setForm] = useState({ patient_id: "", doc_type: "progress_note", date: "", title: "", attested: false });
  const [phase, setPhase] = useState<UPhase>("idle");
  const [pct, setPct] = useState(0);
  const [result, setResult] = useState<UploadRecord | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [recent, setRecent] = useState<UploadRecord[] | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const loadRecent = () => { if (enabled) api.uploads(8).then(setRecent).catch(() => setRecent([])); };
  useEffect(loadRecent, [enabled]);

  const pick = (f: File | undefined | null) => {
    setResult(null); setErr(null);
    if (!f) return;
    const e = validateUploadFile({ name: f.name, size: f.size, type: f.type }, maxBytes);
    setFileErr(e); setFile(e ? null : f);
    if (!e) setForm((x) => ({ ...x, title: x.title || titleFromFilename(f.name) }));
  };
  const patientOk = form.patient_id === "" || /^P-\d{4}$/.test(form.patient_id);
  const valid = !!file && form.attested && patientOk && /^\d{4}-\d{2}-\d{2}$/.test(form.date) && form.title.trim().length >= 3;

  const send = async () => {
    if (!file || !valid) return;
    const fd = new FormData();
    fd.append("file", file, file.name);
    fd.append("doc_type", form.doc_type); fd.append("date", form.date); fd.append("title", form.title.trim());
    fd.append("patient_id", form.patient_id); fd.append("attested", form.attested ? "true" : "false");
    setPhase("uploading"); setPct(0); setErr(null); setResult(null);
    try {
      const r = await api.uploadDocument(fd, (p) => { setPct(p); if (p >= 100) setPhase("processing"); });
      setResult(r); setPhase("done");
      if (r.status === "INDEXED") onIndexed();
      loadRecent();
    } catch (e) {
      setPhase("done"); setErr(e as ApiError); loadRecent();
    }
  };
  const retry = async () => {
    if (!result) return;
    setPhase("processing"); setErr(null);
    try { const r = await api.retryUpload(result.upload_id); setResult(r); setPhase("done"); if (r.status === "INDEXED") onIndexed(); loadRecent(); }
    catch (e) { setPhase("done"); setErr(e as ApiError); }
  };
  const reset = () => { setFile(null); setFileErr(null); setResult(null); setErr(null); setPhase("idle"); setPct(0); if (inputRef.current) inputRef.current.value = ""; };

  if (!enabled) {
    return (
      <section className="dx-upload" aria-label="Upload documents">
        <div className="dx-upload-state" role="status">
          <Icon name="alert" size={16} />
          <span>Document upload is turned off on this server. Uploads are a local-development feature: the public deployment has no sign-in, so it cannot accept patient documents. The library shows the synthetic corpus.</span>
        </div>
      </section>
    );
  }

  const busy = phase === "uploading" || phase === "processing";
  return (
    <section className="dx-upload" aria-label="Upload documents">
      <div className={"dx-drop" + (dragOver ? " over" : "") + (busy ? " busy" : "")}
        onDragOver={(e) => { e.preventDefault(); setDragOver(true); }} onDragLeave={() => setDragOver(false)}
        onDrop={(e) => { e.preventDefault(); setDragOver(false); if (!busy) pick(e.dataTransfer.files[0]); }}>
        <span className="dx-drop-icon" aria-hidden="true"><Icon name="upload" size={26} /></span>
        <div className="dx-drop-copy">
          <b>{file ? file.name : "Drop a PDF here"}</b>
          <span className="small muted">PDF with selectable text, up to {(maxBytes / (1024 * 1024)).toFixed(1)} MB and {config?.upload_max_pages ?? 50} pages. Synthetic or de-identified documents only.</span>
          {fileErr && <span className="dx-field-err" role="alert">{fileErr}</span>}
        </div>
        <input ref={inputRef} type="file" accept="application/pdf,.pdf" className="sr-only" id="dx-file" disabled={busy}
          onChange={(e) => pick(e.target.files?.[0])} aria-label="Choose a PDF file" />
        <label htmlFor="dx-file" className={"btn primary" + (busy ? " disabled" : "")} aria-disabled={busy}><Icon name="upload" size={16} />Browse files</label>
      </div>

      <div className="dx-form">
        <div className="field"><label htmlFor="dx-type">Document type</label>
          <select id="dx-type" className="input" value={form.doc_type} disabled={busy} onChange={(e) => setForm({ ...form, doc_type: e.target.value })}>
            {ALLOWED_TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></div>
        <div className="field"><label htmlFor="dx-patient">Synthetic patient ID</label>
          <input id="dx-patient" className="input" list="dx-patient-list" placeholder="P-1234, or empty for policy" value={form.patient_id} disabled={busy}
            aria-invalid={!patientOk} aria-describedby="dx-patient-hint" onChange={(e) => setForm({ ...form, patient_id: e.target.value.trim() })} />
          <datalist id="dx-patient-list">{patients.map((p) => <option key={p} value={p} />)}</datalist>
          <span id="dx-patient-hint" className={"small " + (patientOk ? "muted" : "dx-field-err")}>{patientOk ? "Existing patients are suggested. Leave empty for a policy document." : "Use the form P-1234 (four digits)."}</span></div>
        <div className="field"><label htmlFor="dx-date">Document date</label>
          <input id="dx-date" type="date" className="input" value={form.date} disabled={busy} onChange={(e) => setForm({ ...form, date: e.target.value })} /></div>
        <div className="field"><label htmlFor="dx-title">Title</label>
          <input id="dx-title" className="input" maxLength={200} value={form.title} disabled={busy} onChange={(e) => setForm({ ...form, title: e.target.value })} /></div>
        <label className="dx-attest small"><input type="checkbox" checked={form.attested} disabled={busy} onChange={(e) => setForm({ ...form, attested: e.target.checked })} />
          I confirm this document is synthetic or de-identified. Real patient information must not be uploaded.</label>
        <div className="row" style={{ gap: 10, flexWrap: "wrap" }}>
          <button type="button" className="btn primary" disabled={!valid || busy} onClick={send}>
            {busy ? <span className="spinner" /> : <Icon name="upload" size={16} />}{phase === "processing" ? "Processing…" : phase === "uploading" ? "Uploading…" : "Upload and index"}</button>
          {(file || result) && !busy && <button type="button" className="btn" onClick={reset}>Clear</button>}
        </div>
      </div>

      {phase === "uploading" && (
        <div className="dx-status" role="status" aria-live="polite">
          <span className="dx-status-step">Uploaded {pct}%</span>
          <div className="dx-progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}><i style={{ width: pct + "%" }} /></div>
        </div>
      )}
      {phase === "processing" && (
        <div className="dx-status" role="status" aria-live="polite"><span className="spinner" /><span className="dx-status-step">Processing: checking the file, extracting text and indexing it</span></div>
      )}

      {result && result.status === "INDEXED" && (
        <div className="dx-result ok" role="status">
          <Icon name="check" size={18} />
          <div><b>Indexed as {result.doc_id}</b><div className="small">{result.page_count} page(s) extracted. Available in the library, Case Analysis and the Evidence Ledger.</div></div>
          {result.doc_id && <button type="button" className="btn sm" onClick={() => onOpen(result.doc_id!)}>Open document</button>}
        </div>
      )}
      {result && result.status === "FAILED" && (
        <div className="dx-result bad" role="alert">
          <Icon name="alert" size={18} />
          <div><b>Not indexed</b><div className="small">{result.error_message}</div><div className="small muted">{hintFor(result.error_code, result.retryable)}</div></div>
          {result.retryable && <button type="button" className="btn sm" onClick={retry} disabled={busy}>Retry</button>}
        </div>
      )}
      {err && !result && (
        <div className="dx-result bad" role="alert">
          <Icon name="alert" size={18} />
          <div><b>{err.code === "DUPLICATE_DOCUMENT" ? "Already in the library" : "Upload not accepted"}</b><div className="small">{err.message}</div>
            <div className="small muted">{hintFor(err.code, false)}</div></div>
          {err.code === "DUPLICATE_DOCUMENT" && (err.detail as UploadRecord | undefined)?.doc_id && (
            <button type="button" className="btn sm" onClick={() => onOpen((err.detail as UploadRecord).doc_id!)}>Open existing</button>)}
        </div>
      )}

      {recent && recent.length > 0 && (
        <div className="dx-recent" aria-label="Recent uploads">
          <span className="eyebrow">Recent uploads</span>
          <ul>
            {recent.map((u) => (
              <li key={u.upload_id}>
                <span className="mono small">{u.filename}</span>
                {u.error_code === "DUPLICATE_DOCUMENT"
                  ? <Badge tone="amber">Duplicate</Badge>
                  : <Badge tone={u.status === "INDEXED" ? "green" : u.status === "FAILED" ? "red" : "slate"}>{UPLOAD_STATUS_LABEL[u.status] ?? u.status}</Badge>}
                {u.status === "FAILED" && <span className="small muted">{u.error_message}</span>}
                {u.doc_id && u.status === "INDEXED" && <a className="small" href={"#/documents/" + u.doc_id}>{u.doc_id}</a>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function Insights({ docs, ready, byDoc }: { docs: DocumentSummary[]; ready: ReadyStatus | null; byDoc: Map<string, DocBucket> }) {
  const indexed = docs.filter((d) => d.chunk_count > 0).length;
  const noPatient = docs.filter((d) => !d.patient_id).length;
  const withEvidence = docs.filter((d) => (byDoc.get(d.doc_id)?.ev.length ?? 0) > 0).length;
  const avgChunks = docs.length ? (docs.reduce((a, d) => a + d.chunk_count, 0) / docs.length).toFixed(1) : null;
  const items: { label: string; value: string; sub: string; tone: string }[] = [
    { label: "Processed", value: String(indexed), sub: `of ${docs.length} documents indexed`, tone: "green" },
    { label: "Failed", value: String(docs.length - indexed), sub: docs.length - indexed === 0 ? "no extraction failures recorded" : "documents with no chunks", tone: docs.length - indexed ? "red" : "green" },
    { label: "Chunks", value: ready ? String(ready.chunks) : "n/a", sub: avgChunks ? `avg ${avgChunks} per document` : "from the readiness check", tone: "violet" },
    { label: "With extracted evidence", value: String(withEvidence), sub: "documents cited by analysed cases", tone: "amber" },
    { label: "No patient (policy)", value: String(noPatient), sub: "not linked to a synthetic patient", tone: "slate" },
    { label: "Processing time", value: "unavailable", sub: "not recorded per document", tone: "slate" },
  ];
  return (
    <section className="dx-insights" aria-label="Processing insights">
      {items.map((i) => (
        <div key={i.label} className={"dx-ins " + i.tone}>
          <span className="dx-ins-label">{i.label}</span>
          <b className="dx-ins-value ev-num">{i.value}</b>
          <span className="small muted">{i.sub}</span>
        </div>
      ))}
    </section>
  );
}

/** Repeated analyses of the same finding collapse into one link with a count, most recent case first. */
function groupFindings(refs: FindingRef[]): { label: string; state: string; caseId: string; count: number }[] {
  const m = new Map<string, { label: string; state: string; caseId: string; count: number }>();
  for (const r of refs) {
    const k = r.label + "|" + r.reviewState;
    const g = m.get(k);
    if (g) g.count += 1; else m.set(k, { label: r.label, state: r.reviewState, caseId: r.caseId, count: 1 });
  }
  return [...m.values()];
}

function EvidenceList({ ev, activeId, onFocus, byEv }: { ev: EvRef[]; activeId: string | null; onFocus: (id: string) => void; byEv: Record<string, FindingRef[]> }) {
  if (ev.length === 0) return <Empty>No extracted evidence references this document yet. Evidence appears here after a case that cites it is analysed.</Empty>;
  return (
    <ol className="dx-evlist">
      {ev.map((e) => {
        const on = e.evidence_id === activeId;
        return (
          <li key={e.evidence_id}>
            <button type="button" className={"dx-ev" + (on ? " on" : "")} aria-current={on ? "true" : undefined} onClick={() => onFocus(e.evidence_id)}>
              <span className="mono small">{e.chunk_id} · chars {e.char_start}–{e.char_end}</span>
              <span className="dx-ev-quote">“{e.quote}”</span>
              <span className="dx-ev-meta">
                {e.verified ? <Badge tone="green" icon="check">Verbatim verified</Badge> : <Badge tone="red" icon="ban">Not verified</Badge>}
                <span className="small muted">{e.assertion.replace(/_/g, " ").toLowerCase()}</span>
              </span>
            </button>
            {groupFindings(byEv[e.evidence_id] ?? []).length > 0 && (
              <div className="dx-ev-findings">
                {groupFindings(byEv[e.evidence_id] ?? []).map((g) => (
                  <a key={g.label + g.state} href={"#/case-analysis/" + g.caseId} className="chip" title={`Open case ${g.caseId}`}>
                    {g.label} · {g.state.replace(/_/g, " ").toLowerCase()}{g.count > 1 ? ` · ${g.count} analyses` : ""}
                  </a>
                ))}
              </div>
            )}
          </li>
        );
      })}
    </ol>
  );
}

function Extraction({ doc, ev, findings, chunkSize }: { doc: DocumentDetail; ev: EvRef[]; findings: FindingRef[]; chunkSize: number | null }) {
  const verified = ev.filter((e) => e.verified).length;
  const steps = [
    { icon: "docs", name: "Source document", value: `${doc.char_count.toLocaleString()} chars`, note: doc.title },
    { icon: "note", name: "Extracted text", value: `${doc.text.length.toLocaleString()} chars`, note: "plain text read from the front-matter file" },
    { icon: "layers", name: "Chunks", value: `${doc.chunk_count}`, note: chunkSize ? `chunking size ${chunkSize} chars (configured)` : "chunks indexed for retrieval" },
    { icon: "link", name: "Evidence references", value: `${ev.length}`, note: `${verified} verbatim verified` },
    { icon: "review", name: "Clinical findings", value: `${new Set(findings.map((f) => f.label)).size}`, note: `distinct findings · ${findings.length} analyses cite this document` },
  ];
  return (
    <div className="col" style={{ gap: 16 }}>
      <ol className="dx-flow" aria-label="How this document moves through the pipeline">
        {steps.map((s, i) => (
          <li key={s.name}>
            <div className="dx-step">
              <span className="dx-step-icon" aria-hidden="true"><Icon name={s.icon} size={18} /></span>
              <div><div className="dx-step-name">{s.name}</div><b className="dx-step-value ev-num">{s.value}</b><div className="small muted">{s.note}</div></div>
            </div>
            {i < steps.length - 1 && <span className="dx-arrow" aria-hidden="true"><Icon name="chevron" size={16} /></span>}
          </li>
        ))}
      </ol>
      <div className="grid g2">
        <Card>
          <h3>Processing status</h3>
          <div className="row" style={{ gap: 8, marginTop: 8 }}><StatusBadge indexed={doc.chunk_count > 0} /><span className="small muted">{doc.chunk_count > 0 ? "chunks are available for retrieval" : "no chunks: this document cannot be retrieved"}</span></div>
          <p className="small muted" style={{ marginTop: 10 }}>Processing duration is not recorded per document.</p>
        </Card>
        <Card>
          <h3>Warnings and gaps</h3>
          <ul className="dx-warn">
            {!doc.patient_id && <li><Icon name="alert" size={14} />No synthetic patient: this is a policy or guideline document.</li>}
            {ev.length === 0 && <li><Icon name="alert" size={14} />No extracted evidence yet from analysed cases.</li>}
            {ev.length > 0 && verified < ev.length && <li><Icon name="ban" size={14} />{ev.length - verified} evidence reference(s) failed verbatim verification.</li>}
            {doc.chunk_count > 0 && ev.length > 0 && verified === ev.length && <li><Icon name="check" size={14} />Every evidence reference is a verbatim substring of its chunk.</li>}
          </ul>
        </Card>
      </div>
    </div>
  );
}

/** Removes an uploaded document, its chunks and its index entries. Needs a second click; the server also refuses synthetic documents. */
function DeleteUpload({ docId, onDeleted }: { docId: string; onDeleted: () => void }) {
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const run = async () => {
    setBusy(true); setErr(null);
    try { await api.deleteDocument(docId); onDeleted(); }
    catch (e) { setErr((e as Error).message); setBusy(false); }
  };
  if (!confirm) return <button type="button" className="btn sm" onClick={() => setConfirm(true)}>Delete upload</button>;
  return (
    <span className="row" style={{ gap: 6, alignItems: "center" }} role="alertdialog" aria-label="Confirm delete">
      <span className="small">Remove {docId} and its index entries?</span>
      <button type="button" className="btn sm danger" disabled={busy} onClick={run}>{busy ? "Deleting…" : "Yes, delete"}</button>
      <button type="button" className="btn sm" disabled={busy} onClick={() => setConfirm(false)}>Cancel</button>
      {err && <span className="small" style={{ color: "var(--red)" }}>{err}</span>}
    </span>
  );
}

function Preview({ id, docMeta, byDoc, cfg, ready, onDeleted }: { id: string; docMeta: DocumentSummary; byDoc: Map<string, DocBucket>; cfg: { size: number; overlap: number } | null; ready: ReadyStatus | null; onDeleted: () => void }) {
  const doc = useAsync(() => api.document(id), [id]);
  const [tab, setTab] = useState<Tab>("text");
  const [focus, setFocus] = useState<string | null>(null);
  const bucket = byDoc.get(id) ?? { ev: [], findings: [], byEv: {} };
  const focusEv = (evId: string) => {
    setFocus(evId);
    requestAnimationFrame(() => document.querySelector(`mark[data-ids~="${evId}"]`)?.scrollIntoView({ behavior: "smooth", block: "center" }));
  };
  return (
    <div className="col" style={{ gap: 16 }}>
      <div className="dx-meta">
        <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}>
          <div>
            <div className="eyebrow">{docMeta.doc_id}</div>
            <h2 className="dx-title">{docMeta.title}</h2>
          </div>
          <div className="row" style={{ gap: 8, alignItems: "center" }}>
            <StatusBadge indexed={docMeta.chunk_count > 0} />
            {docMeta.source === "upload" && <DeleteUpload docId={docMeta.doc_id} onDeleted={onDeleted} />}
          </div>
        </div>
        <dl className="dx-facts">
          <div><dt>Type</dt><dd><Icon name={TYPE_ICON[docMeta.doc_type] ?? "docs"} size={14} /> {title(docMeta.doc_type)}</dd></div>
          <div><dt>Patient</dt><dd>{docMeta.patient_id ?? "none (policy)"}</dd></div>
          <div><dt>Document date</dt><dd className="mono">{docMeta.date}</dd></div>
          <div><dt>Chunks</dt><dd className="ev-num">{docMeta.chunk_count}</dd></div>
          <div><dt>Characters</dt><dd className="ev-num">{docMeta.char_count.toLocaleString()}</dd></div>
          <div><dt>Pages</dt><dd className="muted">not in source data</dd></div>
        </dl>
        {Object.keys(docMeta.source_metadata).length > 0 && (
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>{Object.entries(docMeta.source_metadata).map(([k, v]) => <span key={k} className="chip"><b>{k.replace(/_/g, " ")}:</b> {v}</span>)}</div>
        )}
      </div>

      <div className="dx-tabs" role="tablist" aria-label="Document views">
        {([["text", "Text and evidence"], ["extraction", "Extraction"], ["chunking", "Chunking and retrieval"]] as [Tab, string][]).map(([k, label]) => (
          <button key={k} role="tab" type="button" aria-selected={tab === k} className={"dx-tab" + (tab === k ? " on" : "")} onClick={() => setTab(k)}>{label}</button>
        ))}
      </div>

      {doc.loading && <Skel h={280} />}
      {doc.error && <ErrorBox error={doc.error} onRetry={doc.reload} />}
      {doc.data && tab === "text" && (
        <div className="dx-text-grid">
          <section aria-label="Evidence references">
            <div className="card-head"><h3>Evidence references</h3><span className="small muted">{bucket.ev.length} in this document</span></div>
            <EvidenceList ev={bucket.ev} activeId={focus} onFocus={focusEv} byEv={bucket.byEv} />
          </section>
          <section aria-label="Document text">
            <div className="card-head"><h3>Extracted text</h3><span className="small muted">highlights show the exact source span of each evidence reference</span></div>
            <div className="dx-text" tabIndex={0} aria-label="Extracted document text">{segments(doc.data.text, bucket.ev, focus)}</div>
            <p className="small muted" style={{ marginTop: 8 }}>Text preview of the extracted plain text. The original file rendering is not available.</p>
          </section>
        </div>
      )}
      {doc.data && tab === "extraction" && <Extraction doc={doc.data} ev={bucket.ev} findings={bucket.findings} chunkSize={cfg?.size ?? null} />}
      {doc.data && tab === "chunking" && cfg && <Detail id={id} cfg={cfg} />}
      {doc.data && !cfg && tab === "chunking" && <Skel h={200} />}
    </div>
  );
}

export default function Documents({ param }: { param: string }) {
  const docs = useAsync(() => api.documents(), []);
  const cfg = useAsync(() => api.config(), []);
  const ready = useAsync(() => api.ready(), []);
  const ledger = useAsync(() => api.ledger({}), []);
  const patients = useAsync(() => api.patients(), []);
  const refreshAll = () => { docs.reload(); ledger.reload(); ready.reload(); patients.reload(); };
  const [q, setQ] = useState("");
  const [patient, setPatient] = useState("");
  const [dtype, setDtype] = useState("");
  const [status, setStatus] = useState<Status>("all");
  const [sort, setSort] = useState<Sort>("date_desc");
  const [view, setView] = useState<"grid" | "list">("grid");
  const [picked, setPicked] = useState<string | null>(null);

  const all = docs.data ?? [];
  const byDoc = evidenceByDoc(ledger.data ?? []);
  const types = [...new Set(all.map((d) => d.doc_type))].sort();
  const needle = q.trim().toLowerCase();
  const rows = all
    .filter((d) => !patient || (patient === "__none" ? !d.patient_id : d.patient_id === patient))
    .filter((d) => !dtype || d.doc_type === dtype)
    .filter((d) => status === "all" || (status === "indexed" ? d.chunk_count > 0 : d.chunk_count === 0))
    .filter((d) => !needle || `${d.doc_id} ${d.title} ${d.patient_id ?? ""} ${d.doc_type}`.toLowerCase().includes(needle))
    .sort((a, b) => sort === "date_desc" ? b.date.localeCompare(a.date) : sort === "date_asc" ? a.date.localeCompare(b.date)
      : sort === "name_asc" ? a.title.localeCompare(b.title) : b.title.localeCompare(a.title));
  const selected = param || picked || rows[0]?.doc_id || all[0]?.doc_id || "";
  const selMeta = all.find((d) => d.doc_id === selected) ?? null;
  const indexed = all.filter((d) => d.chunk_count > 0).length;
  const failed = all.length - indexed;

  return (
    <main className="page dx">
      <header className="pg-hero pg-hero-orchid dx-hero">
        <div>
          <div className="eyebrow">Evidence corpus</div>
          <h1 className="pg-title">Document Intelligence</h1>
          <p className="pg-sub">Synthetic documents, how each one is indexed, and the evidence the pipeline has taken from it. No real PHI.</p>
        </div>
        <div className="pg-stats" aria-label="Corpus summary">
          <div><span>{all.length}</span><small>documents</small></div>
          <div><span>{indexed}</span><small>processed</small></div>
          <div><span>{failed}</span><small>failed</small></div>
          <div><span>{patients.data?.length ?? "n/a"}</span><small>patients</small></div>
        </div>
      </header>
      {docs.error && <ErrorBox error={docs.error} onRetry={docs.reload} />}

      <div className="dx-top">
        <UploadPanel config={cfg.data ?? null} patients={(patients.data ?? []).map((p: Patient) => p.patient_id)} onIndexed={refreshAll} onOpen={(id) => { setPicked(id); setQ(""); setPatient(""); setDtype(""); setStatus("all"); }} />
        <Insights docs={all} ready={ready.data ?? null} byDoc={byDoc} />
      </div>

      <div className="dx-toolbar" role="search">
        <label className="dx-search"><Icon name="search" size={15} /><input type="search" className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search title, id, patient or type" aria-label="Search documents" /></label>
        <select className="input" value={patient} onChange={(e) => setPatient(e.target.value)} aria-label="Filter by patient">
          <option value="">All patients</option>
          {[...new Set(all.map((d) => d.patient_id).filter(Boolean))].sort().map((p) => <option key={p as string} value={p as string}>{p}</option>)}
          <option value="__none">No patient (policy)</option>
        </select>
        <select className="input" value={dtype} onChange={(e) => setDtype(e.target.value)} aria-label="Filter by document type">
          <option value="">All types</option>
          {types.map((t) => <option key={t} value={t}>{title(t)}</option>)}
        </select>
        <select className="input" value={status} onChange={(e) => setStatus(e.target.value as Status)} aria-label="Filter by processing status">
          <option value="all">Any status</option><option value="indexed">Indexed</option><option value="not_indexed">Not indexed</option>
        </select>
        <select className="input" value={sort} onChange={(e) => setSort(e.target.value as Sort)} aria-label="Sort documents">
          <option value="date_desc">Document date, newest</option><option value="date_asc">Document date, oldest</option>
          <option value="name_asc">Name, A to Z</option><option value="name_desc">Name, Z to A</option>
        </select>
        <div className="dx-view" role="group" aria-label="Library layout">
          <button type="button" aria-pressed={view === "grid"} className={view === "grid" ? "on" : ""} onClick={() => setView("grid")}>Grid</button>
          <button type="button" aria-pressed={view === "list"} className={view === "list" ? "on" : ""} onClick={() => setView("list")}>List</button>
        </div>
      </div>

      <div className="split">
        <section className="dx-library" aria-label="Document library">
          <div className="small muted" aria-live="polite">{rows.length} of {all.length} documents</div>
          {docs.loading && <Skel h={160} />}
          {!docs.loading && all.length > 0 && rows.length === 0 && <Empty>No documents match these filters. Clear a filter or search to see the library.</Empty>}
          {all.length === 0 && !docs.loading && !docs.error && <Empty>No documents are loaded. The corpus is read from data/synthetic_documents at startup.</Empty>}
          <ul className={"dx-items " + view}>
            {rows.map((d) => {
              const ev = byDoc.get(d.doc_id)?.ev.length ?? 0;
              const on = d.doc_id === selected;
              return (
                <li key={d.doc_id}>
                  <button type="button" className={"dx-item" + (on ? " on" : "")} aria-current={on ? "true" : undefined} onClick={() => setPicked(d.doc_id)}>
                    <DocThumb type={d.doc_type} />
                    <span className="dx-item-main">
                      <span className="dx-item-top"><span className="mono small">{d.doc_id}</span><span className="row" style={{ gap: 6 }}>{d.source === "upload" && <Badge tone="violet" icon="upload">Uploaded</Badge>}<StatusBadge indexed={d.chunk_count > 0} /></span></span>
                      <b className="dx-item-title">{d.title}</b>
                      <span className="dx-item-meta">
                        <Badge tone="teal" icon={TYPE_ICON[d.doc_type] ?? "docs"}>{title(d.doc_type)}</Badge>
                        <span className="small muted">{d.patient_id ?? "policy"}</span>
                        <span className="small muted mono">{d.date}</span>
                        <span className="small muted">{d.chunk_count} chunks</span>
                        {ev > 0 && <span className="small muted">{ev} evidence</span>}
                      </span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </section>

        <section className="dx-preview" aria-label="Document preview">
          {!selMeta && !docs.loading && <Empty>Select a document to open its preview.</Empty>}
          {selMeta && cfg.data && <Preview key={selMeta.doc_id} id={selMeta.doc_id} docMeta={selMeta} byDoc={byDoc} cfg={{ size: cfg.data.chunk_size, overlap: cfg.data.chunk_overlap }} ready={ready.data ?? null} onDeleted={() => { setPicked(null); refreshAll(); }} />}
          {selMeta && cfg.error && <ErrorBox error={cfg.error} />}
        </section>
      </div>
    </main>
  );
}
