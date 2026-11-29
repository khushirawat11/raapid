"""Coding-detail notes (Fix B): an official coding rule reports a required specificity element as not documented.

The note is display-only. It must never change review_state, approval, abstention or the candidate codes (Fix A keeps
an insufficient code non-suggestable). It must never name a code or invent the missing element. Synthetic data only;
each case uses a fresh synthetic patient id so the bundled corpus cannot change the result.
"""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from app.agents.gaps import coding_documentation_notes
from app.main import create_app
from app.schemas.models import ToolResult, ToolStatus
from app.services.app_state import AppState
from app.storage.db import Database
from tests.conftest import make_settings
from tests.pdf_fixtures import make_pdf

DIABETES_Q = "Does the patient have type 2 diabetes with diabetic chronic kidney disease?"
HF_Q = "Is heart failure an active condition for this patient?"
# The synthetic report (DOC-204 wording): diabetes with CKD, no CKD stage stated.
REPORT = ("Type 2 diabetes mellitus with diabetic chronic kidney disease, poorly controlled and active, HbA1c 9.8 percent. "
          "Continue current diabetes therapy and renal monitoring.")
CODE_LIKE = re.compile(r"\b[A-TV-Z]\d{2}(\.\d{1,2})?\b")  # ICD-10-CM shaped tokens, e.g. E11.22, N18.9


@pytest.fixture()
def client(tmp_path):
    state = AppState(make_settings(uploads_enabled=True, upload_dir=tmp_path / "uploads"), db=Database(tmp_path / "c.db"))
    with TestClient(create_app(state)) as c:
        yield c


def upload_and_analyse(c, patient: str, text: str, query: str):
    up = c.post("/api/documents/upload", data={"patient_id": patient, "doc_type": "progress_note", "date": "2025-03-04",
                                               "title": "Synthetic coding-note test", "attested": "true"},
                files={"file": ("synthetic.pdf", make_pdf([text]), "application/pdf")})
    assert up.status_code == 201 and up.json()["status"] == "INDEXED", up.text
    r = c.post("/api/cases/analyze", json={"query": query, "patient_id": patient})
    assert r.status_code == 200, r.text
    return r.json()


def coding_notes(body):
    return [m for m in body["missing_information"] if m.startswith("Coding detail not documented")]


def test_synthetic_report_reports_the_missing_stage_without_changing_the_decision(client):
    body = upload_and_analyse(client, "P-9001", REPORT, DIABETES_Q)
    # the missing stage is reported to the reviewer
    notes = coding_notes(body)
    assert len(notes) == 1
    assert "'Type 2 diabetes with diabetic chronic kidney disease'" in notes[0]
    assert "CKD stage" in notes[0] and "not suggested" in notes[0]
    assert not CODE_LIKE.search(notes[0]), "the note must not name a code"
    # the decision is unchanged: still ready for review, finding still supported and approvable, no abstention
    assert body["review_state"] == "READY_FOR_REVIEW"
    assert body["abstention_reason"] is None
    f = body["suggested_findings"][0]
    assert f["coverage"] == "SUPPORTED" and f["approvable"] is True
    # no code is suggestable without the stage (Fix A): the insufficient lookup stays visible only as a lookup
    assert body["candidate_codes"] == []
    statuses = {c["validation"] for lk in body["code_lookups"] for c in lk["candidates"]}
    assert "OFFICIAL_SPECIFICITY_INSUFFICIENT" in statuses


def test_a_stated_stage_adds_no_coding_note_and_the_code_is_suggestable(client):
    # the stage must be in the same sentence as the diagnosis: the official rules judge the cited evidence text
    staged = REPORT.replace("with diabetic chronic kidney disease,", "with diabetic chronic kidney disease, stage 3b,")
    body = upload_and_analyse(client, "P-9002", staged, DIABETES_Q)
    assert coding_notes(body) == []
    assert body["review_state"] == "READY_FOR_REVIEW"
    assert any(c["code"] == "E11.22" and c["specificity_supported"] for c in body["candidate_codes"])


