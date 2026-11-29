import { describe, expect, it } from "vitest";
import { CODE_NOTE, GAP_KIND_LABEL, GAP_NOTE, LOOKUP_LABEL, REVIEW_STATUS_LABEL, VALIDATION_LABEL, findingReviewStatus, gapSourceLabel, lookupLimitationLines } from "./gaps";
import { caseCodeViews, caseGapViews } from "./caseViews";
import type { CaseResult } from "../services/types";

// Copy rule: no label may state that a condition is confirmed or that a code is validated, except in an explicit negation.
const CLAIM = /(?<!not )(?<!not clinically )(?<!never )\b(confirmed|validated)\b/i;

describe("wording never claims confirmation or validation", () => {
  const all = [...Object.values(GAP_KIND_LABEL), ...Object.values(VALIDATION_LABEL), ...Object.values(LOOKUP_LABEL), ...Object.values(REVIEW_STATUS_LABEL), GAP_NOTE, CODE_NOTE];
  it.each(all)("%s", (text) => { expect(CLAIM.test(text)).toBe(false); });
  it("the copy rule does catch an unqualified claim", () => {
    expect(CLAIM.test("Diagnosis confirmed by reviewer")).toBe(true);
    expect(CLAIM.test("Code validated")).toBe(true);
  });
  it("the reviewer-approval line states the code is not separately approved or validated", () => {
    expect(REVIEW_STATUS_LABEL.FINDING_APPROVED_BY_REVIEWER).toMatch(/not separately approved/);
    expect(REVIEW_STATUS_LABEL.FINDING_APPROVED_BY_REVIEWER).toMatch(/not clinically validated/);
  });
});

describe("review status of a finding is read-only and derived from the decision record", () => {
  const approved = [{ decision: "APPROVE", approved_finding_ids: ["F-01"] }];
  it("an approved finding shows approved; an unapproved one does not", () => {
    expect(findingReviewStatus("APPROVED_BY_REVIEWER", approved, "F-01")).toBe("FINDING_APPROVED_BY_REVIEWER");
    expect(findingReviewStatus("APPROVED_BY_REVIEWER", approved, "F-02")).toBe("NOT_APPROVED");
  });
  it("a rejected case shows rejected", () => {
    expect(findingReviewStatus("REJECTED_BY_REVIEWER", [], "F-01")).toBe("CASE_REJECTED");
  });
  it("a pending case shows not approved", () => {
    expect(findingReviewStatus("READY_FOR_REVIEW", [], "F-01")).toBe("NOT_APPROVED");
  });
});

describe("lookup limitations are described as lookup limitations", () => {
  it("names missing and excluded terms without giving a documentation instruction", () => {
    const lines = lookupLimitationLines({ validation: "EXCLUDED_BY_TERM", missing_required_terms: ["systolic"], excluded_by_terms: ["stage 3b"] });
    expect(lines).toHaveLength(2);
    expect(lines.every((l) => l.startsWith("Lookup limitation:"))).toBe(true);
    expect(lines.join(" ")).not.toMatch(/add|document|should/i);
  });
  it("no lines when the keyword check passed", () => {
    expect(lookupLimitationLines({ validation: "KEYWORD_RULES_PASSED", missing_required_terms: [], excluded_by_terms: [] })).toEqual([]);
  });
});

describe("gap source labels keep model text unverified", () => {
  it("model-reported text is never labelled as derived from verified text", () => {
    expect(gapSourceLabel({ source: "model_reported", derived_from_verified_text: false })).toMatch(/not verified/);
    expect(gapSourceLabel({ source: "rule", derived_from_verified_text: true })).toMatch(/verified text/);
  });
});

