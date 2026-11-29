"""Patient-level read models: endpoint contract, date ordering and labelling, citation spans, grouping, conflicts,
deleted-source handling and the reviewer handoff. Synthetic data only; uploads are generated in the test."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services import patient_view
from app.services.app_state import AppState
from app.storage.db import Database
from tests.conftest import make_settings
from tests.pdf_fixtures import make_pdf


def analyze(client, query, patient):
    r = client.post("/api/cases/analyze", json={"query": query, "patient_id": patient})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def client():
    with TestClient(create_app(AppState(make_settings(), db=Database(":memory:")))) as c:
        yield c


@pytest.fixture()
def upload_client(tmp_path):
    state = AppState(make_settings(uploads_enabled=True, upload_dir=tmp_path / "u"), db=Database(tmp_path / "d.db"))
    with TestClient(create_app(state)) as c:
        yield c


# ----------------------------------------------------------------- contract
def test_unknown_or_malformed_patient_is_not_found(client):
    for path in ("/api/patients/P-9999/overview", "/api/patients/P-9999/timeline", "/api/patients/nobody/overview"):
        r = client.get(path)
        assert r.status_code == 404, path


def test_patient_with_documents_but_no_analyses_has_empty_findings(client):
    ov = client.get("/api/patients/P-1002/overview").json()
    assert ov["documents"] >= 1 and ov["conditions"] == 0 and ov["condition_groups"] == [] and ov["cases"] == 0 and ov["pending_reviews"] == []
    tl = client.get("/api/patients/P-1002/timeline").json()
    assert tl["events"] and all(e["kind"] == "document" for e in tl["events"])


# ----------------------------------------------------------------- timeline
def test_timeline_is_ordered_by_document_date_and_labelled(client):
    tl = client.get("/api/patients/P-1001/timeline").json()
    dates = [e["date"] for e in tl["events"]]
    assert dates == sorted(dates)
    assert tl["date_basis"] == "document_date" and tl["coverage_note"]
    assert all(e["date_basis"] == "document_date" for e in tl["events"])
    assert not any("created_at" in e or "upload" in str(e).lower() for e in tl["events"]), "no upload time is ever a clinical date"


def test_timeline_evidence_points_to_the_exact_source_span(client):
    analyze(client, "Is heart failure an active condition for this patient?", "P-1001")
    tl = client.get("/api/patients/P-1001/timeline").json()
    evidence = [e for e in tl["events"] if e["kind"] == "evidence"]
    assert evidence, "analysed evidence should appear on the timeline"
    for e in evidence:
        doc = client.get(f"/api/documents/{e['doc_id']}").json()
        span = doc["text"][e["char_start"]:e["char_end"]]
        if e["verified"]:
            assert span.strip() == e["quote"].strip(), e
        assert e["source_available"] is True


def test_timeline_document_events_match_the_library(client):
    tl = client.get("/api/patients/P-1001/timeline").json()
    docs = {d["doc_id"]: d for d in client.get("/api/documents").json() if d["patient_id"] == "P-1001"}
    doc_events = {e["doc_id"]: e for e in tl["events"] if e["kind"] == "document"}
    assert set(doc_events) == set(docs)
    assert all(doc_events[k]["date"] == docs[k]["date"] for k in docs)


# ----------------------------------------------------------------- conditions and grouping
def test_conflicting_condition_shows_both_statements_with_dates_and_sources(client):
    analyze(client, "Is heart failure an active condition for this patient?", "P-1001")
    ov = client.get("/api/patients/P-1001/overview").json()
    hf = [g for g in ov["condition_groups"] if "heart" in g["label"].lower()]
    assert hf and hf[0]["status"] == "CONFLICTING"
    flag = hf[0]["contradictions"][0]
    assert "[" not in flag["summary"] and "'ACTIVE'" not in flag["summary"], "summary must be readable, not a list repr"
    assert len(flag["statements"]) >= 2
    assert all(s["doc_date"] and s["doc_id"] and s["quote"] for s in flag["statements"])
    assert all(s["source_available"] for s in flag["statements"])
    assert flag["requires_human_review"] is True and flag["resolution"] == "NOT_RESOLVED_BY_SYSTEM"


def test_grouping_keeps_each_findings_own_evidence(client):
    """Grouping must not merge findings: each finding keeps exactly the evidence spans the stored case gives it."""
    case = analyze(client, "Is heart failure an active condition for this patient?", "P-1001")
    ev_by_id = {e["evidence_id"]: e for e in case["evidence"]}
    expected = sorted(
        (f["coverage"], tuple(sorted((ev_by_id[i]["doc_id"], ev_by_id[i]["char_start"], ev_by_id[i]["char_end"])
                                     for i in f["evidence_ids"] if i in ev_by_id)))
        for f in case["suggested_findings"])
    ov = client.get("/api/patients/P-1001/overview").json()
    got = sorted(
        (f["coverage"], tuple(sorted((e["doc_id"], e["char_start"], e["char_end"]) for e in f["evidence"])))
        for g in ov["condition_groups"] for f in g["findings"] if f["case_id"] == case["case_id"])
    assert expected and got == expected


def test_status_vocabulary_never_calls_an_unsupported_finding_established():
    assert patient_view.COVERAGE_STATUS["UNSUPPORTED"] == "NOT_ESTABLISHED"
    assert patient_view.STATUS_ORDER.index("NOT_ESTABLISHED") < patient_view.STATUS_ORDER.index("SUPPORTED")


def test_handoff_lists_pending_reviews_and_never_approves(client):
    case = analyze(client, "Is heart failure an active condition for this patient?", "P-1001")
    ov = client.get("/api/patients/P-1001/overview").json()
    assert case["case_id"] in {p["case_id"] for p in ov["pending_reviews"]}
    assert ov["decided_cases"] == 0
    stored = client.get(f"/api/cases/{case['case_id']}").json()
    assert stored["review_state"] != "APPROVED_BY_REVIEWER" and stored["review_decisions"] == []


# ----------------------------------------------------------------- uploads, deletion and stale sources
def test_uploaded_document_is_dated_by_its_document_date_and_removed_on_delete(upload_client):
    c = upload_client
    pdf = make_pdf(["DISCHARGE SUMMARY (SYNTHETIC)\nAssessment: Type 2 diabetes mellitus with diabetic chronic kidney disease, stable."])
    r = c.post("/api/documents/upload", data={"patient_id": "P-1010", "doc_type": "discharge_summary", "date": "2025-11-02",
                                              "title": "Synthetic discharge", "attested": "true"},
               files={"file": ("synthetic.pdf", pdf, "application/pdf")})
    assert r.status_code == 201 and r.json()["status"] == "INDEXED", r.text
    doc_id = r.json()["doc_id"]
    tl = c.get("/api/patients/P-1010/timeline").json()
    doc_event = [e for e in tl["events"] if e["kind"] == "document"]
    assert len(doc_event) == 1 and doc_event[0]["date"] == "2025-11-02" and doc_event[0]["doc_id"] == doc_id
    analyze(c, "Does the patient have type 2 diabetes with diabetic chronic kidney disease?", "P-1010")
    assert any(e["doc_id"] == doc_id for e in c.get("/api/patients/P-1010/timeline").json()["events"])
    assert c.delete(f"/api/documents/{doc_id}").status_code == 200
    tl2 = c.get("/api/patients/P-1010/timeline")
    assert tl2.status_code == 404 or all(e["doc_id"] != doc_id or e.get("source_available") is False for e in tl2.json()["events"])
    ov = c.get("/api/patients/P-1010/overview").json()
    assert ov["deleted_source_citations"] >= 1
    deleted_ev = [e for g in ov["condition_groups"] for f in g["findings"] for e in f["evidence"] if e["doc_id"] == doc_id]
    assert deleted_ev and all(e["source_available"] is False for e in deleted_ev)


def test_patient_with_only_deleted_documents_is_handled_without_errors(upload_client):
    c = upload_client
    pdf = make_pdf(["PROGRESS NOTE (SYNTHETIC)\nAssessment: Chronic obstructive pulmonary disease, stable."])
    r = c.post("/api/documents/upload", data={"patient_id": "P-1011", "doc_type": "progress_note", "date": "2025-12-01",
                                              "title": "Synthetic COPD note", "attested": "true"},
               files={"file": ("copd.pdf", pdf, "application/pdf")})
    c.delete(f"/api/documents/{r.json()['doc_id']}")
    assert c.get("/api/patients/P-1011/overview").status_code == 404


def test_unverified_citation_never_becomes_a_dated_timeline_event(monkeypatch):
    """An unverifiable citation carries a placeholder date (1900-01-01). It must not appear on the timeline as a document date."""
    from types import SimpleNamespace

    unverified = SimpleNamespace(doc_id="DOC-999", chunk_id="DOC-999#c0", doc_date="1900-01-01", doc_type="unknown", section=None,
                                 quote="not a verbatim quote", char_start=0, char_end=0, concept_key="heart_failure",
                                 assertion=SimpleNamespace(value="MENTIONED"), verified=False)
    fake_case = SimpleNamespace(evidence=[unverified])
    monkeypatch.setattr(patient_view, "_patient_cases", lambda state, pid: [fake_case])
    state = SimpleNamespace(documents={}, db=None)
    monkeypatch.setattr(patient_view, "_patient_docs", lambda state, pid: [SimpleNamespace(date="2025-01-02", doc_id="DOC-001",
                                                                                           doc_type="progress_note", title="t", patient_id="P-1001")])
    tl = patient_view.timeline(state, "P-1001")
    assert not [e for e in tl["events"] if e["kind"] == "evidence"], "unverified evidence must not be a timeline event"
    assert not any(e["date"].startswith("1900") for e in tl["events"])
