"""P2C structured clinical reasoning: frozen expectations, invariants, decision rules, deleted sources and non-interference.

Synthetic data only. Unit tests build findings and evidence directly; integration tests run the real pipeline.
"""
from __future__ import annotations

import copy

import pytest
from fastapi.testclient import TestClient

from app.agents.assertion import clinical_status_of
from app.agents.reasoning import _temporal, build_reasoning
from app.evaluation.reasoning_eval import check_expectations, frozen_cases, invariant_violations, run_frozen
from app.knowledge.concepts import CONCEPTS
from app.main import create_app
from app.schemas.models import (AssertionStatus as A, CaseResult, ClinicalStatus, ConflictStatement, ContradictionFlag, Coverage,
                                EvidenceItem, Finding)
from app.services.app_state import AppState
from app.storage.db import Database
from tests.conftest import make_settings
from tests.pdf_fixtures import make_pdf


# ------------------------------------------------------------------ frozen expectations (written before implementation)
@pytest.fixture(scope="module")
def state():
    return AppState(make_settings(), db=Database(":memory:"))


def test_frozen_reasoning_expectations_are_met(state):
    res = run_frozen(state)
    assert res["total"] == len(frozen_cases())
    failed = [r for r in res["cases"] if not r["passed"]]
    assert not failed, failed


def test_no_invariant_is_violated_on_the_frozen_queries(state):
    assert run_frozen(state)["invariant_violations"] == []


# ------------------------------------------------------------------ decision rules (unit)
def ev(eid, status, verified=True, doc="DOC-001", date="2025-01-01", start=0, assertion=A.ACTIVE, section="ASSESSMENT", concept="heart_failure"):
    quote = "Heart failure, stable."
    return EvidenceItem(evidence_id=eid, doc_id=doc, chunk_id=f"{doc}#c0", patient_id="P-1001", doc_type="progress_note",
                        doc_date=date, section=section, concept_key=concept, quote=quote, char_start=start, char_end=start + len(quote),
                        similarity=0.5, assertion=assertion, verified=verified, origin="model_citation", clinical_status=status,
                        verification_note=None if verified else "quote is not a verbatim substring of the cited chunk")


def finding(fid, coverage, evidence_ids, conflicts=(), assertion=A.ACTIVE, concept="heart_failure", reasons=()):
    return Finding(finding_id=fid, concept_key=concept, label="Heart failure", assertion=assertion, model_claimed_assertion="ACTIVE",
                   coverage=coverage, coverage_reasons=list(reasons) or ["2 verified verbatim quote(s) from 2 document(s) cover all required elements."],
                   evidence_ids=list(evidence_ids), interpretation="i", rationale="r", conflict_flag_ids=list(conflicts),
                   approvable=coverage != Coverage.UNSUPPORTED)


def one(findings, evidence, flags=()):
    out = build_reasoning(findings, evidence, list(flags), [])
    assert len(out) == len(findings)
    return out


def test_conflict_is_conflicting_whatever_the_wording():
    e = [ev("EV-1", ClinicalStatus.ACTIVE)]
    f = finding("F-01", Coverage.SUPPORTED, ["EV-1"], conflicts=["CF-01"])
    assert one([f], e)[0].evidence_strength.value == "CONFLICTING"


def test_supported_when_verified_active_and_no_conflict():
    r = one([finding("F-01", Coverage.SUPPORTED, ["EV-1"])], [ev("EV-1", ClinicalStatus.ACTIVE)])[0]
    assert r.evidence_strength.value == "SUPPORTED" and r.supporting_evidence_ids == ["EV-1"]


def test_partial_when_coverage_is_partial():
    r = one([finding("F-01", Coverage.PARTIALLY_SUPPORTED, ["EV-1"])], [ev("EV-1", ClinicalStatus.UNSPECIFIED, assertion=A.MENTIONED)])[0]
    assert r.evidence_strength.value == "PARTIAL"


def test_negated_only_unsupported_is_historical_only_and_otherwise_not_established():
    neg = one([finding("F-01", Coverage.UNSUPPORTED, ["EV-1"], assertion=A.NEGATED)], [ev("EV-1", ClinicalStatus.NEGATED, assertion=A.NEGATED)])[0]
    assert neg.evidence_strength.value == "HISTORICAL_ONLY"
    none = one([finding("F-01", Coverage.UNSUPPORTED, ["EV-1"])], [ev("EV-1", ClinicalStatus.ACTIVE, verified=False)])[0]
    assert none.evidence_strength.value == "NOT_ESTABLISHED"


