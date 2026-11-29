"""P2C: score clinical-status classification against the frozen gold sets.

Uses the same functions the pipeline uses (classify for the assertion, clinical_status_of for the presentation status).
Deterministic. No model is called.

Usage (from the repository root): .venv/bin/python scripts/benchmark_clinical_status_p2c.py --set tuning --out clinical_status_tuning
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.agents.assertion import classify, clinical_status_of  # noqa: E402
from app.knowledge.concepts import CONCEPTS  # noqa: E402

SETS = {"tuning": ROOT / "evaluations" / "test_cases" / "clinical_status_p2c_tuning.json",
        "holdout": ROOT / "evaluations" / "test_cases" / "clinical_status_p2c_holdout.json"}


def score(rows):
    out, confusion = [], Counter()
    unmatched = []
    for r in rows:
        concept = CONCEPTS[r["concept"]]
        if not concept.regex().search(r["sentence"]):
            unmatched.append(r["sentence"])
        assertion = classify(r["sentence"], concept, None)
        got = clinical_status_of(r["sentence"], assertion, True, concept.kind, concept)  # same arguments as the pipeline
        got_v = got.value if got is not None else None
        ok = got_v == r["gold"]
        if not ok:
            confusion[(r["gold"], got_v)] += 1
        out.append({"concept": r["concept"], "sentence": r["sentence"], "gold": r["gold"], "got": got_v,
                    "assertion": assertion.value, "correct": ok})
    n = len(out)
    correct = sum(x["correct"] for x in out)
    per_gold = {}
    for g in sorted({x["gold"] for x in out}):
        sub = [x for x in out if x["gold"] == g]
        per_gold[g] = {"n": len(sub), "correct": sum(x["correct"] for x in sub)}
    return {"n": n, "accuracy": round(correct / n, 4), "correct": correct, "per_gold": per_gold,
            "errors": [x for x in out if not x["correct"]],
            "confusions": [{"gold": g, "got": p, "count": c} for (g, p), c in confusion.most_common()],
            "concept_not_matched_in_sentence": unmatched}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="tuning", choices=list(SETS))
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    rows = json.loads(SETS[args.set].read_text())["rows"]
    res = score(rows)
    print(f"[{args.set}] accuracy {res['accuracy']} ({res['correct']}/{res['n']})")
    for e in res["errors"]:
        print(f"  ERROR gold={e['gold']} got={e['got']} assertion={e['assertion']} :: {e['sentence']}")
    if args.out:
        out = ROOT / "evaluations" / "results" / f"{args.out}.json"
        out.write_text(json.dumps({"note": "Deterministic rule-based classification against a frozen synthetic gold set. Not a model result.",
                                   "set": args.set, "result": res}, indent=2))
        print("wrote", out)


if __name__ == "__main__":
    main()
