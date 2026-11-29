"""P2B retrieval: channels, gates, scope, deletion, provenance and backward compatibility.

These tests use the deterministic hashing embedder configured by make_settings (the same one the other tests use), so they
do not depend on a model download. Expansion, phrase, concept and gate behaviour does not depend on the embedder.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.knowledge.concepts import CONCEPTS, match_query_concepts
from app.main import create_app
from app.retrieval.p2b import expanded_query, hit_used
from app.schemas.models import AnalyzeRequest, QueryIntent, RetrievalHit
from app.services.app_state import AppState
from app.storage.db import Database
from tests.conftest import make_settings


@pytest.fixture()
def state():
    s = make_settings(retrieval_strategy="p2b")
    return AppState(s, db=Database(":memory:"))


def retrieve(state, query, patient_id, intent=None):
    qu_concepts = match_query_concepts(query)
    if intent is None:
        intent = QueryIntent.POLICY_QUESTION if any(c.kind.value == "POLICY" for c in qu_concepts) else QueryIntent.CONDITION_EVIDENCE
    thr = state.settings.similarity_threshold or 0.12
    return state.services.retriever.retrieve_p2b(query, qu_concepts, intent, patient_id, 6, thr, strict_scope=True)


def used_docs(res):
    return sorted({h.chunk.doc_id for h in res.hits if hit_used(h)})


# ------------------------------------------------------------------ terminology expansion comes from the registry
def test_expansion_uses_the_registry_synonyms_of_the_matched_concept():
    concepts = match_query_concepts("CHF status for this patient")
    assert [c.key for c in concepts] == ["heart_failure"]
    text, terms = expanded_query("CHF status for this patient", concepts)
    assert terms == {"heart_failure": CONCEPTS["heart_failure"].synonyms}
    assert "HFrEF" in text and "heart failure" in text.lower()


def test_expansion_is_empty_when_no_concept_is_named():
    text, terms = expanded_query("stage 3b", [])
    assert text == "stage 3b" and terms == {}


# ------------------------------------------------------------------ channels
def test_exact_phrase_channel_finds_keyword_passages_and_says_why(state):
    res = retrieve(state, "stage 3b", "P-1001")
    assert used_docs(res) == ["DOC-001", "DOC-003"]
    for h in res.hits:
        if hit_used(h):
            assert any("verbatim query phrase" in r for r in h.reasons)


def test_exact_phrase_does_not_match_a_different_value(state):
    res = retrieve(state, "HbA1c 7.4%", "P-1001")
    assert used_docs(res) == ["DOC-004"], "DOC-001 has HbA1c 8.2%, which must not match"


def test_concept_rule_is_recorded_on_the_hit(state):
    res = retrieve(state, "CHF status for this patient", "P-1001")
    concept_hits = [h for h in res.hits if hit_used(h) and h.concept_matches]
    assert {h.chunk.doc_id for h in concept_hits} >= {"DOC-002", "DOC-003", "DOC-004"}
    assert all(h.concept_matches == ["heart_failure"] for h in concept_hits)


def test_expansion_recovers_an_abbreviation_the_plain_query_misses(state):
    """B01 of the frozen benchmark: 'CHF' must reach notes written as 'heart failure'."""
    res = retrieve(state, "CHF status for this patient", "P-1001")
    assert "DOC-002" in used_docs(res)


# ------------------------------------------------------------------ gate G1: wording similarity alone is not evidence
def test_concept_question_does_not_use_wording_similarity_alone(state):
    """Pulmonary hypertension is not documented. Hypertension notes share wording but are not about it."""
    res = retrieve(state, "pulmonary hypertension", "P-1002")
    assert used_docs(res) == [], "no hypertension note may be used for a pulmonary hypertension question"
    gated = [h for h in res.hits if not hit_used(h) and h.above_threshold]
    assert gated, "the similar-wording passages are still returned, marked as not used"
    assert all(any("similar in wording only" in r for r in h.reasons) for h in gated)


def test_every_term_present_somewhere_is_not_a_phrase_match_for_a_concept_question(state):
    res = retrieve(state, "pulmonary hypertension", "P-1002")
    assert not any(h.lexical_score == 1.0 and hit_used(h) for h in res.hits)


# ------------------------------------------------------------------ contradictory, historical and negated evidence is kept
def test_resolved_and_active_statements_are_both_retrieved_for_a_contradiction_question(state):
    res = retrieve(state, "is heart failure still an active problem", "P-1001")
    assert {"DOC-002", "DOC-003", "DOC-004"} <= set(used_docs(res))


def test_negated_statement_is_retrieved_not_discarded(state):
    res = retrieve(state, "heart attack", "P-1003")
    assert "DOC-009" in used_docs(res)


def test_historical_wording_is_retrieved(state):
    res = retrieve(state, "previous angioedema history", "P-1002")
    assert {"DOC-006", "DOC-010"} <= set(used_docs(res))


# ------------------------------------------------------------------ gate G2: policy text is not clinical evidence
def test_clinical_question_does_not_use_policy_or_guideline_text(state):
    res = retrieve(state, "diabetic chronic kidney disease", "P-1001", intent=QueryIntent.CONDITION_EVIDENCE)
    assert not {"DOC-007", "DOC-008"} & set(used_docs(res))
    assert all(not hit_used(h) for h in res.hits if h.chunk.doc_id in {"DOC-007", "DOC-008"})


def test_policy_question_uses_the_policy_document(state):
    res = retrieve(state, "Documentation must be authored by a physician", None, intent=QueryIntent.POLICY_QUESTION)
    assert "DOC-007" in used_docs(res)


def test_a_number_in_the_query_must_appear_in_the_passage(state):
    res = retrieve(state, "HbA1c 7.4%", "P-1001")
    assert used_docs(res) == ["DOC-004"]
    assert not any(hit_used(h) for h in res.hits if h.chunk.doc_id == "DOC-001"), "8.2% must never answer a 7.4% query"


# ------------------------------------------------------------------ scope and deletion
def test_no_hit_from_another_patient_for_a_patient_question(state):
    for query in ["heart failure", "COPD", "lisinopril continued or discontinued"]:
        res = retrieve(state, query, "P-1002")
        assert all(h.chunk.patient_id in (None, "P-1002") for h in res.hits), query


def test_no_patient_note_for_a_question_without_a_patient(state):
    res = retrieve(state, "diabetic chronic kidney disease", None)
    assert all(h.chunk.patient_id is None for h in res.hits)


def test_deleted_source_is_never_retrieved_or_used(state):
    assert "DOC-004" in used_docs(retrieve(state, "HbA1c 7.4%", "P-1001"))
    state.store.remove_document("DOC-004")
    res = retrieve(state, "HbA1c 7.4%", "P-1001")
    assert all(h.chunk.doc_id != "DOC-004" for h in res.hits)
    assert used_docs(res) == []


# ------------------------------------------------------------------ provenance and determinism
def test_every_used_hit_says_why_it_was_retrieved(state):
    res = retrieve(state, "CHF status for this patient", "P-1001")
    for h in res.hits:
        assert h.reasons, h.chunk.chunk_id
        if hit_used(h):
            assert not any(r.startswith("not used") for r in h.reasons)


def test_every_unused_hit_says_why_it_was_not_used(state):
    res = retrieve(state, "pulmonary hypertension", "P-1002")
    for h in res.hits:
        if not hit_used(h):
            assert any(r.startswith("not used") for r in h.reasons), h.chunk.chunk_id


def test_above_threshold_keeps_its_meaning(state):
    thr = state.settings.similarity_threshold or 0.12
    res = retrieve(state, "CHF status for this patient", "P-1001")
    assert all(h.above_threshold == (h.score >= thr) for h in res.hits)
    assert res.num_above_threshold == sum(h.above_threshold for h in res.hits)


def test_retrieval_is_deterministic(state):
    a = retrieve(state, "CHF status for this patient", "P-1001")
    b = retrieve(state, "CHF status for this patient", "P-1001")
    assert [(h.chunk.chunk_id, h.score, hit_used(h), h.reasons) for h in a.hits] == [(h.chunk.chunk_id, h.score, hit_used(h), h.reasons) for h in b.hits]


def test_p2b_citations_are_exact_source_spans(state):
    from app.services.app_state import AppState as _A  # noqa: F401
    st = state
    for q, pid in [("CHF status for this patient", "P-1001"), ("Does the patient have type 2 diabetes with diabetic chronic kidney disease?", "P-1001")]:
        case = st.pipeline.run(AnalyzeRequest(query=q, patient_id=pid), "t")
        for e in case.evidence:
            assert st.documents[e.doc_id].text[e.char_start:e.char_end] == e.quote, e.evidence_id


# ------------------------------------------------------------------ backward compatibility
def test_legacy_hits_without_the_new_fields_fall_back_to_the_threshold():
    from app.schemas.models import Chunk
    chunk = Chunk(chunk_id="DOC-001#c0", doc_id="DOC-001", index=0, text="x", char_start=0, char_end=1, section=None,
                  patient_id="P-1001", doc_type="progress_note", doc_date="2025-01-01", sentence_count=1, overlaps_previous=False)
    legacy = RetrievalHit(chunk=chunk, score=0.5, above_threshold=True)
    assert legacy.used is None and legacy.reasons == []
    assert hit_used(legacy) is True
    assert hit_used(RetrievalHit(chunk=chunk, score=0.1, above_threshold=False)) is False


def test_baseline_strategy_is_unchanged_and_marks_used_as_the_threshold():
    s = make_settings(retrieval_strategy="baseline")
    st = AppState(s, db=Database(":memory:"))
    case = st.pipeline.run(AnalyzeRequest(query="Is heart failure an active condition for this patient?", patient_id="P-1001"), "t")
    assert all(h.used == h.above_threshold for h in case.retrieval.hits)


def test_retrieve_endpoint_returns_the_additive_fields():
    with TestClient(create_app(AppState(make_settings(retrieval_strategy="p2b"), db=Database(":memory:")))) as c:
        body = c.post("/api/retrieve", json={"query": "CHF status for this patient", "patient_id": "P-1001"}).json()
        assert body["hits"] and all({"used", "reasons", "concept_matches", "lexical_score"} <= set(h) for h in body["hits"])


def test_settings_accept_p2b_and_reject_unknown_strategies():
    base = make_settings(retrieval_strategy="p2b")
    base.validate()  # must not raise for the new strategy
    bad = make_settings(retrieval_strategy="magic")
    with pytest.raises(Exception, match="RETRIEVAL_STRATEGY"):
        bad.validate()


def test_code_system_names_are_not_numeric_values(state):
    """'ICD-10' names a code system. It must not require the number 10 to appear in a passage."""
    res = retrieve(state, "Suggest an ICD-10 code for diabetic chronic kidney disease", "P-1001")
    assert {"DOC-001", "DOC-003", "DOC-004"} & set(used_docs(res)), "the diabetic CKD notes must still be usable"


def test_a_number_inside_a_concept_name_does_not_block_its_passage(state):
    """'type 2' is part of the diabetes concept name, not a value. A passage that says 'Diabetic kidney disease is stable.'
    (no 'type 2') must stay usable for a question that says 'type 2 diabetes with diabetic chronic kidney disease'."""
    import numpy as np
    from app.schemas.models import Chunk
    text = "Assessment: Diabetic kidney disease is stable."
    chunk = Chunk(chunk_id="DOC-900#c0", doc_id="DOC-900", index=0, text=text, char_start=0, char_end=len(text), section="ASSESSMENT",
                  patient_id="P-1011", doc_type="progress_note", doc_date="2025-11-02", sentence_count=1, overlaps_previous=False)
    vec = state.services.retriever.embedder.embed([text])
    state.store.add([chunk], vec)
    res = retrieve(state, "Does the patient have type 2 diabetes with diabetic chronic kidney disease?", "P-1011")
    assert "DOC-900" in used_docs(res)
