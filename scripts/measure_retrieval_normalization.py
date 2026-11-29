"""Offline (no LLM): compare retrieval with the raw query vs the normalised retrieval query.

For each case, reports whether every expected document has a chunk above threshold, and which chunks are returned.
Writes evaluations/results/retrieval_normalization.json. Used to decide whether a normalisation change helps before
any live run.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.agents.query_understanding import understand  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.services.app_state import AppState  # noqa: E402
from app.storage.db import Database  # noqa: E402
from app.evaluation.runner import load_cases  # noqa: E402


def hits(state, text, pid):
    r = state.services.retriever.retrieve(text, pid, state.settings.top_k, state.settings.similarity_threshold, strict_scope=True)
    return [h.chunk for h in r.hits if h.above_threshold]


def concept_found(chunks, docs, concept_regexes):
    """A document counts as found only if a retrieved chunk of that document CONTAINS the clinical concept."""
    return sorted(d for d in docs if any(c.doc_id == d and any(rx.search(c.text) for rx in concept_regexes) for c in chunks))


def main():
    s = get_settings(); s.llm_provider = "mock"; s.log_level = "WARNING"
    st = AppState(s, db=Database(":memory:"))
    held = json.loads((ROOT / "evaluations/test_cases/heldout_cases.json").read_text())["cases"]
    out = {}
    for name, cases in [("heldout", held), ("original_16", load_cases(st))]:
        rows = []
        for c in cases:
            exp = set(c["expect"].get("expected_citation_docs") or c["expect"].get("relevant_docs") or [])
            if not exp:
                continue
            pid = c.get("patient_id")
            raw = understand(c["query"], pid)  # normalised query is the only difference we compare
            raw_text = " ".join(c["query"].replace(pid or "", "").split())
            before = hits(st, raw_text, pid)
            after = hits(st, raw.normalized_query, pid)
            from app.knowledge.concepts import CONCEPTS
            rxs = [CONCEPTS[c.key].regex() for c in raw.concepts] or [CONCEPTS["copd"].regex()]
            cov = lambda chunks: concept_found(chunks, exp, rxs)
            rows.append({"id": c["id"], "expected_docs": sorted(exp), "retrieval_query_before": raw_text,
                         "retrieval_query_after": raw.normalized_query,
                         "docs_found_before": cov(before), "docs_found_after": cov(after),
                         "complete_before": set(cov(before)) == exp, "complete_after": set(cov(after)) == exp})
        n = len(rows)
        out[name] = {"cases": n, "complete_before": sum(r["complete_before"] for r in rows), "complete_after": sum(r["complete_after"] for r in rows), "rows": rows}
        print(f"{name}: cases with ALL expected documents (containing the concept) retrieved: before {out[name]['complete_before']}/{n} -> after {out[name]['complete_after']}/{n}")
        for r in rows:
            if r["complete_before"] != r["complete_after"]:
                print(f"   {r['id']}: {r['docs_found_before']} -> {r['docs_found_after']} (expected {r['expected_docs']})")
    (ROOT / "evaluations/results/retrieval_normalization.json").write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
