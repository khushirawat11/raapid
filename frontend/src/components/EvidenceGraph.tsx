import type { ConflictStatement, EvidenceItem } from "../services/types";

export interface GraphConflict { flag_id: string; statements: ConflictStatement[] }

const W = 640, H = 320, CX = 320, CY = 160;

function spread(n: number, top: number, bottom: number): number[] {
  if (n <= 1) return [(top + bottom) / 2];
  return Array.from({ length: n }, (_, i) => top + (i * (bottom - top)) / (n - 1));
}

/** Claim-centred relationship graph built only from the finding's real evidence and conflict statements. */
export function EvidenceGraph({
  label, coverage, evidence, conflicts, onPick,
}: {
  label: string; coverage: string; evidence: EvidenceItem[]; conflicts: GraphConflict[];
  onPick: (targetId: string) => void;
}) {
  const confStatements = conflicts.flatMap((c) => c.statements.map((s, i) => ({ key: `${c.flag_id}-${i}`, flagId: c.flag_id, s })));
  const evY = spread(evidence.length, 56, H - 56);
  const cfY = spread(confStatements.length, 56, H - 56);
  const centreTone = coverage === "UNSUPPORTED" ? "red" : coverage === "SUPPORTED" ? "teal" : "amber";
  const clip = label.length > 26 ? label.slice(0, 25) + "…" : label;
  const missing = evidence.length === 0;
  const verified = evidence.filter((e) => e.verified).length;
  const unverified = evidence.length - verified;

  return (
    <figure className="egraph">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Evidence graph for ${label}: ${evidence.length} supporting, ${confStatements.length} conflicting`}>
        {evidence.map((e, i) => (
          <line key={"l" + e.evidence_id} x1={CX} y1={CY} x2={150} y2={evY[i]}
            className={"eg-edge " + (e.verified ? "ok" : "bad")} />
        ))}
        {confStatements.map((c, i) => (
          <line key={"c" + c.key} x1={CX} y1={CY} x2={W - 150} y2={cfY[i]} className="eg-edge conf" />
        ))}
        {missing && <line x1={CX} y1={CY} x2={150} y2={CY} className="eg-edge missing" />}

        <g className={"eg-claim " + centreTone} transform={`translate(${CX},${CY})`}>
          <rect x={-104} y={-34} width={208} height={68} rx={16} />
          <text y={-6} textAnchor="middle" className="eg-claim-kicker">{coverage.replace(/_/g, " ").toLowerCase()}</text>
          <text y={14} textAnchor="middle" className="eg-claim-label">{clip}</text>
        </g>

        {evidence.map((e, i) => (
          <g key={e.evidence_id} role="button" tabIndex={0} className={"eg-node " + (e.verified ? "ok" : "bad")}
            transform={`translate(150,${evY[i]})`} aria-label={`Open supporting evidence ${e.doc_id} ${e.chunk_id}`}
            onClick={() => onPick("ev-" + e.evidence_id)}
            onKeyDown={(k) => (k.key === "Enter" || k.key === " ") && onPick("ev-" + e.evidence_id)}>
            <circle r={24} />
            <text y={4} textAnchor="middle" className="eg-node-text">{e.doc_id.replace("DOC-", "D")}</text>
            <text y={42} textAnchor="middle" className="eg-node-sub">{e.verified ? "verified" : "not verified"}</text>
          </g>
        ))}

        {confStatements.map((c, i) => (
          <g key={c.key} role="button" tabIndex={0} className="eg-node conf" transform={`translate(${W - 150},${cfY[i]})`}
            aria-label={`Open conflicting statement ${c.s.doc_id} ${c.s.chunk_id}`}
            onClick={() => onPick("cf-" + c.flagId)}
            onKeyDown={(k) => (k.key === "Enter" || k.key === " ") && onPick("cf-" + c.flagId)}>
            <circle r={24} />
            <text y={4} textAnchor="middle" className="eg-node-text">{c.s.doc_id.replace("DOC-", "D")}</text>
            <text y={42} textAnchor="middle" className="eg-node-sub">{c.s.status.replace(/_/g, " ").toLowerCase()}</text>
          </g>
        ))}

        {missing && (
          <g className="eg-node missing" transform={`translate(150,${CY})`}>
            <circle r={24} />
            <text y={4} textAnchor="middle" className="eg-node-text">?</text>
            <text y={42} textAnchor="middle" className="eg-node-sub">no evidence</text>
          </g>
        )}
      </svg>
      <figcaption className="eg-legend small">
        <span><i className="sw ok" />verified evidence · {verified}</span>
        <span><i className="sw bad" />not verified · {unverified}</span>
        <span><i className="sw conf" />conflicting statement · {confStatements.length}</span>
        <span><i className="sw missing" />missing evidence</span>
      </figcaption>
    </figure>
  );
}

/** Timeline of the finding's evidence ordered by real document date. */
export function EvidenceTimeline({ evidence, onPick }: { evidence: EvidenceItem[]; onPick: (targetId: string) => void }) {
  if (evidence.length === 0) return null;
  const items = [...evidence].sort((a, b) => a.doc_date.localeCompare(b.doc_date));
  return (
    <div className="etl" aria-label="Evidence timeline">
      <span className="eyebrow">Evidence trail by document date</span>
      <ol>
        {items.map((e) => (
          <li key={e.evidence_id} className={e.verified ? "ok" : "bad"}>
            <button type="button" onClick={() => onPick("ev-" + e.evidence_id)}>
              <span className="etl-dot" aria-hidden="true" />
              <b className="mono">{e.doc_date}</b>
              <span>{e.doc_id} · {e.doc_type.replace(/_/g, " ")}</span>
            </button>
          </li>
        ))}
      </ol>
    </div>
  );
}
