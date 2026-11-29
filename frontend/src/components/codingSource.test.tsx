import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { CodeRecommendationPanel, type LookupInfo } from "./CodeRecommendationPanel";
import { CODING_STATUS_LABEL, LOOKUP_SOURCE_LABEL, VALIDATION_LABEL, type CodeView } from "../lib/gaps";

const code = (over: Partial<CodeView> = {}): CodeView => ({
  finding_ids: ["F-01"], code: "I50.22", description: "Chronic systolic (congestive) heart failure", validation: "OFFICIAL_RULES_MET",
  lookup_status: "OK", matched_terms: [], missing_required_terms: [], excluded_by_terms: [],
  why_retrieved: "Official rule: chronic systolic heart failure, both elements documented.", listed_as_candidate: true,
  suggested_by_model: false, findings: [], role: "primary", lookup_source: "OFFICIAL_SNAPSHOT", coding_status: "CANDIDATE_FOUND",
  terminology_release: "FY2027", ...over,
});

const official: LookupInfo = {
  concept_label: "Heart failure", lookup_status: "OK", error: null, lookup_source: "OFFICIAL_SNAPSHOT",
  coding_status: "SPECIFICITY_INSUFFICIENT", terminology: { name: "ICD-10-CM", release: "FY2027", effective_period: "2026-10-01",
    snapshot_sha256: "3c0583a38ee0e848f7dc0ac8ce88e8f001bbba8c6385ed825d44d46f6e5297c9", code_count: 74879, rules_version: "p2d-subset-1" },
  missing_elements: ["acuity"], missing_element_labels: { acuity: "acuity (acute, chronic or acute on chronic)" },
  review_reasons: [], notes: [],
};

describe("P2D source labels", () => {
  it("names every lookup source and coding status in words a reviewer can check", () => {
    expect(LOOKUP_SOURCE_LABEL.OFFICIAL_SNAPSHOT).toContain("Official ICD-10-CM FY2027");
    expect(LOOKUP_SOURCE_LABEL.CURATED_FALLBACK).toContain("not official");
    expect(LOOKUP_SOURCE_LABEL.UNAVAILABLE).toContain("No lookup result");
    expect(Object.keys(CODING_STATUS_LABEL)).toHaveLength(7);
    expect(VALIDATION_LABEL.OFFICIAL_RULES_MET).toContain("Official subset rule");
  });
});

describe("CodeRecommendationPanel with official results", () => {
  it("labels an official candidate as an official rule, not a keyword check", () => {
    const html = renderToStaticMarkup(<CodeRecommendationPanel items={[code()]} lookups={[official]} />);
    expect(html).toContain("Official ICD-10-CM FY2027 snapshot");
    expect(html).toContain("Official rule");
    expect(html).not.toMatch(/<span class="cr-k">Keyword check<\/span>/);
    expect(html).toContain("ICD-10-CM FY2027");
    expect(html).toContain("rules p2d-subset-1");
    expect(html).toContain("checksum 3c0583a38ee0");
  });

  it("shows the missing element in words and the specificity status", () => {
    const html = renderToStaticMarkup(<CodeRecommendationPanel items={[]} lookups={[official]} />);
    expect(html).toContain("Not documented: acuity (acute, chronic or acute on chronic).");
    expect(html).toContain("Specificity insufficient");
  });

  it("shows a human-review result with its reason even when no code is suggested", () => {
    const review: LookupInfo = { ...official, coding_status: "HUMAN_REVIEW_REQUIRED", missing_elements: [],
      review_reasons: ["Hypertension is documented in this case. A coder must decide."] };
    const html = renderToStaticMarkup(<CodeRecommendationPanel items={[]} lookups={[review]} />);
    expect(html).toContain("Human review required: no code suggested");
    expect(html).toContain("Hypertension is documented in this case.");
  });

  it("marks a curated fallback as not official, including on each candidate", () => {
    const fb: CodeView = code({ code: "J44.9", description: "COPD, unspecified", validation: "KEYWORD_RULES_PASSED", role: null,
      lookup_source: "CURATED_FALLBACK", coding_status: null });
    const html = renderToStaticMarkup(<CodeRecommendationPanel items={[fb]} lookups={[{ concept_label: "COPD", lookup_status: "OK",
      error: null, lookup_source: "CURATED_FALLBACK", coding_status: "LOOKUP_UNAVAILABLE", review_reasons: [], notes: [] }]} />);
    expect(html).toContain("Curated fallback table (not official)");
    expect(html).toContain("Keyword check");
    expect(html).toContain("Official snapshot unavailable");
    expect(html).not.toContain("Official ICD-10-CM FY2027 snapshot");
  });

  it("shows a not-supported family code as visible with its reason and never as a listed candidate", () => {
    const rej = code({ code: "I50.20", description: "Unspecified systolic (congestive) heart failure", listed_as_candidate: false,
      validation: "OFFICIAL_SPECIFICITY_INSUFFICIENT", role: "not_supported", why_retrieved: "Not supported by the documentation: The acuity of heart failure is not documented." });
    const html = renderToStaticMarkup(<CodeRecommendationPanel items={[rej]} lookups={[official]} />);
    expect(html).toContain("Not supported by the documentation");
    expect(html).toContain("Not listed as a candidate code");
    expect(html).not.toContain("Listed as a candidate code");
  });

  it("keeps the unavailable lookup notice for failed tool calls", () => {
    const html = renderToStaticMarkup(<CodeRecommendationPanel items={[]} lookups={[{ concept_label: "Heart failure", lookup_status: "ERROR", error: "x" }]} />);
    expect(html).toContain("Lookup failed");
    expect(html).toContain("does not mean no code applies");
  });
});
