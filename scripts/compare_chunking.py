"""Offline comparison of chunking strategies (MOCK LLM; no live calls). The similarity threshold is held FIXED at the
current calibrated value for every variant, so any change comes from the chunks, not from threshold tuning.

Variants (each run with baseline and union retrieval):
  window_450_120 (current default)   window_250_60   window_200_40   sentence_1 (one sentence per chunk)
Writes evaluations/results/chunking_comparison.json and .md
"""
import dataclasses
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))
from app.core.config import get_settings  # noqa: E402
from app.evaluation.runner import load_cases, run_suite  # noqa: E402
from app.services.app_state import AppState  # noqa: E402
from app.storage.db import Database  # noqa: E402
from compare_retrieval_strategies import case_metrics, retrieve_for  # noqa: E402

VARIANTS = {
    "window_450_120": dict(chunk_mode="window", chunk_size=450, chunk_overlap=120),
    "window_250_60": dict(chunk_mode="window", chunk_size=250, chunk_overlap=60),
    "window_200_40": dict(chunk_mode="window", chunk_size=200, chunk_overlap=40),
    "sentence_1": dict(chunk_mode="sentence", sentences_per_chunk=1),
}
STRATEGIES = ["baseline", "union"]
FIXED_THRESHOLD = None  # filled from the default settings below (the calibrated value), never changed per variant


def main():
    s0 = get_settings()
    s0.llm_provider, s0.log_level = "mock", "WARNING"
    global FIXED_THRESHOLD
    FIXED_THRESHOLD = AppState(dataclasses.replace(s0), db=Database(":memory:")).settings.similarity_threshold  # calibrated value
    held = json.loads((ROOT / "evaluations/test_cases/heldout_cases.json").read_text())["cases"]
    report = {"note": "MOCK LLM; no live model called. Threshold fixed at %.4f for every variant." % FIXED_THRESHOLD,
              "variants": {}, "chunk_counts": {}}
    per_case = {}
    for vname, v in VARIANTS.items():
        for strat in STRATEGIES:
            key = f"{vname}|{strat}"
            s = dataclasses.replace(s0, retrieval_strategy=strat, similarity_threshold=FIXED_THRESHOLD, top_k=6, **v)
            state = AppState(s, db=Database(":memory:"))
            report["chunk_counts"].setdefault(vname, len(state.store))
            rows = {}
            for group, cases in [("original16", load_cases(state)), ("heldout", held)]:
                for c in cases:
                    u, chunks, rxs = retrieve_for(state, c, strat, 6)
                    rows.setdefault(c["id"], {"group": group})
                    rows[c["id"]].update(case_metrics(c, chunks, rxs))
                    if c["id"] == "H02":
                        rows[c["id"]]["target_chunks"] = {ch.chunk_id: ch.text[:60] for ch in state.store.all_chunks(lambda x: x.doc_id in ("DOC-006", "DOC-010")) if "ypertension" in ch.text}
                rep = run_suite(state, "v2", cases=cases)
                for crow in rep["cases"]:
                    rows[crow["id"]].update({"pipeline_passed": crow["passed"], "review_state": crow["review_state"]})
            per_case[key] = rows
            report["variants"][key] = {}
            for group in ("original16", "heldout"):
                rs = [r for r in rows.values() if r["group"] == group and "complete" in r]
                report["variants"][key][group] = {
                    "pipeline_passed": sum(r["pipeline_passed"] for r in rows.values() if r["group"] == group),
                    "cases": sum(1 for r in rows.values() if r["group"] == group),
                    "retrieval_complete": sum(r["complete"] for r in rs), "retrieval_cases": len(rs),
                    "mean_doc_recall": round(sum(r["doc_recall"] for r in rs) / len(rs), 4) if rs else None,
                    "mean_chunk_precision": round(sum((r["chunk_precision"] or 0) for r in rs) / len(rs), 4) if rs else None,
                    "mean_chunks_retrieved": round(sum(r["retrieved_count"] for r in rows.values() if r["group"] == group) /
                                                   max(1, sum(1 for r in rows.values() if r["group"] == group)), 2)}
    # per-case differences against the current default (window_450_120 | baseline)
    ref = per_case["window_450_120|baseline"]
    changes = []
    for key, rows in per_case.items():
        if key == "window_450_120|baseline":
            continue
        for cid, r in rows.items():
            b = ref[cid]
            if (r["pipeline_passed"], r["review_state"], r.get("complete")) != (b["pipeline_passed"], b["review_state"], b.get("complete")):
                changes.append({"variant_config": key, "id": cid, "group": r["group"],
                                "default": {"passed": b["pipeline_passed"], "state": b["review_state"], "complete": b.get("complete")},
                                "changed_to": {"passed": r["pipeline_passed"], "state": r["review_state"], "complete": r.get("complete")}})
    report["changed_vs_default"] = changes
    report["per_case"] = per_case
    out = ROOT / "evaluations/results"
    (out / "chunking_comparison.json").write_text(json.dumps(report, indent=2))
    lines = ["# Chunking comparison (MOCK LLM, offline; threshold fixed at %.4f)" % FIXED_THRESHOLD, "", report["note"], "",
             "| variant | chunks | group | pipeline passed | retrieval complete | mean doc recall | mean chunk precision | mean chunks retrieved |",
             "|---|---|---|---|---|---|---|---|"]
    for key, g in report["variants"].items():
        vname = key.split("|")[0]
        for grp in ("original16", "heldout"):
            x = g[grp]
            lines.append(f"| {key.replace('|', ' / ')} | {report['chunk_counts'][vname]} | {grp} | {x['pipeline_passed']}/{x['cases']} | {x['retrieval_complete']}/{x['retrieval_cases']} | "
                         f"{x['mean_doc_recall']} | {x['mean_chunk_precision']} | {x['mean_chunks_retrieved']} |")
    lines += ["", "## Per-case changes vs current default (window_450_120 | baseline)", ""]
    lines += [f"- {c['variant_config'].replace('|', ' / ')} · {c['id']} ({c['group']}): default {c['default']} -> {c['changed_to']}" for c in changes] or ["- none"]
    lines += ["", "## H02 target chunks (hypertension sentence in DOC-006 / DOC-010)", ""]
    for key, rows in per_case.items():
        lines.append(f"- {key.replace('|', ' / ')}: {rows['H02'].get('target_chunks')}")
    (out / "chunking_comparison.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
