"""P1.1 integration audit: deleted-source integrity and review-decision synchronisation.

Synthetic uploads only. Each test builds its own database under tmp_path. Approval rules are not changed by these tests;
they check that the existing rules are applied consistently everywhere a reviewer decision is shown.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.app_state import AppState
from app.storage.db import Database
from tests.conftest import make_settings
from tests.pdf_fixtures import make_pdf

DIAB_Q = "Does the patient have type 2 diabetes with diabetic chronic kidney disease?"
HTN_Q = "Does the patient have hypertension?"


@pytest.fixture()
def world(tmp_path):
    state = AppState(make_settings(uploads_enabled=True, upload_dir=tmp_path / "u"), db=Database(tmp_path / "d.db"))
    with TestClient(create_app(state)) as c:
        yield c, state


def upload(c, pid, text, title, date="2025-11-02"):
    r = c.post("/api/documents/upload", data={"patient_id": pid, "doc_type": "progress_note", "date": date, "title": title,
                                              "attested": "true"},
               files={"file": ("note.pdf", make_pdf([text]), "application/pdf")})
    assert r.status_code == 201 and r.json()["status"] == "INDEXED", r.text
    return r.json()["doc_id"]


def analyze(c, query, pid):
    r = c.post("/api/cases/analyze", json={"query": query, "patient_id": pid})
    assert r.status_code == 200, r.text
    return r.json()


def seed(c):
    """Patient P-1011: note A gives a partially supported diabetic-CKD finding with a missing-element gap; note B gives an
    unrelated, separately supported hypertension finding."""
    doc_a = upload(c, "P-1011", "PROGRESS NOTE (SYNTHETIC)\nAssessment: Diabetic kidney disease is stable.", "Synthetic note A")
    doc_b = upload(c, "P-1011", "PROGRESS NOTE (SYNTHETIC)\nAssessment: Hypertension is stable on current therapy.",
                   "Synthetic note B", date="2025-11-05")
    return doc_a, doc_b


# ------------------------------------------------------------------ 1. deleted-source integrity (backend)
def test_gap_evidence_from_a_deleted_source_is_marked_unavailable_and_nothing_else_changes(world):
    c, state = world
    doc_a, doc_b = seed(c)
    diab = analyze(c, DIAB_Q, "P-1011")
    htn = analyze(c, HTN_Q, "P-1011")
    gap = next(g for g in diab["gaps"] if g["kind"] == "MISSING_REQUIRED_ELEMENT")
    assert gap["evidence_ids"], "precondition: the gap holds verified evidence from note A"
    assert all(e["doc_id"] == doc_a for e in diab["evidence"] if e["evidence_id"] in gap["evidence_ids"])
    htn_ids = [e["evidence_id"] for e in htn["evidence"] if e["doc_id"] == doc_b and e["verified"]]
    assert htn_ids, "precondition: hypertension finding cites note B"

    assert c.delete(f"/api/documents/{doc_a}").status_code == 200

    # The stored case keeps its audit trail, but every citation to the deleted note is marked unavailable.
    reloaded = c.get(f"/api/cases/{diab['case_id']}").json()
    flags = {e["doc_id"]: e["source_available"] for e in reloaded["evidence"]}
    assert flags.get(doc_a) is False, "deleted-source evidence must be marked source_available=false"
    kept = c.get(f"/api/cases/{htn['case_id']}").json()
    assert all(e["source_available"] is True for e in kept["evidence"] if e["doc_id"] == doc_b), "unrelated evidence stays intact"

    # The Patient Record's gap view carries the same flag, and its excerpt is not presented as valid.
    ov = c.get("/api/patients/P-1011/overview").json()
    gaps = [gp for g in ov["condition_groups"] for gp in g["gaps"] if gp["kind"] == "MISSING_REQUIRED_ELEMENT"]
    assert gaps and all(e["source_available"] is False for gp in gaps for e in gp["evidence"] if e["doc_id"] == doc_a)
    assert all(e["verified"] is True and e["quote"] for gp in gaps for e in gp["evidence"]), "gap excerpts are verified and carry their text"
    assert ov["deleted_source_citations"] >= 1


def test_deleted_source_cannot_be_retrieved_and_is_not_cited_by_a_new_analysis(world):
    c, state = world
    doc_a, doc_b = seed(c)
    assert c.delete(f"/api/documents/{doc_a}").status_code == 200
    assert c.get(f"/api/documents/{doc_a}").status_code == 404
    assert doc_a not in {d["doc_id"] for d in c.get("/api/documents").json()}
    # No chunk of the deleted note remains in the live index (no stale entry).
    assert not [ch for ch in state.store.all_chunks() if ch.doc_id == doc_a]
    ret = c.post("/api/retrieve", json={"query": "diabetic kidney disease stable", "patient_id": "P-1011"}).json()
    assert all(h["chunk"]["doc_id"] != doc_a for h in ret["hits"])
    fresh = analyze(c, DIAB_Q, "P-1011")
    assert all(e["doc_id"] != doc_a for e in fresh["evidence"]), "a new analysis must not cite the deleted note"


def test_approval_of_a_finding_citing_a_deleted_source_is_blocked_and_recorded(world):
    c, state = world
    doc_a, doc_b = seed(c)
    diab = analyze(c, DIAB_Q, "P-1011")
    fid = [f["finding_id"] for f in diab["suggested_findings"] if f["approvable"]][0]
    assert c.delete(f"/api/documents/{doc_a}").status_code == 200
    r = c.post(f"/api/cases/{diab['case_id']}/review",
               json={"decision": "APPROVE", "reviewer_id": "reviewer_01", "note": "", "approved_finding_ids": [fid]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "APPROVAL_BLOCKED", r.text
    after = c.get(f"/api/cases/{diab['case_id']}").json()
    assert after["review_state"] != "APPROVED_BY_REVIEWER" and after["review_decisions"] == []


def test_stored_case_api_and_patient_record_agree_about_a_deleted_source(world):
    c, state = world
    doc_a, doc_b = seed(c)
    diab = analyze(c, DIAB_Q, "P-1011")
    assert c.delete(f"/api/documents/{doc_a}").status_code == 200
    case = c.get(f"/api/cases/{diab['case_id']}").json()
    ov = c.get("/api/patients/P-1011/overview").json()
    case_deleted = {e["evidence_id"] for e in case["evidence"] if e["source_available"] is False}
    pr_deleted = {e["evidence_id"] for g in ov["condition_groups"] for gp in g["gaps"] for e in gp["evidence"] if e["source_available"] is False}
    assert pr_deleted and pr_deleted <= case_deleted


# ------------------------------------------------------------------ 2. review decisions stay consistent across views
def _queue_ids(c):
    return {x["case_id"] for x in c.get("/api/review-queue").json()}


def test_approval_is_reflected_everywhere_and_is_not_repeatable(world):
    c, state = world
    seed(c)
    htn = analyze(c, HTN_Q, "P-1011")
    cid = htn["case_id"]
    assert cid in _queue_ids(c)
    assert cid in {p["case_id"] for p in c.get("/api/patients/P-1011/overview").json()["pending_reviews"]}
    fid = [f["finding_id"] for f in htn["suggested_findings"] if f["approvable"]][0]
    body = {"decision": "APPROVE", "reviewer_id": "reviewer_01", "note": "", "approved_finding_ids": [fid]}
    r = c.post(f"/api/cases/{cid}/review", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["review_state"] == "APPROVED_BY_REVIEWER"
    # Repeated submission (double-click or refresh and resubmit) is refused, and the record does not change.
    again = c.post(f"/api/cases/{cid}/review", json=body)
    assert again.status_code in (400, 409), again.status_code
    reject = c.post(f"/api/cases/{cid}/review", json={"decision": "REJECT", "reviewer_id": "reviewer_01", "note": "changed my mind"})
    assert reject.status_code in (400, 409)
    stored = c.get(f"/api/cases/{cid}").json()
    assert stored["review_state"] == "APPROVED_BY_REVIEWER"
    assert len(stored["review_decisions"]) == 1, "exactly one decision is recorded"
    # Queue, patient handoff and patient record all agree.
    assert cid not in _queue_ids(c)
    ov = c.get("/api/patients/P-1011/overview").json()
    assert cid not in {p["case_id"] for p in ov["pending_reviews"]}
    assert ov["decided_cases"] == 1
    hyp = [g for g in ov["condition_groups"] if "hypert" in g["label"].lower()]
    assert hyp and any(f["case_id"] == cid and f["review_state"] == "APPROVED_BY_REVIEWER" for f in hyp[0]["findings"])


def test_rejection_is_reflected_everywhere_and_cannot_be_overturned(world):
    c, state = world
    seed(c)
    htn = analyze(c, HTN_Q, "P-1011")
    cid = htn["case_id"]
    r = c.post(f"/api/cases/{cid}/review", json={"decision": "REJECT", "reviewer_id": "reviewer_01", "note": "Not clinically relevant."})
    assert r.status_code == 200 and r.json()["review_state"] == "REJECTED_BY_REVIEWER"
    fid = [f["finding_id"] for f in htn["suggested_findings"] if f["approvable"]][0]
    late = c.post(f"/api/cases/{cid}/review", json={"decision": "APPROVE", "reviewer_id": "reviewer_01", "note": "", "approved_finding_ids": [fid]})
    assert late.status_code in (400, 409)
    assert cid not in _queue_ids(c)
    ov = c.get("/api/patients/P-1011/overview").json()
    assert ov["decided_cases"] == 1 and cid not in {p["case_id"] for p in ov["pending_reviews"]}
    hyp = [g for g in ov["condition_groups"] if "hypert" in g["label"].lower()][0]
    assert any(f["case_id"] == cid and f["review_state"] == "REJECTED_BY_REVIEWER" for f in hyp["findings"])


def test_approval_is_still_blocked_for_abstained_cases(world):
    c, state = world
    seed(c)
    copd = analyze(c, "Is COPD documented?", "P-1011")
    assert copd["review_state"] == "ABSTAINED"
    r = c.post(f"/api/cases/{copd['case_id']}/review",
               json={"decision": "APPROVE", "reviewer_id": "reviewer_01", "note": "", "approved_finding_ids": ["F-01"]})
    assert r.status_code in (400, 409)
    assert c.get(f"/api/cases/{copd['case_id']}").json()["review_state"] == "ABSTAINED"


def test_decision_history_is_ordered_and_complete(world):
    c, state = world
    seed(c)
    htn = analyze(c, HTN_Q, "P-1011")
    cid = htn["case_id"]
    fid = [f["finding_id"] for f in htn["suggested_findings"] if f["approvable"]][0]
    c.post(f"/api/cases/{cid}/review", json={"decision": "APPROVE", "reviewer_id": "reviewer_01", "note": "", "approved_finding_ids": [fid]})
    hist = c.get(f"/api/cases/{cid}").json()["review_decisions"]
    assert [h["decision"] for h in hist] == ["APPROVE"] and hist[0]["approved_finding_ids"] == [fid]
    assert hist[0]["reviewer_id"] == "reviewer_01" and hist[0]["decided_at"]


# ------------------------------------------------------------------ 4. gaps never create or relabel a condition
def test_gap_without_a_finding_for_its_condition_is_case_level_not_a_condition(world):
    c, state = world
    seed(c)
    before = {g["concept_key"] for g in c.get("/api/patients/P-1011/overview").json()["condition_groups"]}
    copd = analyze(c, "Is COPD documented?", "P-1011")
    assert any(g["kind"] == "NO_DOCUMENTATION_FOUND" for g in copd["gaps"])
    ov = c.get("/api/patients/P-1011/overview").json()
    assert {g["concept_key"] for g in ov["condition_groups"]} == before, "no condition may be created from a gap"
    assert "copd" not in {g["concept_key"] for g in ov["condition_groups"]}
    assert any(gp["case_id"] == copd["case_id"] and gp["kind"] == "NO_DOCUMENTATION_FOUND" for gp in ov["case_gaps"])
    assert ov["gaps_total"] == sum(g["gap_count"] for g in ov["condition_groups"]) + len(ov["case_gaps"])


def test_gap_tied_to_a_finding_of_the_same_analysis_attaches_to_its_condition(world):
    c, state = world
    seed(c)
    diab = analyze(c, DIAB_Q, "P-1011")
    ov = c.get("/api/patients/P-1011/overview").json()
    group = [g for g in ov["condition_groups"] if g["concept_key"] == "diabetic_ckd"][0]
    assert any(gp["kind"] == "MISSING_REQUIRED_ELEMENT" and gp["case_id"] == diab["case_id"] for gp in group["gaps"])
    assert group["status"] == "PARTIALLY_SUPPORTED", "attaching a gap must not change the condition status"
    assert not any(gp["kind"] == "MISSING_REQUIRED_ELEMENT" for gp in ov["case_gaps"])


def test_model_reported_text_is_never_attached_to_a_condition(world):
    c, state = world
    seed(c)
    diab = analyze(c, DIAB_Q, "P-1011")
    ov = c.get("/api/patients/P-1011/overview").json()
    attached = [gp for g in ov["condition_groups"] for gp in g["gaps"] if gp["kind"] == "MODEL_REPORTED"]
    assert attached == [] and all(gp["derived_from_verified_text"] is False for gp in ov["case_gaps"] if gp["kind"] == "MODEL_REPORTED")
