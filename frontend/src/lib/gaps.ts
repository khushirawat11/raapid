// P1 presentation helpers for documentation gaps and code-lookup candidates. Pure functions; no clinical logic lives here.
// Every label is a description of what the record or the lookup shows. None says a condition is confirmed or a code is validated.
import type { CodeValidation, GapKind, ToolStatus } from "../services/types";
import type { CodingStatus, LookupSource } from "../services/types";

export const GAP_NOTE = "A documentation gap is not evidence that the condition exists or does not exist. It only records what the verified text does not show. Gaps never change review status or approval.";
export const CODE_NOTE = "A lookup result is not a coding decision and is not clinically validated. Keyword checks are not clinical validation. A reviewer approving a finding does not validate the codes suggested for it.";

export const GAP_KIND_LABEL: Record<GapKind, string> = {
  MISSING_REQUIRED_ELEMENT: "Required element not in verified quotes",
  NO_ACTIVE_STATEMENT: "No verified statement of the condition as active",
  PROBLEM_LIST_ONLY: "Problem-list text only",
  NEGATED_OR_RESOLVED_ONLY: "Only negated or resolved wording",
  NO_VERIFIED_CITATION: "No cited quote could be verified",
  NO_DOCUMENTATION_FOUND: "No documentation found in the documents examined",
  LOOKUP_NOT_COMPLETED: "Code lookup did not complete",
  MODEL_REPORTED: "Reported by the model (not verified)",
};

export const VALIDATION_LABEL: Record<CodeValidation, string> = {
  KEYWORD_RULES_PASSED: "Keyword rules passed",
  SPECIFICITY_NOT_SHOWN: "Lookup limitation: a required term is not in the cited text",
  EXCLUDED_BY_TERM: "Lookup limitation: an exclusion term is in the cited text",
  OFFICIAL_RULES_MET: "Official subset rule met by the verified wording",
  OFFICIAL_SPECIFICITY_INSUFFICIENT: "Official rule: a more specific code needs documentation that is not present",
};

/** P2D: where a lookup came from, in words a reviewer can check. */
export const LOOKUP_SOURCE_LABEL: Record<LookupSource, string> = {
  OFFICIAL_SNAPSHOT: "Official ICD-10-CM FY2027 snapshot",
  CURATED_FALLBACK: "Curated fallback table (not official)",
  UNAVAILABLE: "No lookup result available",
};

export const CODING_STATUS_LABEL: Record<CodingStatus, string> = {
  CANDIDATE_FOUND: "Candidate found: the most specific code the documentation supports",
  SPECIFICITY_INSUFFICIENT: "Specificity insufficient: a more specific code needs documentation that is not present",
  NO_MATCHING_CANDIDATE: "No matching candidate in this subset",
  HUMAN_REVIEW_REQUIRED: "Human review required: no code suggested",
  DOCUMENTATION_GAP: "Documentation gap: no verified wording",
  LOOKUP_UNAVAILABLE: "Official snapshot unavailable",
  OUTSIDE_OFFICIAL_SUBSET: "Outside the official subset: curated table only",
};

export const TERMINOLOGY_NOTE = "Official results apply documented subset rules to verified wording. Curated fallback results come from a small synthetic table and are not official. A code shown here is never validated, assigned or approved by the system.";

export const LOOKUP_LABEL: Record<ToolStatus, string> = {
  OK: "Lookup completed",
  ERROR: "Lookup failed",
  TIMEOUT: "Lookup timed out",
};

export const REVIEW_STATUS_LABEL: Record<string, string> = {
  NOT_APPROVED: "Finding not approved by a reviewer",
  FINDING_APPROVED_BY_REVIEWER: "Finding approved by a reviewer. The code itself is not separately approved and is not clinically validated.",
  CASE_REJECTED: "Case rejected by a reviewer",
};

export const SOURCE_LABEL: Record<string, string> = {
  rule: "Derived from verified text",
  system: "System outcome",
  model_reported: "Reported by the model, not verified",
};

/** Review status of a finding, derived from the decision record. Read-only: nothing here changes approval. */
export function findingReviewStatus(caseState: string, decisions: { decision: string; approved_finding_ids: string[] }[], findingId: string): string {
  if (caseState === "REJECTED_BY_REVIEWER") return "CASE_REJECTED";
  if (decisions.some((d) => d.decision === "APPROVE" && d.approved_finding_ids.includes(findingId))) return "FINDING_APPROVED_BY_REVIEWER";
  return "NOT_APPROVED";
}

/** Plain-language lines for the terms the lookup could not match. These describe a lookup limitation, not a documentation instruction. */
export function lookupLimitationLines(c: { validation: CodeValidation; missing_required_terms: string[]; excluded_by_terms: string[] }): string[] {
  const lines: string[] = [];
  for (const t of c.missing_required_terms) lines.push(`Lookup limitation: no term for "${t}" appears in the cited text, so the keyword check did not pass.`);
  for (const t of c.excluded_by_terms) lines.push(`Lookup limitation: the exclusion term "${t}" appears in the cited text.`);
  return lines;
}

export function gapSourceLabel(g: { source: string; derived_from_verified_text: boolean }): string {
  if (!g.derived_from_verified_text) return SOURCE_LABEL.model_reported;
  return SOURCE_LABEL[g.source] ?? SOURCE_LABEL.system;
}

/** View-model shared by the case view and the patient record. */
export interface QuoteView { quote: string; doc_id: string; doc_date: string; source_available: boolean | null }
export interface GapView {
  gap_id: string; kind: GapKind; source: string; derived_from_verified_text: boolean; concept_label: string | null;
  finding_ids: string[]; message: string; insufficiency: string; missing_elements: string[]; documents_examined: string[];
  clarification: string | null; evidence: QuoteView[]; seen_in_cases?: number; note: string; context?: string;
}
export interface CodeFindingView { finding_id: string; label: string; coverage: string; review_status: string; quotes: QuoteView[] }
export interface CodeView {
  finding_ids: string[]; code: string; description: string; validation: CodeValidation; lookup_status: ToolStatus; matched_terms: string[];
  missing_required_terms: string[]; excluded_by_terms: string[]; why_retrieved: string; listed_as_candidate: boolean;
  suggested_by_model: boolean; findings: CodeFindingView[];
  role?: string | null; lookup_source?: LookupSource | null; coding_status?: CodingStatus | null; terminology_release?: string | null;
}
