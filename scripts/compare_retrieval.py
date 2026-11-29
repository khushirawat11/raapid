"""Compare retrieval configurations on the SAME 16 evaluation cases (prompt v2, mock LLM) plus the synonym probe.

Thresholds come from data/reference/thresholds.json (calibrated on a disjoint set). The legacy lexical
configuration at its hand-tuned 0.12 is included for transparency.
Usage: .venv/bin/python scripts/compare_retrieval.py
"""
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.core.config import get_settings  # noqa: E402
from app.evaluation.runner import run_suite  # noqa: E402
from app.services.app_state import AppState  # noqa: E402
from app.storage.db import Database  # noqa: E402

NEURAL = ["sentence-transformers/all-MiniLM-L6-v2", "BAAI/bge-small-en-v1.5", "BAAI/bge-base-en-v1.5"]
CONFIGS = [("lexical (legacy hand-tuned 0.12)", "hashing", None, 0.12), ("lexical (calibrated)", "hashing", None, None)]
CONFIGS += [(f"neural {m.split('/')[-1]}", "fastembed", m, None) for m in NEURAL]
CONFIGS += [(f"hybrid {m.split('/')[-1]}", "hybrid", m, None) for m in NEURAL]
KEYS = ["cases_passed", "retrieval_precision_at_k", "retrieval_recall_at_k", "citation_precision", "citation_recall",
        "unsupported_claim_rate_final", "unsupported_claims_approvable", "abstention_precision", "abstention_recall",
        "contradiction_recall", "avg_retrieval_ms", "avg_latency_ms"]


def probe(state, probes):
    rec, mrr, ms = [], [], []
    for p in probes:
        t = time.perf_counter()
        r = state.services.retriever.retrieve(p["query"], p["patient_id"], state.settings.top_k, state.settings.similarity_threshold)
        ms.append((time.perf_counter() - t) * 1000)
        above = [h.chunk.doc_id for h in r.hits if h.above_threshold]
        rec.append(len(set(above) & set(p["relevant_docs"])) / len(p["relevant_docs"]))
        rank = next((i + 1 for i, d in enumerate(above) if d in p["relevant_docs"]), None)
        mrr.append(1 / rank if rank else 0.0)
    return {"probe_recall_at_k": round(float(np.mean(rec)), 4), "probe_mrr": round(float(np.mean(mrr)), 4),
            "probe_query_ms": round(float(np.mean(ms)), 2)}


def main():
    probes = json.loads((ROOT / "evaluations/test_cases/retrieval_probe.json").read_text())["probes"]
    rows = []
    for label, provider, model, thr in CONFIGS:
        s = get_settings()
        s.log_level, s.embedding_provider, s.similarity_threshold = "WARNING", provider, thr
        s.llm_provider = "mock"  # MOCK-only comparison; never make live calls
        if model:
            s.embedding_model = model
        t = time.perf_counter()
        state = AppState(s, db=Database(":memory:"))
        startup = round(time.perf_counter() - t, 2)
        rep = run_suite(state, "v2")
        row = {"config": label, "embedder": state.embedder.name, "threshold": s.similarity_threshold, "startup_s": startup,
               **{k: rep["summary"][k] for k in KEYS}, **probe(state, probes),
               "failed_cases": [c["id"] for c in rep["cases"] if not c["passed"]]}
        rows.append(row)
        print(f"{label:34s} pass={row['cases_passed']}/16 P@k={row['retrieval_precision_at_k']} R@k={row['retrieval_recall_at_k']} "
              f"probeR={row['probe_recall_at_k']} fails={row['failed_cases']}")
    out = ROOT / "evaluations/results"
    (out / "retrieval_comparison.json").write_text(json.dumps(rows, indent=2))
    cols = ["config", "threshold", "cases_passed", "retrieval_precision_at_k", "retrieval_recall_at_k", "probe_recall_at_k",
            "probe_mrr", "citation_precision", "citation_recall", "unsupported_claim_rate_final", "abstention_recall",
            "avg_retrieval_ms", "startup_s", "failed_cases"]
    fmt = lambda v: "n/a" if v is None else (f"{v:.3f}" if isinstance(v, float) else ", ".join(v) if isinstance(v, list) else str(v))
    md = ["# Retrieval comparison (actual run, prompt v2, MOCK LLM)", "",
          "Same 16 evaluation cases for every row; thresholds calibrated on a disjoint set (`scripts/calibrate_thresholds.py`).", "",
          "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    md += ["| " + " | ".join(fmt(r[c]) for c in cols) + " |" for r in rows]
    (out / "retrieval_comparison.md").write_text("\n".join(md) + "\n")
    print("wrote", out / "retrieval_comparison.md")


if __name__ == "__main__":
    main()
