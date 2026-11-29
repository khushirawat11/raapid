"""Compare retrieval strategies offline (MOCK LLM only; no live calls).

Configurations
  baseline      normalised query, top_k=6                   (current default)
  union         normalised query + concept label, top_k=6   (EXPERIMENTAL)
  control_k12   normalised query, top_k=12                  (same retrieval budget as union: tests "more documents")

Cases: the 16 original evaluation cases and the 9 held-out cases (criteria unchanged; held-out expectations were written
before any retrieval change). Thresholds are unchanged. The original query in each case is never modified.

Writes evaluations/results/retrieval_strategy_comparison.json and .md
"""
import dataclasses
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.agents.query_understanding import understand  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.evaluation.runner import load_cases, run_suite  # noqa: E402
from app.knowledge.concepts import CONCEPTS  # noqa: E402
from app.schemas.models import QueryIntent  # noqa: E402
from app.services.app_state import AppState  # noqa: E402
from app.storage.db import Database  # noqa: E402

CONFIGS = {"baseline": ("baseline", 6), "union": ("union", 6), "control_k12": ("baseline", 12)}


def retrieve_for(state, case, strategy, top_k):
    """Mirror the pipeline's retrieval choice for one case (no LLM)."""
    s = state.settings
    pid = case.get("patient_id")
    u = understand(case["query"], pid)
    r = state.services.retriever
    if strategy == "union" and u.concepts and u.intent == QueryIntent.CONDITION_EVIDENCE:
        res = r.retrieve_union([u.normalized_query, " ; ".join(c.label for c in u.concepts)], u.patient_id, top_k,
                               s.similarity_threshold, strict_scope=True)
    else:
        res = r.retrieve(u.normalized_query, u.patient_id, top_k, s.similarity_threshold, strict_scope=True)
    chunks = [h.chunk for h in res.hits if h.above_threshold]
    rxs = [CONCEPTS[c.key].regex() for c in u.concepts] or []
    return u, chunks, rxs


def case_metrics(case, chunks, rxs):
    exp = set(case["expect"].get("expected_citation_docs") or case["expect"].get("relevant_docs") or [])
    docs = sorted({c.doc_id for c in chunks})
    row = {"id": case["id"], "category": case["category"], "query": case["query"], "expected_docs": sorted(exp),
           "retrieved_docs": docs, "retrieved_chunks": [c.chunk_id for c in chunks],
           "retrieved_count": len(chunks)}
    if exp:
        found_concept = {d for d in exp if any(c.doc_id == d and any(rx.search(c.text) for rx in rxs) for c in chunks)}
        row["complete"] = found_concept == exp
        row["missing_concept_docs"] = sorted(exp - found_concept)
        row["doc_recall"] = round(len(exp & set(docs)) / len(exp), 4)
        row["chunk_precision"] = round(sum(c.doc_id in exp for c in chunks) / len(chunks), 4) if chunks else None
    return row


def main():
    s0 = get_settings()
    s0.llm_provider, s0.log_level = "mock", "WARNING"
    held = json.loads((ROOT / "evaluations/test_cases/heldout_cases.json").read_text())["cases"]
    report = {"note": "MOCK LLM. Retrieval and pipeline stages are deterministic; no live model was called.",
              "configs": {}}
    per_case = {}
    for name, (strategy, k) in CONFIGS.items():
        s = dataclasses.replace(s0, retrieval_strategy=strategy, top_k=k)
        state = AppState(s, db=Database(":memory:"))
        cases16, cases_h = load_cases(state), held
        rows = {}
        for group, cases in [("original16", cases16), ("heldout", cases_h)]:
            for c in cases:
                u, chunks, rxs = retrieve_for(state, c, strategy, k)
                rows.setdefault(c["id"], {"group": group})
                rows[c["id"]].update(case_metrics(c, chunks, rxs))
            rep = run_suite(state, "v2", cases=cases)
            for crow in rep["cases"]:
                rows[crow["id"]].update({"pipeline_passed": crow["passed"], "review_state": crow["review_state"],
                                         "failed_checks": [x["name"] for x in crow["checks"] if not x["passed"]],
                                         "unsupported_approvable": rep["summary"]["unsupported_claims_approvable"]})
            report["configs"].setdefault(name, {})[group] = {
                "cases_passed": rep["summary"]["cases_passed"], "cases": len(cases),
                "citation_recall": rep["summary"]["citation_recall"],
                "unsupported_claims_approvable": rep["summary"]["unsupported_claims_approvable"]}
        per_case[name] = rows

    # aggregate retrieval metrics over cases with expected documents
    for name in CONFIGS:
        for group in ("original16", "heldout"):
            rs = [r for r in per_case[name].values() if r["group"] == group and "complete" in r]
            report["configs"][name][group]["retrieval"] = {
                "cases_with_expectations": len(rs),
                "complete": sum(r["complete"] for r in rs),
                "mean_doc_recall": round(sum(r["doc_recall"] for r in rs) / len(rs), 4) if rs else None,
                "mean_chunk_precision": round(sum(r["chunk_precision"] or 0 for r in rs) / len(rs), 4) if rs else None,
                "mean_retrieved_chunks": round(sum(r["retrieved_count"] for r in per_case[name].values() if r["group"] == group) /
                                               max(1, sum(1 for r in per_case[name].values() if r["group"] == group)), 2)}
    # per-case differences baseline -> union, and against the control
    diffs = []
    for cid, b in per_case["baseline"].items():
        u, k12 = per_case["union"][cid], per_case["control_k12"][cid]
        if b["pipeline_passed"] != u["pipeline_passed"] or b["review_state"] != u["review_state"] or b.get("complete") != u.get("complete"):
            diffs.append({"id": cid, "group": b["group"], "baseline": {"passed": b["pipeline_passed"], "state": b["review_state"], "complete": b.get("complete")},
                          "union": {"passed": u["pipeline_passed"], "state": u["review_state"], "complete": u.get("complete")},
                          "control_k12": {"passed": k12["pipeline_passed"], "state": k12["review_state"], "complete": k12.get("complete")}})
    report["changed_cases_baseline_vs_union"] = diffs
    report["per_case"] = per_case
    out = ROOT / "evaluations/results"
    (out / "retrieval_strategy_comparison.json").write_text(json.dumps(report, indent=2))
    lines = ["# Retrieval strategy comparison (MOCK LLM, offline)", "", report["note"], "",
             "| config | group | pipeline passed | complete retrieval | mean doc recall | mean chunk precision | mean chunks retrieved | unsupported approvable |",
             "|---|---|---|---|---|---|---|---|"]
    for name in CONFIGS:
        for group in ("original16", "heldout"):
            g = report["configs"][name][group]; rt = g["retrieval"]
            lines.append(f"| {name} | {group} | {g['cases_passed']}/{g['cases']} | {rt['complete']}/{rt['cases_with_expectations']} | "
                         f"{rt['mean_doc_recall']} | {rt['mean_chunk_precision']} | {rt['mean_retrieved_chunks']} | {g['unsupported_claims_approvable']} |")
    lines += ["", "## Cases whose outcome changed (baseline vs union)", ""]
    lines += [f"- {d['id']} ({d['group']}): baseline {d['baseline']} -> union {d['union']} (control_k12 {d['control_k12']})" for d in diffs] or ["- none"]
    (out / "retrieval_strategy_comparison.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
