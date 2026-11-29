"""Tool 1: mock ICD-10 lookup over a small local table.

Returns *lookup results*, never validated coding. For each hit it also performs a transparent specificity check:
every ``requires`` group must be matched in the supplied evidence text and no ``excluded_if`` term may appear.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List

from ..retrieval.embeddings import tokenize

NOTE = "Lookup result from a small synthetic table. Not an authoritative or clinically validated code assignment."


class ICD10Lookup:
    name = "icd10_lookup"

    def __init__(self, path: Path):
        data = json.loads(path.read_text(encoding="utf-8"))
        self.entries: List[Dict[str, Any]] = data["entries"]
        self._tokens = [set(tokenize(e["description"] + " " + " ".join(e.get("synonyms", [])))) for e in self.entries]

    def codes(self) -> set:
        return {e["code"] for e in self.entries}

    def run(self, concept_label: str, evidence_text: str = "", top_n: int = 5, min_score: float = 0.34) -> Dict[str, Any]:
        if not concept_label.strip():
            raise ValueError("concept_label must be non-empty")
        q = set(tokenize(concept_label + " " + evidence_text))
        ev = evidence_text.lower()
        scored = []
        for e, toks in zip(self.entries, self._tokens):
            score = len(q & toks) / max(1, len(toks))
            if score >= min_score:
                matched_terms, missing = [], []
                for g in e["requires"]:
                    hit = next((t for t in g if re.search(re.escape(t), ev)), None)
                    if hit is None:
                        missing.append(g)
                    else:
                        matched_terms.append(hit)
                excluded = [t for t in e.get("excluded_if", []) if t in ev]
                n_req = len(e["requires"])
                why = (f"matched {len(matched_terms)} of {n_req} required term group(s) in the cited text" if n_req
                       else "no required term groups defined")
                why += f"; label and synonym overlap {score:.2f}"
                scored.append({"code": e["code"], "description": e["description"], "match_score": round(score, 3),
                               "specificity_supported": not missing and not excluded,
                               "missing_required_terms": [g[0] for g in missing], "excluded_by_terms": excluded,
                               "matched_terms": matched_terms, "why_retrieved": why})
        scored.sort(key=lambda r: (-r["specificity_supported"], -r["match_score"], r["code"]))
        return {"candidates": scored[:top_n], "validated": False, "note": NOTE}
