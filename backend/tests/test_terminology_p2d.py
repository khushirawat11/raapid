"""P2D: official ICD-10-CM snapshot, subset rules, labelled fallback and the decision boundary.

Synthetic data only. No network calls. The official files are read from the repository copy under data/terminology.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.schemas.models import AnalyzeRequest
from app.services.app_state import AppState
from app.storage.db import Database
from app.terminology import service as service_mod
from app.terminology.rules import SUBSET_CONCEPTS, load_rules
from app.terminology.service import TerminologyService, TerminologyTool
from app.terminology.snapshot import TerminologyUnavailable, load_snapshot
from app.terminology.specificity import guard_snippets, htn_documented
from app.tools.icd10 import ICD10Lookup
from tests.conftest import make_settings

ROOT = Path(__file__).resolve().parents[2]
SNAP = ROOT / "data" / "terminology" / "icd10cm" / "fy2027"
CURATED = ROOT / "data" / "reference" / "icd10_mock.json"
CASES = ROOT / "evaluations" / "test_cases" / "coding_p2d_cases.json"


def fresh_copy(tmp_path: Path) -> Path:
    dst = tmp_path / "fy2027"
    shutil.copytree(SNAP, dst)
    return dst


def svc(path: Path = SNAP, fallback=True) -> TerminologyService:
    return TerminologyService(path, fallback=ICD10Lookup(CURATED) if fallback else None)


# ------------------------------------------------------------------ official snapshot integrity
def test_snapshot_checksum_and_count_match_the_manifest():
    manifest = json.loads((SNAP / "manifest.json").read_text())
    raw = (SNAP / "icd10cm-codes-2027.txt").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == manifest["snapshot_file"]["sha256"]
    snap = load_snapshot(SNAP)
    assert snap.code_count == manifest["code_count"] == 74879
    assert snap.release == "FY2027" and snap.effective_period.startswith("2026-10-01")


def test_official_descriptions_are_reproduced_unchanged():
    snap = load_snapshot(SNAP)
    assert snap.description("E11.22") == "Type 2 diabetes mellitus with diabetic chronic kidney disease"
    assert snap.description("I50.22") == "Chronic systolic (congestive) heart failure"
    assert snap.description("N18.32") == "Chronic kidney disease, stage 3b"
    assert not snap.has("E11.9X") and not snap.has("I50.99")


def test_manifest_records_source_attribution_licensing_and_dates():
    m = json.loads((SNAP / "manifest.json").read_text())
    assert m["download_date"] and m["import_date"]
    assert all(z["sha256"] and z["url"].startswith("https://ftp.cdc.gov/") for z in m["source_zips"].values())
    assert "National Center for Health Statistics" in m["publisher"] and "attribution" in m
    text = " ".join(m["licensing_notes"])
    assert "World Health Organization" in text and "No legal clearance" in text


def test_a_changed_code_file_is_refused_not_used(tmp_path):
    d = fresh_copy(tmp_path)
    with open(d / "icd10cm-codes-2027.txt", "a", encoding="utf-8") as fh:
        fh.write("Z99999  Synthetic tampered line\n")
    with pytest.raises(TerminologyUnavailable, match="checksum"):
        load_snapshot(d)


def test_a_missing_snapshot_is_reported_as_unavailable(tmp_path):
    with pytest.raises(TerminologyUnavailable, match="manifest not found"):
        load_snapshot(tmp_path / "absent")


# ------------------------------------------------------------------ subset rules
def test_rules_only_use_codes_from_the_official_snapshot():
    rules = load_rules(SNAP / "subset_rules.json", load_snapshot(SNAP))
    assert set(rules.concepts) == SUBSET_CONCEPTS == {"diabetic_ckd", "ckd", "heart_failure", "copd", "acute_mi"}
    assert rules.rules_version == "p2d-subset-1"


def test_a_rule_naming_a_code_outside_the_snapshot_is_refused(tmp_path):
    d = fresh_copy(tmp_path)
    data = json.loads((d / "subset_rules.json").read_text())
    data["concepts"]["copd"]["codes"]["unspecified"] = "J44.99"
    (d / "subset_rules.json").write_text(json.dumps(data))
    with pytest.raises(TerminologyUnavailable, match="not in the official snapshot"):
        load_rules(d / "subset_rules.json", load_snapshot(d))


def test_a_rules_file_with_a_different_subset_is_refused(tmp_path):
    d = fresh_copy(tmp_path)
    data = json.loads((d / "subset_rules.json").read_text())
    del data["concepts"]["acute_mi"]
    (d / "subset_rules.json").write_text(json.dumps(data))
    with pytest.raises(TerminologyUnavailable, match="expected"):
        load_rules(d / "subset_rules.json", load_snapshot(d))


# ------------------------------------------------------------------ labelled sources and failure modes
def test_official_result_is_labelled_with_release_and_checksum():
    r = svc().lookup("copd", "COPD", evidence=["Assessment: COPD with acute exacerbation, treated with prednisone."])
    assert r["lookup_source"] == "OFFICIAL_SNAPSHOT" and r["coding_status"] == "CANDIDATE_FOUND"
    assert r["terminology"]["release"] == "FY2027"
    assert r["terminology"]["snapshot_sha256"] == load_snapshot(SNAP).sha256
    assert r["validated"] is False and "not a coding decision" in r["note"]


def test_snapshot_unavailable_falls_back_and_says_so(tmp_path):
    r = svc(tmp_path / "absent").lookup("heart_failure", "Heart failure", evidence=["Assessment: Heart failure, ongoing."])
    assert r["lookup_source"] == "CURATED_FALLBACK" and r["coding_status"] == "LOOKUP_UNAVAILABLE"
    assert r["terminology"] is None and r["primary_code"] is None
    assert any("Official snapshot unavailable" in n for n in r["notes"])
    assert all(c["lookup_source"] == "CURATED_FALLBACK" for c in r["candidates"])


def test_outside_the_subset_is_fallback_only_with_an_explicit_status():
    r = svc().lookup("depression", "Major depressive disorder",
                     evidence=["Assessment: Major depressive disorder, single episode, moderate, improving."])
    assert r["lookup_source"] == "CURATED_FALLBACK" and r["coding_status"] == "OUTSIDE_OFFICIAL_SUBSET"
    assert r["terminology"] is None


def test_nothing_available_is_unavailable_and_the_tool_reports_an_error(tmp_path):
    s = TerminologyService(tmp_path / "absent", fallback=None)
    r = s.lookup("ckd", "CKD", evidence=["Chronic kidney disease stage 3b."])
    assert r["lookup_source"] == "UNAVAILABLE" and r["candidates"] == [] and r["primary_code"] is None
    with pytest.raises(TerminologyUnavailable):
        TerminologyTool(s).run("CKD", concept_key="ckd", evidence=["Chronic kidney disease stage 3b."])


def test_legacy_tool_call_without_a_concept_key_keeps_the_curated_output():
    tool = TerminologyTool(svc())
    out = tool.run("Type 2 diabetes with diabetic chronic kidney disease", "Type 2 diabetes with diabetic chronic kidney disease, stage 3b.")
    assert out["validated"] is False and out["candidates"]
    assert "lookup_source" not in out and "E11.22" in {c["code"] for c in out["candidates"]}


def test_only_the_official_rules_met_candidates_are_suggestable():
    r = svc().lookup("heart_failure", "Heart failure", evidence=["Assessment: Heart failure, ongoing, on carvedilol."])
    assert r["coding_status"] == "SPECIFICITY_INSUFFICIENT" and r["primary_code"] == "I50.9"
    # Insufficient specificity: the unspecified code is shown with its reason, but it is not suggestable.
    assert r["candidates"] and not any(c["specificity_supported"] for c in r["candidates"])
    assert {c["code"] for c in r["not_supported"]} == {"I50.20", "I50.30", "I50.40"}
    assert not ({c["code"] for c in r["candidates"]} & {c["code"] for c in r["not_supported"]})


# ------------------------------------------------------------------ helpers
def test_hypertension_guard_ignores_secondary_forms_and_is_sentence_scoped():
    assert htn_documented(["Problem list: Hypertension, controlled."])
    assert not htn_documented(["Assessment: Pulmonary hypertension, stable."])
    assert not htn_documented(["Assessment: Pulmonary arterial hypertension, stable."])
    snippets = guard_snippets(["Heart failure, chronic. Hypertension, controlled on amlodipine. Smokes."])
    assert snippets == ["Hypertension, controlled on amlodipine."]


# ------------------------------------------------------------------ frozen benchmark as a regression guard
def test_frozen_benchmark_passes_except_the_known_fallback_limit():
    import importlib.util
    spec = importlib.util.spec_from_file_location("bench", ROOT / "scripts" / "benchmark_coding_p2d.py")
    bench = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bench)
    from app.knowledge.concepts import CONCEPTS
    cases = json.loads(CASES.read_text())["cases"]
    cache: dict = {}
    failed = []
    for case in cases:
        label = CONCEPTS[case["concept_key"]].label
        got = bench.after_service(case, cache).lookup(case["concept_key"], label, evidence=case.get("evidence", []),
                                                       uncertain=case.get("uncertain", []), context=case.get("context", []))
        res = bench.score_case(case, got)
        if not res["pass"]:
            failed.append(res["id"])
        assert not res["unsafe"], res
    assert failed == ["F04"], "only the known curated-table limit may fail (see the benchmark notes)"


# ------------------------------------------------------------------ pipeline: traceability and the decision boundary
@pytest.fixture()
def state(tmp_path):
    return AppState(make_settings(uploads_enabled=True, upload_dir=tmp_path / "u"), db=Database(tmp_path / "d.db"))


def run_case(state, query, pid="P-1001"):
    return state.pipeline.run(AnalyzeRequest(query=query, patient_id=pid), "t")


DIABETES_Q = "Does the patient have type 2 diabetes with diabetic chronic kidney disease? Suggest ICD-10 codes."


def test_every_lookup_code_traces_to_its_declared_source(state):
    snap = load_snapshot(SNAP)
    curated = {e["code"] for e in json.loads(CURATED.read_text())["entries"]}
    r = run_case(state, DIABETES_Q)
    assert r.code_lookups
    for lk in r.code_lookups:
        for c in lk.candidates:
            if lk.lookup_source and lk.lookup_source.value == "OFFICIAL_SNAPSHOT":
                assert snap.has(c.code) and c.lookup_source.value == "OFFICIAL_SNAPSHOT"
                assert c.description == snap.description(c.code)
            else:
                assert c.code in curated and (c.lookup_source is None or c.lookup_source.value == "CURATED_FALLBACK")


def test_diabetic_ckd_keeps_e11_22_visible_with_the_hypertension_review_reason(state):
    r = run_case(state, DIABETES_Q)
    lk = [x for x in r.code_lookups if x.concept_key == "diabetic_ckd"][0]
    assert lk.coding_status.value == "CANDIDATE_FOUND" and lk.primary_code == "E11.22"
    assert any("hypertensive CKD" in x for x in lk.review_reasons)
    assert {c.code for c in r.candidate_codes} >= {"E11.22"}


def test_candidate_codes_are_only_the_official_or_curated_suggestable_codes(state):
    r = run_case(state, DIABETES_Q)
    assert r.candidate_codes and all(c.specificity_supported for c in r.candidate_codes)
    assert all(c.coding_status in (None, "CANDIDATE_FOUND", "SPECIFICITY_INSUFFICIENT") for c in r.candidate_codes)


def test_conflicting_heart_failure_gives_review_and_no_code(state):
    r = run_case(state, "Is heart failure an active condition for this patient?")
    lk = [x for x in r.code_lookups if x.concept_key == "heart_failure"][0]
    assert lk.coding_status.value == "HUMAN_REVIEW_REQUIRED" and lk.primary_code is None
    assert not [c for c in r.candidate_codes if c.concept_key == "heart_failure"]


def test_decision_fields_do_not_depend_on_the_terminology_layer(state, monkeypatch):
    """Coverage, approvability, assertion, evidence and conflict flags must not move when the coding layer changes.
    A lookup that fails entirely is an existing P1 gap (LOOKUP_NOT_COMPLETED); that gap is the only difference allowed."""
    def findings(res):
        f = sorted(res.suggested_findings, key=lambda x: x.finding_id)
        return ([(x.finding_id, x.coverage.value, x.approvable, x.assertion.value, sorted(x.evidence_ids), sorted(x.conflict_flag_ids),
                  x.label) for x in f],
                sorted((e.evidence_id, e.verified, e.assertion.value) for e in res.evidence))

    def review(res):
        return (res.review_state.value, res.human_review_required)

    base = run_case(state, DIABETES_Q)
    baseline, base_review = findings(base), review(base)
    for mode in ("candidate-stronger", "unavailable", "human-review"):
        def fake(self, concept_key, concept_label, evidence=(), uncertain=(), context=(), conflict=False, _m=mode):
            if _m == "unavailable":
                raise TerminologyUnavailable("forced")
            if _m == "human-review":
                return {"lookup_source": "OFFICIAL_SNAPSHOT", "coding_status": "HUMAN_REVIEW_REQUIRED", "primary_code": None,
                        "additional_code": None, "candidates": [], "not_supported": [], "missing_elements": [],
                        "missing_element_labels": {}, "review_reasons": ["forced"], "basis": "", "terminology": None,
                        "notes": [], "validated": False, "note": ""}
            return {"lookup_source": "OFFICIAL_SNAPSHOT", "coding_status": "CANDIDATE_FOUND", "primary_code": "I50.42",
                    "additional_code": None, "candidates": [{"code": "I50.42", "description": "x", "role": "primary",
                                                             "specificity_supported": True, "match_score": 0.0, "matched_terms": [],
                                                             "missing_required_terms": [], "excluded_by_terms": [],
                                                             "why_retrieved": "forced", "coding_status": "CANDIDATE_FOUND",
                                                             "lookup_source": "OFFICIAL_SNAPSHOT", "terminology_release": "FY2027"}],
                    "not_supported": [], "missing_elements": [], "missing_element_labels": {}, "review_reasons": [],
                    "basis": "", "terminology": None, "notes": [], "validated": False, "note": ""}
        monkeypatch.setattr(TerminologyService, "lookup", fake)
        res = run_case(state, DIABETES_Q)
        assert findings(res) == baseline, mode
        if mode != "unavailable":
            assert review(res) == base_review, mode
        else:
            gaps = [g.kind.value for g in res.gaps]
            assert "LOOKUP_NOT_COMPLETED" in gaps, "a failed lookup is the existing P1 gap"
        monkeypatch.undo()


# ------------------------------------------------------------------ API contract stays backward compatible
def test_analyze_response_keeps_existing_fields_and_adds_source_fields(tmp_path):
    st = AppState(Settings(), db=Database(":memory:"))
    with TestClient(__import__("app.main", fromlist=["create_app"]).create_app(st)) as c:
        body = c.post("/api/cases/analyze", json={"query": DIABETES_Q, "patient_id": "P-1001"}).json()
    lk = body["code_lookups"][0]
    for old in ("concept_key", "concept_label", "tool_call_id", "lookup_status", "error", "candidates", "note"):
        assert old in lk
    assert lk["lookup_source"] == "OFFICIAL_SNAPSHOT" and lk["coding_status"]
    assert "terminology_note" in lk and lk["terminology"]["release"] == "FY2027"
    assert all(k in body for k in ("candidate_codes", "suggested_findings", "review_state", "gaps"))


def test_unsupported_family_codes_are_never_sent_to_the_model(state, monkeypatch):
    from app.agents import pipeline as pipeline_mod
    captured = {}
    original = pipeline_mod.generate

    def spy(llm, system, repair, ctx, *args, **kwargs):
        captured["ctx"] = ctx
        return original(llm, system, repair, ctx, *args, **kwargs)

    def fake(self, concept_key, concept_label, evidence=(), uncertain=(), context=(), conflict=False):
        # Acuity is not documented, so the official rules return the unspecified code, and it is NOT suggestable.
        return {"lookup_source": "OFFICIAL_SNAPSHOT", "coding_status": "SPECIFICITY_INSUFFICIENT", "primary_code": "I50.9",
                "additional_code": None, "missing_elements": ["acuity"], "missing_element_labels": {"acuity": "acuity"},
                "review_reasons": [], "basis": "", "terminology": None, "notes": [], "validated": False, "note": "",
                "candidates": [{"code": "I50.9", "description": "Heart failure, unspecified", "role": "primary", "specificity_supported": False,
                                "match_score": 0.0, "matched_terms": [], "missing_required_terms": ["acuity"], "excluded_by_terms": [],
                                "why_retrieved": "x", "coding_status": "SPECIFICITY_INSUFFICIENT", "lookup_source": "OFFICIAL_SNAPSHOT",
                                "terminology_release": "FY2027"}],
                "not_supported": [{"code": "I50.22", "description": "Chronic systolic heart failure", "missing_required_terms": ["acuity"],
                                   "why_retrieved": "Not supported by the documentation: acuity not documented.",
                                   "coding_status": "SPECIFICITY_INSUFFICIENT", "lookup_source": "OFFICIAL_SNAPSHOT",
                                   "terminology_release": "FY2027"}]}

    monkeypatch.setattr(TerminologyService, "lookup", fake)
    monkeypatch.setattr(pipeline_mod, "generate", spy)
    run_case(state, "Is heart failure an active condition for this patient?")
    ctx = captured["ctx"]
    sent = json.dumps(ctx["tool_results"])
    assert "I50.22" not in sent and "not_supported" not in sent
    assert "I50.22" not in json.dumps(ctx["allowed_codes_by_concept"])
    # An insufficient lookup is never suggestable: its unspecified code must not reach the model's allowed list.
    assert ctx["allowed_codes_by_concept"]["heart_failure"] == []
    assert "I50.9" not in json.dumps(ctx["allowed_codes_by_concept"])
