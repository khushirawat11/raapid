"""Source-deletion visibility. Deleting an uploaded source must:
- keep the recorded review decision (audit history is never rewritten),
- mark the affected case SOURCE_UNAVAILABLE with the missing document ids (read-only, derived at read time),
- leave the approval gate unchanged: a finding that cites a deleted source still cannot be newly approved (409).
Synthetic data only."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.app_state import AppState
from app.storage.db import Database
from tests.conftest import make_settings
from tests.pdf_fixtures import make_pdf

NOTE = ("Type 2 diabetes mellitus with diabetic chronic kidney disease, poorly controlled and active, HbA1c 9.8%. "
        "Continue current diabetes therapy and renal monitoring.")
DIABETIC_CKD = "Does the patient have type 2 diabetes with diabetic chronic kidney disease?"
META = {"patient_id": "P-1031", "doc_type": "progress_note", "date": "2025-03-04", "title": "Synthetic visibility test note"}


@pytest.fixture()
def client(tmp_path):
    state = AppState(make_settings(uploads_enabled=True, upload_dir=tmp_path / "uploads"), db=Database(tmp_path / "c.db"))
    with TestClient(create_app(state)) as c:
        yield c


def analyze(c, query, patient_id):
    r = c.post("/api/cases/analyze", json={"query": query, "patient_id": patient_id})
    assert r.status_code == 200, r.text
    return r.json()


def approve(c, case_id, finding_ids):
    return c.post(f"/api/cases/{case_id}/review", json={"decision": "APPROVE", "reviewer_id": "rev1",
                                                        "note": "evidence checked", "approved_finding_ids": finding_ids})


def test_synthetic_only_case_reports_all_sources_available(client):
    case = analyze(client, "Is heart failure an active condition for this patient?", "P-1001")
    body = client.get(f"/api/cases/{case['case_id']}").json()
    assert body["source_status"] == "ALL_SOURCES_AVAILABLE"
    assert body["unavailable_source_doc_ids"] == []


def test_deleting_a_cited_source_is_visible_and_keeps_the_recorded_decision(client):
    up = client.post("/api/documents/upload", data={**META, "attested": "true"},
                     files={"file": ("note.pdf", make_pdf([NOTE]), "application/pdf")})
    assert up.status_code == 201 and up.json()["status"] == "INDEXED", up.text
    doc_id = up.json()["doc_id"]

    case = analyze(client, DIABETIC_CKD, "P-1031")
    assert case["review_state"] == "READY_FOR_REVIEW", case
    fid = case["suggested_findings"][0]["finding_id"]
    ok = approve(client, case["case_id"], [fid])
    assert ok.status_code == 200 and ok.json()["review_state"] == "APPROVED_BY_REVIEWER", ok.text
    decisions_before = ok.json()["review_decisions"]
    assert len(decisions_before) == 1

    assert client.delete(f"/api/documents/{doc_id}").status_code == 200

    after = client.get(f"/api/cases/{case['case_id']}").json()
    assert after["source_status"] == "SOURCE_UNAVAILABLE"
    assert doc_id in after["unavailable_source_doc_ids"]
    assert after["review_state"] == "APPROVED_BY_REVIEWER"          # the decision is not rewritten
    assert after["review_decisions"] == decisions_before             # the audit record is unchanged

    listed = {c["case_id"]: c for c in client.get("/api/cases").json()}
    assert listed[case["case_id"]]["source_status"] == "SOURCE_UNAVAILABLE"
    assert doc_id in listed[case["case_id"]]["unavailable_source_doc_ids"]


def test_a_new_approval_citing_a_deleted_source_is_still_blocked(client):
    up = client.post("/api/documents/upload", data={**META, "attested": "true"},
                     files={"file": ("note.pdf", make_pdf([NOTE]), "application/pdf")})
    assert up.status_code == 201 and up.json()["status"] == "INDEXED", up.text
    doc_id = up.json()["doc_id"]

    # Two cases built from the same evidence: one is approved before deletion, the other stays awaiting review.
    approved = analyze(client, DIABETIC_CKD, "P-1031")
    pending = analyze(client, DIABETIC_CKD, "P-1031")
    assert pending["review_state"] == "READY_FOR_REVIEW"
    assert approve(client, approved["case_id"], [approved["suggested_findings"][0]["finding_id"]]).status_code == 200

    assert client.delete(f"/api/documents/{doc_id}").status_code == 200

    fid = pending["suggested_findings"][0]["finding_id"]
    blocked = approve(client, pending["case_id"], [fid])
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "APPROVAL_BLOCKED"
    still = client.get(f"/api/cases/{pending['case_id']}").json()
    assert still["review_state"] == "READY_FOR_REVIEW"
    assert still["review_decisions"] == []
    assert still["source_status"] == "SOURCE_UNAVAILABLE"
