"""Versioned, validated concept registry (P2A).

The registry file is the single source of concept definitions. It is loaded and validated once at import time; an invalid
file stops the application from starting rather than silently changing what the system can verify.

Rules enforced here:
* every pattern must compile; concept keys are unique; ``subsumes`` must reference existing concepts;
* every required element has a name and at least one pattern;
* every synonym must be matched by at least one pattern of the same concept, so the human-readable list cannot drift
  away from the rule that actually runs;
* ``reviewed_by`` is informational. It is never set by the code, and nothing treats its absence as a failure.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..schemas.models import ConceptKind

DEFAULT_REGISTRY = Path(__file__).resolve().parents[3] / "data" / "knowledge" / "concepts" / "v1.json"


class RegistryError(ValueError):
    """Raised when a registry file is malformed. The message names the concept and the problem."""


class ConceptDef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    label: str = Field(min_length=3, max_length=160)
    kind: ConceptKind
    synonyms: List[str] = Field(min_length=1)
    patterns: List[str] = Field(min_length=1)
    exclusion_notes: str = ""
    required_elements: Dict[str, List[str]] = Field(default_factory=dict)
    subsumes: List[str] = Field(default_factory=list)
    source_ref: str = Field(min_length=3)
    reviewed_by: Optional[str] = None

    @field_validator("patterns")
    @classmethod
    def _patterns_compile(cls, pats: List[str]) -> List[str]:
        for p in pats:
            try:
                re.compile(p)
            except re.error as exc:
                raise ValueError(f"pattern {p!r} does not compile: {exc}") from exc
        return pats

    @field_validator("required_elements")
    @classmethod
    def _elements_valid(cls, elems: Dict[str, List[str]]) -> Dict[str, List[str]]:
        for name, pats in elems.items():
            if not name.strip() or not pats:
                raise ValueError(f"required element {name!r} needs a name and at least one pattern")
            for p in pats:
                re.compile(p)
        return elems

    @model_validator(mode="after")
    def _synonyms_are_matched(self):
        for syn in self.synonyms:
            if not any(re.search(p, syn, re.I) for p in self.patterns):
                raise ValueError(f"synonym {syn!r} is not matched by any pattern of {self.key!r}")
        return self


class Registry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    registry_id: str
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    concepts: List[ConceptDef] = Field(min_length=1)

    @model_validator(mode="after")
    def _cross_checks(self):
        keys = [c.key for c in self.concepts]
        dupes = sorted({k for k in keys if keys.count(k) > 1})
        if dupes:
            raise ValueError(f"duplicate concept keys: {dupes}")
        known = set(keys)
        for c in self.concepts:
            missing = [s for s in c.subsumes if s not in known]
            if missing:
                raise ValueError(f"{c.key!r} subsumes unknown concept(s) {missing}")
        return self


def load_registry(path: Path = DEFAULT_REGISTRY) -> Registry:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RegistryError(f"cannot read concept registry {path}: {exc}") from exc
    raw = {k: v for k, v in raw.items() if not k.startswith("_")}
    try:
        return Registry.model_validate(raw)
    except Exception as exc:  # pydantic ValidationError: keep the message readable
        raise RegistryError(f"invalid concept registry {path}: {exc}") from exc
