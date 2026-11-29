// Adapters from stored results to the view models used by the panels. No clinical logic: they select and label what is stored.
import type { CaseResult, DocumentationGap, CodeCandidate, PatientCode, PatientGap, PatientEvidenceRef } from "../services/types";
import { findingReviewStatus, type CodeView, type GapView, type QuoteView } from "./gaps";
import type { CodingStatus, LookupSource } from "../services/types";

type Avail = (docId: string) => boolean | null;

/** Verified evidence only. An unverifiable citation is never shown as evidence. */
function verifiedQuotes(r: CaseResult, ids: string[], avail: Avail): QuoteView[] {
  return r.evidence.filter((e) => e.verified && ids.includes(e.evidence_id))
    .map((e) => ({ quote: e.quote, doc_id: e.doc_id, doc_date: e.doc_date,
      // The server annotates every citation on read; the document list is only a fallback for older responses.
      source_available: typeof e.source_available === "boolean" ? e.source_available : avail(e.doc_id) }));
}

export function caseGapViews(r: CaseResult, avail: Avail): GapView[] {
  return (r.gaps ?? []).map((g: DocumentationGap) => ({
    gap_id: g.gap_id, kind: g.kind, source: g.source, derived_from_verified_text: g.derived_from_verified_text,
    concept_label: g.concept_label, finding_ids: g.finding_ids, message: g.message, insufficiency: g.insufficiency,
    missing_elements: g.missing_elements, documents_examined: g.documents_examined, clarification: g.clarification,
    evidence: verifiedQuotes(r, g.evidence_ids, avail), note: g.note,
  }));
}

export function caseCodeViews(r: CaseResult, avail: Avail): CodeView[] {
  const out: CodeView[] = [];
  for (const lk of r.code_lookups ?? []) {
    for (const c of lk.candidates as CodeCandidate[]) {
      out.push({
        finding_ids: c.finding_ids, code: c.code, description: c.description, validation: c.validation, lookup_status: c.lookup_status,
        matched_terms: c.matched_terms, missing_required_terms: c.missing_required_terms, excluded_by_terms: c.excluded_by_terms,
        why_retrieved: c.why_retrieved, listed_as_candidate: c.listed_as_candidate, suggested_by_model: c.suggested_by_model,
        role: c.role ?? null, lookup_source: (c.lookup_source as LookupSource | null) ?? null,
        coding_status: (c.coding_status as CodingStatus | null) ?? null, terminology_release: c.terminology_release ?? null,
        findings: c.finding_ids.map((fid) => {
          const f = r.suggested_findings.find((x) => x.finding_id === fid);
          return f ? {
            finding_id: f.finding_id, label: f.label, coverage: f.coverage,
            review_status: findingReviewStatus(r.review_state, r.review_decisions, fid),
            quotes: verifiedQuotes(r, f.evidence_ids, avail),
          } : null;
        }).filter((x): x is NonNullable<typeof x> => x !== null),
      });
    }
  }
  return out;
}

export function caseLookupErrors(r: CaseResult) {
  return (r.code_lookups ?? []).map((l) => ({
    concept_label: l.concept_label, lookup_status: l.lookup_status, error: l.error,
    lookup_source: l.lookup_source ?? null, coding_status: l.coding_status ?? null, terminology: l.terminology ?? null,
    missing_elements: l.missing_elements ?? [], missing_element_labels: l.missing_element_labels ?? {},
    review_reasons: l.review_reasons ?? [], notes: l.notes ?? [],
  }));
}

// ---- patient record (already resolved by the server; deleted sources are flagged there)
/** Only excerpts the server marks verified (or omits the flag on a verified-by-construction list) are shown. Deleted sources are flagged, not hidden. */
const patientQuotes = (ev: PatientEvidenceRef[]): QuoteView[] =>
  ev.filter((e) => e.verified !== false).map((e) => ({ quote: e.quote, doc_id: e.doc_id, doc_date: e.doc_date, source_available: e.source_available }));

export function patientGapViews(gaps: PatientGap[], conceptLabel: string): GapView[] {
  return gaps.map((g) => ({
    gap_id: g.gap_id, kind: g.kind as GapView["kind"], source: g.source, derived_from_verified_text: g.derived_from_verified_text,
    concept_label: conceptLabel, finding_ids: [], message: g.message, insufficiency: g.insufficiency,
    missing_elements: g.missing_elements, documents_examined: g.documents_examined, clarification: g.clarification,
    evidence: patientQuotes(g.evidence), seen_in_cases: g.seen_in_cases, note: g.note,
  }));
}

export function patientCodeViews(codes: PatientCode[]): CodeView[] {
  return codes.map((c) => ({
    finding_ids: c.findings.map((f) => f.finding_id), code: c.code, description: c.description, validation: c.validation,
    lookup_status: c.lookup_status, matched_terms: c.matched_terms, missing_required_terms: c.missing_required_terms,
    excluded_by_terms: c.excluded_by_terms, why_retrieved: c.why_retrieved, listed_as_candidate: c.listed_as_candidate,
    suggested_by_model: c.suggested_by_model,
    findings: c.findings.map((f) => ({ finding_id: f.finding_id, label: f.label, coverage: f.coverage, review_status: f.review_status, quotes: patientQuotes(f.evidence) })),
  }));
}

/** Case-level gaps: not tied to a documented condition, so shown on their own with the analysis they came from. */
export function patientCaseGapViews(rows: (PatientGap & { concept_label: string | null; query: string })[]): GapView[] {
  return rows.map((g) => ({
    gap_id: g.gap_id, kind: g.kind as GapView["kind"], source: g.source, derived_from_verified_text: g.derived_from_verified_text,
    concept_label: g.concept_label, finding_ids: [], message: g.message, insufficiency: g.insufficiency,
    missing_elements: g.missing_elements, documents_examined: g.documents_examined, clarification: g.clarification,
    evidence: patientQuotes(g.evidence), seen_in_cases: g.seen_in_cases, note: g.note,
    context: `From analysis “${g.query}”`,
  }));
}
