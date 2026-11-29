import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { CodeRecommendationPanel, groupByFinding } from "./CodeRecommendationPanel";
import { GapPanel } from "./GapPanel";
import type { CodeFindingView, CodeView, GapView, QuoteView } from "../lib/gaps";

const quote = (over: Partial<QuoteView> = {}): QuoteView => ({ quote: "Stage 3b CKD, stable.", doc_id: "DOC-001", doc_date: "2025-03-04", source_available: true, ...over });
const finding = (over: Partial<CodeFindingView> = {}): CodeFindingView => ({
  finding_id: "F-01", label: "Diabetic CKD", coverage: "SUPPORTED", review_status: "FINDING_APPROVED_BY_REVIEWER", quotes: [quote()], ...over,
});
const code = (over: Partial<CodeView> = {}): CodeView => ({
  finding_ids: ["F-01"], code: "N18.30", description: "Chronic kidney disease, stage 3 unspecified", validation: "EXCLUDED_BY_TERM",
  lookup_status: "OK", matched_terms: ["ckd"], missing_required_terms: [], excluded_by_terms: ["stage 3b"],
  why_retrieved: "matched 2 of 2 required term group(s)", listed_as_candidate: false, suggested_by_model: false,
  findings: [finding()], ...over,
});
const gap = (over: Partial<GapView> = {}): GapView => ({
  gap_id: "GAP-01", kind: "MISSING_REQUIRED_ELEMENT", source: "rule", derived_from_verified_text: true, concept_label: "Heart failure",
  finding_ids: ["F-01"], message: "The verified quotes do not show: chronic_kidney_disease.", insufficiency: "Each element must appear.",
  missing_elements: ["chronic_kidney_disease"], documents_examined: ["DOC-001"], clarification: "No verified quote contains it.",
  evidence: [quote({ quote: "Type 2 diabetes.", source_available: true })], note: "n", ...over,
});
const count = (html: string, needle: string) => html.split(needle).length - 1;

describe("CodeRecommendationPanel: grouped under the finding", () => {
  it("shows each supporting excerpt once per finding, not once per candidate", () => {
    const items = [code({ code: "N18.32", listed_as_candidate: true, validation: "KEYWORD_RULES_PASSED", excluded_by_terms: [] }),
                   code({ code: "E11.22", listed_as_candidate: true, validation: "KEYWORD_RULES_PASSED", excluded_by_terms: [] }),
                   code()];
    const html = renderToStaticMarkup(<CodeRecommendationPanel items={items} />);
    expect(count(html, "Stage 3b CKD, stable.")).toBe(1);
    expect(count(html, "Diabetic CKD")).toBe(1);
    expect(count(html, "Supporting evidence for this finding")).toBe(1);
  });
  it("keeps each code under the finding it relates to", () => {
    const f2 = finding({ finding_id: "F-02", label: "Hypertension", quotes: [quote({ quote: "Hypertension, stable.", doc_id: "DOC-002" })] });
    const items = [code({ code: "I10", findings: [f2], finding_ids: ["F-02"] }), code({ code: "N18.30", findings: [finding()], finding_ids: ["F-01"] })];
    const groups = groupByFinding(items);
    expect(groups.map((g) => g.finding?.finding_id).sort()).toEqual(["F-01", "F-02"]);
    expect(groups.find((g) => g.finding?.finding_id === "F-02")!.candidates.map((c) => c.code)).toEqual(["I10"]);
    const html = renderToStaticMarkup(<CodeRecommendationPanel items={items} />);
    expect(html.indexOf("Hypertension")).toBeLessThan(html.indexOf("I10"));
    expect(html.indexOf("Diabetic CKD")).toBeLessThan(html.indexOf("N18.30"));
  });
  it("shows lookup, keyword check and review as separate statuses for each candidate", () => {
    const html = renderToStaticMarkup(<CodeRecommendationPanel items={[code()]} />);
    expect(html).toContain("Lookup completed");
    expect(html).toContain("Keyword check");
    expect(html).toContain("Lookup limitation: an exclusion term is in the cited text");
    expect(html).toContain("Finding approved by a reviewer. The code itself is not separately approved");
  });
  it("keeps rejected candidates visible with a plain reason", () => {
    const html = renderToStaticMarkup(<CodeRecommendationPanel items={[code()]} />);
    expect(html).toContain("Lookup candidate, not listed");
    expect(html).toContain("Not listed as a candidate code");
  });
  it("explains the top-two rule for a supported candidate that was not listed", () => {
    const html = renderToStaticMarkup(<CodeRecommendationPanel items={[code({ validation: "KEYWORD_RULES_PASSED", excluded_by_terms: [] })]} />);
    expect(html).toContain("Not listed: only the top two supported lookup candidates per finding are listed");
  });
  it("a candidate with no finding is placed in its own group", () => {
    const html = renderToStaticMarkup(<CodeRecommendationPanel items={[code({ findings: [], finding_ids: [] })]} />);
    expect(html).toContain("No related finding in this analysis");
  });
  it("a deleted source is shown as not valid evidence and its text is not displayed", () => {
    const html = renderToStaticMarkup(<CodeRecommendationPanel items={[code({ findings: [finding({ quotes: [quote({ quote: "SECRET TEXT", source_available: false })] })] })]} />);
    expect(html).toContain("was deleted. This excerpt is not valid evidence and is hidden.");
    expect(html).not.toContain("SECRET TEXT");
  });
  it("an excerpt whose source status is unknown is hidden, never presented as valid", () => {
    const html = renderToStaticMarkup(<CodeRecommendationPanel items={[code({ findings: [finding({ quotes: [quote({ quote: "UNCHECKED TEXT", source_available: null })] })] })]} />);
    expect(html).toContain("has not been checked, so the excerpt is hidden");
    expect(html).not.toContain("UNCHECKED TEXT");
  });
  it("a failed lookup is reported without implying that no code applies", () => {
    const html = renderToStaticMarkup(<CodeRecommendationPanel items={[]} lookups={[{ concept_label: "Heart failure", lookup_status: "ERROR", error: "x" }]} />);
    expect(html).toContain("Lookup failed");
    expect(html).toContain("This does not mean no code applies");
  });
  it("renders nothing when there is nothing to show", () => {
    expect(renderToStaticMarkup(<CodeRecommendationPanel items={[]} />)).toBe("");
  });
});

