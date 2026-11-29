"""Union retrieval (experimental). Guarantees: threshold applied to each hit's own score, no hit below threshold,
scores are not rescaled, and the default strategy is still the baseline."""
from app.core.config import Settings


def test_default_strategy_is_baseline():
    import os
    os.environ.pop("RETRIEVAL_STRATEGY", None)
    assert Settings().retrieval_strategy == "baseline"


def test_union_never_returns_below_threshold_and_keeps_scores(state):
    r = state.services.retriever
    t = state.settings.similarity_threshold
    u = r.retrieve_union(["Is hypertension documented", "Hypertension"], "P-1001", 6, t, strict_scope=True)
    assert all(h.score >= t and h.above_threshold for h in u.hits)
    single = {h.chunk.chunk_id: h.score for h in r.retrieve("Hypertension", "P-1001", 50, -1.0, strict_scope=True).hits}
    assert all(abs(h.score - single[h.chunk.chunk_id]) < 1e-9 for h in u.hits if h.chunk.chunk_id in single)


def test_union_keeps_patient_isolation(state):
    u = state.services.retriever.retrieve_union(["Is COPD documented", "Chronic obstructive pulmonary disease"], "P-1002", 6,
                                                state.settings.similarity_threshold, strict_scope=True)
    assert all(h.chunk.patient_id in (None, "P-1002") for h in u.hits)


def test_union_pipeline_path_only_for_condition_questions(state):
    import dataclasses
    from app.agents.pipeline import Pipeline
    from app.schemas.models import AnalyzeRequest
    s = dataclasses.replace(state.settings, retrieval_strategy="union")
    svc = dataclasses.replace(state.services, settings=s)
    r = Pipeline(svc, sleep=lambda _: None).run(AnalyzeRequest(query="Does the payer policy accept problem-list-only documentation for HCC capture?"), "req_u1")
    assert r.retrieval.query_used == r.query_understanding.normalized_query  # policy questions keep the single query
