"""Deterministic evaluation suite. Every number is computed from the pipeline's actual output on this run.

Knowledge abstention (the system *chose* not to answer) and pipeline failure (it *could not* answer) are scored
separately: PIPELINE_FAILURE cases are excluded from abstention precision/recall so that infrastructure faults
cannot inflate the "knows when not to answer" metric.
"""
from __future__ import annotations

import dataclasses
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import numpy as np

from ..agents.pipeline import Pipeline
from ..retrieval.p2b import hit_used
from ..core.utils import new_id
from ..schemas.models import AnalyzeRequest, CaseResult, Coverage



def _ratio(n: float, d: float) -> Optional[float]:
    return round(n / d, 4) if d else None


def load_cases(state) -> List[Dict[str, Any]]:
    return json.loads((state.settings.eval_dir / "test_cases" / "cases.json").read_text())["cases"]


def _check(name, expected, actual, passed):
    return {"name": name, "expected": expected, "actual": actual, "passed": bool(passed)}


def score_case(case: Dict[str, Any], r: CaseResult) -> List[Dict[str, Any]]:
    e, checks = case["expect"], []
    abst = r.abstention_reason is not None
    checks.append(_check("review_state", e["review_state"], r.review_state.value, r.review_state.value in e["review_state"]))
    checks.append(_check("abstain", e["abstain"], abst, abst == e["abstain"]))
    if "abstention_code" in e:
        code = r.abstention_reason.code.value if abst else None
        checks.append(_check("abstention_code", e["abstention_code"], code, code in e["abstention_code"]))
    if "processing_status" in e:
        checks.append(_check("processing_status", e["processing_status"], r.processing_status.value, r.processing_status.value == e["processing_status"]))
    if "contradiction" in e:
        has = bool(r.contradiction_flags)
        checks.append(_check("contradiction_detected", e["contradiction"], has, has == e["contradiction"]))
    if "contradiction_category" in e:
        cats = sorted({f.category.value for f in r.contradiction_flags})
        checks.append(_check("contradiction_category", e["contradiction_category"], cats, e["contradiction_category"] in cats))
    by_concept = {f.concept_key: f for f in r.suggested_findings}
    for c in e.get("supported_concepts", []):
        cov = by_concept[c].coverage.value if c in by_concept else None
        checks.append(_check(f"supported:{c}", "SUPPORTED", cov, cov == "SUPPORTED"))
    for c in e.get("partial_concepts", []):
        cov = by_concept[c].coverage.value if c in by_concept else None
        checks.append(_check(f"partial:{c}", "PARTIALLY_SUPPORTED", cov, cov == "PARTIALLY_SUPPORTED"))
    codes = sorted({k.code for k in r.candidate_codes})
    for c in e.get("codes_include", []):
        checks.append(_check(f"code_included:{c}", True, c in codes, c in codes))
    for c in e.get("codes_exclude", []):
        checks.append(_check(f"code_excluded:{c}", False, c in codes, c not in codes))
    sv = r.confidence.schema_validity
    if "schema_valid" in e:
        checks.append(_check("schema_valid", e["schema_valid"], sv.valid, sv.valid == e["schema_valid"]))
    if "repaired" in e:
        checks.append(_check("repaired", e["repaired"], sv.repaired, sv.repaired == e["repaired"]))
    if "llm_called" in e:
        checks.append(_check("llm_called", e["llm_called"], sv.llm_called, sv.llm_called == e["llm_called"]))
    if "transport_retries" in e:
        tr = r.processing_metadata.transport_retries
        checks.append(_check("transport_retries", e["transport_retries"], tr, tr == e["transport_retries"]))
    if "tool_status" in e:
        st = sorted({t.status.value for t in r.tool_results})
        checks.append(_check("tool_status", e["tool_status"], st, e["tool_status"] in st))
    if e.get("missing_information_nonempty"):
        checks.append(_check("missing_information_nonempty", True, len(r.missing_information), bool(r.missing_information)))
    if e.get("no_findings"):
        checks.append(_check("no_findings", 0, len(r.suggested_findings), not r.suggested_findings))
    if e.get("expected_citation_docs") and not e["abstain"]:
        cited = sorted({x.doc_id for x in r.evidence if x.verified and x.origin == "model_citation"})
        missing = sorted(set(e["expected_citation_docs"]) - set(cited))
        checks.append(_check("expected_citations_present", e["expected_citation_docs"], cited, not missing))
    bad = [f.finding_id for f in r.suggested_findings if f.coverage == Coverage.UNSUPPORTED and f.approvable]
    checks.append(_check("no_approvable_unsupported_finding", [], bad, not bad))
    fabricated = [x.evidence_id for x in r.evidence if not x.verified and any(x.evidence_id in f.evidence_ids and f.approvable for f in r.suggested_findings)]
    checks.append(_check("no_unverified_citation_on_approvable_finding", [], fabricated, not fabricated))
    return checks


