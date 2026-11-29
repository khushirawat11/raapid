"""P2C evaluation: check the frozen structured-reasoning expectations and the reasoning invariants on the synthetic corpus.

Deterministic (mock LLM, offline embedder configured by the caller). Used by the benchmark script and by the tests."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List

from ..schemas.models import AnalyzeRequest, CaseResult

CASES = Path(__file__).resolve().parents[3] / "evaluations" / "test_cases" / "reasoning_p2c_cases.json"
UNQUALIFIED_CLAIM = re.compile(r"(?<!not )(?<!not a )\bconfirmed\b|\bvalidated\b|\bdiagnosis is\b", re.I)


def frozen_cases() -> List[Dict[str, Any]]:
    return json.loads(CASES.read_text())["cases"]


def check_expectations(case: CaseResult, expect: Dict[str, Any]) -> List[str]:
    """Return the list of failed expectations (empty when the case meets all of them)."""
    fails: List[str] = []
    if expect.get("no_finding"):
        if case.suggested_findings or case.reasoning:
            fails.append("expected no finding")
        return fails
    by = {r.concept_key: r for r in case.reasoning}
    r = by.get(expect["concept"])
    if r is None:
        return [f"no reasoning for {expect['concept']}"]
    if expect.get("no_supported_current_finding"):
        if r.evidence_strength.value == "SUPPORTED" or r.temporal_status.value == "CURRENT_ACTIVE":
            fails.append("a current supported finding was reported for a historical-only condition")
        return fails
    for key, attr in [("evidence_strength", "evidence_strength"), ("temporal_status", "temporal_status"), ("next_action", "next_review_action")]:
        if key in expect and getattr(r, attr).value != expect[key]:
            fails.append(f"{key}: expected {expect[key]}, got {getattr(r, attr).value}")
    if "min_contradicting_statements" in expect and len(r.contradicting_statements) < expect["min_contradicting_statements"]:
        fails.append(f"contradicting statements {len(r.contradicting_statements)} < {expect['min_contradicting_statements']}")
    if "suspected_or_unverified_supported" in expect and expect["suspected_or_unverified_supported"] is False:
        if r.uncertain_evidence_ids and r.evidence_strength.value == "SUPPORTED":
            fails.append("a suspected or uncertain finding is marked SUPPORTED")
    return fails


def invariant_violations(state, case: CaseResult) -> List[str]:
    """Properties that must hold for every analysis, whatever it concludes."""
    bad: List[str] = []
    if len(case.reasoning) != len(case.suggested_findings):
        bad.append("reasoning count differs from finding count")
    by_id = {e.evidence_id: e for e in case.evidence}
    for r in case.reasoning:
        for eid in r.supporting_evidence_ids + r.historical_evidence_ids + r.uncertain_evidence_ids:
            if eid not in by_id or not by_id[eid].verified:
                bad.append(f"{r.finding_id}: non-verified evidence {eid} presented as evidence")
        for s in r.contradicting_statements:
            doc = state.documents.get(s.doc_id)
            if doc is None or doc.text[s.char_start:s.char_end] != s.quote:
                bad.append(f"{r.finding_id}: contradicting quote is not the exact source span ({s.doc_id})")
        if not r.needs_human_attention:
            bad.append(f"{r.finding_id}: reasoning claims human review is not needed")
        for text in [r.evidence_strength_basis, r.next_review_text, *r.uncertainty_notes, *r.attention_reasons]:
            if UNQUALIFIED_CLAIM.search(text):
                bad.append(f"{r.finding_id}: unqualified clinical claim in text: {text[:60]}")
    if any(f.approvable is False and f.coverage.value == "SUPPORTED" for f in case.suggested_findings):
        bad.append("a supported finding is marked not approvable")  # existing rule; reported if it ever changes
    return bad


def run_frozen(state) -> Dict[str, Any]:
    rows, invariants = [], []
    for rc in frozen_cases():
        case = state.pipeline.run(AnalyzeRequest(query=rc["query"], patient_id=rc["patient_id"]), f"p2c_{rc['id']}")
        fails = check_expectations(case, rc["expect"])
        rows.append({"id": rc["id"], "passed": not fails, "failures": fails, "state": case.review_state.value,
                     "reasoning": [{"concept": r.concept_key, "strength": r.evidence_strength.value, "temporal": r.temporal_status.value,
                                    "contradicting": len(r.contradicting_statements), "next": r.next_review_action.value}
                                   for r in case.reasoning]})
        invariants += [f"{rc['id']}: {v}" for v in invariant_violations(state, case)]
    return {"cases": rows, "passed": sum(r["passed"] for r in rows), "total": len(rows), "invariant_violations": invariants}
