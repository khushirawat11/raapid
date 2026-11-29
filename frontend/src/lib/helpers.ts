// Small pure helpers (no React / DOM) so they can be unit-tested in a node environment.

/** Ratio (0..1) as a percentage string; null/undefined/NaN is "n/a", never 0. */
export function fmtRatio(v: number | null | undefined, digits = 0): string {
  return v === null || v === undefined || Number.isNaN(v) ? "n/a" : (v * 100).toFixed(digits) + "%";
}

/** "fastembed:sentence-transformers/all-MiniLM-L6-v2" -> "neural · all-MiniLM-L6-v2"; hashing -> "lexical · …". */
export function shortEmbedder(name: string | null | undefined): string {
  if (!name) return "n/a";
  const model = name.split(":").pop()!.split("/").pop()!;
  if (/hash|lexical|tfidf/i.test(name)) return "lexical · " + model;
  if (/fastembed|sentence|minilm|neural/i.test(name)) return "neural · " + model;
  return model;
}

/**
 * Notice for a case whose cited source document was deleted after analysis. Null when every cited source is
 * still indexed. It describes the record; it never changes a recorded decision or the approval rules.
 * The wording depends on the review state so a reviewer sees what the existing decision means now.
 */
export function sourceNotice(status: string | null | undefined, missingDocIds: string[] | null | undefined, reviewState?: string | null): string | null {
  if (status !== "SOURCE_UNAVAILABLE") return null;
  const ids = (missingDocIds ?? []).filter(Boolean);
  const subject = ids.length === 0 ? "A cited source document"
    : ids.length === 1 ? `A cited source document (${ids[0]})`
    : `Cited source documents (${ids.join(", ")})`;
  const verb = ids.length > 1 ? "were" : "was";
  const base = `${subject} ${verb} deleted after this case was analysed, so this case is not currently backed by available evidence for those citations.`;
  if (reviewState === "APPROVED_BY_REVIEWER")
    return `${base} This case was approved before the source was removed. The approval and its audit record are kept as they were recorded; they were not re-checked against the current index, and the case is not reopened.`;
  if (reviewState === "REJECTED_BY_REVIEWER")
    return `${base} This case was rejected by a reviewer. The rejection is kept as recorded.`;
  return `${base} New approvals that cite these documents are blocked; run a fresh analysis on the current index before approving.`;
}

/** Display-only: a missing-information line from an official coding rule (backend coding_documentation_notes). */
export const isCodingGap = (text: string): boolean => text.startsWith("Coding detail not documented");

/** Shown beside the "Ready for review" state. That state asks for a human decision; it is never an approval. */
export const READY_STATUS_NOTE = "Awaiting a human reviewer. Nothing has been approved.";
export function reviewStatusNote(state: string | null | undefined): string | null {
  return state === "READY_FOR_REVIEW" ? READY_STATUS_NOTE : null;
}

/** Shown next to the Approve button. Approval records a reviewer decision for findings only, never a code. */
export const APPROVAL_CONFIRMATION = "Approval needs your confirmation. Approving records your decision for the selected findings only; codes are never approved by this action.";

export interface TimelinePoint { pos: number; lane: number; }
const MIN_GAP = 0.2; // minimum fractional distance before a label is moved to another lane

/**
 * Positions ISO dates along a 0..1 axis proportionally to time. A single date, or all-equal dates,
 * sit at 0.5. Equal/close dates are assigned different lanes so their labels do not overlap.
 * Output order matches input order.
 */
export function timelineLayout(dates: string[]): TimelinePoint[] {
  const t = dates.map((d) => Date.parse(d));
  const valid = t.filter((x) => !Number.isNaN(x));
  const min = valid.length ? Math.min(...valid) : 0, max = valid.length ? Math.max(...valid) : 0;
  const pos = t.map((x) => (Number.isNaN(x) || max === min ? 0.5 : (x - min) / (max - min)));
  const order = pos.map((_, i) => i).sort((a, b) => pos[a] - pos[b] || a - b);
  const lastInLane: number[] = [];
  const lane = new Array<number>(pos.length).fill(0);
  for (const i of order) {
    let l = 0;
    while (lastInLane[l] !== undefined && pos[i] - lastInLane[l] < MIN_GAP) l++;
    lane[i] = l; lastInLane[l] = pos[i];
  }
  return pos.map((p, i) => ({ pos: p, lane: lane[i] }));
}

export const ABSTENTION_TITLES: Record<string, string> = {
  EMPTY_RETRIEVAL: "Nothing relevant in the corpus",
  NO_SUPPORTED_CONCEPT: "No clinical concept could be supported",
  PATIENT_NOT_SPECIFIED: "Patient not specified",
  NO_EVIDENCE_FOR_REQUESTED_CONDITION: "No evidence for the requested condition",
  EVIDENCE_NEGATES_CONDITION: "Evidence negates the condition",
  ALL_FINDINGS_UNSUPPORTED: "Every candidate finding was unsupported",
  MODEL_ABSTAINED: "The model abstained",
  PIPELINE_FAILURE: "Pipeline failure",
};
export function abstentionTitle(code: string): string {
  return ABSTENTION_TITLES[code] ?? code.replace(/_/g, " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase());
}

export const RATE_LIMIT_MESSAGE = "Too many requests — wait a minute and try again.";
export function isRateLimited(e: { code?: string; status?: number } | null | undefined): boolean {
  return !!e && (e.code === "RATE_LIMITED" || e.status === 429);
}

export const usd = (v: number | null | undefined) => (v === null || v === undefined ? "n/a" : "$" + (v < 0.01 ? v.toFixed(4) : v.toFixed(2)));

/** Review progress from the two real counts: pending queue size and cases with a final reviewer decision.
 *  Returns null while the pending count is unknown, so the UI never shows a made-up 0 of 0. */
export function reviewProgress(pending: number | null, decided: number): { pending: number; decided: number; total: number; pct: number } | null {
  if (pending === null) return null;
  const total = pending + decided;
  return { pending, decided, total, pct: total === 0 ? 0 : Math.round((decided / total) * 100) };
}

export type CaseOutcome = "pass" | "partial" | "fail";
/** Outcome of one evaluation case from its real checks: passed; partial when some checks passed but the case failed; otherwise failed. */
export function caseOutcome(c: { passed: boolean; checks: { passed: boolean }[] }): CaseOutcome {
  if (c.passed) return "pass";
  return c.checks.some((k) => k.passed) ? "partial" : "fail";
}
