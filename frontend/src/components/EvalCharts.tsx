import { Fragment, useMemo, useState } from "react";
import type { EvalCaseResult } from "../services/types";
import { caseOutcome, type CaseOutcome } from "../lib/helpers";
import { Badge, Empty, ms, title } from "./ui";
import { Icon } from "./Icon";

export const OUT_LABEL: Record<CaseOutcome, string> = { pass: "Passed", partial: "Partially passed", fail: "Failed" };
const OUT_TONE: Record<CaseOutcome, string> = { pass: "green", partial: "amber", fail: "red" };
const OUT_ICON: Record<CaseOutcome, string> = { pass: "check", partial: "alert", fail: "x" };
const ORDER: CaseOutcome[] = ["pass", "partial", "fail"];
const show = (v: unknown) => (typeof v === "object" ? JSON.stringify(v) : String(v));

/** Stacked outcome bar. Widths are the real case counts; an empty run shows an empty state, not a bar. */
export function OutcomeBar({ cases }: { cases: EvalCaseResult[] }) {
  const total = cases.length;
  if (total === 0) return <Empty>No cases in this run.</Empty>;
  const counts: Record<CaseOutcome, number> = { pass: 0, partial: 0, fail: 0 };
  cases.forEach((c) => { counts[caseOutcome(c)] += 1; });
  return (
    <div className="out-bar">
      <div className="out-track" role="img" aria-label={`${counts.pass} passed, ${counts.partial} partially passed, ${counts.fail} failed, of ${total} cases`}>
        {ORDER.map((k) => counts[k] > 0 && <i key={k} className={"seg " + k} style={{ width: (counts[k] / total) * 100 + "%" }} />)}
      </div>
      <ul className="out-legend">
        {ORDER.map((k) => (
          <li key={k} className={k}>
            <span className="out-dot" aria-hidden="true" />
            <b className="ev-num">{counts[k]}</b> {OUT_LABEL[k].toLowerCase()}
          </li>
        ))}
      </ul>
      <p className="small muted">Partially passed means the case failed overall but at least one of its checks passed. Derived from each case&apos;s checks.</p>
    </div>
  );
}

export interface GroupRow { label: string; v1: number | null; v2: number | null }

