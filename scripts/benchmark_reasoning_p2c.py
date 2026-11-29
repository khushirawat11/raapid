"""P2C: frozen structured-reasoning expectations and invariants, plus the clinical-status gold sets.

Usage (repository root): .venv/bin/python scripts/benchmark_reasoning_p2c.py --out reasoning_p2c
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import Settings  # noqa: E402
from app.evaluation.reasoning_eval import run_frozen  # noqa: E402
from app.services.app_state import AppState  # noqa: E402
from app.storage.db import Database  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="reasoning_p2c")
    args = ap.parse_args()
    state = AppState(Settings(), db=Database(":memory:"))
    res = run_frozen(state)
    print(f"[frozen reasoning] {res['passed']}/{res['total']} expectations met; invariant violations: {len(res['invariant_violations'])}")
    for r in res["cases"]:
        print(f"  {r['id']} {'PASS' if r['passed'] else 'FAIL'} {r['failures'] or ''} {r['reasoning']}")
    for v in res["invariant_violations"][:20]:
        print("  INVARIANT", v)
    out = ROOT / "evaluations" / "results" / f"{args.out}.json"
    out.write_text(json.dumps({"note": "Deterministic rule-based reasoning on the synthetic corpus, mock LLM. Not model performance.",
                               "frozen_cases": res}, indent=2))
    print("wrote", out)


if __name__ == "__main__":
    main()