def test_two_stages_adds_no_coding_note_because_the_stage_needs_a_human_decision(client):
    both = REPORT.replace("with diabetic chronic kidney disease,", "with diabetic chronic kidney disease, stage 3a and stage 4,")
    body = upload_and_analyse(client, "P-9003", both, DIABETES_Q)
    assert coding_notes(body) == []
    # Review state is decided by findings, flags and missing_information, not by coding results. Pinned as observed:
    # the finding is supported, so the case stays ready for a human reviewer, and no code is suggested.
    assert body["review_state"] == "READY_FOR_REVIEW"
    assert body["candidate_codes"] == []


def test_heart_failure_missing_acuity_is_reported_but_no_code_is_suggested(client):
    body = upload_and_analyse(client, "P-9004", "Assessment: Heart failure, ongoing, on carvedilol.", HF_Q)
    notes = coding_notes(body)
    assert len(notes) == 1 and "acuity" in notes[0].lower() and "not suggested" in notes[0]
    assert not CODE_LIKE.search(notes[0])
    assert body["candidate_codes"] == []


def test_approval_stays_open_and_is_not_gated_by_the_note(client):
    body = upload_and_analyse(client, "P-9005", REPORT, DIABETES_Q)
    assert coding_notes(body)
    fid = body["suggested_findings"][0]["finding_id"]
    r = client.post(f"/api/cases/{body['case_id']}/review",
                    json={"decision": "APPROVE", "reviewer_id": "rev1", "note": "evidence checked", "approved_finding_ids": [fid]})
    assert r.status_code == 200 and r.json()["review_state"] == "APPROVED_BY_REVIEWER"


def test_no_note_when_the_condition_is_not_documented(client):
    body = upload_and_analyse(client, "P-9006", "Type 2 diabetes mellitus, HbA1c 7.0 percent. No kidney findings recorded.", DIABETES_Q)
    assert coding_notes(body) == []


def _tool(name, status, output, concept="Type 2 diabetes with diabetic chronic kidney disease", tid="t1"):
    return ToolResult(tool_call_id=tid, tool_name=name, status=status, inputs={"concept_label": concept}, output=output,
                      error=None, duration_ms=1.0, attempts=1, note="test")


INSUFFICIENT = {"coding_status": "SPECIFICITY_INSUFFICIENT", "missing_elements": ["stage"],
                "missing_element_labels": {"stage": "CKD stage (1, 2, 3a, 3b, 4, 5 or ESRD)"}}


def test_notes_are_built_only_from_official_insufficient_icd_lookups():
    tools = [
        _tool("icd10_lookup", ToolStatus.OK, INSUFFICIENT),
        _tool("icd10_lookup", ToolStatus.OK, INSUFFICIENT, tid="t2"),                    # duplicate: deduplicated
        _tool("icd10_lookup", ToolStatus.OK, {"coding_status": "CANDIDATE_FOUND", "missing_elements": []}, tid="t3"),
        _tool("policy_eligibility_check", ToolStatus.OK, INSUFFICIENT, tid="t4"),         # not an ICD lookup
        _tool("icd10_lookup", ToolStatus.TIMEOUT, None, tid="t5"),                         # no output
    ]
    notes = coding_documentation_notes(tools)
    assert len(notes) == 1
    assert notes[0].startswith("Coding detail not documented for 'Type 2 diabetes with diabetic chronic kidney disease': CKD stage")
    assert "not suggested until this is documented" in notes[0]


@pytest.mark.parametrize("output", [
    {"coding_status": "HUMAN_REVIEW_REQUIRED", "missing_elements": [], "missing_element_labels": {}},
    {"coding_status": "NO_MATCHING_CANDIDATE", "missing_elements": ["stage"], "missing_element_labels": {"stage": "CKD stage"}},
    {"coding_status": "SPECIFICITY_INSUFFICIENT", "missing_elements": [], "missing_element_labels": {}},
])
def test_no_note_for_other_statuses_or_without_a_named_element(output):
    assert coding_documentation_notes([_tool("icd10_lookup", ToolStatus.OK, output)]) == []


def test_note_falls_back_to_the_element_key_when_no_label_is_given():
    notes = coding_documentation_notes([_tool("icd10_lookup", ToolStatus.OK,
                                              {"coding_status": "SPECIFICITY_INSUFFICIENT", "missing_elements": ["acuity"],
                                               "missing_element_labels": {}}, concept="Heart failure")])
    assert notes == ["Coding detail not documented for 'Heart failure': acuity. The more specific code is not suggested until this is documented."]
