"""Run the held-out cases (evaluations/test_cases/heldout_cases.json) for one prompt version.

MOCK by default. Live needs --live --confirm and is local-only; it uses the same guards as run_eval_live.py.
Writes evaluations/results/heldout_<version>[_live_<provider>_<model>].json. Kept separate from the 16-case results.

Usage:  .venv/bin/python scripts/run_heldout.py v2 v3
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.core.config import get_settings  # noqa: E402
from app.evaluation.runner import run_suite  # noqa: E402
from app.services.app_state import AppState  # noqa: E402
from app.storage.db import Database  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("versions", nargs="+")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--confirm", action="store_true")
    ap.add_argument("--provider", default="gemini")
    a = ap.parse_args()
    s = get_settings()
    s.log_level = "WARNING"
    if a.live:
        if s.is_production:
            sys.exit("Refusing: live runs are local-only.")
        if not a.confirm:
            sys.exit("Live run requested. Re-run with --live --confirm to make API calls.")
        s.llm_provider = a.provider
        s.validate()
    else:
        s.llm_provider = "mock"
    state = AppState(s, db=Database(":memory:"))
    cases = json.loads((ROOT / "evaluations/test_cases/heldout_cases.json").read_text())["cases"]
    for v in a.versions:
        rep = run_suite(state, v, cases=cases, live=a.live, pace_s=20.0 if a.live else 0.0)
        full = rep.pop("full_cases", None)
        suffix = f"_live_{a.provider}_{state.services.llm.model}" if a.live else "_mock"
        out = ROOT / "evaluations/results" / f"heldout_{v}{suffix}.json"
        out.write_text(json.dumps(rep, indent=2))
        if full is not None:
            (ROOT / "evaluations/results" / f"heldout_{v}{suffix}_outputs.json").write_text(json.dumps(full, indent=2))
        sm = rep["summary"]
        print(f"[{v}{suffix}] {sm['cases_passed']}/{sm['cases_total']} passed · citation recall {sm['citation_recall']} · "
              f"unsupported approvable {sm['unsupported_claims_approvable']} · wrote {out.name}")
        for c in rep["cases"]:
            if not c["passed"]:
                print("   FAIL", c["id"], [x["name"] for x in c["checks"] if not x["passed"]])


if __name__ == "__main__":
    main()
