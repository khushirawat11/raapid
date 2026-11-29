"""Simulated human review. The AI never approves; these rules gate what a reviewer may approve."""
from __future__ import annotations

from datetime import datetime, timezone

from ..core.errors import ApprovalBlockedError
from ..core.utils import new_id
from ..schemas.models import CaseResult, Coverage, ReviewDecision, ReviewRequest, ReviewState, ProcessingStatus

APPROVABLE_STATES = {ReviewState.READY_FOR_REVIEW, ReviewState.NEEDS_MORE_EVIDENCE, ReviewState.CONFLICT_DETECTED}
FINAL = {ReviewState.APPROVED_BY_REVIEWER, ReviewState.REJECTED_BY_REVIEWER}


def apply_review(case: CaseResult, req: ReviewRequest) -> ReviewDecision:
    if case.review_state in FINAL:
        raise ApprovalBlockedError("This case already has a final reviewer decision.")
    if req.decision == "REJECT":
        if len(req.note.strip()) < 5:
            raise ApprovalBlockedError("A rejection note of at least 5 characters is required.")
        case.review_state = ReviewState.REJECTED_BY_REVIEWER
    else:
        if case.processing_status == ProcessingStatus.FAILED or case.review_state not in APPROVABLE_STATES:
            raise ApprovalBlockedError("Abstained or failed cases cannot be approved; reject or re-run with more evidence.")
        if not req.approved_finding_ids:
            raise ApprovalBlockedError("Select at least one finding to approve.")
        by_id = {f.finding_id: f for f in case.suggested_findings}
        for fid in req.approved_finding_ids:
            f = by_id.get(fid)
            if f is None:
                raise ApprovalBlockedError(f"Unknown finding {fid}.")
            if f.coverage == Coverage.UNSUPPORTED or not f.approvable:
                raise ApprovalBlockedError(f"Finding {fid} is unsupported by verifiable evidence and is blocked from approval.")
            if f.conflict_flag_ids and len(req.note.strip()) < 20:
                raise ApprovalBlockedError(f"Finding {fid} has conflicting evidence: a reviewer note (>= 20 characters) explaining the resolution is required.")
        case.review_state = ReviewState.APPROVED_BY_REVIEWER
    return ReviewDecision(decision_id=new_id("dec"), case_id=case.case_id, decision=req.decision, reviewer_id=req.reviewer_id,
                          note=req.note, approved_finding_ids=req.approved_finding_ids if req.decision == "APPROVE" else [],
                          decided_at=datetime.now(timezone.utc))
