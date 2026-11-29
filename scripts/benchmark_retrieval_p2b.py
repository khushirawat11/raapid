"""P2B retrieval benchmark: run every frozen case through the real pipeline for each retrieval strategy and score it.

Deterministic for a given embedder. Uses the same embedding provider and calibrated threshold as the running app
(Settings defaults), and the mock LLM. Nothing here calls a live model.

A document is "used" when the pipeline's evidence extraction would look at it: a hit with ``used`` set (P2B and later), or
``above_threshold`` for strategies that predate the field.

Scores (per case unless noted):
  * precision / recall of used documents against relevant_docs (positive cases only)
  * false positives on negative cases (every used document is wrong)
  * scope violations: any returned hit from another patient, or any patient document for a no-patient query (must be 0)
  * status recall: how many documents with a non-active status (negated, resolved, historical, uncertain) were used
  * citation exactness: every evidence item's quote equals its exact source span, and the share of verified citations

Usage (from the repository root, with the project venv):
  .venv/bin/python scripts/benchmark_retrieval_p2b.py --strategies baseline union p2b --out retrieval_p2b
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import Settings  # noqa: E402
from app.schemas.models import AnalyzeRequest  # noqa: E402
from app.services.app_state import AppState  # noqa: E402
from app.storage.db import Database  # noqa: E402

CASES_DIR = ROOT / "evaluations" / "test_cases"
NON_ACTIVE = {"NEGATED", "RESOLVED", "HISTORICAL", "UNCERTAIN"}


def used(h) -> bool:
    u = getattr(h, "used", None)
    return h.above_threshold if u is None else bool(u)


def run_strategy(strategy: str, cases):
    settings = Settings()
    settings.retrieval_strategy = strategy
    state = AppState(settings, db=Database(":memory:"))
    rows = []
    for c in cases:
        req = AnalyzeRequest(query=c["query"], patient_id=c["patient_id"])
        case = state.pipeline.run(req, f"bench_{strategy}_{c['id']}")
        hits = case.retrieval.hits if case.retrieval else []
        used_docs = sorted({h.chunk.doc_id for h in hits if used(h)})
        rel = set(c["relevant_docs"])
        pid = c["patient_id"]
        violations = [h.chunk.doc_id for h in hits if h.chunk.patient_id is not None and h.chunk.patient_id != pid]
        ud = set(used_docs)
        row = {"id": c["id"], "category": c["category"], "query": c["query"], "patient_id": pid,
               "relevant_docs": sorted(rel), "used_docs": used_docs, "scope_violations": sorted(set(violations)),
               "state": case.review_state.value, "latency_ms": case.processing_metadata.latency_ms}
        if rel:
            hit_rel = ud & rel
            row["precision"] = round(len(hit_rel) / len(ud), 4) if ud else 0.0
            row["recall"] = round(len(hit_rel) / len(rel), 4)
            row["missing_docs"] = sorted(rel - ud)
            row["extra_docs"] = sorted(ud - rel)
        else:
            row["false_positive_docs"] = sorted(ud)
        status_hits = {}
        for doc, st in c.get("statuses", {}).items():
            if st in NON_ACTIVE:
                status_hits[doc] = {"status": st, "used": doc in ud}
        row["non_active_status_docs"] = status_hits
        ev = case.evidence
        docs = {d: state.documents[d] for d in {e.doc_id for e in ev} if d in state.documents}
        exact = sum(1 for e in ev if e.doc_id in docs and docs[e.doc_id].text[e.char_start:e.char_end] == e.quote)
        verified = sum(1 for e in ev if e.verified)
        row["citations"] = {"total": len(ev), "verified": verified, "exact_span": exact,
                            "invalid_exact": [e.evidence_id for e in ev if not (e.doc_id in docs and docs[e.doc_id].text[e.char_start:e.char_end] == e.quote)]}
        rows.append(row)
    return rows


def aggregate(rows):
    pos = [r for r in rows if "recall" in r]
    neg = [r for r in rows if "false_positive_docs" in r]
    agg = {
        "cases": len(rows),
        "positive_cases": len(pos),
        "mean_precision": round(sum(r["precision"] for r in pos) / len(pos), 4) if pos else None,
        "mean_recall": round(sum(r["recall"] for r in pos) / len(pos), 4) if pos else None,
        "fully_recalled_cases": sum(1 for r in pos if r["recall"] == 1.0),
        "negative_cases": len(neg),
        "negative_false_positive_docs": sum(len(r["false_positive_docs"]) for r in neg),
        "negative_cases_with_any_fp": sum(1 for r in neg if r["false_positive_docs"]),
        "scope_violations": sum(len(r["scope_violations"]) for r in rows),
        "citations_total": sum(r["citations"]["total"] for r in rows),
        "citations_exact_span": sum(r["citations"]["exact_span"] for r in rows),
        "citations_verified": sum(r["citations"]["verified"] for r in rows),
        "mean_latency_ms": round(sum(r["latency_ms"] for r in rows) / len(rows), 2),
    }
    agg["citation_exact_rate"] = round(agg["citations_exact_span"] / agg["citations_total"], 4) if agg["citations_total"] else None
    status = defaultdict(lambda: [0, 0])
    for r in rows:
        for info in r["non_active_status_docs"].values():
            status[info["status"]][0] += 1
            status[info["status"]][1] += int(info["used"])
    agg["non_active_recall"] = {k: {"used": v[1], "total": v[0]} for k, v in sorted(status.items())}
    cats = defaultdict(list)
    for r in pos:
        cats[r["category"]].append(r["recall"])
    agg["recall_by_category"] = {k: round(sum(v) / len(v), 4) for k, v in sorted(cats.items())}
    agg["failures"] = [{"id": r["id"], "category": r["category"], "missing": r.get("missing_docs"), "extra": r.get("extra_docs"),
                        "false_positives": r.get("false_positive_docs"), "scope_violations": r["scope_violations"]}
                       for r in rows if (r.get("missing_docs") or r.get("extra_docs") or r.get("false_positive_docs") or r["scope_violations"])]
    return agg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--strategies", nargs="+", default=["baseline"])
    ap.add_argument("--out", default="retrieval_p2b")
    ap.add_argument("--set", default="tuning", choices=["tuning", "holdout"])
    args = ap.parse_args()
    cases_file = CASES_DIR / ("retrieval_p2b_cases.json" if args.set == "tuning" else "retrieval_p2b_holdout.json")
    cases = json.loads(cases_file.read_text())["cases"]
    results = {}
    for strategy in args.strategies:
        rows = run_strategy(strategy, cases)
        results[strategy] = {"aggregate": aggregate(rows), "cases": rows}
        a = results[strategy]["aggregate"]
        print(f"[{args.set}/{strategy}] precision {a['mean_precision']} recall {a['mean_recall']} fully-recalled {a['fully_recalled_cases']}/{a['positive_cases']} "
              f"neg-FP {a['negative_false_positive_docs']} scope-violations {a['scope_violations']} citation-exact {a['citation_exact_rate']}", flush=True)
    out = ROOT / "evaluations" / "results" / f"{args.out}.json"
    out.write_text(json.dumps({"note": "Synthetic corpus, deterministic embedder configured by Settings, mock LLM. Not live model performance.",
                               "cases_file": cases_file.name, "set": args.set, "strategies": results}, indent=2))
    print("wrote", out)


if __name__ == "__main__":
    main()
