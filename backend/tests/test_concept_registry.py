"""P2A: versioned concept registry.

Golden tests prove the migration from the hardcoded lexicon is behaviour-identical: the same patterns, required elements,
extraction offsets and assertions on the synthetic corpus, and the same query matching. Schema tests prove the registry
refuses malformed definitions. Clinical-status tests cover the additive field. Compatibility tests cover stored cases.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.agents.assertion import classify, clinical_status_of
from app.agents.evidence_extraction import extract_candidates
from app.knowledge.concepts import CONCEPTS, REGISTRY_ID, REGISTRY_VERSION, match_query_concepts
from app.knowledge.registry import ConceptDef, Registry, RegistryError, load_registry
from app.main import create_app
from app.schemas.models import AssertionStatus as A, CaseResult, ClinicalStatus, ConceptKind, EvidenceItem
from app.services.app_state import AppState
from app.storage.db import Database
from tests.conftest import make_settings

GOLDEN = json.loads((Path(__file__).parent / "fixtures" / "concept_golden_v1.json").read_text())
REGISTRY_PATH = Path(__file__).resolve().parents[2] / "data" / "knowledge" / "concepts" / "v1.json"


@pytest.fixture(scope="module")
def state():
    return AppState(make_settings(), db=Database(":memory:"))


# ------------------------------------------------------------------ golden: the migration changed nothing
def test_every_concept_definition_is_identical_to_the_pre_p2a_lexicon():
    assert set(CONCEPTS) == set(GOLDEN["concepts"])
    for key, g in GOLDEN["concepts"].items():
        c = CONCEPTS[key]
        assert c.label == g["label"] and c.kind.value == g["kind"], key
        assert c.patterns == g["patterns"], key
        assert c.required_elements == g["required_elements"], key
        assert c.subsumes == g["subsumes"], key


def test_compiled_matching_rule_is_identical_for_every_concept():
    for key, g in GOLDEN["concepts"].items():
        expected = "|".join(f"(?:{p})" for p in g["patterns"])
        assert CONCEPTS[key].regex().pattern == expected, key


def test_extraction_on_the_synthetic_corpus_is_identical(state):
    cands = extract_candidates(state.store.all_chunks(), list(CONCEPTS.values()), {})
    got = sorted([e.doc_id, e.char_start, e.char_end, e.concept_key, e.assertion.value, e.quote] for e in cands)
    assert got == GOLDEN["extracted"]


def test_query_matching_is_identical():
    for query, keys in GOLDEN["query_matches"].items():
        assert [c.key for c in match_query_concepts(query)] == keys, query


def test_assertion_classification_is_identical():
    for sentence, key, status in GOLDEN["classify_samples"]:
        assert classify(sentence, CONCEPTS[key], None).value == status, sentence


# ------------------------------------------------------------------ registry contents and version
def test_registry_is_versioned_and_loaded():
    reg = load_registry(REGISTRY_PATH)
    assert REGISTRY_ID == reg.registry_id and REGISTRY_VERSION == reg.version == "1.0.0"
    assert len(reg.concepts) == 13


def test_every_synonym_is_matched_by_the_rule_that_runs():
    for c in CONCEPTS.values():
        for syn in c.synonyms:
            assert c.regex().search(syn), f"{c.key}: synonym {syn!r} is not matched"


def test_no_reviewer_sign_off_is_claimed_by_the_registry():
    assert all(c.reviewed_by is None for c in CONCEPTS.values())


def test_every_concept_states_its_source_and_its_exclusion_notes_where_relevant():
    assert all(c.source_ref for c in CONCEPTS.values())
    assert "pulmonary" in CONCEPTS["hypertension"].exclusion_notes.lower()


# ------------------------------------------------------------------ schema validation: malformed definitions are refused
def _valid(**over):
    d = {"key": "test_concept", "label": "Test concept", "kind": "CONDITION", "synonyms": ["test concept"],
         "patterns": ["test concept"], "required_elements": {}, "subsumes": [], "source_ref": "unit test", "reviewed_by": None}
    d.update(over)
    return d


def test_valid_definition_is_accepted():
    ConceptDef.model_validate(_valid())


@pytest.mark.parametrize("over", [
    {"patterns": ["[unclosed"]},
    {"key": "Bad Key"},
    {"kind": "DIAGNOSIS"},
    {"synonyms": ["a synonym no pattern matches"]},
    {"required_elements": {"": ["x"]}},
    {"required_elements": {"element": []}},
    {"extra_field": 1},
    {"synonyms": []},
])
def test_malformed_definition_is_refused(over):
    with pytest.raises(ValidationError):
        ConceptDef.model_validate(_valid(**over))


def test_duplicate_keys_and_unknown_subsumption_are_refused():
    base = ConceptDef.model_validate(_valid()).model_dump()
    with pytest.raises(ValidationError, match="duplicate"):
        Registry.model_validate({"registry_id": "x", "version": "1.0.0", "concepts": [base, base]})
    with pytest.raises(ValidationError, match="unknown"):
        Registry.model_validate({"registry_id": "x", "version": "1.0.0", "concepts": [_valid(subsumes=["nope"])]})


def test_invalid_registry_file_stops_loading_with_a_clear_error(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"registry_id": "x", "version": "1.0", "concepts": []}))
    with pytest.raises(RegistryError, match="invalid concept registry"):
        load_registry(bad)
    missing = tmp_path / "missing.json"
    with pytest.raises(RegistryError, match="cannot read"):
        load_registry(missing)


def test_underscore_notice_fields_are_ignored_by_the_loader():
    assert len(load_registry(REGISTRY_PATH).concepts) == 13


# ------------------------------------------------------------------ additive clinical status
@pytest.mark.parametrize("sentence,assertion,expected", [
    ("Heart failure, ongoing.", A.ACTIVE, ClinicalStatus.ACTIVE),
    ("Heart failure: resolved.", A.RESOLVED, ClinicalStatus.RESOLVED),
    ("No evidence of heart failure.", A.NEGATED, ClinicalStatus.NEGATED),
    ("Lisinopril was discontinued.", A.DISCONTINUED, ClinicalStatus.HISTORICAL),
    ("Possible COPD, under evaluation.", A.UNCERTAIN, ClinicalStatus.SUSPECTED),
    ("COPD under evaluation.", A.UNCERTAIN, ClinicalStatus.UNCERTAIN),
    ("History of heart failure in 2019.", A.MENTIONED, ClinicalStatus.HISTORICAL),
    ("Previously treated for pneumonia.", A.MENTIONED, ClinicalStatus.HISTORICAL),
    ("Heart failure noted.", A.MENTIONED, ClinicalStatus.UNSPECIFIED),
    ("Unverifiable citation.", A.ACTIVE, None),
])
def test_clinical_status_mapping(sentence, assertion, expected):
    if expected is None:
        assert clinical_status_of(sentence, A.ALLOWS) is None
    else:
        assert clinical_status_of(sentence, assertion, True) == expected


def test_unverified_citation_is_unsupported_whatever_its_wording():
    assert clinical_status_of("Heart failure, ongoing.", A.ACTIVE, verified=False) == ClinicalStatus.UNSUPPORTED


def test_extracted_evidence_carries_a_clinical_status(state):
    cands = extract_candidates(state.store.all_chunks(), list(CONCEPTS.values()), {})
    assert cands
    for e in cands:
        if e.concept_key == "problem_list_policy":
            assert e.clinical_status is None, "policy assertions have no clinical status"
        else:
            assert e.clinical_status is not None, e.quote


def test_clinical_status_does_not_change_the_assertion_or_coverage(state):
    cands = extract_candidates(state.store.all_chunks(), list(CONCEPTS.values()), {})
    for e in cands:
        assert e.assertion.value in {x[4] for x in GOLDEN["extracted"] if x[0] == e.doc_id and x[1] == e.char_start}


# ------------------------------------------------------------------ API and stored-result compatibility
@pytest.fixture()
def client():
    with TestClient(create_app(AppState(make_settings(), db=Database(":memory:")))) as c:
        yield c


def test_concepts_endpoint_is_read_only_and_lists_the_registry(client):
    r = client.get("/api/concepts")
    assert r.status_code == 200
    body = r.json()
    assert body["version"] == "1.0.0" and body["count"] == 13 and body["reviewed_count"] == 0
    assert {c["key"] for c in body["concepts"]} == set(GOLDEN["concepts"])
    assert all("patterns" not in c for c in body["concepts"]), "matching rules are not exposed as UI terminology"
    assert client.post("/api/concepts", json={}).status_code == 405


def test_analysis_records_the_registry_version(client):
    r = client.post("/api/cases/analyze", json={"query": "Is heart failure an active condition for this patient?", "patient_id": "P-1001"})
    assert r.json()["processing_metadata"]["config"]["concept_registry_version"] == "1.0.0"


def test_stored_results_without_the_new_fields_still_load():
    legacy = EvidenceItem.model_validate({"evidence_id": "EV-1", "doc_id": "DOC-001", "chunk_id": "DOC-001#c0", "patient_id": "P-1001",
                                          "doc_type": "progress_note", "doc_date": "2025-01-01", "section": None,
                                          "concept_key": "heart_failure", "quote": "Heart failure.", "char_start": 0, "char_end": 14,
                                          "similarity": None, "assertion": "ACTIVE", "verified": True, "origin": "extractor"})
    assert legacy.clinical_status is None and legacy.source_available is None


def test_every_extracted_status_is_one_of_the_documented_values(client):
    r = client.post("/api/cases/analyze", json={"query": "Does the patient have type 2 diabetes with diabetic chronic kidney disease?", "patient_id": "P-1001"})
    allowed = {s.value for s in ClinicalStatus}
    for e in r.json()["evidence"]:
        assert e["clinical_status"] in allowed | {None}