/** Grouped vertical bars, v1 against v2. A null value is labelled n/a and draws no bar. */
export function GroupedBars({ rows, v1Label, v2Label }: { rows: GroupRow[]; v1Label: string; v2Label: string }) {
  const W = 960, H = 330, padL = 44, padT = 24, padB = 84;
  const plotH = H - padT - padB, plotW = W - padL - 12;
  const gw = plotW / Math.max(rows.length, 1), bw = Math.min(30, gw * 0.28);
  const y = (v: number) => padT + plotH * (1 - v);
  return (
    <div className="gb-wrap">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Grouped bars comparing ${v1Label} and ${v2Label} on ${rows.length} metrics`} className="gb">
        {[0, 0.25, 0.5, 0.75, 1].map((t) => (
          <g key={t}>
            <line x1={padL} x2={W - 12} y1={y(t)} y2={y(t)} className="gb-grid" />
            <text x={padL - 8} y={y(t) + 4} textAnchor="end" className="gb-tick">{Math.round(t * 100)}%</text>
          </g>
        ))}
        {rows.map((r, i) => {
          const cx = padL + gw * i + gw / 2;
          const bars = [{ v: r.v1, cls: "gb-v1", dx: -bw / 2 - 6, tag: v1Label }, { v: r.v2, cls: "gb-v2", dx: bw / 2 + 6, tag: v2Label }];
          return (
            <g key={r.label}>
              {bars.map((b) => b.v === null ? (
                <text key={b.tag} x={cx + b.dx} y={y(0) - 8} textAnchor="middle" className="gb-na">n/a</text>
              ) : (
                <g key={b.tag}>
                  <rect x={cx + b.dx - bw / 2} y={y(b.v)} width={bw} height={Math.max(0, plotH * b.v)} rx={5} className={b.cls}>
                    <title>{`${r.label} · ${b.tag}: ${Math.round(b.v * 100)}%`}</title>
                  </rect>
                  <text x={cx + b.dx} y={y(b.v) - 7} textAnchor="middle" className="gb-val">{Math.round(b.v * 100)}%</text>
                </g>
              ))}
              <text x={cx} y={H - padB + 20} textAnchor="middle" className="gb-cat">
                {r.label.split(" ").map((w, k) => <tspan key={k} x={cx} dy={k === 0 ? 0 : 15}>{w}</tspan>)}
              </text>
            </g>
          );
        })}
      </svg>
      <div className="legend gb-legend"><span><i className="gb-sw gb-v1" />{v1Label}</span><span><i className="gb-sw gb-v2" />{v2Label}</span></div>
    </div>
  );
}

/** Failed and partially passed cases, each expandable into its failed checks. */
export function FailedCases({ cases }: { cases: EvalCaseResult[] }) {
  const bad = cases.filter((c) => !c.passed);
  if (bad.length === 0) return <Empty>Every case in this run passed its expected outcome.</Empty>;
  return (
    <ul className="fc-list">
      {bad.map((c) => {
        const o = caseOutcome(c);
        const failed = c.checks.filter((k) => !k.passed);
        return (
          <li key={c.id}>
            <details className={"fc-card " + o}>
              <summary>
                <span className={"fc-icon " + OUT_TONE[o]} aria-hidden="true"><Icon name={OUT_ICON[o]} size={15} /></span>
                <span className="fc-main"><b className="mono">{c.id}</b> <span>{title(c.category)}</span>
                  <span className="small muted fc-q">{c.query}</span></span>
                <Badge tone={OUT_TONE[o]}>{OUT_LABEL[o]}</Badge>
              </summary>
              <div className="fc-body">
                <div className="small"><b>{failed.length}</b> of {c.checks.length} checks failed{c.fault ? <> · injected fault: <span className="mono">{c.fault}</span></> : null}.</div>
                {failed.length > 0 && (
                  <table className="tbl fc-tbl"><thead><tr><th>Check</th><th>Expected</th><th>Actual</th></tr></thead><tbody>
                    {failed.map((k, i) => <tr key={i}><td>{k.name}</td><td className="mono">{show(k.expected)}</td><td className="mono">{show(k.actual)}</td></tr>)}
                  </tbody></table>
                )}
                <a href={"#/case-analysis/" + c.case_id} className="small">Open full case {c.case_id}</a>
              </div>
            </details>
          </li>
        );
      })}
    </ul>
  );
}

/** Searchable, filterable table of every case. Each row expands to its checks. */
export function CaseTable({ cases }: { cases: EvalCaseResult[] }) {
  const [q, setQ] = useState("");
  const [f, setF] = useState<"all" | CaseOutcome>("all");
  const [open, setOpen] = useState<string | null>(null);
  const rows = useMemo(() => cases.filter((c) => {
    if (f !== "all" && caseOutcome(c) !== f) return false;
    const needle = q.trim().toLowerCase();
    return !needle || `${c.id} ${c.query} ${c.category} ${c.fault ?? ""}`.toLowerCase().includes(needle);
  }), [cases, q, f]);
  const count = (k: CaseOutcome) => cases.filter((c) => caseOutcome(c) === k).length;
  return (
    <div className="ct">
      <div className="ct-tools">
        <label className="ct-search">
          <Icon name="search" size={15} />
          <input type="search" className="input" placeholder="Search id, question, category or fault" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search test cases" />
        </label>
        <div className="ct-filters" role="group" aria-label="Filter by outcome">
          <button type="button" className={"ct-chip" + (f === "all" ? " on" : "")} aria-pressed={f === "all"} onClick={() => setF("all")}>All <span>{cases.length}</span></button>
          {ORDER.map((k) => (
            <button key={k} type="button" className={"ct-chip " + k + (f === k ? " on" : "")} aria-pressed={f === k} onClick={() => setF(k)}>{OUT_LABEL[k]} <span>{count(k)}</span></button>
          ))}
        </div>
      </div>
      <div className="tbl-wrap"><table className="tbl ct-table"><thead><tr><th style={{ width: 28 }} /><th>Case</th><th>Category</th><th>Outcome</th><th>Checks</th><th>Review state</th><th>Latency</th></tr></thead><tbody>
        {rows.length === 0 && <tr><td colSpan={7} className="small muted">No cases match this search and filter.</td></tr>}
        {rows.map((c) => {
          const o = caseOutcome(c), isOpen = open === c.id, passedChecks = c.checks.filter((k) => k.passed).length;
          const toggle = () => setOpen(isOpen ? null : c.id);
          return (
            <Fragment key={c.id}>
              <tr className={"click ct-row " + o} onClick={toggle} onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && toggle()} tabIndex={0} aria-expanded={isOpen}>
                <td><span className={"ct-caret" + (isOpen ? " open" : "")}><Icon name="chev" size={14} /></span></td>
                <td><b className="mono">{c.id}</b><div className="small muted">{c.query}</div></td>
                <td>{title(c.category)}{c.fault && <div><Badge tone="amber" icon="bolt">{title(c.fault)}</Badge></div>}</td>
                <td><Badge tone={OUT_TONE[o]} icon={OUT_ICON[o]}>{OUT_LABEL[o]}</Badge></td>
                <td className="num">{passedChecks}/{c.checks.length}</td>
                <td className="small">{title(c.review_state)}<div className="muted">{title(c.processing_status)}</div></td>
                <td className="num">{ms(c.latency_ms)}</td>
              </tr>
              {isOpen && (
                <tr><td colSpan={7} className="ct-detail">
                  <table className="tbl"><thead><tr><th>Check</th><th>Expected</th><th>Actual</th><th /></tr></thead><tbody>
                    {c.checks.map((k, i) => <tr key={i}><td>{k.name}</td><td className="mono">{show(k.expected)}</td><td className="mono">{show(k.actual)}</td><td>{k.passed ? <Badge tone="green" icon="check">ok</Badge> : <Badge tone="red" icon="x">mismatch</Badge>}</td></tr>)}
                  </tbody></table>
                  <a href={"#/case-analysis/" + c.case_id} className="small">Open full case {c.case_id}</a>
                </td></tr>
              )}
            </Fragment>
          );
        })}
      </tbody></table></div>
    </div>
  );
}
