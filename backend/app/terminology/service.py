"""P2D: ICD-10-CM coding lookup with an official snapshot, a labelled curated fallback and explicit unavailability.

Every result says where it came from:
  OFFICIAL_SNAPSHOT  the subset rules were applied to the verified wording using the official FY2027 code set
  CURATED_FALLBACK   the small synthetic keyword table was used (concept outside the subset, or snapshot unavailable)
  UNAVAILABLE        neither source could produce a result. The tool reports an error and no codes are shown.

Nothing here assigns, approves or validates a code. Results are reviewer aids only.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from ..schemas.models import CodingStatus as S
from ..tools.icd10 import ICD10Lookup
from . import specificity
from .rules import SUBSET_CONCEPTS, SubsetRules, load_rules
from .snapshot import Snapshot, TerminologyUnavailable, load_snapshot

NOTE = ("Coding result for review, not a coding decision. Official results apply documented subset rules to verified wording. "
        "Curated fallback results come from a small synthetic keyword table and are not official. A code shown here is never "
        "validated, assigned or approved by the system.")
RULES_FILE = "subset_rules.json"


class TerminologyService:
    def __init__(self, snapshot_dir: Path, fallback: Optional[ICD10Lookup] = None):
        self.snapshot_dir = Path(snapshot_dir)
        self.rules_path = self.snapshot_dir / RULES_FILE
        self.fallback = fallback
        self._loaded = False
        self._snapshot: Optional[Snapshot] = None
        self._rules: Optional[SubsetRules] = None
        self.error: Optional[str] = None

    # ------------------------------------------------------------ loading
    def _ensure(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        try:
            self._snapshot = load_snapshot(self.snapshot_dir)
            self._rules = load_rules(self.rules_path, self._snapshot)
        except TerminologyUnavailable as exc:
            self._snapshot, self._rules, self.error = None, None, str(exc)

    def _subset_raw(self) -> Dict[str, Any]:
        """Concept definitions from the rules file. Read even when the snapshot is unavailable, so the subset is known."""
        try:
            return json.loads(self.rules_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"concepts": {}, "excluded_concepts": {}}

    # ------------------------------------------------------------ lookup
    def lookup(self, concept_key: str, concept_label: str, evidence: Sequence[str] = (), uncertain: Sequence[str] = (),
               context: Sequence[str] = (), conflict: bool = False) -> Dict[str, Any]:
        """``evidence``: verified active or mentioned wording for the concept. ``uncertain``: verified uncertain wording.
        ``context``: other verified wording from the case, used only for combination-code guards.
        ``conflict``: contradiction flags exist for this concept. No code is suggested until a reviewer resolves it."""
        self._ensure()
        ev_text = " ".join(s for s in evidence if s and s.strip())
        unc_text = " ".join(s for s in uncertain if s and s.strip())
        if concept_key in SUBSET_CONCEPTS:
            if self._snapshot is not None and self._rules is not None:
                return self._official(concept_key, concept_label, ev_text, unc_text, list(context), conflict)
            return self._fallback(concept_key, concept_label, ev_text, S.LOOKUP_UNAVAILABLE,
                                  f"Official snapshot unavailable: {self.error}")
        reason = self._excluded_reason(concept_key)
        return self._fallback(concept_key, concept_label, ev_text, S.OUTSIDE_OFFICIAL_SUBSET,
                              f"Concept is outside the official subset. {reason}".strip())

    def _excluded_reason(self, concept_key: str) -> str:
        return self._subset_raw().get("excluded_concepts", {}).get(concept_key, "")

    def _official(self, concept_key: str, label: str, ev_text: str, unc_text: str, context: List[str],
                  conflict: bool = False) -> Dict[str, Any]:
        outcome = specificity.evaluate(concept_key, self._rules, ev_text, unc_text, context, conflict)
        candidates: List[Dict[str, Any]] = []
        for role, code in (("primary", outcome.primary), ("additional", outcome.additional)):
            if not code:
                continue
            candidates.append({
                "code": code, "description": self._snapshot.description(code), "role": role,
                # Only a candidate whose official rules are met is suggestable. Insufficient or review outcomes are shown
                # with their reason, but are never flagged as specificity-supported (see validation.py).
                "specificity_supported": outcome.status == S.CANDIDATE_FOUND and not outcome.missing,
                "match_score": 0.0, "matched_terms": [],
                "missing_required_terms": list(outcome.missing), "excluded_by_terms": [],
                "why_retrieved": outcome.basis, "coding_status": outcome.status.value,
                "lookup_source": "OFFICIAL_SNAPSHOT", "terminology_release": self._snapshot.release,
            })
        # More specific family codes the documentation does not support. Shown to reviewers with the reason, never suggested:
        # they are kept out of ``candidates``, which is the only list the model and the grounding check may use.
        not_supported = [{"code": code, "description": self._snapshot.description(code),
                          "missing_required_terms": [element], "why_retrieved": f"Not supported by the documentation: {reason}",
                          "coding_status": outcome.status.value, "lookup_source": "OFFICIAL_SNAPSHOT",
                          "terminology_release": self._snapshot.release} for code, element, reason in outcome.rejected]
        labels = {m: self._rules.element_label(concept_key, m) for m in outcome.missing}
        return {
            "lookup_source": "OFFICIAL_SNAPSHOT", "coding_status": outcome.status.value,
            "primary_code": outcome.primary, "additional_code": outcome.additional, "candidates": candidates,
            "not_supported": not_supported,
            "missing_elements": list(outcome.missing), "missing_element_labels": labels,
            "review_reasons": list(outcome.reasons), "basis": outcome.basis,
            "terminology": {"name": "ICD-10-CM", "release": self._snapshot.release,
                            "effective_period": self._snapshot.effective_period,
                            "snapshot_sha256": self._snapshot.sha256, "code_count": self._snapshot.code_count,
                            "rules_version": self._rules.rules_version},
            "notes": [], "validated": False, "note": NOTE,
        }

    def _fallback(self, concept_key: str, label: str, ev_text: str, status: S, reason: str) -> Dict[str, Any]:
        if self.fallback is None:
            return {"lookup_source": "UNAVAILABLE", "coding_status": status.value, "primary_code": None, "additional_code": None,
                    "candidates": [], "missing_elements": [], "missing_element_labels": {}, "review_reasons": [], "basis": "",
                    "terminology": None, "notes": [reason, "No curated fallback is configured. No codes are available."],
                    "validated": False, "note": NOTE}
        out = self.fallback.run(label, ev_text[:900])
        candidates = []
        for c in out["candidates"]:
            row = dict(c)
            row["lookup_source"] = "CURATED_FALLBACK"
            candidates.append(row)
        return {"lookup_source": "CURATED_FALLBACK", "coding_status": status.value, "primary_code": None,
                "additional_code": None, "candidates": candidates, "missing_elements": [], "missing_element_labels": {},
                "review_reasons": [], "basis": "", "terminology": None,
                "notes": [reason, "Curated fallback: a small synthetic keyword table, not the official ICD-10-CM code set."],
                "validated": False, "note": NOTE}


class TerminologyTool:
    """The ``icd10_lookup`` tool. Calls without ``concept_key`` keep the pre-P2D behaviour (curated table only)."""
    name = "icd10_lookup"

    def __init__(self, service: TerminologyService):
        self.service = service

    def run(self, concept_label: str, evidence_text: str = "", top_n: int = 5, min_score: float = 0.34,
            concept_key: Optional[str] = None, evidence: Optional[List[str]] = None, uncertain: Optional[List[str]] = None,
            context: Optional[List[str]] = None, conflict: bool = False) -> Dict[str, Any]:
        if not concept_label.strip():
            raise ValueError("concept_label must be non-empty")
        if concept_key is None:
            if self.service.fallback is None:
                raise TerminologyUnavailable("no curated fallback is configured")
            return self.service.fallback.run(concept_label, evidence_text, top_n=top_n, min_score=min_score)
        ev = list(evidence) if evidence is not None else ([evidence_text] if evidence_text else [])
        res = self.service.lookup(concept_key, concept_label, evidence=ev, uncertain=uncertain or [], context=context or [],
                                  conflict=conflict)
        if res["lookup_source"] == "UNAVAILABLE":
            raise TerminologyUnavailable("; ".join(res["notes"]))
        return res
