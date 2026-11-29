"""Read-side aggregations: case summaries, overview statistics, evidence ledger."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np

from ..schemas.models import CaseResult, Coverage, ReviewState


def source_availability(c: CaseResult, documents) -> tuple:
    """Which documents cited by this case's findings are no longer in the corpus. Read-only: decisions are never changed."""
    by_id = {e.evidence_id: e for e in c.evidence}
    cited = {by_id[i].doc_id for f in c.suggested_findings for i in f.evidence_ids if i in by_id}
    missing = sorted(d for d in cited if d not in documents)
    return ("SOURCE_UNAVAILABLE" if missing else "ALL_SOURCES_AVAILABLE"), missing


def summarize(c: CaseResult, documents=None) -> Dict[str, Any]:
    f = c.suggested_findings
    extra = {}
    if documents is not None:
        status, missing = source_availability(c, documents)
        extra = {"source_status": status, "unavailable_source_doc_ids": missing}
    return {**extra, "case_id": c.case_id, "query": c.query, "patient_id": c.patient_id, "processing_status": c.processing_status.value,
            "review_state": c.review_state.value, "created_at": c.processing_metadata.created_at.isoformat(), "n_findings": len(f),
            "n_supported": sum(x.coverage == Coverage.SUPPORTED for x in f), "n_unsupported": sum(x.coverage == Coverage.UNSUPPORTED for x in f),
            "n_conflicts": len(c.contradiction_flags), "abstention_code": c.abstention_reason.code.value if c.abstention_reason else None,
            "latency_ms": c.processing_metadata.latency_ms, "prompt_version": c.processing_metadata.prompt_version,
            "llm_is_mock": c.processing_metadata.llm_is_mock}


def overview(state, cases: List[CaseResult]) -> Dict[str, Any]:
    lat = [c.processing_metadata.latency_ms for c in cases]
    called = [c for c in cases if c.confidence.schema_validity.llm_called]
    ev = state.db.latest_eval_any()
    counts = {s.value: 0 for s in ReviewState}
    for c in cases:
        counts[c.review_state.value] += 1
    findings = [x for c in cases for x in c.suggested_findings]
    return {
        "documents": len(state.documents), "chunks": len(state.store), "patients": len({d.patient_id for d in state.documents.values() if d.patient_id}),
        "cases_processed": len(cases), "findings_total": len(findings),
        "findings_supported": sum(x.coverage == Coverage.SUPPORTED for x in findings),
        "findings_partial": sum(x.coverage == Coverage.PARTIALLY_SUPPORTED for x in findings),
        "findings_unsupported": sum(x.coverage == Coverage.UNSUPPORTED for x in findings),
        "contradictions_detected": sum(len(c.contradiction_flags) for c in cases),
        "abstentions": sum(1 for c in cases if c.abstention_reason and c.abstention_reason.code.value != "PIPELINE_FAILURE"),
        "pipeline_failures": sum(c.processing_status.value == "FAILED" for c in cases),
        "schema_failures_first_attempt": sum(not c.confidence.schema_validity.first_attempt_valid for c in called),
        "schema_failures_final": sum(not c.confidence.schema_validity.valid for c in called),
        "latency_ms": ({"avg": round(float(np.mean(lat)), 1), "p50": round(float(np.percentile(lat, 50)), 1), "p95": round(float(np.percentile(lat, 95)), 1), "max": round(max(lat), 1)} if lat else None),
        "review_state_counts": counts,
        "last_eval": ({"prompt_version": ev["prompt_version"], "ran_at": ev["ran_at"], "passed": ev["summary"]["cases_passed"], "total": ev["summary"]["cases_total"]} if ev else None),
        "mock_mode": state.settings.llm_is_mock,
    }


def ledger(cases: List[CaseResult], patient_id: Optional[str], coverage: Optional[str], conflicts_only: bool) -> List[Dict[str, Any]]:
    rows = []
    for c in cases:
        if patient_id and c.patient_id != patient_id:
            continue
        ev = {e.evidence_id: e for e in c.evidence}
        fl = {f.flag_id: f for f in c.contradiction_flags}
        codes = {}
        for k in c.candidate_codes:
            codes.setdefault(k.finding_id, []).append(k)
        for f in c.suggested_findings:
            if coverage and f.coverage.value != coverage:
                continue
            if conflicts_only and not f.conflict_flag_ids:
                continue
            rows.append({"case_id": c.case_id, "created_at": c.processing_metadata.created_at.isoformat(), "query": c.query,
                         "patient_id": c.patient_id, "finding": f.model_dump(mode="json"),
                         "evidence": [ev[i].model_dump(mode="json") for i in f.evidence_ids if i in ev],
                         "conflicts": [fl[i].model_dump(mode="json") for i in f.conflict_flag_ids if i in fl],
                         "candidate_codes": [k.model_dump(mode="json") for k in codes.get(f.finding_id, [])],
                         "tool_results": [t.model_dump(mode="json") for t in c.tool_results], "review_state": c.review_state.value})
    return rows
