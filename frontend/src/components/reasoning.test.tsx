import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { ReasoningPanel } from "./ReasoningPanel";
import type { FindingReasoning } from "../services/types";

const base = (over: Partial<FindingReasoning> = {}): FindingReasoning => ({
  finding_id: "F-01", concept_key: "heart_failure", concept_label: "Heart failure", evidence_strength: "CONFLICTING",
  evidence_strength_basis: "Statements about this concept disagree in the record.", temporal_status: "CHANGED_OVER_TIME",
  latest_document_date: "2025-09-10", latest_status: "RESOLVED", supporting_evidence_ids: ["EV-1"], historical_evidence_ids: [],
  uncertain_evidence_ids: [], contradicting_statements: [{ flag_id: "CF-01", doc_id: "DOC-004", doc_date: "2025-09-10",
    quote: "Heart failure: resolved.", char_start: 207, char_end: 297, status: "RESOLVED", source_available: true }],
  unverified_citation_notes: [], documentation_limitations: [], related_gap_ids: [], uncertainty_notes: ["Statements disagree."],
  needs_human_attention: true, attention_reasons: ["Evidence strength: conflicting statements."],
  next_review_action: "REVIEW_CONFLICT", next_review_text: "Read both conflicting statements against the source record before any decision.",
  note: "n", ...over,
});
const yes = () => true;

describe("ReasoningPanel", () => {
  it("shows the strength, the temporal line with its document date, and the next action", () => {
    const html = renderToStaticMarkup(<ReasoningPanel r={base()} available={yes} />);
    expect(html).toContain("Conflicting statements");
    expect(html).toContain("latest document date 2025-09-10");
    expect(html).toContain("Review the conflict");
  });
  it("a statement whose source was deleted is not shown as valid text", () => {
    const html = renderToStaticMarkup(<ReasoningPanel r={base({ contradicting_statements: [{ flag_id: "CF-01", doc_id: "DOC-004", doc_date: "2025-09-10",
      quote: "SECRET STATEMENT", char_start: 0, char_end: 16, status: "RESOLVED", source_available: false }] })} available={yes} />);
    expect(html).toContain("Source document DOC-004 was deleted");
    expect(html).not.toContain("SECRET STATEMENT");
  });
  it("a statement whose availability is unknown is hidden until checked", () => {
    const html = renderToStaticMarkup(<ReasoningPanel r={base({ contradicting_statements: [{ flag_id: "CF-01", doc_id: "DOC-004", doc_date: "2025-09-10",
      quote: "UNCHECKED STATEMENT", char_start: 0, char_end: 19, status: "RESOLVED", source_available: null }] })} available={() => null} />);
    expect(html).toContain("has not been checked");
    expect(html).not.toContain("UNCHECKED STATEMENT");
  });
  it("compact mode omits the detail but keeps the strength and next action", () => {
    const html = renderToStaticMarkup(<ReasoningPanel r={base()} available={yes} compact />);
    expect(html).toContain("Review the conflict");
    expect(html).not.toContain("Contradicting statements");
  });
  it("never claims a diagnosis is confirmed", () => {
    const html = renderToStaticMarkup(<ReasoningPanel r={base()} available={yes} />);
    expect(/(?<!not )(?<!not a )\bconfirmed\b/i.test(html.replace(/<[^>]+>/g, " "))).toBe(false);
  });
});