def test_evidence_strength_does_not_read_the_presentation_status():
    """Changing only clinical_status must not change the strength (it is a presentation label)."""
    f = finding("F-01", Coverage.SUPPORTED, ["EV-1"])
    a = one([f], [ev("EV-1", ClinicalStatus.ACTIVE)])[0].evidence_strength
    b = one([f], [ev("EV-1", ClinicalStatus.HISTORICAL)])[0].evidence_strength
    assert a == b


# ------------------------------------------------------------------ temporal status (unit)
def test_temporal_status_rules():
    assert _temporal([])[0].value == "NO_DATED_STATEMENT"
    assert _temporal([("2025-01-01", 0, ClinicalStatus.ACTIVE), ("2025-06-01", 0, ClinicalStatus.ACTIVE)])[0].value == "CURRENT_ACTIVE"
    assert _temporal([("2025-01-01", 0, ClinicalStatus.ACTIVE), ("2025-06-01", 0, ClinicalStatus.RESOLVED)])[0].value == "CHANGED_OVER_TIME"
    assert _temporal([("2025-01-01", 0, ClinicalStatus.RESOLVED)])[0].value == "NOT_CURRENT"
    assert _temporal([("2025-01-01", 0, ClinicalStatus.SUSPECTED)])[0].value == "UNCERTAIN_LATEST"


def test_temporal_latest_is_the_most_recent_document_date_not_the_order_given():
    t, latest, status = _temporal([("2025-09-10", 0, ClinicalStatus.RESOLVED), ("2025-03-04", 0, ClinicalStatus.ACTIVE)])
    assert latest == "2025-09-10" and status == "RESOLVED" and t.value == "CHANGED_OVER_TIME"


# ------------------------------------------------------------------ suspected and unverified are never presented as settled
def test_suspected_finding_carries_a_not_confirmed_note_and_is_not_supported():
    e = [ev("EV-1", ClinicalStatus.SUSPECTED, assertion=A.UNCERTAIN, concept="copd")]
    f = Finding(finding_id="F-01", concept_key="copd", label="COPD", assertion=A.UNCERTAIN, model_claimed_assertion="UNCERTAIN",
                coverage=Coverage.PARTIALLY_SUPPORTED, coverage_reasons=["No quote states the condition as active/assessed."],
                evidence_ids=["EV-1"], interpretation="i", rationale="r", approvable=True)
    r = build_reasoning([f], e, [], [])[0]
    assert r.evidence_strength.value != "SUPPORTED"
    assert r.uncertain_evidence_ids == ["EV-1"]
    assert any("not a confirmed diagnosis" in n for n in r.uncertainty_notes)


def test_unverified_citation_is_listed_and_never_supporting():
    e = [ev("EV-1", ClinicalStatus.ACTIVE, verified=False)]
    r = one([finding("F-01", Coverage.SUPPORTED, ["EV-1"])], e)[0]
    assert r.supporting_evidence_ids == []
    assert any("EV-1" in n and "not verified" in n for n in r.unverified_citation_notes)


def test_next_action_priority_is_fixed():
    conflict = one([finding("F-01", Coverage.SUPPORTED, ["EV-1"], conflicts=["CF-1"])], [ev("EV-1", ClinicalStatus.ACTIVE)])[0]
    assert conflict.next_review_action.value == "REVIEW_CONFLICT"
    unverified = one([finding("F-01", Coverage.SUPPORTED, ["EV-1", "EV-2"])], [ev("EV-1", ClinicalStatus.ACTIVE), ev("EV-2", None, verified=False)])[0]
    assert unverified.next_review_action.value == "RECHECK_UNVERIFIED_CITATIONS"


def test_reasoning_text_never_claims_confirmation():
    r = one([finding("F-01", Coverage.SUPPORTED, ["EV-1"])], [ev("EV-1", ClinicalStatus.ACTIVE)])[0]
    texts = [r.evidence_strength_basis, r.next_review_text, *r.uncertainty_notes, *r.attention_reasons]
    assert all("confirmed" not in t.lower() or "not a confirmed" in t.lower() for t in texts)


