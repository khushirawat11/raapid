"""Transparent concept lexicon: the only things the system claims it can verify.

Definitions live in the versioned registry file (data/knowledge/concepts/v1.json) and are validated by
``knowledge/registry.py``. A concept is a set of regex patterns plus ``required_elements`` that must each appear in the
verified quotes for a finding to count as fully supported. Anything outside this lexicon cannot be verified, so the
pipeline abstains rather than letting a model answer from general medical knowledge.

The public names (``Concept``, ``CONCEPTS``, ``match_query_concepts``) are unchanged from the hardcoded version, so every
caller keeps working. ``REGISTRY_VERSION`` is recorded on each stored analysis.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from ..schemas.models import ConceptKind
from .registry import load_registry

_REGISTRY = load_registry()
REGISTRY_ID = _REGISTRY.registry_id
REGISTRY_VERSION = _REGISTRY.version


@dataclass(frozen=True)
class Concept:
    key: str
    label: str
    kind: ConceptKind
    patterns: List[str]
    required_elements: Dict[str, List[str]] = field(default_factory=dict)
    subsumes: List[str] = field(default_factory=list)
    synonyms: List[str] = field(default_factory=list)
    exclusion_notes: str = ""
    source_ref: str = ""
    reviewed_by: Optional[str] = None

    def regex(self) -> re.Pattern:
        return re.compile("|".join(f"(?:{p})" for p in self.patterns), re.I)


_CONCEPTS = [
    Concept(c.key, c.label, c.kind, list(c.patterns), dict(c.required_elements), list(c.subsumes), list(c.synonyms),
            c.exclusion_notes, c.source_ref, c.reviewed_by)
    for c in _REGISTRY.concepts
]
CONCEPTS: Dict[str, Concept] = {c.key: c for c in _CONCEPTS}


def match_query_concepts(text: str) -> List[Concept]:
    found = [c for c in _CONCEPTS if c.regex().search(text)]
    drop = {k for c in found for k in c.subsumes}
    return [c for c in found if c.key not in drop]
