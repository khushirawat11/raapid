// P2C presentation of structured clinical reasoning. Labels describe what the verified text shows. None says a condition is
// confirmed, and none changes what a reviewer may approve.
import type { EvidenceStrength, FindingReasoning, NextReviewAction, TemporalStatus } from "../services/types";

export const STRENGTH_LABEL: Record<EvidenceStrength, string> = {
  SUPPORTED: "Supported by verified active wording",
  PARTIAL: "Partly supported",
  CONFLICTING: "Conflicting statements",
  HISTORICAL_ONLY: "Historical or negated wording only",
  NOT_ESTABLISHED: "Not established by verified text",
};
export const STRENGTH_TONE: Record<EvidenceStrength, string> = {
  SUPPORTED: "green", PARTIAL: "amber", CONFLICTING: "violet", HISTORICAL_ONLY: "slate", NOT_ESTABLISHED: "red",
};
export const TEMPORAL_LABEL: Record<TemporalStatus, string> = {
  CURRENT_ACTIVE: "The latest dated statement is active",
  CHANGED_OVER_TIME: "The status differs across document dates",
  NOT_CURRENT: "The latest dated statement is resolved, negated or historical",
  UNCERTAIN_LATEST: "The latest dated statement is suspected or uncertain",
  NO_DATED_STATEMENT: "No dated statement carries a status",
};
export const ACTION_LABEL: Record<NextReviewAction, string> = {
  REVIEW_CONFLICT: "Review the conflict",
  RECHECK_UNVERIFIED_CITATIONS: "Recheck unverified citations",
  REVIEW_HISTORICAL_STATUS: "Confirm the current status in the source",
  READ_LIMITATION: "Read the documentation limitation",
  CHECK_SOURCE_BEFORE_DECISION: "Check the source before any decision",
};
export const REASONING_NOTE = "Evidence strength describes agreement between verified quotes and existing rule outcomes. It is not clinical certainty and not a probability. A human reviewer decides.";

/** Document dates are shown as document dates. An upload time is never displayed here. */
export function temporalLine(r: Pick<FindingReasoning, "temporal_status" | "latest_document_date">): string {
  const base = TEMPORAL_LABEL[r.temporal_status];
  return r.latest_document_date ? `${base} (latest document date ${r.latest_document_date})` : base;
}

/** A contradicting statement's excerpt is shown only when its source is known to exist. */
export function statementVisibility(source_available: boolean | null): "shown" | "deleted" | "unchecked" {
  if (source_available === false) return "deleted";
  if (source_available === true) return "shown";
  return "unchecked";
}
