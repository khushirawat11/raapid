"""Run the evaluation suite for v1 and v2 and write JSON + Markdown results to evaluations/results/.

Usage:  .venv/bin/python scripts/run_eval.py [v1 v2]
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.config import get_settings  # noqa: E402
from app.evaluation.runner import run_suite  # noqa: E402
from app.services.app_state import AppState  # noqa: E402
from app.storage.db import Database  # noqa: E402


def fmt(v):
    return "n/a" if v is None else (f"{v:.2%}" if isinstance(v, float) and v <= 1 else str(v))


def main(versions):
    s = get_settings()
    s.log_level = "WARNING"
    s.llm_provider = "mock"  # this script is MOCK-only; never let a provider in .env make live calls
    state = AppState(s, db=Database(s.db_path))
    out = s.eval_dir / "results"
    out.mkdir(parents=True, exist_ok=True)
    reports = {}
    for v in versions:
        rep = run_suite(state, v)
        state.db.save_eval(rep["run_id"], v, rep["ran_at"], rep)
        (out / f"eval_{v}.json").write_text(json.dumps(rep, indent=2))
        reports[v] = rep
        print(f"[{v}] {rep['summary']['cases_passed']}/{rep['summary']['cases_total']} passed")
        for c in rep["cases"]:
            if not c["passed"]:
                print("   FAIL", c["id"], c["category"], [x["name"] for x in c["checks"] if not x["passed"]])
    keys = list(next(iter(reports.values()))["summary"])
    lines = ["# Evaluation results", "", f"_{next(iter(reports.values()))['note']}_", "",
             "| metric | " + " | ".join(reports) + " |", "|---|" + "---|" * len(reports)]
    lines += [f"| {k} | " + " | ".join(fmt(r["summary"][k]) for r in reports.values()) + " |" for k in keys]
    for v, r in reports.items():
        lines += ["", f"## {v} per-case", "", "| id | category | passed | review_state | failed checks |", "|---|---|---|---|---|"]
        lines += [f"| {c['id']} | {c['category']} | {'PASS' if c['passed'] else 'FAIL'} | {c['review_state']} | "
                  f"{', '.join(x['name'] for x in c['checks'] if not x['passed']) or '-'} |" for c in r["cases"]]
    (out / "summary.md").write_text("\n".join(lines) + "\n")
    print("wrote", out / "summary.md")


if __name__ == "__main__":
    main(sys.argv[1:] or ["v1", "v2"])
