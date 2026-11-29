"""Neural (ONNX) retrieval path. Skipped automatically if fastembed or the model cannot be loaded offline."""
import pytest

from tests.conftest import make_settings


@pytest.fixture(scope="module")
def neural_state():
    pytest.importorskip("fastembed")
    from app.services.app_state import AppState
    from app.storage.db import Database
    s = make_settings(embedding_provider="fastembed", embedding_model="sentence-transformers/all-MiniLM-L6-v2", similarity_threshold=None)
    try:
        return AppState(s, db=Database(":memory:"))
    except Exception as e:  # model not cached and no network
        pytest.skip(f"embedding model unavailable: {type(e).__name__}")


def test_threshold_comes_from_calibration_file(neural_state):
    import json
    t = json.loads((neural_state.settings.reference_dir / "thresholds.json").read_text())["thresholds"][neural_state.embedder.name]["threshold"]
    assert neural_state.settings.similarity_threshold == t


def test_synonym_query_retrieves_without_word_overlap(neural_state):
    r = neural_state.services.retriever.retrieve("weak heart pump with breathlessness on exertion", "P-1001", 6, neural_state.settings.similarity_threshold)
    assert {"DOC-002", "DOC-003"} & {h.chunk.doc_id for h in r.hits if h.above_threshold}


def test_patient_isolation_and_metadata_preserved(neural_state):
    r = neural_state.services.retriever.retrieve("heart failure ejection fraction", "P-1002", 20, 0.0)
    assert r.hits and all(h.chunk.patient_id in (None, "P-1002") for h in r.hits)
    for h in r.hits:
        doc = neural_state.documents[h.chunk.doc_id]
        assert doc.text[h.chunk.char_start:h.chunk.char_end] == h.chunk.text


def test_off_corpus_query_abstains_end_to_end(neural_state):
    from app.schemas.models import AnalyzeRequest
    r = neural_state.pipeline.run(AnalyzeRequest(query="What is the best pizza topping in Rome?"), "req_n1")
    assert r.abstention_reason is not None and not r.suggested_findings


def test_supported_case_still_verified_end_to_end(neural_state):
    from app.schemas.models import AnalyzeRequest
    r = neural_state.pipeline.run(AnalyzeRequest(query="Does the patient have type 2 diabetes with diabetic chronic kidney disease?", patient_id="P-1001"), "req_n2")
    assert r.review_state.value == "READY_FOR_REVIEW" and all(e.verified for e in r.evidence)


def test_hybrid_score_is_exact_convex_combination():
    pytest.importorskip("fastembed")
    import numpy as np
    from app.retrieval.embeddings import FastEmbedEmbedder, HashingEmbedder, HybridEmbedder
    s = make_settings()
    try:
        n = FastEmbedEmbedder("sentence-transformers/all-MiniLM-L6-v2", s.embedding_cache_dir)
    except Exception as e:
        pytest.skip(f"embedding model unavailable: {type(e).__name__}")
    lx, h = HashingEmbedder(), HybridEmbedder(n, HashingEmbedder(), 0.3)
    q, d = "heart failure", "Chronic systolic heart failure, ongoing."
    expect = 0.3 * float(n.embed_query(q) @ n.embed([d])[0]) + 0.7 * float(lx.embed([q])[0] @ lx.embed([d])[0])
    assert abs(float(h.embed_query(q) @ h.embed([d])[0]) - expect) < 1e-5
