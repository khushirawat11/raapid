import pytest

from app.schemas.models import AnalyzeRequest, CaseResult


def run(state, q, p=None, **kw):
    r = state.pipeline.run(AnalyzeRequest(query=q, patient_id=p, **kw), "req_test01")
    CaseResult.model_validate(r.model_dump(mode="json"))  # round-trips through the strict schema
    return r


def test_e2e_supported_with_traceable_citations_and_tools(state):
    r = run(state, "Does the patient have type 2 diabetes with diabetic chronic kidney disease? Suggest ICD-10 codes.", "P-1001")
    assert r.processing_status.value == "COMPLETED" and r.review_state.value == "READY_FOR_REVIEW" and r.human_review_required
    f = r.suggested_findings[0]
    assert f.coverage.value == "SUPPORTED" and f.approvable
    for e in r.evidence:
        assert e.verified and state.documents[e.doc_id].text[e.char_start:e.char_end] == e.quote
    assert {t.tool_name for t in r.tool_results} == {"icd10_lookup", "policy_eligibility_check"}
    assert all(t.status.value == "OK" and t.duration_ms >= 0 for t in r.tool_results)
    assert "E11.22" in {c.code for c in r.candidate_codes}
    assert all(c.status == "LOOKUP_RESULT_NOT_CLINICALLY_VALIDATED" for c in r.candidate_codes)
    assert [s.stage for s in r.processing_metadata.stage_trace][0] == "1_query_understanding" and len(r.processing_metadata.stage_trace) == 9
    assert r.processing_metadata.llm_is_mock


def test_e2e_irrelevant_query_abstains_without_llm(state):
    r = run(state, "What is the best pizza topping in Rome?")
    assert r.review_state.value == "ABSTAINED" and r.abstention_reason.code.value == "EMPTY_RETRIEVAL"
    assert not r.confidence.schema_validity.llm_called and r.missing_information and not r.suggested_findings


def test_e2e_contradiction_flags_and_needs_review(state):
    r = run(state, "Is heart failure an active condition for this patient?", "P-1001")
    assert r.review_state.value == "CONFLICT_DETECTED" and r.contradiction_flags
    f = r.suggested_findings[0]
    assert f.assertion.value == "CONFLICTING" and f.conflict_flag_ids
    assert {"DOC-002", "DOC-004"} <= {e.doc_id for e in r.evidence}


def test_negated_condition_abstains_and_suggests_no_code(state):
    r = run(state, "Suggest an ICD-10 code for acute myocardial infarction.", "P-1003")
    assert r.abstention_reason.code.value == "EVIDENCE_NEGATES_CONDITION" and not r.candidate_codes


def test_patient_scope_guard_for_policy_question(state):
    r = run(state, "Does the payer policy accept problem-list-only documentation for HCC capture?")
    assert all(e.patient_id is None for e in r.evidence) and all(e.verified for e in r.evidence)


def test_clinical_question_without_patient_abstains(state):
    r = run(state, "Is COPD documented?")
    assert r.abstention_reason.code.value == "PATIENT_NOT_SPECIFIED"


@pytest.mark.parametrize("fault,status,state_,abst", [
    ("malformed_json_recovered", "COMPLETED", "READY_FOR_REVIEW", None),
    ("malformed_json_persistent", "FAILED", "ABSTAINED", "PIPELINE_FAILURE"),
    ("schema_invalid_recovered", "COMPLETED", "READY_FOR_REVIEW", None),
    ("llm_timeout", "FAILED", "ABSTAINED", "PIPELINE_FAILURE"),
    ("rate_limit_recovered", "COMPLETED", "READY_FOR_REVIEW", None),
    ("tool_timeout", "DEGRADED", "NEEDS_MORE_EVIDENCE", None),
    ("tool_error", "DEGRADED", "NEEDS_MORE_EVIDENCE", None),
    ("retrieval_failure", "FAILED", "ABSTAINED", "PIPELINE_FAILURE"),
])
def test_failure_modes(state, fault, status, state_, abst):
    r = run(state, "Is COPD documented?", "P-1002", fault=fault)
    assert r.processing_status.value == status and r.review_state.value == state_
    assert (r.abstention_reason.code.value if r.abstention_reason else None) == abst
    if status == "FAILED":
        assert r.error and not r.suggested_findings and not r.candidate_codes
    md = r.processing_metadata
    assert md.llm_attempts <= md.max_llm_attempts and md.transport_retries <= 3


def test_evaluation_suite_runs_and_v2_beats_v1(state):
    from app.evaluation.runner import run_suite
    v1, v2 = run_suite(state, "v1"), run_suite(state, "v2")
    assert v2["summary"]["cases_passed"] == v2["summary"]["cases_total"]
    assert v1["summary"]["citation_recall"] < v2["summary"]["citation_recall"]
    assert v1["summary"]["unsupported_claims_approvable"] == 0 and v2["summary"]["unsupported_claims_approvable"] == 0
    assert "MOCK" in v2["note"]


def test_case_without_patient_never_retrieves_patient_documents(state):
    """Regression (found by scripts/smoke_api.py): a policy question with no patient listed P-1003's note in its
    retrieval hits. Case retrieval is now strictly scoped to patient-less documents when no patient is given."""
    r = run(state, "Does the payer policy accept problem-list-only documentation for HCC capture?")
    assert r.retrieval.hits and all(h.chunk.patient_id is None for h in r.retrieval.hits)
    assert all(e.patient_id is None for e in r.evidence)
