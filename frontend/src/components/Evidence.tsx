import { useState } from "react";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";
import type { ConflictStatement, EvidenceItem } from "../services/types";
import { AssertBadge, Badge, ErrorBox, Highlighted, Skel, num } from "./ui";
import { Icon } from "./Icon";

/** Quote shown inside ±N chars of its source document text, fetched from the real document endpoint. */
export function QuoteInContext({ docId, start, end, bad }: { docId: string; start: number; end: number; bad?: boolean }) {
  const { data, error, loading } = useAsync(() => api.document(docId), [docId]);
  if (loading) return <Skel h={64} />;
  if (error || !data) return error ? <ErrorBox error={error} /> : null;
  const a = Math.max(0, start - 170), b = Math.min(data.text.length, end + 170);
  return (
    <div className="ctx">{a > 0 && "… "}<Highlighted text={data.text.slice(a, b)} start={start - a} end={end - a} cls={bad ? "red" : ""} />{b < data.text.length && " …"}</div>
  );
}

export function EvidenceCard({ ev, showContext = true }: { ev: EvidenceItem; showContext?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="col" style={{ gap: 8 }}>
      <div className="row" style={{ gap: 8 }}>
        <Badge tone="blue" icon="link">{ev.doc_id}</Badge>
        <span className="chip mono">{ev.chunk_id}</span>
        <AssertBadge a={ev.assertion} />
        {ev.verified ? <Badge tone="green" icon="check">Verbatim verified</Badge> : <Badge tone="red" icon="ban">Not verified</Badge>}
      </div>
      <div className={"quote " + (ev.verified ? "" : "bad")}>“{ev.quote}”</div>
      <div className="small muted row" style={{ gap: 14 }}>
        <span>{ev.doc_type.replace(/_/g, " ")} · {ev.doc_date}{ev.section ? " · " + ev.section : ""}</span>
        <span className="mono">{ev.page ? (ev.page_end && ev.page_end !== ev.page ? `pages ${ev.page}–${ev.page_end}` : `page ${ev.page}`) : "page not recorded"} · chars {ev.char_start}–{ev.char_end}</span>
        <span>similarity {ev.similarity === null ? "n/a (not retrieved)" : num(ev.similarity, 3)}</span>
        <span>origin: {ev.origin.replace(/_/g, " ")}</span>
      </div>
      {ev.verification_note && <div className="small" style={{ color: "var(--red)" }}>{ev.verification_note}</div>}
      {ev.source_available === false && (
        <div className="notice warn"><Icon name="alert" size={16} />The source document for this citation was deleted. The quote is kept for the audit trail only; its source context can no longer be shown.</div>
      )}
      {showContext && ev.verified && ev.source_available !== false && (
        <div><button className="btn sm" onClick={() => setOpen(!open)}>{open ? "Hide" : "Show"} source context</button>
          {open && <div style={{ marginTop: 8 }}><QuoteInContext docId={ev.doc_id} start={ev.char_start} end={ev.char_end} /></div>}</div>
      )}
    </div>
  );
}

export function ConflictSide({ s }: { s: ConflictStatement }) {
  const tone = s.status === "ACTIVE" || s.status === "ALLOWS" ? "" : "res";
  return (
    <div className="col" style={{ gap: 8 }}>
      <div className="row" style={{ gap: 8 }}><Badge tone="blue" icon="link">{s.doc_id}</Badge><span className="chip mono">{s.chunk_id}</span><AssertBadge a={s.status} /></div>
      <div className={"quote " + tone}>“{s.quote}”</div>
      <div className="small muted mono">{s.doc_date} · chars {s.char_start}–{s.char_end}</div>
    </div>
  );
}
