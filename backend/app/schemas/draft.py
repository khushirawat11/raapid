"""The structure the LLM must return. Validated strictly before anything is trusted."""
from __future__ import annotations

from typing import List, Optional

from pydantic import Field

from .models import StrictModel


class DraftEvidenceRef(StrictModel):
    chunk_id: str = Field(min_length=3, max_length=40)
    quote: str = Field(min_length=3, max_length=600)


class DraftFinding(StrictModel):
    concept: str = Field(min_length=2, max_length=60)
    label: str = Field(min_length=2, max_length=200)
    claimed_assertion: str = Field(min_length=2, max_length=30)
    evidence: List[DraftEvidenceRef]
    interpretation: str = Field(max_length=800)
    rationale: str = Field(max_length=800)
    suggested_code: Optional[str] = Field(default=None, max_length=12)


class LLMDraft(StrictModel):
    findings: List[DraftFinding]
    abstain: bool
    abstention_reason: Optional[str] = Field(default=None, max_length=400)
    missing_information: List[str] = Field(default_factory=list)
