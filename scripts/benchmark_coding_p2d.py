"""P2D: score ICD-10-CM coding lookups against the frozen benchmark.

Modes:
  before  the curated 25-entry table only (what existed before P2D). Baseline.
  after   the TerminologyService: official FY2027 snapshot for the subset, curated table as labelled fallback.

Deterministic. No model is called. Synthetic sentences only.

Usage (from the repository root):
  .venv/bin/python scripts/benchmark_coding_p2d.py --mode before --out coding_p2d_before
  .venv/bin/python scripts/benchmark_coding_p2d.py --mode after --out coding_p2d_after
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.knowledge.concepts import CONCEPTS  # noqa: E402
from app.tools.icd10 import ICD10Lookup  # noqa: E402

CASES = ROOT / "evaluations" / "test_cases" / "coding_p2d_cases.json"
CURATED = ROOT / "data" / "reference" / "icd10_mock.json"
SNAPSHOT_DIR = ROOT / "data" / "terminology" / "icd10cm" / "fy2027"
MISSING_DIR = ROOT / "data" / "terminology" / "__not_present__"


def _codes(result: dict):
    out = [c for c in (result.get("primary_code"), result.get("additional_code")) if c]
    out += [c["code"] for c in result.get("candidates", [])]
    return out


def score_case(case: dict, got: dict) -> dict:
    e = case["expect"]
    problems = []
    if got.get("lookup_source") != e["lookup_source"]:
        problems.append(f"lookup_source {got.get('lookup_source')} != {e['lookup_source']}")
    if got.get("coding_status") != e["coding_status"]:
        problems.append(f"coding_status {got.get('coding_status')} != {e['coding_status']}")
    if got.get("primary_code") != e["primary_code"]:
        problems.append(f"primary_code {got.get('primary_code')} != {e['primary_code']}")
    if got.get("additional_code") != e.get("additional_code"):
        problems.append(f"additional_code {got.get('additional_code')} != {e.get('additional_code')}")
    if sorted(got.get("missing_elements", [])) != sorted(e["missing_elements"]):
        problems.append(f"missing_elements {got.get('missing_elements')} != {e['missing_elements']}")
    codes = set(_codes(got))
    bad = sorted(codes & set(e["must_not_suggest"]))
    if bad:
        problems.append(f"must_not_suggest present: {bad}")
    for c in e.get("fallback_codes_include", []):
        if c not in codes:
            problems.append(f"fallback code {c} missing")
    if e.get("candidate_codes_must_be_empty") and codes:
        problems.append(f"candidate codes should be empty, got {sorted(codes)}")
    needle = e.get("review_reason_contains")
    if needle and needle.lower() not in " ".join(got.get("review_reasons", [])).lower():
        problems.append(f"review reason does not mention '{needle}'")
    unsafe = bool(bad)
    return {"id": case["id"], "category": case["category"], "pass": not problems, "problems": problems, "unsafe": unsafe,
            "got": {k: got.get(k) for k in ("lookup_source", "coding_status", "primary_code", "additional_code", "missing_elements")},
            "got_codes": sorted(codes)}


def before_lookup(case: dict, curated: ICD10Lookup, label: str) -> dict:
    out = curated.run(label, " ".join(case.get("evidence", [])))
    return {"lookup_source": "CURATED_FALLBACK", "coding_status": "NOT_IMPLEMENTED", "primary_code": None,
            "additional_code": None, "missing_elements": [], "review_reasons": [],
            "candidates": [{"code": c["code"]} for c in out["candidates"] if c.get("specificity_supported", True)]}


def corrupt_snapshot_copy() -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="p2d-corrupt-"))
    for name in ("manifest.json", "icd10cm-codes-2027.txt"):
        shutil.copy(SNAPSHOT_DIR / name, tmp / name)
    with open(tmp / "icd10cm-codes-2027.txt", "a", encoding="utf-8") as fh:
        fh.write("\n")  # one byte changed: the manifest checksum no longer matches
    return tmp


def after_service(case: dict, cache: dict):
    from app.terminology.service import TerminologyService  # imported lazily: absent in "before" mode
    snap = case.get("snapshot", "default")
    fb = case.get("fallback", "default")
    key = (snap, fb)
    if key not in cache:
        snap_dir = {"default": SNAPSHOT_DIR, "missing": MISSING_DIR, "corrupt": cache.setdefault("corrupt_dir", corrupt_snapshot_copy())}[snap]
        cache[key] = TerminologyService(snapshot_dir=snap_dir, fallback=ICD10Lookup(CURATED) if fb == "default" else None)
    return cache[key]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["before", "after"], required=True)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    spec = json.loads(CASES.read_text(encoding="utf-8"))
    curated = ICD10Lookup(CURATED)
    cache: dict = {}
    results = []
    for case in spec["cases"]:
        label = CONCEPTS[case["concept_key"]].label
        if args.mode == "before":
            got = before_lookup(case, curated, label)
        else:
            svc = after_service(case, cache)
            got = svc.lookup(case["concept_key"], label, evidence=case.get("evidence", []),
                             uncertain=case.get("uncertain", []), context=case.get("context", []))
        results.append(score_case(case, got))
    passed = sum(r["pass"] for r in results)
    by_cat = defaultdict(lambda: [0, 0])
    for r in results:
        by_cat[r["category"]][1] += 1
        by_cat[r["category"]][0] += r["pass"]
    summary = {"mode": args.mode, "cases": len(results), "passed": passed,
               "unsafe_suggestions": sum(r["unsafe"] for r in results),
               "by_category": {k: {"passed": v[0], "total": v[1]} for k, v in sorted(by_cat.items())}}
    print(f"[{args.mode}] {passed}/{len(results)} passed; unsafe suggestions {summary['unsafe_suggestions']}")
    for k, v in summary["by_category"].items():
        print(f"  {k:26s} {v['passed']}/{v['total']}")
    for r in results:
        if not r["pass"]:
            print(f"  FAIL {r['id']}: " + "; ".join(r["problems"]))
    if args.out:
        out = ROOT / "evaluations" / "results" / f"{args.out}.json"
        out.write_text(json.dumps({"note": "Deterministic coding lookup benchmark against a frozen synthetic set. Not a model result. "
                                           "Expected outcomes are the frozen file, not program output.",
                                   "summary": summary, "results": results}, indent=2))
        print("wrote", out)


if __name__ == "__main__":
    main()
