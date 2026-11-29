"""Stage 9a (P2C): structured clinical reasoning for each suggested finding. Deterministic. No model call.

Each finding gets a fixed set of fields instead of a free-text model answer:
  * evidence strength: decided only from the existing decision fields (coverage, conflict flags, verification). It never
    reads the presentation status, so it cannot change what the system suggests or what a reviewer may approve.
  * temporal status: from document dates and the presentation status (clinical_status), labelled as document dates.
  * supporting, historical, uncertain and contradicting statements, each with its exact source span.
  * unverified model citations, documentation limitations and related gaps, shown separately.
  * one fixed next-review action. Nothing here approves, rejects or confirms anything.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence

from ..schemas.models import (AssertionStatus as A, ClinicalStatus, ContradictionFlag, ContradictingStatement, Coverage,
                              DocumentationGap, EvidenceItem, EvidenceStrength, Finding, FindingReasoning, NextReviewAction,
                              TemporalStatus)

_ACTIVE = {ClinicalStatus.ACTIVE}
_PAST = {ClinicalStatus.RESOLVED, ClinicalStatus.HISTORICAL, ClinicalStatus.NEGATED}
_UNCERTAIN = {ClinicalStatus.SUSPECTED, ClinicalStatus.UNCERTAIN}
_ASSERTION_TO_CLINICAL = {A.ACTIVE: ClinicalStatus.ACTIVE, A.RESOLVED: ClinicalStatus.RESOLVED, A.NEGATED: ClinicalStatus.NEGATED,
                          A.DISCONTINUED: ClinicalStatus.HISTORICAL, A.UNCERTAIN: ClinicalStatus.UNCERTAIN,
                          A.MENTIONED: ClinicalStatus.UNSPECIFIED}
_NEG_ONLY = {A.NEGATED, A.RESOLVED, A.DISCONTINUED}

ACTIONS = {
    NextReviewAction.REVIEW_CONFLICT: "Read both conflicting statements against the source record before any decision. The system does not resolve conflicts.",
    NextReviewAction.RECHECK_UNVERIFIED_CITATIONS: "Some model citations failed verification and were not used as evidence. Read the source record directly for this finding.",
    NextReviewAction.REVIEW_HISTORICAL_STATUS: "The verified wording describes a past, resolved or negated status. Confirm the current status in the source record before any decision.",
    NextReviewAction.READ_LIMITATION: "A documentation limitation is recorded for this finding. Read the cited passages and the limitation before any decision.",
    NextReviewAction.CHECK_SOURCE_BEFORE_DECISION: "Read the cited passages against the source record before any decision. This is not a confirmed diagnosis.",
}


def _strength(f: Finding, verified: List[EvidenceItem], flags: Sequence[ContradictionFlag]):
    if f.conflict_flag_ids or flags:
        return EvidenceStrength.CONFLICTING, "Statements about this concept disagree in the record."
    if f.coverage == Coverage.UNSUPPORTED:
        if verified and {e.assertion for e in verified} <= _NEG_ONLY:
            return EvidenceStrength.HISTORICAL_ONLY, "Verified wording is negated, resolved or discontinued only."
        return EvidenceStrength.NOT_ESTABLISHED, "No verified support for this finding."
    if f.coverage == Coverage.PARTIALLY_SUPPORTED:
        return EvidenceStrength.PARTIAL, "Verified support does not cover every required element or does not state the condition as active."
    return EvidenceStrength.SUPPORTED, "Verified active wording covers the required elements, with no conflicting statement."


def _temporal(dated: List[tuple]):
    """dated: (doc_date, char_start, ClinicalStatus) for verified evidence and contradicting statements."""
    if not dated:
        return TemporalStatus.NO_DATED_STATEMENT, None, None
    dated = sorted(dated, key=lambda x: (x[0], x[1]))
    statuses = {s for _, _, s in dated}
    latest_date, _, latest = dated[-1]
    if statuses & _ACTIVE and statuses & _PAST:
        return TemporalStatus.CHANGED_OVER_TIME, latest_date, latest.value
    if latest in _ACTIVE:
        return TemporalStatus.CURRENT_ACTIVE, latest_date, latest.value
    if latest in _UNCERTAIN:
        return TemporalStatus.UNCERTAIN_LATEST, latest_date, latest.value
    if latest in _PAST:
        return TemporalStatus.NOT_CURRENT, latest_date, latest.value
    return TemporalStatus.NO_DATED_STATEMENT, latest_date, latest.value


def _next_action(strength, unverified: bool, limitations: List[str], uncertain: bool):
    """Depends only on decision-layer outputs (strength, verification, limitations). Temporal and clinical status are
    informational and never choose the action, so they cannot steer what a reviewer is told to look at first."""
    if strength == EvidenceStrength.CONFLICTING:
        return NextReviewAction.REVIEW_CONFLICT
    if unverified:
        return NextReviewAction.RECHECK_UNVERIFIED_CITATIONS
    if strength in (EvidenceStrength.HISTORICAL_ONLY, EvidenceStrength.NOT_ESTABLISHED):
        return NextReviewAction.REVIEW_HISTORICAL_STATUS
    if strength == EvidenceStrength.PARTIAL or uncertain or limitations:
        return NextReviewAction.READ_LIMITATION
    return NextReviewAction.CHECK_SOURCE_BEFORE_DECISION


def build_reasoning(findings: Sequence[Finding], evidence: Sequence[EvidenceItem], flags: Sequence[ContradictionFlag],
                    gaps: Sequence[DocumentationGap]) -> List[FindingReasoning]:
    by_id = {e.evidence_id: e for e in evidence}
    out: List[FindingReasoning] = []
    for f in findings:
        items = [by_id[i] for i in f.evidence_ids if i in by_id]
        verified = [e for e in items if e.verified]
        unverified = [e for e in items if not e.verified]
        concept_flags = [x for x in flags if x.concept_key == f.concept_key]
        strength, basis = _strength(f, verified, concept_flags)

        def cstatus(e: EvidenceItem):
            return e.clinical_status if e.clinical_status is not None else _ASSERTION_TO_CLINICAL.get(e.assertion)

        supporting = [e.evidence_id for e in verified if cstatus(e) in _ACTIVE]
        historical = [e.evidence_id for e in verified if cstatus(e) in _PAST]
        uncertain_ids = [e.evidence_id for e in verified if cstatus(e) in _UNCERTAIN]
        statements = []
        dated = [(e.doc_date, e.char_start, cstatus(e)) for e in verified if cstatus(e) is not None]
        for fl in concept_flags:
            for s in fl.statements:
                statements.append(ContradictingStatement(flag_id=fl.flag_id, doc_id=s.doc_id, doc_date=s.doc_date, quote=s.quote,
                                                         char_start=s.char_start, char_end=s.char_end, status=s.status.value))
                st = _ASSERTION_TO_CLINICAL.get(s.status)
                if st is not None:
                    dated.append((s.doc_date, s.char_start, st))
        temporal, latest_date, latest_status = _temporal(dated)

        notes = [f"Citation {e.evidence_id} in {e.doc_id} was not verified and was not used as evidence: {e.verification_note or 'not verifiable'}."
                 for e in unverified]
        notes += [r for r in f.coverage_reasons if r.startswith("Model claimed")]
        limitations = [r for r in f.coverage_reasons
                       if not (r.startswith(f"{len(verified)} verified verbatim quote") or r.startswith("Model claimed"))]
        related = [g for g in gaps if f.finding_id in g.finding_ids]
        limitations += [g.insufficiency for g in related]

        uncertainty = []
        if uncertain_ids or f.assertion == A.UNCERTAIN:
            uncertainty.append("The record documents this as possible, suspected or uncertain. It is not a confirmed diagnosis.")
        if strength == EvidenceStrength.CONFLICTING:
            uncertainty.append("Statements disagree. The system does not decide which statement is current.")
        if temporal == TemporalStatus.CHANGED_OVER_TIME:
            uncertainty.append("The status differs across document dates. The system does not decide which status is current.")

        reasons = []
        if strength != EvidenceStrength.SUPPORTED:
            reasons.append(f"Evidence strength: {strength.value.lower().replace('_', ' ')}.")
        if temporal in (TemporalStatus.NOT_CURRENT, TemporalStatus.CHANGED_OVER_TIME, TemporalStatus.UNCERTAIN_LATEST):
            reasons.append(f"Temporal status: {temporal.value.lower().replace('_', ' ')}.")
        if notes:
            reasons.append("Unverified model citations were excluded.")
        if limitations:
            reasons.append("Documentation limitations are recorded.")
        if not reasons:
            reasons.append("All suggested findings require human review before any decision.")
        # The trigger is the decision-layer assertion only; the presentation-status list above is informational.
        action = _next_action(strength, bool(unverified), limitations, f.assertion == A.UNCERTAIN)

        out.append(FindingReasoning(
            finding_id=f.finding_id, concept_key=f.concept_key, concept_label=f.label,
            evidence_strength=strength, evidence_strength_basis=basis,
            temporal_status=temporal, latest_document_date=latest_date, latest_status=latest_status,
            supporting_evidence_ids=supporting, historical_evidence_ids=historical, uncertain_evidence_ids=uncertain_ids,
            contradicting_statements=statements, unverified_citation_notes=notes, documentation_limitations=limitations,
            related_gap_ids=[g.gap_id for g in related], uncertainty_notes=uncertainty,
            needs_human_attention=True, attention_reasons=reasons,
            next_review_action=action, next_review_text=ACTIONS[action]))
    return out
