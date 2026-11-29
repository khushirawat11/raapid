"""LOCAL-ONLY: run the same 16 evaluation cases against a REAL LLM and compare with the mock v2 run.

Safety rails
  * provider key is read from the backend environment / git-ignored .env only (GEMINI_API_KEY or ANTHROPIC_API_KEY);
    never pass a key on the command line;
  * refuses to run when APP_ENV=production (this is a local evaluation tool, not a deployed feature);
  * refuses to make calls without --confirm, after printing the expected number of calls and a cost ceiling;
  * paces requests (--pace seconds between cases) and really sleeps on backoff, to respect free-tier rate limits.
Results are written to evaluations/results/eval_live_<provider>_<model>.json and labelled LIVE.

Usage:
  .venv/bin/python scripts/run_eval_live.py                      # dry run: shows plan, makes NO API calls
  .venv/bin/python scripts/run_eval_live.py --confirm            # Gemini (default provider), real calls
  .venv/bin/python scripts/run_eval_live.py --confirm   # defaults: gemini-3.5-flash-lite, 20 s pacing
  .venv/bin/python scripts/run_eval_live.py --confirm --provider anthropic
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.core.config import get_settings  # noqa: E402

# ~20 real calls: 16 cases; repair faults add a few; the llm_timeout fault never reaches the API.
CALLS, IN_TOK, OUT_TOK = 20, 6000, 6000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", choices=["gemini", "anthropic"], default="gemini")
    ap.add_argument("--model", default=None)
    ap.add_argument("--prompt-version", default="v2")
    ap.add_argument("--pace", type=float, default=20.0, help="seconds between cases (free-tier friendly)")
    ap.add_argument("--confirm", action="store_true")
    a = ap.parse_args()
    s = get_settings()
    if s.is_production:
        sys.exit("Refusing: live evaluation is local-only (APP_ENV=production).")
    s.llm_provider, s.log_level = a.provider, "WARNING"
    key_var = "GEMINI_API_KEY" if a.provider == "gemini" else "ANTHROPIC_API_KEY"
    if not (s.gemini_api_key if a.provider == "gemini" else s.anthropic_api_key):
        sys.exit(f"{key_var} is not set. Add it to clinsure-ai/.env (git-ignored) or export it in your shell. Nothing was sent.")
    if a.model:
        if a.provider == "gemini":
            s.gemini_model = a.model
        else:
            s.llm_model = a.model
    model = s.active_llm_model
    prices = json.loads((s.reference_dir / "model_pricing.json").read_text())["models"].get(model)
    print(f"Provider {a.provider} · model {model} · prompt {a.prompt_version} · ~{CALLS} calls · {a.pace:.0f}s pacing")
    if prices:
        ceiling = CALLS * (IN_TOK * prices["input_per_mtok"] + OUT_TOK * prices["output_per_mtok"]) / 1e6
        print(f"Paid-tier cost ceiling ~${ceiling:.2f} (Gemini free tier: $0 within quota; free-tier content may be used by Google to improve products - synthetic data only).")
    if not a.confirm:
        sys.exit("Dry run only. Re-run with --confirm to make the live API calls.")
    from app.evaluation.runner import run_suite
    from app.services.app_state import AppState
    from app.storage.db import Database
    s.validate()
    state = AppState(s, db=Database(s.db_path))
    rep = run_suite(state, a.prompt_version, live=True, pace_s=a.pace,
                    progress=lambda i, n, cid: print(f"  case {i}/{n} {cid}", flush=True))
    full = rep.pop("full_cases", [])
    for case_dump in full:  # every live case is stored in the database as well
        from app.schemas.models import CaseResult
        state.db.save_case(CaseResult.model_validate(case_dump))
    state.db.save_eval(rep["run_id"], f"{a.prompt_version}-live-{a.provider}", rep["ran_at"], rep)
    out = ROOT / "evaluations/results" / f"eval_live_{a.provider}_{model}.json"
    out.write_text(json.dumps(rep, indent=2))
    # Full audit artifact: exact context sent, every raw reply, and claimed-vs-verified claims per case.
    audit = ROOT / "evaluations/results" / f"live_outputs_{a.provider}_{model}.json"
    audit.write_text(json.dumps({"run_id": rep["run_id"], "provider": a.provider, "model": model,
                                 "note": "Full live outputs for audit. Synthetic data only. Contains raw model text.",
                                 "cases": full}, indent=2))
    print("audit written", audit)
    mock = json.loads((ROOT / "evaluations/results/eval_v2.json").read_text())
    keys = ["cases_passed", "retrieval_precision_at_k", "retrieval_recall_at_k", "citation_precision", "citation_recall",
            "raw_model_unsupported_claim_rate", "raw_model_assertion_mismatch_rate", "unsupported_claims_approvable",
            "schema_first_attempt_pass_rate", "schema_final_pass_rate", "abstention_precision", "abstention_recall",
            "contradiction_precision", "contradiction_recall", "avg_latency_ms", "p95_latency_ms",
            "total_prompt_tokens", "total_completion_tokens", "estimated_cost_usd"]
    print(f"\n{'metric':36s} {'MOCK v2':>12s} {'LIVE ' + model:>26s}")
    for k in keys:
        print(f"{k:36s} {str(mock['summary'].get(k)):>12s} {str(rep['summary'].get(k)):>26s}")
    print("served models:", rep["summary"]["llm_served_models"])
    print("failed cases:", [(c["id"], [x["name"] for x in c["checks"] if not x["passed"]]) for c in rep["cases"] if not c["passed"]])
    print("wrote", out)


if __name__ == "__main__":
    main()