# ------------------------------------------------------------------ non-interference: reasoning never changes a decision
def test_building_reasoning_does_not_mutate_findings_or_evidence():
    fs = [finding("F-01", Coverage.SUPPORTED, ["EV-1"], conflicts=["CF-1"])]
    es = [ev("EV-1", ClinicalStatus.ACTIVE)]
    before = (copy.deepcopy([f.model_dump() for f in fs]), copy.deepcopy([e.model_dump() for e in es]))
    build_reasoning(fs, es, [], [])
    assert ([f.model_dump() for f in fs], [e.model_dump() for e in es]) == before


def test_clinical_status_is_clause_scoped_and_leaves_the_assertion_alone():
    s = "History of COPD; hypertension stable."
    copd, htn = CONCEPTS["copd"], CONCEPTS["hypertension"]
    from app.agents.assertion import classify
    assert classify(s, copd, None) == A.ACTIVE  # the sentence-level assertion is unchanged; only the presentation status is clause-scoped
    assert clinical_status_of(s, classify(s, copd, None), True, copd.kind, copd) == ClinicalStatus.HISTORICAL
    assert clinical_status_of(s, classify(s, htn, None), True, htn.kind, htn) == ClinicalStatus.ACTIVE


# ------------------------------------------------------------------ integration: real pipeline and deleted sources
@pytest.fixture()
def upload_client(tmp_path):
    state = AppState(make_settings(uploads_enabled=True, upload_dir=tmp_path / "u"), db=Database(tmp_path / "d.db"))
    with TestClient(create_app(state)) as c:
        yield c


def _upload(c, pid, text, date):
    r = c.post("/api/documents/upload", data={"patient_id": pid, "doc_type": "progress_note", "date": date, "title": "Synthetic note",
                                              "attested": "true"},
               files={"file": ("n.pdf", make_pdf([text]), "application/pdf")})
    assert r.status_code == 201, r.text
    return r.json()["doc_id"]


def test_reasoning_statement_from_a_deleted_document_is_marked_and_the_rest_is_intact(upload_client):
    c = upload_client
    doc_a = _upload(c, "P-1021", "PROGRESS NOTE (SYNTHETIC)\nAssessment: Heart failure, ongoing, on carvedilol.", "2025-03-04")
    doc_b = _upload(c, "P-1021", "PROGRESS NOTE (SYNTHETIC)\nAssessment: Heart failure: resolved, no longer an active problem.", "2025-09-10")
    case = c.post("/api/cases/analyze", json={"query": "Is heart failure an active condition for this patient?", "patient_id": "P-1021"}).json()
    hf = [r for r in case["reasoning"] if r["concept_key"] == "heart_failure"][0]
    assert hf["evidence_strength"] == "CONFLICTING" and hf["temporal_status"] == "CHANGED_OVER_TIME"
    assert {s["doc_id"] for s in hf["contradicting_statements"]} >= {doc_a, doc_b}
    assert c.delete(f"/api/documents/{doc_a}").status_code == 200
    stored = c.get(f"/api/cases/{case['case_id']}").json()
    hf2 = [r for r in stored["reasoning"] if r["concept_key"] == "heart_failure"][0]
    flags = {s["doc_id"]: s["source_available"] for s in hf2["contradicting_statements"]}
    assert flags[doc_a] is False, "a deleted source must be marked unavailable"
    assert flags[doc_b] is True, "unrelated, still-present evidence stays available"
    for s in hf2["contradicting_statements"]:
        if s["doc_id"] == doc_b:
            assert s["quote"] and s["char_end"] > s["char_start"]
    assert hf2["evidence_strength"] == hf["evidence_strength"], "deleting a source is recorded, not silently reinterpreted"


def test_reasoning_survives_a_stored_round_trip_and_loads_without_the_field(state):
    case = state.pipeline.run(__import__("app.schemas.models", fromlist=["AnalyzeRequest"]).AnalyzeRequest(
        query="Does the patient have hypertension?", patient_id="P-1002"), "rt")
    again = CaseResult.model_validate_json(case.model_dump_json())
    assert [r.evidence_strength for r in again.reasoning] == [r.evidence_strength for r in case.reasoning]
    legacy = {k: v for k, v in case.model_dump(mode="json").items() if k != "reasoning"}
    assert CaseResult.model_validate(legacy).reasoning == []


