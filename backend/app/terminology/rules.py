"""P2D: the subset rules file, loaded and checked against the official snapshot.

Every code named in the ``codes`` blocks must exist in the official code file. If one does not, the rules are refused.
The rules are data (data/terminology/icd10cm/fy2027/subset_rules.json); the matching logic lives in specificity.py.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

from .snapshot import Snapshot, TerminologyUnavailable

# The official subset. Membership is fixed in code so it stays known when the snapshot folder is missing (fail closed).
# rules.load_rules() checks that subset_rules.json defines exactly these concepts.
SUBSET_CONCEPTS = frozenset({"diabetic_ckd", "ckd", "heart_failure", "copd", "acute_mi"})


@dataclass(frozen=True)
class SubsetRules:
    rules_version: str
    concepts: Dict[str, Dict[str, Any]]
    excluded: Dict[str, str]
    policies: Dict[str, str]
    reviewed_by: Any

    def codes(self, concept_key: str) -> Dict[str, Any]:
        return self.concepts[concept_key]["codes"]

    def element_label(self, concept_key: str, element: str) -> str:
        return self.concepts[concept_key]["elements"].get(element, element)


def _collect_codes(node: Any, out: List[str]) -> None:
    if isinstance(node, dict):
        for v in node.values():
            _collect_codes(v, out)
    elif isinstance(node, str):
        out.append(node)


def load_rules(path: Path, snapshot: Snapshot) -> SubsetRules:
    """Load the subset rules and verify every code they use exists in ``snapshot``."""
    if not Path(path).exists():
        raise TerminologyUnavailable(f"subset rules file not found at {path}")
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        concepts = data["concepts"]
        if set(concepts) != SUBSET_CONCEPTS:
            raise TerminologyUnavailable(f"subset rules define {sorted(concepts)}, expected {sorted(SUBSET_CONCEPTS)}")
        for key, block in concepts.items():
            listed: List[str] = []
            _collect_codes(block["codes"], listed)
            missing = sorted({c for c in listed if not snapshot.has(c)})
            if missing:
                raise TerminologyUnavailable(f"subset rules for {key} name codes that are not in the official snapshot: {missing}")
        return SubsetRules(rules_version=data["rules_version"], concepts=concepts, excluded=data["excluded_concepts"],
                           policies=data["policies"], reviewed_by=data.get("reviewed_by"))
    except TerminologyUnavailable:
        raise
    except (OSError, ValueError, KeyError) as exc:
        raise TerminologyUnavailable(f"subset rules could not be read: {type(exc).__name__}") from exc
