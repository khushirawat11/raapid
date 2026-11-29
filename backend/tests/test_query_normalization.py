"""Retrieval-query normalisation: removes meta-questions about documentation sources, keeps the clinical wording.
The ORIGINAL query is never changed (it is what the case reports and what the evaluation checks)."""
import pytest

from app.agents.query_understanding import strip_meta, understand


@pytest.mark.parametrize("query,expected", [
    ("Is COPD documented, and which documents support it?", "Is COPD documented"),
    ("Is depression documented for P-1002, and which notes support it?", "Is depression documented"),
    ("Is hypertension documented for P-1001, and which documents support it?", "Is hypertension documented"),
])
def test_meta_question_removed(query, expected):
    assert understand(query, None).normalized_query == expected


def test_original_query_is_untouched_and_note_is_recorded():
    q = "Is COPD documented, and which documents support it?"
    u = understand(q, "P-1002")
    assert "which documents" not in u.normalized_query.lower()
    assert any("normalised" in n for n in u.notes)


@pytest.mark.parametrize("query", [
    "Is COPD documented?",
    "Which documents mention COPD?",          # 'mention COPD' is clinical content, not the pronoun form: kept
    "Suggest an ICD-10 code for acute myocardial infarction.",
    "What is the best pizza topping in Rome?",
])
def test_queries_without_the_meta_pattern_are_unchanged(query):
    assert strip_meta(query)[1] is False


def test_guard_keeps_original_when_stripping_would_leave_almost_nothing():
    text, changed = strip_meta("which documents support it?")
    assert text == "which documents support it?" and changed is False


def test_policy_question_still_retrieves_policy_text(state):
    u = understand("Does the payer policy accept problem-list-only documentation for HCC capture?", None)
    r = state.services.retriever.retrieve(u.normalized_query, None, 6, state.settings.similarity_threshold, strict_scope=True)
    assert any(h.above_threshold and h.chunk.doc_id == "DOC-007" for h in r.hits)