def test_every_case_in_the_evaluation_corpus_meets_the_invariants(state):
    import json
    from pathlib import Path
    from app.schemas.models import AnalyzeRequest
    cases = json.loads((Path(__file__).resolve().parents[2] / "evaluations" / "test_cases" / "cases.json").read_text())["cases"]
    for c in cases:
        case = state.pipeline.run(AnalyzeRequest(query=c["query"], patient_id=c.get("patient_id")), f"inv_{c['id']}")
        assert invariant_violations(state, case) == [], c["id"]



def test_clinical_status_gold_sets_do_not_regress():
    """Measured with scripts/benchmark_clinical_status_p2c.py: tuning 29/30 after P2C (27/30 before), holdout 22/23 (unchanged)."""
    import json
    from pathlib import Path
    from app.agents.assertion import classify, clinical_status_of
    root = Path(__file__).resolve().parents[2] / "evaluations" / "test_cases"
    for name, floor in [("clinical_status_p2c_tuning.json", 29), ("clinical_status_p2c_holdout.json", 22)]:
        rows = json.loads((root / name).read_text())["rows"]
        correct = 0
        for r in rows:
            concept = CONCEPTS[r["concept"]]
            a = classify(r["sentence"], concept, None)
            got = clinical_status_of(r["sentence"], a, True, concept.kind, concept)
            correct += (got.value if got else None) == r["gold"]
        assert correct >= floor, (name, correct, floor)


# ------------------------------------------------------------------ the informational-only boundary (decision 1)
def test_clinical_and_temporal_status_cannot_change_any_decision(state, monkeypatch):
    """Scramble the presentation statuses and every decision field must stay identical: review state, coverage, approvability,
    candidate codes, gaps, and the suggested next action (which is decided by strength, verification and limitations)."""
    import app.agents.assertion as assertion_mod
    import app.agents.evidence_extraction as extraction_mod
    import app.agents.validation as validation_mod
    import app.agents.reasoning as reasoning_mod
    from app.schemas.models import AnalyzeRequest, ClinicalStatus, TemporalStatus

    queries = [("Is heart failure an active condition for this patient?", "P-1001"),
               ("Does the patient have type 2 diabetes with diabetic chronic kidney disease?", "P-1001"),
               ("Does the patient have hypertension?", "P-1002"),
               ("Is angioedema active?", "P-1002")]

    def decisions(case):
        return {"review": case.review_state.value, "findings": [(f.finding_id, f.coverage.value, f.approvable, f.assertion.value,
                                                                  sorted(f.evidence_ids), sorted(f.candidate_code_ids)) for f in case.suggested_findings],
                "codes": sorted((c.code, c.finding_id) for c in case.candidate_codes),
                "gaps": sorted((g.kind.value, tuple(g.finding_ids)) for g in case.gaps),
                "next": [r.next_review_action.value for r in case.reasoning],
                "strength": [r.evidence_strength.value for r in case.reasoning]}

    baseline = [decisions(state.pipeline.run(AnalyzeRequest(query=q, patient_id=p), "b")) for q, p in queries]

    cycle = [ClinicalStatus.HISTORICAL, ClinicalStatus.SUSPECTED, None, ClinicalStatus.ACTIVE, ClinicalStatus.UNSUPPORTED]
    real_cs = assertion_mod.clinical_status_of
    counter = {"n": 0}

    def scrambled(*args, **kwargs):
        counter["n"] += 1
        return cycle[counter["n"] % len(cycle)]

    monkeypatch.setattr(extraction_mod, "clinical_status_of", scrambled)
    monkeypatch.setattr(validation_mod, "clinical_status_of", scrambled)
    monkeypatch.setattr(reasoning_mod, "_temporal", lambda dated: (TemporalStatus.NOT_CURRENT, "2025-01-01", "RESOLVED"))
    scrambled_run = [decisions(state.pipeline.run(AnalyzeRequest(query=q, patient_id=p), "s")) for q, p in queries]
    assert counter["n"] > 0, "the scrambling must have been exercised"
    monkeypatch.setattr(extraction_mod, "clinical_status_of", real_cs)
    monkeypatch.setattr(validation_mod, "clinical_status_of", real_cs)
    assert [{k: v for k, v in d.items() if k != "next"} for d in scrambled_run] == [{k: v for k, v in d.items() if k != "next"} for d in baseline]
    assert [d["next"] for d in scrambled_run] == [d["next"] for d in baseline], "temporal status must not choose the next action"
