// Pure helpers for the patient record (no React, no DOM). Labels describe what the record shows, never a diagnosis.
import type { ConditionStatus, TimelineEvent } from "../services/types";

export const STATUS_LABEL: Record<ConditionStatus, string> = {
  SUPPORTED: "Supported",
  PARTIALLY_SUPPORTED: "Partially supported",
  CONFLICTING: "Conflicting",
  NOT_ESTABLISHED: "Not established",
};
export const STATUS_TONE: Record<ConditionStatus, string> = {
  SUPPORTED: "green", PARTIALLY_SUPPORTED: "amber", CONFLICTING: "violet", NOT_ESTABLISHED: "red",
};
export const COVERAGE_LABEL: Record<string, string> = {
  SUPPORTED: "Supported", PARTIALLY_SUPPORTED: "Partially supported", UNSUPPORTED: "Not established",
};
export const CATEGORY_LABEL: Record<string, string> = {
  STATUS_CONFLICT: "Status conflict", MEDICATION_CONFLICT: "Medication conflict", POLICY_CONFLICT: "Policy conflict",
};

export type TimelineFilter = "all" | "documents" | "evidence" | "verified";

/** Filters the timeline without changing its order or content. */
export function filterEvents(events: TimelineEvent[], f: TimelineFilter): TimelineEvent[] {
  switch (f) {
    case "documents": return events.filter((e) => e.kind === "document");
    case "evidence": return events.filter((e) => e.kind === "evidence");
    case "verified": return events.filter((e) => e.kind === "evidence" && e.verified === true);
    default: return events;
  }
}

/** Plain-language count line for the reviewer handoff. Counts come from the record; nothing is inferred. */
export function handoffLine(o: { conditions: number; status_counts: Record<string, number>; contradictions: number; pending_reviews: unknown[]; decided_cases: number }): string {
  if (o.conditions === 0) return "No analysed conditions yet. Run a question for this patient to build findings.";
  const parts: string[] = [];
  const needs = (o.status_counts.CONFLICTING ?? 0) + (o.status_counts.NOT_ESTABLISHED ?? 0) + (o.status_counts.PARTIALLY_SUPPORTED ?? 0);
  parts.push(`${o.conditions} condition${o.conditions === 1 ? "" : "s"} in the record`);
  parts.push(`${needs} need${needs === 1 ? "s" : ""} attention`);
  if (o.contradictions) parts.push(`${o.contradictions} conflict${o.contradictions === 1 ? "" : "s"} for a reviewer to read`);
  parts.push(`${o.pending_reviews.length} case${o.pending_reviews.length === 1 ? "" : "s"} awaiting review`);
  return parts.join(" · ") + ". Nothing is approved automatically.";
}

/** Date text that states what the date is. Only document dates exist in the source data. */
export function dateNote(e: TimelineEvent): string {
  return e.date ? `Document dated ${e.date}` : "Undated document";
}
