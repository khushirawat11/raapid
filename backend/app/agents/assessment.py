"""Stages 8-9: scorecard, abstention assessment, missing-information, and human-review decision."""
from __future__ import annotations

from typing import List, Optional

from ..schemas.models import (AbstentionCode, AbstentionReason, AbstentionStatus, AssertionStatus as A, CitationCompleteness,
                              ContradictionFlag, ContradictionStatus, Coverage, EvidenceCoverageStat, EvidenceItem, Finding,
                              ProcessingStatus, RetrievalRelevance, RetrievalResult, ReviewState, SchemaValidity, ScoreCard)


def retrieval_relevance(r: Optional[RetrievalResult]) -> RetrievalRelevance:
    if not r or not r.hits:
        return RetrievalRelevance(top_score=0.0, mean_score_above_threshold=None, chunks_above_threshold=0, threshold=r.threshold if r else 0.0, level="NONE")
    above = [h.score for h in r.hits if h.above_threshold]
    top = max(h.score for h in r.hits)
    level = "NONE" if not above else "LOW" if top < 0.25 else "MEDIUM" if top < 0.45 else "HIGH"
    return RetrievalRelevance(top_score=top, mean_score_above_threshold=round(sum(above) / len(above), 4) if above else None,
                              chunks_above_threshold=len(above), threshold=r.threshold, level=level)


def build_scorecard(retrieval, findings: List[Finding], evidence: List[EvidenceItem], flags: List[ContradictionFlag],
                    llm_called: bool, attempts: int, first_valid: bool, repaired: bool, schema_valid: bool,
                    abstention: Optional[AbstentionReason]) -> ScoreCard:
    cov = lambda c: sum(f.coverage == c for f in findings)
    return ScoreCard(
        retrieval_relevance=retrieval_relevance(retrieval),
        evidence_coverage=EvidenceCoverageStat(supported=cov(Coverage.SUPPORTED), partially_supported=cov(Coverage.PARTIALLY_SUPPORTED),
                                               unsupported=cov(Coverage.UNSUPPORTED), total_findings=len(findings)),
        citation_completeness=CitationCompleteness(verified_citations=sum(e.verified for e in evidence), total_citations=len(evidence),
                                                   findings_with_verified_citation=sum(any(e.verified for e in evidence if e.evidence_id in f.evidence_ids) for f in findings),
                                                   total_findings=len(findings)),
        contradiction_status=ContradictionStatus(count=len(flags), status="DETECTED" if flags else "NONE", categories=sorted({f.category.value for f in flags})),
        schema_validity=SchemaValidity(valid=schema_valid, attempts=attempts, first_attempt_valid=first_valid, repaired=repaired, llm_called=llm_called),
        abstention_status=AbstentionStatus(abstained=abstention is not None, code=abstention.code.value if abstention else None))


def decide_abstention(findings: List[Finding], draft_abstained: bool, candidate_statuses: set, any_candidates: bool) -> Optional[AbstentionReason]:
    supported = [f for f in findings if f.coverage != Coverage.UNSUPPORTED]
    if supported:
        return None
    if candidate_statuses and candidate_statuses <= {A.NEGATED, A.RESOLVED, A.DISCONTINUED}:
        return AbstentionReason(code=AbstentionCode.EVIDENCE_NEGATES_CONDITION,
                                message="The source text documents the requested condition only as ruled out, resolved or discontinued, so no active finding can be suggested.")
    if not any_candidates:
        return AbstentionReason(code=AbstentionCode.NO_EVIDENCE_FOR_REQUESTED_CONDITION,
                                message="Relevant text was retrieved, but nothing in it documents the requested condition. The system does not fill gaps from general medical knowledge.")
    if findings:
        return AbstentionReason(code=AbstentionCode.ALL_FINDINGS_UNSUPPORTED, message="Every model-proposed finding failed evidence verification and was blocked.")
    return AbstentionReason(code=AbstentionCode.MODEL_ABSTAINED, message="The model abstained although candidate evidence exists; a human should inspect the evidence directly.")


def decide_review_state(status: ProcessingStatus, abstention, flags, findings: List[Finding], missing: List[str]) -> ReviewState:
    if status == ProcessingStatus.FAILED or abstention:
        return ReviewState.ABSTAINED
    if flags:
        return ReviewState.CONFLICT_DETECTED
    if status == ProcessingStatus.DEGRADED or missing or any(f.coverage != Coverage.SUPPORTED for f in findings):
        return ReviewState.NEEDS_MORE_EVIDENCE
    return ReviewState.READY_FOR_REVIEW