// A minimal stored case with one finding, one verified and one unverified citation, one deleted-source citation, and one code.
const sample = {
  case_id: "case_x", review_state: "READY_FOR_REVIEW", review_decisions: [],
  suggested_findings: [{ finding_id: "F-01", label: "Type 2 diabetes", coverage: "PARTIALLY_SUPPORTED", evidence_ids: ["EV-1", "EV-2"] }],
  evidence: [
    { evidence_id: "EV-1", doc_id: "DOC-001", doc_date: "2025-03-04", quote: "Type 2 diabetes, stable.", verified: true },
    { evidence_id: "EV-2", doc_id: "DOC-999", doc_date: "1900-01-01", quote: "Invented quote", verified: false },
  ],
  gaps: [{ gap_id: "GAP-01", kind: "MISSING_REQUIRED_ELEMENT", source: "rule", derived_from_verified_text: true, concept_key: "diabetic_ckd",
           concept_label: "Diabetic CKD", finding_ids: ["F-01"], message: "m", evidence_ids: ["EV-1", "EV-2"], insufficiency: "i",
           missing_elements: ["chronic_kidney_disease"], documents_examined: ["DOC-001"], examined_scope: "s", clarification: null, note: GAP_NOTE }],
  code_lookups: [{ concept_key: "diabetic_ckd", concept_label: "Diabetic CKD", tool_call_id: "tc", lookup_status: "OK", error: null, note: "n",
    candidates: [{ code: "E11.22", description: "Type 2 diabetes with diabetic CKD", concept_key: "diabetic_ckd", finding_ids: ["F-01"],
      lookup_status: "OK", match_score: 0.9, matched_terms: ["diabet"], missing_required_terms: ["chronic kidney"], excluded_by_terms: [],
      validation: "SPECIFICITY_NOT_SHOWN", why_retrieved: "w", suggested_by_model: false, listed_as_candidate: false, source_tool_call_id: "tc", note: CODE_NOTE }] }],
} as unknown as CaseResult;

describe("case adapters", () => {
  it("gap evidence is verified only", () => {
    const [g] = caseGapViews(sample, () => true);
    expect(g.evidence.map((e) => e.doc_id)).toEqual(["DOC-001"]);
  });
  it("a deleted source is flagged, not presented as available", () => {
    const [g] = caseGapViews(sample, (d) => d !== "DOC-001");
    expect(g.evidence[0].source_available).toBe(false);
  });
  it("unknown availability is reported as null, never as available", () => {
    const [g] = caseGapViews(sample, () => null);
    expect(g.evidence[0].source_available).toBeNull();
  });
  it("code views carry their finding, review status and verified excerpts", () => {
    const [c] = caseCodeViews(sample, () => true);
    expect(c.finding_ids).toEqual(["F-01"]);
    expect(c.findings[0].review_status).toBe("NOT_APPROVED");
    expect(c.findings[0].quotes.map((q) => q.doc_id)).toEqual(["DOC-001"]);
    expect(c.validation).toBe("SPECIFICITY_NOT_SHOWN");
  });
});

import { patientCaseGapViews, patientGapViews } from "./caseViews";
describe("patient-record gap adapters keep verified excerpts and deleted-source flags", () => {
  const ev = { evidence_id: "EV-1", doc_id: "DOC-142", doc_date: "2025-11-02", quote: "Diabetic kidney disease is stable.", char_start: 0, char_end: 10, source_available: false };
  it("an excerpt whose verified flag is absent is still shown (and flagged deleted), not dropped", () => {
    const [g] = patientGapViews([{ gap_id: "GAP-01", kind: "MISSING_REQUIRED_ELEMENT", source: "rule", derived_from_verified_text: true,
      concept_key: "diabetic_ckd", message: "m", insufficiency: "i", missing_elements: [], clarification: null, documents_examined: [],
      note: "n", case_id: "c", created_at: "t", seen_in_cases: 1, evidence: [ev] } as never], "Diabetic");
    expect(g.evidence).toHaveLength(1);
    expect(g.evidence[0].source_available).toBe(false);
  });
  it("an excerpt the server marks unverified is not shown", () => {
    const [g] = patientGapViews([{ gap_id: "GAP-01", kind: "MISSING_REQUIRED_ELEMENT", source: "rule", derived_from_verified_text: true,
      concept_key: "k", message: "m", insufficiency: "i", missing_elements: [], clarification: null, documents_examined: [], note: "n",
      case_id: "c", created_at: "t", seen_in_cases: 1, evidence: [{ ...ev, verified: false }] } as never], "L");
    expect(g.evidence).toHaveLength(0);
  });
  it("case-level gap rows carry the analysis they came from", () => {
    const [g] = patientCaseGapViews([{ gap_id: "GAP-01", kind: "NO_DOCUMENTATION_FOUND", source: "system", derived_from_verified_text: true,
      concept_key: "copd", concept_label: "COPD", message: "m", insufficiency: "i", missing_elements: [], clarification: null, documents_examined: [],
      note: "n", case_id: "c", created_at: "t", seen_in_cases: 1, evidence: [], query: "Is COPD documented?" } as never]);
    expect(g.context).toContain("Is COPD documented?");
  });
});
