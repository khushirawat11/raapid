"""P1: documentation gaps and code-lookup transparency.

Unit tests drive the deterministic rules with synthetic objects. Integration tests run the real pipeline on the synthetic
corpus. The invariants checked throughout: gaps come only from verified evidence, nothing generates a code, a gap never
changes review state or approval, the approval record shape is unchanged, and stored cases without the new fields still load.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.knowledge.concepts import CONCEPTS
from app.main import create_app
from app.schemas.models import (AssertionStatus as A, CandidateCode, CaseResult, CodeValidation, Coverage, EvidenceItem, Finding,
                                GapKind, ReviewDecision, ToolResult, ToolStatus)
from app.agents.gaps import derive_code_lookups, derive_gaps
from app.services.app_state import AppState
from app.storage.db import Database
from tests.conftest import make_settings

ICD_TABLE = json.loads((Path(__file__).resolve().parents[2] / "data" / "reference" / "icd10_mock.json").read_text())
ICD_CODES = {e["code"] for e in ICD_TABLE["entries"]}
ICD_DESCRIPTIONS = {e["description"] for e in ICD_TABLE["entries"]}
CODE_PATTERN = re.compile(r"\b[A-Z]\d{2}\.[0-9A-Z]{1,4}\b|\b[A-Z]\d{2}\b")


# ----------------------------------------------------------------- helpers for synthetic cases
def ev(eid, concept, quote, assertion, verified=True, section="ASSESSMENT", doc="DOC-001"):
    return EvidenceItem(evidence_id=eid, doc_id=doc, chunk_id=f"{doc}#c0", patient_id="P-1001", doc_type="progress_note",
                        doc_date="2025-03-04", section=section, concept_key=concept, quote=quote, char_start=0, char_end=len(quote),
                        similarity=0.5, assertion=assertion, verified=verified, origin="model_citation")


def finding(fid, concept, coverage, evidence_ids, label="x"):
    return Finding(finding_id=fid, concept_key=concept, label=label, assertion=A.ACTIVE, model_claimed_assertion="ACTIVE",
                   coverage=coverage, coverage_reasons=["r"], evidence_ids=evidence_ids, interpretation="i", rationale="r",
                   approvable=coverage != Coverage.UNSUPPORTED)


def run_gaps(findings, evidence, requested_keys, **kw):
    requested = [CONCEPTS[k] for k in requested_keys]
    args = dict(candidates=[], flags=[], tools=[], model_missing=[], retrieved_docs=["DOC-001"], check_absence=True)
    args.update(kw)
    return derive_gaps(findings, evidence, requested, **args)


def kinds(gaps):
    return [g.kind for g in gaps]


# ----------------------------------------------------------------- rule gaps (unit)
def test_missing_required_element_names_the_lexicon_element_only():
    e = ev("EV-1", "diabetic_ckd", "Type 2 diabetes mellitus, stable.", A.ACTIVE)
    gaps = run_gaps([finding("F-01", "diabetic_ckd", Coverage.PARTIALLY_SUPPORTED, ["EV-1"])], [e], ["diabetic_ckd"])
    g = [x for x in gaps if x.kind == GapKind.MISSING_REQUIRED_ELEMENT]
    assert len(g) == 1
    assert g[0].missing_elements == ["chronic_kidney_disease"]
    assert g[0].finding_ids == ["F-01"] and g[0].evidence_ids == ["EV-1"]
    assert g[0].derived_from_verified_text is True and g[0].source == "rule"
    assert "not evidence" in g[0].note


def test_mention_only_wording_is_a_no_active_statement_gap():
    e = ev("EV-1", "heart_failure", "History of heart failure.", A.MENTIONED)
    gaps = run_gaps([finding("F-01", "heart_failure", Coverage.PARTIALLY_SUPPORTED, ["EV-1"])], [e], ["heart_failure"])
    assert GapKind.NO_ACTIVE_STATEMENT in kinds(gaps)
    assert GapKind.MISSING_REQUIRED_ELEMENT not in kinds(gaps)


def test_problem_list_only_is_flagged_with_the_policy_reason():
    e = ev("EV-1", "heart_failure", "Heart failure.", A.ACTIVE, section="PROBLEM LIST")
    gaps = run_gaps([finding("F-01", "heart_failure", Coverage.PARTIALLY_SUPPORTED, ["EV-1"])], [e], ["heart_failure"])
    g = [x for x in gaps if x.kind == GapKind.PROBLEM_LIST_ONLY]
    assert len(g) == 1 and "DOC-008" in g[0].insufficiency


def test_resolved_only_unsupported_finding_is_a_negated_gap():
    e = ev("EV-1", "heart_failure", "Heart failure: resolved.", A.RESOLVED)
    gaps = run_gaps([finding("F-01", "heart_failure", Coverage.UNSUPPORTED, ["EV-1"])], [e], ["heart_failure"])
    assert GapKind.NEGATED_OR_RESOLVED_ONLY in kinds(gaps)


def test_unverifiable_citations_are_a_no_verified_citation_gap_and_carry_no_evidence_ids():
    e = ev("EV-1", "heart_failure", "Not a real quote.", A.ACTIVE, verified=False)
    gaps = run_gaps([finding("F-01", "heart_failure", Coverage.UNSUPPORTED, ["EV-1"])], [e], ["heart_failure"])
    g = [x for x in gaps if x.kind == GapKind.NO_VERIFIED_CITATION]
    assert len(g) == 1 and g[0].evidence_ids == []


def test_fully_supported_finding_produces_no_gap():
    e = ev("EV-1", "heart_failure", "Chronic systolic heart failure, ongoing.", A.ACTIVE)
    gaps = run_gaps([finding("F-01", "heart_failure", Coverage.SUPPORTED, ["EV-1"])], [e], ["heart_failure"])
    assert gaps == []


def test_no_documentation_gap_only_when_documents_were_actually_examined():
    assert GapKind.NO_DOCUMENTATION_FOUND in kinds(run_gaps([], [], ["heart_failure"], check_absence=True))
    assert run_gaps([], [], ["heart_failure"], check_absence=False) == []


def test_policy_and_medication_concepts_never_get_absence_gaps():
    assert run_gaps([], [], ["problem_list_policy"], check_absence=True) == []


def test_lookup_that_did_not_complete_is_a_gap_not_an_absence_of_codes():
    t = ToolResult(tool_call_id="tc_1", tool_name="icd10_lookup", status=ToolStatus.TIMEOUT, inputs={"concept_label": CONCEPTS["heart_failure"].label},
                   output=None, error="timeout", duration_ms=1, attempts=1, note="n")
    gaps = run_gaps([], [], ["heart_failure"], tools=[t], check_absence=False)
    g = [x for x in gaps if x.kind == GapKind.LOOKUP_NOT_COMPLETED]
    assert len(g) == 1 and g[0].concept_key == "heart_failure" and "no candidate codes" in g[0].message.lower()


def test_model_reported_gaps_are_separate_and_unverified():
    gaps = run_gaps([], [], ["heart_failure"], model_missing=["Heart failure is not documented in DOC-002."], check_absence=False)
    g = [x for x in gaps if x.kind == GapKind.MODEL_REPORTED]
    assert len(g) == 1
    assert g[0].derived_from_verified_text is False and g[0].source == "model_reported"
    assert g[0].concept_key == "heart_failure" and g[0].evidence_ids == []


def test_identical_gaps_across_findings_are_merged_with_all_their_findings():
    e1 = ev("EV-1", "diabetic_ckd", "Type 2 diabetes mellitus, stable.", A.ACTIVE)
    e2 = ev("EV-2", "diabetic_ckd", "Type 2 diabetes mellitus, controlled.", A.ACTIVE)
    gaps = run_gaps([finding("F-01", "diabetic_ckd", Coverage.PARTIALLY_SUPPORTED, ["EV-1"]),
                     finding("F-02", "diabetic_ckd", Coverage.PARTIALLY_SUPPORTED, ["EV-2"])], [e1, e2], ["diabetic_ckd"])
    missing = [g for g in gaps if g.kind == GapKind.MISSING_REQUIRED_ELEMENT]
    assert len(missing) == 1 and missing[0].finding_ids == ["F-01", "F-02"] and missing[0].evidence_ids == ["EV-1", "EV-2"]


def test_gap_ids_are_stable_and_sequential():
    e = ev("EV-1", "diabetic_ckd", "Type 2 diabetes mellitus, stable.", A.ACTIVE)
    gaps = run_gaps([finding("F-01", "diabetic_ckd", Coverage.PARTIALLY_SUPPORTED, ["EV-1"])], [e], ["diabetic_ckd", "heart_failure"])
    assert [g.gap_id for g in gaps] == [f"GAP-{i:02d}" for i in range(1, len(gaps) + 1)]


# ----------------------------------------------------------------- code lookups (unit)
def _lookup_tool(output, status=ToolStatus.OK):
    return ToolResult(tool_call_id="tc_9", tool_name="icd10_lookup", status=status, inputs={"concept_label": "Heart failure"},
                      output=output, error=None, duration_ms=1, attempts=1, note="n")


def test_every_lookup_candidate_is_kept_with_its_validation_and_listing_state():
    output = {"candidates": [
        {"code": "I50.23", "description": "Acute on chronic systolic heart failure", "match_score": 0.9, "specificity_supported": True,
         "missing_required_terms": [], "excluded_by_terms": [], "matched_terms": ["heart failure"], "why_retrieved": "w1"},
        {"code": "I50.22", "description": "Chronic systolic heart failure", "match_score": 0.8, "specificity_supported": False,
         "missing_required_terms": [], "excluded_by_terms": ["acute"], "matched_terms": ["heart failure"], "why_retrieved": "w2"},
        {"code": "I50.9", "description": "Heart failure, unspecified", "match_score": 0.6, "specificity_supported": False,
         "missing_required_terms": ["systolic"], "excluded_by_terms": [], "matched_terms": [], "why_retrieved": "w3"},
    ], "validated": False, "note": "n"}
    shown = [CandidateCode(code="I50.23", description="d", concept_key="heart_failure", finding_id="F-01", source_tool_call_id="tc_9",
                           lookup_score=0.9, specificity_supported=True, suggested_by_model=True)]
    lk = derive_code_lookups([_lookup_tool(output)], [CONCEPTS["heart_failure"]], [finding("F-01", "heart_failure", Coverage.SUPPORTED, [])], shown)
    assert len(lk) == 1 and lk[0].lookup_status == ToolStatus.OK
    by = {c.code: c for c in lk[0].candidates}
    assert set(by) == {"I50.23", "I50.22", "I50.9"}, "rejected candidates are shown, not dropped"
    assert by["I50.23"].validation == CodeValidation.KEYWORD_RULES_PASSED and by["I50.23"].listed_as_candidate and by["I50.23"].suggested_by_model
    assert by["I50.22"].validation == CodeValidation.EXCLUDED_BY_TERM and not by["I50.22"].listed_as_candidate
    assert by["I50.9"].validation == CodeValidation.SPECIFICITY_NOT_SHOWN and by["I50.9"].missing_required_terms == ["systolic"]
    assert by["I50.23"].finding_ids == ["F-01"]


def test_failed_lookup_has_no_candidates_and_keeps_the_error():
    lk = derive_code_lookups([_lookup_tool(None, ToolStatus.ERROR)], [CONCEPTS["heart_failure"]], [], [])
    assert lk[0].lookup_status == ToolStatus.ERROR and lk[0].candidates == [] and lk[0].error is None


# ----------------------------------------------------------------- integration (real pipeline, synthetic corpus)
@pytest.fixture()
def client():
    with TestClient(create_app(AppState(make_settings(), db=Database(":memory:")))) as c:
        yield c


def analyze(client, query, patient="P-1001", **extra):
    r = client.post("/api/cases/analyze", json={"query": query, "patient_id": patient, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def verified_ids(case):
    return {e["evidence_id"] for e in case["evidence"] if e["verified"]}


def test_gap_evidence_is_always_verified_evidence_of_the_same_case(client):
    for q in ["Is heart failure an active condition for this patient?",
              "Does the patient have type 2 diabetes with diabetic chronic kidney disease? Suggest ICD-10 codes.",
              "Is COPD documented?"]:
        case = analyze(client, q)
        for g in case["gaps"]:
            assert set(g["evidence_ids"]) <= verified_ids(case), g["gap_id"]


def test_no_gap_or_lookup_text_contains_a_generated_code_or_description(client):
    case = analyze(client, "Is heart failure an active condition for this patient?")
    for g in case["gaps"]:
        text = " ".join([g["message"], g["insufficiency"], g.get("clarification") or ""])
        assert not CODE_PATTERN.search(text), g["message"]
        assert not any(d in text for d in ICD_DESCRIPTIONS)


def test_every_code_in_code_lookups_comes_from_the_lookup_table(client):
    case = analyze(client, "Is heart failure an active condition for this patient?")
    for lk in case["code_lookups"]:
        for c in lk["candidates"]:
            assert c["code"] in ICD_CODES
            assert c["description"] in ICD_DESCRIPTIONS


def test_candidate_codes_are_unchanged_and_are_a_subset_of_the_lookup(client):
    case = analyze(client, "Does the patient have type 2 diabetes with diabetic chronic kidney disease? Suggest ICD-10 codes.")
    listed = {c["code"] for c in case["candidate_codes"]}
    looked = {c["code"]: c for lk in case["code_lookups"] for c in lk["candidates"]}
    assert listed and listed <= set(looked)
    assert all(looked[c]["listed_as_candidate"] and looked[c]["validation"] in {"KEYWORD_RULES_PASSED", "OFFICIAL_RULES_MET"}
               for c in listed)


def test_rejected_candidate_is_visible_with_the_reason(client):
    case = analyze(client, "Is heart failure an active condition for this patient?")
    lk = [l for l in case["code_lookups"] if l["concept_key"] == "heart_failure"][0]
    rejected = [c for c in lk["candidates"] if not c["listed_as_candidate"]]
    assert all(c["validation"] in {"EXCLUDED_BY_TERM", "SPECIFICITY_NOT_SHOWN", "OFFICIAL_SPECIFICITY_INSUFFICIENT"}
               and c["why_retrieved"] for c in rejected)


def test_lookup_failure_is_a_gap_and_produces_no_codes(client):
    case = analyze(client, "Is heart failure an active condition for this patient?", fault="tool_error")
    lk = [l for l in case["code_lookups"] if l["concept_key"] == "heart_failure"]
    assert lk and lk[0]["lookup_status"] == "ERROR" and lk[0]["candidates"] == []
    assert any(g["kind"] == "LOOKUP_NOT_COMPLETED" for g in case["gaps"])
    assert case["candidate_codes"] == []


def test_gaps_never_change_review_state_or_missing_information(client):
    """With and without a gap, the review state is decided by the same rules; the gap list is informational."""
    case = analyze(client, "Is COPD documented?")
    assert case["review_state"] == "ABSTAINED"
    assert any(g["kind"] == "NO_DOCUMENTATION_FOUND" for g in case["gaps"])
    assert case["missing_information"], "legacy strings are still produced"


def test_approving_a_finding_creates_no_code_level_decision_and_does_not_validate_codes(client):
    case = analyze(client, "Does the patient have type 2 diabetes with diabetic chronic kidney disease? Suggest ICD-10 codes.")
    before_codes = case["code_lookups"]
    fid = [f["finding_id"] for f in case["suggested_findings"] if f["approvable"]][0]
    r = client.post(f"/api/cases/{case['case_id']}/review",
                    json={"decision": "APPROVE", "reviewer_id": "tester", "note": "", "approved_finding_ids": [fid]})
    assert r.status_code == 200, r.text
    after = client.get(f"/api/cases/{case['case_id']}").json()
    assert after["code_lookups"] == before_codes, "approval must not alter the code lookup"
    assert set(ReviewDecision.model_fields) == set(after["review_decisions"][0].keys())
    assert after["review_state"] == "APPROVED_BY_REVIEWER"
    ov = client.get("/api/patients/P-1001/overview").json()
    codes = [c for g in ov["condition_groups"] for c in g["codes"] if c["case_id"] == case["case_id"]]
    assert codes and all(f["review_status"] == "FINDING_APPROVED_BY_REVIEWER" for c in codes for f in c["findings"])


def test_stored_case_without_the_new_fields_still_loads(client):
    case = analyze(client, "Is heart failure an active condition for this patient?")
    legacy = {k: v for k, v in case.items() if k not in ("gaps", "code_lookups")}
    parsed = CaseResult.model_validate(legacy)
    assert parsed.gaps == [] and parsed.code_lookups == []


def test_patient_view_gap_counts_do_not_change_condition_status(client):
    analyze(client, "Is heart failure an active condition for this patient?")
    ov = client.get("/api/patients/P-1001/overview").json()
    hf = [g for g in ov["condition_groups"] if g["concept_key"] == "heart_failure"][0]
    assert hf["status"] == "CONFLICTING"
    assert hf["gap_count"] == len(hf["gaps"]) and "codes" in hf
    assert ov["gaps_total"] == sum(g["gap_count"] for g in ov["condition_groups"])
    for g in ov["condition_groups"]:
        for gp in g["gaps"]:
            assert all(e["source_available"] is True for e in gp["evidence"]), "fresh analysis cites live documents only"


# ----------------------------------------------------------------- real pipeline, uploaded synthetic notes
@pytest.fixture()
def upload_client(tmp_path):
    from tests.pdf_fixtures import make_pdf
    state = AppState(make_settings(uploads_enabled=True, upload_dir=tmp_path / "u"), db=Database(tmp_path / "d.db"))
    with TestClient(create_app(state)) as c:
        yield c


def _upload(c, pid, text, date="2025-11-02"):
    from tests.pdf_fixtures import make_pdf
    r = c.post("/api/documents/upload", data={"patient_id": pid, "doc_type": "progress_note", "date": date, "title": "Synthetic note",
                                              "attested": "true"},
               files={"file": ("note.pdf", make_pdf([text]), "application/pdf")})
    assert r.status_code == 201 and r.json()["status"] == "INDEXED", r.text


def test_partially_supported_upload_yields_a_missing_element_gap_with_its_citation(upload_client):
    # The note names diabetic kidney disease but not chronic kidney disease, so the CKD lexicon element is absent.
    _upload(upload_client, "P-1011", "PROGRESS NOTE (SYNTHETIC)\nAssessment: Diabetic kidney disease is stable.")
    case = analyze(upload_client, "Does the patient have type 2 diabetes with diabetic chronic kidney disease?", "P-1011")
    assert any(f["coverage"] == "PARTIALLY_SUPPORTED" for f in case["suggested_findings"]), case["suggested_findings"]
    gaps = [g for g in case["gaps"] if g["kind"] == "MISSING_REQUIRED_ELEMENT"]
    assert gaps and gaps[0]["derived_from_verified_text"] is True
    assert "chronic_kidney_disease" in gaps[0]["missing_elements"]
    assert gaps[0]["evidence_ids"] and set(gaps[0]["evidence_ids"]) <= verified_ids(case)
    assert case["candidate_codes"] == [] or all(c["code"] for c in case["candidate_codes"])


def test_problem_list_only_upload_yields_a_problem_list_gap(upload_client):
    _upload(upload_client, "P-1012", "PROBLEM LIST:\nType 2 diabetes mellitus with diabetic chronic kidney disease, active.",
            date="2025-11-03")
    case = analyze(upload_client, "Does the patient have type 2 diabetes with diabetic chronic kidney disease?", "P-1012")
    assert any(g["kind"] == "PROBLEM_LIST_ONLY" for g in case["gaps"]), [g["kind"] for g in case["gaps"]]
    assert case["candidate_codes"] == [], "problem-list-only support must not produce candidate codes (existing rule)"
