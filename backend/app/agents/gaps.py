"""Stage 8b: documentation gaps and code-lookup transparency. Deterministic; no model call.

Rules
-----
* A gap records what the verified text does not show. It never proves that a condition exists or does not exist.
* Gaps are derived only from verified evidence and from the lexicon's required elements. The system never proposes
  documentation the record does not already contain, and no gap-to-code path exists.
* Specificity-only gaps (for example CKD stage) are deliberately not generated: the keyword lexicon is too coarse.
* Model-reported gaps are kept separate, labelled as not derived from verified text, and never used for coverage.
* Gap objects never feed review_state, approval, or missing_information. A gap cannot block or trigger approval.
* Coding-detail notes (coding_documentation_notes) are display-only additions to missing_information. They come from the
  official ICD-10 subset rules, never from the keyword lexicon, and they never feed review_state, approval or abstention.
* Code lookups come only from the ICD-10 tool's output. Rejected candidates are shown with the reason they were rejected.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Sequence, Tuple

from ..knowledge.concepts import CONCEPTS, Concept
from ..schemas.models import (AssertionStatus as A, CandidateCode, CodeCandidate, CodeLookup, CodeValidation, ConceptKind,
                              ContradictionFlag, Coverage, DocumentationGap, EvidenceItem, Finding, GapKind, ToolResult, ToolStatus)
from .validation import NEG_ONLY, coverage_checks

_ORDER = {k: i for i, k in enumerate(GapKind)}


_CODE_LIKE = re.compile(r"\b[A-TV-Z]\d{2}(\.\d{1,2})?\b")


def _element_name(labels: Dict[str, str], key: str) -> str:
    """The element's name only. Rule labels may carry a sentence about codes (e.g. 'Needed for the additional N18 code.'),
    which a reviewer note must not repeat, so that sentence is dropped. Falls back to the element key."""
    name = str(labels.get(key, key)).split(". ")[0].rstrip(".").strip()
    return key if (not name or _CODE_LIKE.search(name)) else name


def coding_documentation_notes(tools: Sequence[ToolResult]) -> List[str]:
    """Reviewer-facing notes: an official coding rule found required specificity elements not documented.

    Built only from the ICD-10 lookup output. The note names the missing element and says the more specific code is not
    suggested. It names no code and never proposes a value for the element.
    """
    notes: List[str] = []
    for t in tools:
        out = t.output or {}
        if t.tool_name != "icd10_lookup" or out.get("coding_status") != "SPECIFICITY_INSUFFICIENT":
            continue
        labels = out.get("missing_element_labels") or {}
        names = [_element_name(labels, m) for m in out.get("missing_elements", [])]
        if not names:
            continue
        concept = str((t.inputs or {}).get("concept_label") or "this condition")
        msg = (f"Coding detail not documented for '{concept}': {', '.join(names)}. "
               "The more specific code is not suggested until this is documented.")
        if msg not in notes:
            notes.append(msg)
    return notes


def _names(statuses) -> str:
    return " and ".join(sorted({s.value.lower() for s in statuses}))


def derive_gaps(findings: Sequence[Finding], evidence: Sequence[EvidenceItem], requested: Sequence[Concept],
                candidates: Sequence[EvidenceItem], flags: Sequence[ContradictionFlag], tools: Sequence[ToolResult],
                model_missing: Sequence[str], retrieved_docs: Sequence[str], check_absence: bool) -> List[DocumentationGap]:
    """Build the case's gaps. ``check_absence`` is False when retrieval failed or no patient is selected: an absence
    claim is only made when the documents were actually examined."""
    by_id = {e.evidence_id: e for e in evidence}
    raw: List[Dict] = []

    def add(kind: GapKind, source: str, message: str, insufficiency: str, concept: Optional[Concept] = None,
            finding_ids=(), evidence_ids=(), missing=(), clarification=None, derived=True):
        raw.append(dict(kind=kind, source=source, derived_from_verified_text=derived,
                        concept_key=concept.key if concept else None, concept_label=concept.label if concept else None,
                        finding_ids=list(finding_ids), message=message, evidence_ids=list(evidence_ids),
                        insufficiency=insufficiency, missing_elements=list(missing), documents_examined=list(retrieved_docs),
                        clarification=clarification))

    # ---- rule gaps, one per finding and rule that fired
    for f in findings:
        concept = CONCEPTS.get(f.concept_key)
        if concept is None:
            continue  # outside the lexicon: the abstention already says so
        ev = [by_id[i] for i in f.evidence_ids if i in by_id]
        verified = [e for e in ev if e.verified]
        ids = [e.evidence_id for e in verified]
        if f.coverage == Coverage.UNSUPPORTED:
            if not verified:
                add(GapKind.NO_VERIFIED_CITATION, "rule",
                    f"None of the cited quotes for '{concept.label}' could be verified against the source text.",
                    "Every cited quote failed verification, so the finding has no verified support.",
                    concept, [f.finding_id], ids)
            elif {e.assertion for e in verified} <= NEG_ONLY:
                add(GapKind.NEGATED_OR_RESOLVED_ONLY, "rule",
                    f"The verified text mentions '{concept.label}' only as {_names({e.assertion for e in verified})}.",
                    "Negated, resolved or discontinued wording does not establish an active condition.",
                    concept, [f.finding_id], ids)
            continue
        flags_c = [x for x in flags if x.concept_key == f.concept_key]
        checks = coverage_checks(concept, verified, flags_c)
        if checks["missing_elements"]:
            miss = checks["missing_elements"]
            add(GapKind.MISSING_REQUIRED_ELEMENT, "rule",
                f"The verified quotes for '{concept.label}' do not show: {', '.join(miss)}.",
                "A finding counts as fully supported only when every lexicon element appears in verified quotes.",
                concept, [f.finding_id], ids, miss,
                clarification=f"No verified quote contains text for {', '.join(miss)}. This system does not supply it.")
        if checks["no_active_statement"]:
            add(GapKind.NO_ACTIVE_STATEMENT, "rule",
                f"No verified quote states '{concept.label}' as active or assessed.",
                "The verified wording is mention or uncertain only.", concept, [f.finding_id], ids)
        if checks["problem_list_only"]:
            add(GapKind.PROBLEM_LIST_ONLY, "rule",
                f"The only verified text for '{concept.label}' is in the problem list.",
                "Problem-list text is not accepted as support without an assessment or plan (policy DOC-008, section 3).",
                concept, [f.finding_id], ids)

    # ---- absence: a requested condition with no sentence in the retrieved context and no finding
    if check_absence:
        found = {f.concept_key for f in findings}
        for c in requested:
            if c.kind != ConceptKind.CONDITION or c.key in found or any(e.concept_key == c.key for e in candidates):
                continue
            add(GapKind.NO_DOCUMENTATION_FOUND, "system",
                f"No sentence about '{c.label}' was found in the documents examined.",
                "Retrieval and sentence extraction produced no candidate sentence for this concept above the similarity threshold.",
                c)

    # ---- lookup did not complete
    by_label = {c.label: c for c in requested}
    for t in tools:
        if t.tool_name != "icd10_lookup" or t.status == ToolStatus.OK:
            continue
        label = (t.inputs or {}).get("concept_label", "")
        c = by_label.get(label)
        add(GapKind.LOOKUP_NOT_COMPLETED, "system",
            f"The ICD-10 lookup for '{label}' did not complete ({t.status.value}). No candidate codes are available from it.",
            "The lookup returned no result, so the absence of a code here says nothing about the record.", c)

    # ---- model-reported gaps: unverified, shown separately
    for m in model_missing:
        c = next((x for x in requested if x.label and x.label.lower() in m.lower()), None)
        add(GapKind.MODEL_REPORTED, "model_reported", m,
            "Reported by the model in its draft. Not checked against the source text and not used for coverage.",
            c, derived=False)

    # ---- merge identical rule gaps across findings, then order and number them
    merged: Dict[Tuple, Dict] = {}
    for g in raw:
        key = (g["kind"], g["concept_key"], g["message"], g["source"])
        if key in merged:
            m = merged[key]
            m["finding_ids"] = sorted(set(m["finding_ids"]) | set(g["finding_ids"]))
            m["evidence_ids"] = sorted(set(m["evidence_ids"]) | set(g["evidence_ids"]))
        else:
            merged[key] = dict(g)
    ordered = sorted(merged.values(), key=lambda g: (_ORDER[g["kind"]], g["concept_key"] or "", g["message"]))
    return [DocumentationGap(gap_id=f"GAP-{i:02d}", **g) for i, g in enumerate(ordered, 1)]


def derive_code_lookups(tools: Sequence[ToolResult], requested: Sequence[Concept], findings: Sequence[Finding],
                        codes: Sequence[CandidateCode]) -> List[CodeLookup]:
    """Every ICD-10 lookup the pipeline ran, with all candidates. Nothing is added that the tool did not return."""
    label_to_key = {c.label: c.key for c in requested}
    listed = {(c.concept_key, c.code): c for c in codes}
    out: List[CodeLookup] = []
    for t in tools:
        if t.tool_name != "icd10_lookup":
            continue
        label = (t.inputs or {}).get("concept_label", "")
        key = label_to_key.get(label, label)
        finding_ids = [f.finding_id for f in findings if f.concept_key == key]
        cands: List[CodeCandidate] = []
        res = t.output if (t.status == ToolStatus.OK and t.output) else {}
        for c in res.get("candidates", []):
            excl, missing = c.get("excluded_by_terms", []), c.get("missing_required_terms", [])
            if c.get("lookup_source") == "OFFICIAL_SNAPSHOT":   # P2D: official subset rule, validation names the rule outcome
                met = c.get("coding_status") == "CANDIDATE_FOUND" and c.get("specificity_supported")
                validation = CodeValidation.OFFICIAL_RULES_MET if met else CodeValidation.OFFICIAL_SPECIFICITY_INSUFFICIENT
            else:
                validation = (CodeValidation.EXCLUDED_BY_TERM if excl else
                              CodeValidation.SPECIFICITY_NOT_SHOWN if missing else CodeValidation.KEYWORD_RULES_PASSED)
            shown = listed.get((key, c["code"]))
            cands.append(CodeCandidate(
                code=c["code"], description=c["description"], concept_key=key, finding_ids=finding_ids,
                lookup_status=t.status, match_score=c["match_score"], matched_terms=c.get("matched_terms", []),
                missing_required_terms=missing, excluded_by_terms=excl, validation=validation,
                why_retrieved=c.get("why_retrieved", ""), suggested_by_model=bool(shown and shown.suggested_by_model),
                listed_as_candidate=shown is not None, source_tool_call_id=t.tool_call_id,
                role=c.get("role"), lookup_source=c.get("lookup_source"), coding_status=c.get("coding_status"),
                terminology_release=c.get("terminology_release")))
        for c in res.get("not_supported", []):   # P2D: official family codes the documentation does not support (never suggested)
            cands.append(CodeCandidate(
                code=c["code"], description=c["description"], concept_key=key, finding_ids=finding_ids,
                lookup_status=t.status, match_score=0.0, matched_terms=[], missing_required_terms=c.get("missing_required_terms", []),
                excluded_by_terms=[], validation=CodeValidation.OFFICIAL_SPECIFICITY_INSUFFICIENT,
                why_retrieved=c.get("why_retrieved", ""), suggested_by_model=False, listed_as_candidate=False,
                source_tool_call_id=t.tool_call_id, role="not_supported", lookup_source=c.get("lookup_source"),
                coding_status=c.get("coding_status"), terminology_release=c.get("terminology_release")))
        out.append(CodeLookup(concept_key=key, concept_label=label, tool_call_id=t.tool_call_id, lookup_status=t.status,
                              error=t.error, candidates=cands,
                              lookup_source=res.get("lookup_source"), coding_status=res.get("coding_status"),
                              primary_code=res.get("primary_code"), additional_code=res.get("additional_code"),
                              terminology=res.get("terminology"), missing_elements=res.get("missing_elements", []),
                              missing_element_labels=res.get("missing_element_labels", {}),
                              review_reasons=res.get("review_reasons", []), notes=res.get("notes", [])))
    return out
