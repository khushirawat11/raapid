"""P2B: retrieval latency, repeated, for each strategy on the frozen benchmark queries.

Each query is run REPEATS times per strategy through the real pipeline; the stage-2 (retrieval) duration and the total
pipeline latency are summarised by median and p95. Deterministic work, but timings vary between runs, so the repeats matter.

Usage (repository root): .venv/bin/python scripts/benchmark_retrieval_latency.py --strategies baseline p2b --repeats 5
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import Settings  # noqa: E402
from app.schemas.models import AnalyzeRequest  # noqa: E402
from app.services.app_state import AppState  # noqa: E402
from app.storage.db import Database  # noqa: E402

SETS = [ROOT / "evaluations" / "test_cases" / "retrieval_p2b_cases.json", ROOT / "evaluations" / "test_cases" / "retrieval_p2b_holdout.json"]


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--strategies", nargs="+", default=["baseline", "p2b"])
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--out", default="retrieval_latency_p2b")
    args = ap.parse_args()
    queries = [c for f in SETS for c in json.loads(f.read_text())["cases"]]
    result = {}
    for strategy in args.strategies:
        s = Settings()
        s.retrieval_strategy = strategy
        state = AppState(s, db=Database(":memory:"))
        for c in queries[:3]:  # warm-up, not counted
            state.pipeline.run(AnalyzeRequest(query=c["query"], patient_id=c["patient_id"]), "warm")
        retr, total = [], []
        for _ in range(args.repeats):
            for c in queries:
                case = state.pipeline.run(AnalyzeRequest(query=c["query"], patient_id=c["patient_id"]), "lat")
                total.append(case.processing_metadata.latency_ms)
                retr += [st.duration_ms for st in case.processing_metadata.stage_trace if st.stage == "2_evidence_retrieval" and st.status == "OK"]
        result[strategy] = {"runs": len(total), "retrieval_ms_median": round(statistics.median(retr), 3), "retrieval_ms_p95": round(pct(retr, 0.95), 3),
                            "pipeline_ms_median": round(statistics.median(total), 3), "pipeline_ms_p95": round(pct(total, 0.95), 3)}
        print(strategy, result[strategy], flush=True)
    out = ROOT / "evaluations" / "results" / f"{args.out}.json"
    out.write_text(json.dumps({"note": "Wall-clock on this machine, deterministic workload, mock LLM. Repeated runs; not a production benchmark.",
                               "repeats": args.repeats, "queries": len(queries), "strategies": result}, indent=2))
    print("wrote", out)


if __name__ == "__main__":
    main()
