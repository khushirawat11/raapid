import json

import pytest

from app.agents.assertion import classify
from app.agents.contradiction import detect_contradictions
from app.agents.query_understanding import understand
from app.knowledge.concepts import CONCEPTS
from app.schemas.models import AssertionStatus as A


@pytest.mark.parametrize("sentence,concept,section,expected", [
    ("Heart failure: resolved, no longer an active problem; removed from the problem list today.", "heart_failure", "ASSESSMENT", A.RESOLVED),
    ("Chronic systolic heart failure with reduced ejection fraction, ongoing, NYHA class II.", "heart_failure", "ASSESSMENT", A.ACTIVE),
    ("Myocardial infarction ruled out by serial troponin testing.", "acute_mi", "ASSESSMENT", A.NEGATED),
    ("Lisinopril was discontinued on 2025-07-20 because of angioedema.", "lisinopril", "MEDICATION CHANGES", A.DISCONTINUED),
    ("Acute decompensation resolved with diuresis; chronic systolic heart failure remains active.", "heart_failure", "ASSESSMENT", A.ACTIVE),
    ("Possible heart failure, echo pending.", "heart_failure", "ASSESSMENT", A.UNCERTAIN),
    ("Obesity (BMI 34.2).", "obesity", "PROBLEM LIST", A.MENTIONED),
])
def test_assertion_classification(sentence, concept, section, expected):
    assert classify(sentence, CONCEPTS[concept], section) == expected


def test_policy_polarity():
    c = CONCEPTS["problem_list_policy"]
    assert classify("A diagnosis recorded on the active problem list is acceptable for risk adjustment capture.", c, None) == A.ALLOWS
    assert classify("A diagnosis that appears only on a problem list, without such evidence, is not acceptable support.", c, None) == A.DISALLOWS


def test_query_understanding():
    q = understand("Is CHF active for P-1001?", None)
    assert q.patient_id == "P-1001" and q.patient_source == "query_text" and [c.key for c in q.concepts] == ["heart_failure"]
    q = understand("Type 2 diabetes with diabetic chronic kidney disease?", "P-1001")
    assert [c.key for c in q.concepts] == ["diabetic_ckd"]  # subsumes type2_diabetes and ckd
    assert understand("best pizza in Rome", None).intent.value == "UNSUPPORTED"
    assert understand("Does the patient have pulmonary hypertension?", "P-1003").concepts[0].key == "pulmonary_hypertension"


@pytest.mark.parametrize("concept,patient,category", [
    ("heart_failure", "P-1001", "STATUS_CONFLICT"), ("lisinopril", "P-1002", "MEDICATION_CONFLICT"), ("problem_list_policy", None, "POLICY_CONFLICT")])
def test_contradictions_detected_with_sources(state, concept, patient, category):
    flags = detect_contradictions(state.store, [CONCEPTS[concept]], patient)
    assert len(flags) == 1 and flags[0].category.value == category
    f = flags[0]
    assert f.resolution == "NOT_RESOLVED_BY_SYSTEM" and f.requires_human_review
    for s in f.statements:
        assert state.documents[s.doc_id].text[s.char_start:s.char_end] == s.quote
    assert len({s.status for s in f.statements}) >= 2


@pytest.mark.parametrize("concept,patient", [("diabetic_ckd", "P-1001"), ("copd", "P-1002"), ("acute_mi", "P-1003")])
def test_no_false_contradictions(state, concept, patient):
    assert detect_contradictions(state.store, [CONCEPTS[concept]], patient) == []


def test_icd_lookup_specificity(state):
    out = state.services.icd.run("Type 2 diabetes with diabetic chronic kidney disease",
                                 "Type 2 diabetes mellitus with diabetic chronic kidney disease, stage 3b, poorly controlled.")
    sup = {c["code"] for c in out["candidates"] if c["specificity_supported"]}
    assert {"E11.22", "N18.32"} <= sup and "N18.30" not in sup and "N18.31" not in sup
    assert out["validated"] is False
    with pytest.raises(ValueError):
        state.services.icd.run("  ")


def test_policy_rules_quote_the_policy_document(state):
    """Rules engine and DOC-007 must not drift apart: every rule quotes the document verbatim."""
    text = " ".join(state.documents["DOC-007"].text.split())
    for rule in state.services.policy.rules["rules"].values():
        assert rule["quote"] in text


def test_policy_check(state):
    p = state.services.policy
    assert p.run("office_visit", "2025-09-10", "nurse_practitioner")["eligible"]
    r = p.run("telehealth_audio_only", "2024-12-01", "registered_nurse")
    assert not r["eligible"] and all(not x["passed"] for x in r["rule_results"])
    with pytest.raises(ValueError):
        p.run("office_visit", "not-a-date", "physician")


def test_tool_runner_timeout_error_and_recording(state):
    import time
    from app.tools.runner import ToolRunner

    class Slow:
        def run(self, **kw):
            time.sleep(0.5); return {}

    class Boom:
        def run(self, **kw):
            raise RuntimeError("x")
    r = ToolRunner({"slow": Slow(), "boom": Boom()}, timeout_s=0.1, max_retries=1)
    t = r.execute("slow", "n", a=1)
    assert t.status.value == "TIMEOUT" and t.attempts == 2 and t.inputs == {"a": 1}
    b = r.execute("boom", "n")
    assert b.status.value == "ERROR" and b.attempts == 1  # deterministic errors are not retried