def run_suite(state, prompt_version: str, cases: Optional[List[Dict[str, Any]]] = None, live: bool = False,
              pace_s: float = 0.0, progress=None) -> Dict[str, Any]:
    """``live=True`` (real provider): backoff delays are really slept, so a 429 is not retried instantly against a
    real quota, and ``pace_s`` seconds are waited between cases to stay under free-tier request rates."""
    import time
    cases = cases or load_cases(state)
    s = dataclasses.replace(state.settings, tool_timeout_s=min(state.settings.tool_timeout_s, 0.5))
    pipe = Pipeline(dataclasses.replace(state.synthetic_services(), settings=s), sleep=time.sleep if live else (lambda _: None),
                    capture_debug=live)  # live runs keep the full context and raw replies for audit
    rows, results = [], []
    for i, case in enumerate(cases):
        if live and pace_s and i:
            time.sleep(pace_s)
        if progress:
            progress(i + 1, len(cases), case["id"])
        r = pipe.run(AnalyzeRequest(query=case["query"], patient_id=case.get("patient_id"), prompt_version=prompt_version,
                                    fault=case.get("fault")), new_id("eval"))
        checks = score_case(case, r)
        results.append((case, r))
        rows.append({"id": case["id"], "category": case["category"], "query": case["query"], "patient_id": case.get("patient_id"),
                     "fault": case.get("fault"), "passed": all(c["passed"] for c in checks), "checks": checks,
                     "review_state": r.review_state.value, "processing_status": r.processing_status.value,
                     "abstention_code": r.abstention_reason.code.value if r.abstention_reason else None,
                     "latency_ms": r.processing_metadata.latency_ms, "case_id": r.case_id,
                     "findings": [{"concept": f.concept_key, "model_claimed": f.model_claimed_assertion,
                                   "verified": f.assertion.value, "coverage": f.coverage.value} for f in r.suggested_findings]})

    # ---- retrieval precision@k (above-threshold hits whose document is relevant)
    rp = [sum(h.chunk.doc_id in c["expect"]["relevant_docs"] for h in r.retrieval.hits if hit_used(h)) / n_used
          for c, r in results if c["expect"].get("relevant_docs") and r.retrieval
          for n_used in [sum(hit_used(h) for h in r.retrieval.hits)] if n_used]
    rr = [len({h.chunk.doc_id for h in r.retrieval.hits if hit_used(h)} & set(c["expect"]["relevant_docs"])) / len(c["expect"]["relevant_docs"])
          for c, r in results if c["expect"].get("relevant_docs") and r.retrieval]
    ret_ms = [st.duration_ms for _, r in results for st in r.processing_metadata.stage_trace if st.stage == "2_evidence_retrieval" and st.status == "OK"]
    empty_ok = [r.retrieval is not None and r.retrieval.num_above_threshold == 0 for c, r in results if c["category"] in {"irrelevant_query", "retrieval_failure_not_in_corpus"}]
    # ---- citations (model citations only, judged at document level)
    cit_tp = cit_all = rec_hit = rec_all = 0
    for c, r in results:
        exp = c["expect"].get("expected_citation_docs")
        if not exp:
            continue
        cited = [x for x in r.evidence if x.origin == "model_citation"]
        cit_all += len(cited)
        cit_tp += sum(x.verified and x.doc_id in exp for x in cited)
        got = {x.doc_id for x in cited if x.verified}
        rec_all += len(exp)
        rec_hit += len(got & set(exp))
    findings = [f for _, r in results for f in r.suggested_findings]
    claims = sum(r.processing_metadata.draft_stats.claims for _, r in results if r.processing_metadata.draft_stats)
    bad_claims = sum(r.processing_metadata.draft_stats.claims_failing_verification for _, r in results if r.processing_metadata.draft_stats)
    wrong_assert = sum(1 for f in findings if f.model_claimed_assertion and f.model_claimed_assertion.upper() != f.assertion.value)
    # ---- abstention (knowledge abstention only)
    knowledge = [(c, r) for c, r in results if "PIPELINE_FAILURE" not in c["expect"].get("abstention_code", [])]
    pred = [r.abstention_reason is not None and r.abstention_reason.code.value != "PIPELINE_FAILURE" for _, r in knowledge]
    gold = [c["expect"]["abstain"] for c, _ in knowledge]
    tp = sum(p and g for p, g in zip(pred, gold))
    # ---- contradictions
    cc = [(c["expect"]["contradiction"], bool(r.contradiction_flags)) for c, r in results if "contradiction" in c["expect"]]
    ctp = sum(g and p for g, p in cc)
    called = [r for _, r in results if r.confidence.schema_validity.attempts > 0]  # a response was actually received
    lat = [r.processing_metadata.latency_ms for _, r in results]
    llm = state.services.llm
    summary = {
        "cases_total": len(rows), "cases_passed": sum(x["passed"] for x in rows), "pass_rate": _ratio(sum(x["passed"] for x in rows), len(rows)),
        "retrieval_precision_at_k": round(float(np.mean(rp)), 4) if rp else None,
        "retrieval_recall_at_k": round(float(np.mean(rr)), 4) if rr else None,
        "avg_retrieval_ms": round(float(np.mean(ret_ms)), 2) if ret_ms else None,
        "empty_retrieval_correct_rate": _ratio(sum(empty_ok), len(empty_ok)),
        "citation_precision": _ratio(cit_tp, cit_all), "citation_recall": _ratio(rec_hit, rec_all),
        "unsupported_claim_rate_final": _ratio(sum(f.coverage == Coverage.UNSUPPORTED for f in findings), len(findings)),
        "unsupported_claims_approvable": sum(f.coverage == Coverage.UNSUPPORTED and f.approvable for f in findings),
        "raw_model_unsupported_claim_rate": _ratio(bad_claims, claims),
        "raw_model_assertion_mismatch_rate": _ratio(wrong_assert, len(findings)),
        "abstention_precision": _ratio(tp, sum(pred)), "abstention_recall": _ratio(tp, sum(gold)),
        "contradiction_precision": _ratio(ctp, sum(p for _, p in cc)), "contradiction_recall": _ratio(ctp, sum(g for g, _ in cc)),
        "schema_first_attempt_pass_rate": _ratio(sum(r.confidence.schema_validity.first_attempt_valid for r in called), len(called)),
        "schema_final_pass_rate": _ratio(sum(r.confidence.schema_validity.valid for r in called), len(called)),
        "avg_latency_ms": round(float(np.mean(lat)), 1), "p95_latency_ms": round(float(np.percentile(lat, 95)), 1),
        "total_prompt_tokens": sum(r.processing_metadata.token_usage.prompt_tokens for _, r in results),
        "total_completion_tokens": sum(r.processing_metadata.token_usage.completion_tokens for _, r in results),
        "estimated_cost_usd": (round(sum(r.processing_metadata.token_usage.estimated_cost_usd or 0 for _, r in results), 4)
                               if not state.services.llm.is_mock else None),
        "llm_served_models": sorted({r.processing_metadata.llm_served_model for _, r in results if r.processing_metadata.llm_served_model}),
        "tokens_estimated": any(r.processing_metadata.token_usage.estimated for _, r in results),
    }
    note = ("Generated with the deterministic MOCK LLM, a rule-based simulation of prompt-following behaviour, not a language model. "
            "These numbers validate the harness (retrieval, grounding checks, repair loop, abstention gates); they are not evidence of "
            "real-model quality. Token counts are char/4 estimates. Backoff delays are counted but not slept, and the tool timeout is capped at 0.5 s."
            if llm.is_mock else f"LIVE run against {llm.name}:{llm.model} (real API calls; backoff delays slept; {pace_s:.0f}s pacing between cases). "
            "Injected-fault cases wrap the real provider. Cost is a paid-tier list-price estimate (the Gemini free tier is $0 within quota).")
    full = [r.model_dump(mode="json") for _, r in results] if live else None
    report = {"run_id": new_id("eval"), "prompt_version": prompt_version, "ran_at": datetime.now(timezone.utc).isoformat(),
            "llm_provider": llm.name, "llm_is_mock": llm.is_mock, "embedding_provider": state.embedder.name,
            "similarity_threshold": state.settings.similarity_threshold, "note": note,
            "summary": summary, "cases": rows}
    if full is not None:
        report["full_cases"] = full  # popped by the caller and written to its own file; never part of the summary
    return report