describe("GapPanel", () => {
  it("states that a gap is not evidence that the condition exists or does not exist", () => {
    expect(renderToStaticMarkup(<GapPanel gaps={[gap()]} />)).toContain("not evidence that the condition exists or does not exist");
  });
  it("keeps model-reported text in its own unverified section", () => {
    const html = renderToStaticMarkup(<GapPanel gaps={[gap(), gap({ gap_id: "GAP-02", kind: "MODEL_REPORTED", source: "model_reported",
      derived_from_verified_text: false, message: "Heart failure absent per model." })]} />);
    expect(html).toContain("Reported by the model (not verified)");
    expect(html.indexOf("Heart failure absent per model.")).toBeGreaterThan(html.indexOf("Reported by the model (not verified)"));
  });
  it("a gap whose evidence was deleted shows the warning and hides the excerpt", () => {
    const html = renderToStaticMarkup(<GapPanel gaps={[gap({ evidence: [quote({ quote: "GONE TEXT", source_available: false })] })]} />);
    expect(html).toContain("was deleted. This excerpt is not valid evidence and is hidden.");
    expect(html).not.toContain("GONE TEXT");
  });
  it("a gap whose evidence availability is unknown hides the excerpt", () => {
    const html = renderToStaticMarkup(<GapPanel gaps={[gap({ evidence: [quote({ quote: "UNKNOWN TEXT", source_available: null })] })]} />);
    expect(html).not.toContain("UNKNOWN TEXT");
  });
  it("shows what was examined and what is insufficient, with no coding language", () => {
    const html = renderToStaticMarkup(<GapPanel gaps={[gap()]} />);
    expect(html).toContain("Why it is insufficient");
    expect(html).toContain("DOC-001 (retrieved context)");
    expect(html).not.toMatch(/\bICD\b|\bcode\b/i);
  });
  it("shows the analysis a case-level gap came from", () => {
    expect(renderToStaticMarkup(<GapPanel gaps={[gap({ context: "From analysis “Is COPD documented?”" })]} />)).toContain("From analysis");
  });
  it("renders nothing without gaps", () => {
    expect(renderToStaticMarkup(<GapPanel gaps={[]} />)).toBe("");
  });
});
