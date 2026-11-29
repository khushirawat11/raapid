"""P1: audit capture for live runs. Offline (mock provider only). Proves capture is OFF by default, records the exact
context and raw replies when ON, and does not change any metric."""
import dataclasses

from app.agents.pipeline import Pipeline
from app.evaluation.runner import run_suite
from app.schemas.models import AnalyzeRequest


def test_capture_is_off_by_default(state):
    r = state.pipeline.run(AnalyzeRequest(query="Is COPD documented?", patient_id="P-1002"), "req_dbg0")
    assert r.processing_metadata.debug is None


def test_capture_records_context_raw_replies_and_claims(state):
    pipe = Pipeline(dataclasses.replace(state.services), sleep=lambda _: None, capture_debug=True)
    r = pipe.run(AnalyzeRequest(query="Is COPD documented, and which documents support it?", patient_id="P-1002"), "req_dbg1")
    d = r.processing_metadata.debug
    assert d is not None
    assert {"context_sent", "raw_replies", "claims"} <= set(d)
    chunk_ids = {c["chunk_id"] for c in d["context_sent"]["retrieved_chunks"]}
    assert "DOC-005#c0" in chunk_ids and "DOC-010#c0" in chunk_ids  # the context Gemini would have received
    assert len(d["raw_replies"]) == 1 and d["raw_replies"][0].strip().startswith("{")
    claim = d["claims"][0]
    assert set(claim) == {"finding_id", "concept", "model_claimed", "verified", "coverage"}


def test_eval_rows_carry_findings_and_full_outputs_only_when_live(state):
    rep = run_suite(state, "v2")
    assert "full_cases" not in rep
    row = next(c for c in rep["cases"] if c["id"] == "E01")
    assert row["findings"] and set(row["findings"][0]) == {"concept", "model_claimed", "verified", "coverage"}
    assert rep["summary"]["cases_passed"] == 16  # unchanged by the audit capture

    live = run_suite(state, "v2", live=True, pace_s=0.0)  # still the mock provider: no API call
    assert len(live["full_cases"]) == 16
    assert all(c["processing_metadata"]["debug"] is not None for c in live["full_cases"])
    assert live["summary"]["cases_passed"] == 16
