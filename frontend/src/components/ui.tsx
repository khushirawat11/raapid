import { ReactNode } from "react";
import { ApiError } from "../services/api";
import type { Coverage, ProcessingStatus, ReviewState, ToolStatus } from "../services/types";
import { Icon } from "./Icon";
import { RATE_LIMIT_MESSAGE, isRateLimited, shortEmbedder } from "../lib/helpers";

export const pct = (v: number | null | undefined, d = 0) => (v === null || v === undefined ? "n/a" : (v * 100).toFixed(d) + "%");
export const num = (v: number | null | undefined, d = 0) => (v === null || v === undefined ? "n/a" : v.toFixed(d));
export const ms = (v: number | null | undefined) => (v === null || v === undefined ? "n/a" : v >= 1000 ? (v / 1000).toFixed(2) + " s" : v.toFixed(0) + " ms");
export const when = (iso: string) => { const d = new Date(iso); return isNaN(+d) ? iso : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }); };
export const title = (s: string) => s.replace(/_/g, " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase());

export function Badge({ tone, icon, children }: { tone: string; icon?: string; children: ReactNode }) {
  return <span className={"badge b-" + tone}>{icon && <Icon name={icon} size={13} />}{children}</span>;
}
export const CoverageBadge = ({ c }: { c: Coverage }) =>
  c === "SUPPORTED" ? <Badge tone="green" icon="check">Supported</Badge>
  : c === "PARTIALLY_SUPPORTED" ? <Badge tone="amber" icon="alert">Partially supported</Badge>
  : <Badge tone="red" icon="ban">Unsupported</Badge>;
export const ReviewBadge = ({ s }: { s: ReviewState }) => {
  const m: Record<ReviewState, [string, string]> = {
    READY_FOR_REVIEW: ["teal", "check"], NEEDS_MORE_EVIDENCE: ["amber", "alert"], CONFLICT_DETECTED: ["violet", "split"],
    ABSTAINED: ["slate", "pause"], APPROVED_BY_REVIEWER: ["green", "shield"], REJECTED_BY_REVIEWER: ["red", "x"],
  };
  return <Badge tone={m[s][0]} icon={m[s][1]}>{title(s)}</Badge>;
};
export const StatusBadge = ({ s }: { s: ProcessingStatus }) =>
  s === "COMPLETED" ? <Badge tone="blue" icon="check">Completed</Badge> : s === "DEGRADED" ? <Badge tone="amber" icon="alert">Degraded</Badge> : <Badge tone="red" icon="x">Failed</Badge>;
export const ToolBadge = ({ s }: { s: ToolStatus }) =>
  s === "OK" ? <Badge tone="green" icon="check">OK</Badge> : s === "TIMEOUT" ? <Badge tone="amber" icon="clock">Timeout</Badge> : <Badge tone="red" icon="x">Error</Badge>;
export const AssertBadge = ({ a }: { a: string }) => {
  const t = a === "ACTIVE" || a === "ALLOWS" ? "green" : a === "CONFLICTING" ? "violet" : a === "MENTIONED" || a === "UNCERTAIN" ? "amber" : "slate";
  return <Badge tone={t}>{title(a)}</Badge>;
};

export function Card({ children, className = "", onClick, selected }: { children: ReactNode; className?: string; onClick?: () => void; selected?: boolean }) {
  return (
    <div className={`card ${onClick ? "hover" : ""} ${selected ? "sel" : ""} ${className}`} onClick={onClick}
      tabIndex={onClick ? 0 : undefined} onKeyDown={onClick ? (e) => (e.key === "Enter" || e.key === " ") && onClick() : undefined}>
      {children}
    </div>
  );
}
export function Kpi({ icon, tone = "", label, value, sub }: { icon: string; tone?: string; label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <Card><div className="kpi"><div className={"tile-ico " + tone}><Icon name={icon} /></div>
      <div className="v">{value}</div><div className="l">{label}</div>{sub && <div className="s">{sub}</div>}</div></Card>
  );
}
export const Skel = ({ h = 20, w = "100%" }: { h?: number; w?: string | number }) => <div className="skel" style={{ height: h, width: w }} />;
export const SkelGrid = ({ n = 4, h = 110 }: { n?: number; h?: number }) => (
  <div className="grid g4">{Array.from({ length: n }, (_, i) => <div key={i} className="skel" style={{ height: h, borderRadius: 16 }} />)}</div>
);
export function ErrorBox({ error, onRetry }: { error: ApiError | Error; onRetry?: () => void }) {
  const e = error as ApiError;
  const limited = isRateLimited(e);
  return (
    <div className="errbox" role="alert"><Icon name="alert" />
      <div style={{ flex: 1 }}><b>{limited ? "Rate limited" : e.code ? title(e.code) : "Error"}</b><div>{limited ? RATE_LIMIT_MESSAGE : error.message}</div>
        {e.requestId && <div className="small mono">request id: {e.requestId}</div>}</div>
      {onRetry && <button className="btn sm" onClick={onRetry}>Retry</button>}
    </div>
  );
}
export const Empty = ({ children }: { children: ReactNode }) => <div className="empty">{children}</div>;
export const Bar = ({ value, threshold, dim }: { value: number; threshold?: number; dim?: boolean }) => (
  <div className="bar"><i className={dim ? "dim" : ""} style={{ width: Math.max(0, Math.min(1, value)) * 100 + "%" }} />
    {threshold !== undefined && <span className="thr" style={{ left: threshold * 100 + "%" }} title={`threshold ${threshold}`} />}</div>
);
export function PageHead({ title: t, sub, children }: { title: string; sub?: string; children?: ReactNode }) {
  return <div className="page-head"><div><h1>{t}</h1>{sub && <p>{sub}</p>}</div>{children}</div>;
}
export function Highlighted({ text, start, end, cls = "" }: { text: string; start: number; end: number; cls?: string }) {
  const s = Math.max(0, Math.min(text.length, start)), e = Math.max(s, Math.min(text.length, end));
  return <>{text.slice(0, s)}<mark className={"hl " + cls}>{text.slice(s, e)}</mark>{text.slice(e)}</>;
}

/** Embedding provider (+ similarity threshold) transparency badge. */
export function EmbedderBadge({ provider, threshold }: { provider: string | null | undefined; threshold?: number | null }) {
  if (!provider) return null;
  return (
    <span className="chip" title={`Embedding provider: ${provider}${threshold != null ? ` · similarity threshold ${threshold}` : ""}`}>
      <Icon name="layers" size={12} />{shortEmbedder(provider)}{threshold != null && <span className="mono"> · thr {threshold}</span>}
    </span>
  );
}
