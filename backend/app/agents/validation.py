"""Stage 7b: grounding verification, evidence-coverage assessment, and code gating.

This is where "the model proposes, the code disposes" is enforced:
  * every cited quote must be a verbatim (whitespace-insensitive) substring of a chunk that is (a) ingested,
    (b) inside the context given to the model, and (c) from the same patient (or a policy document);
  * assertion status is re-derived by rules from the verified sentence, not trusted from the model;
  * a suggested code survives only if the lookup tool returned it for that concept and the evidence supports its specificity.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

from ..knowledge.concepts import CONCEPTS, Concept
from ..retrieval.vector_store import InMemoryVectorStore
from ..schemas.draft import LLMDraft
from ..schemas.models import (AssertionStatus as A, CandidateCode, ConceptKind, Coverage, ContradictionFlag, DraftStats,
                              EvidenceItem, Finding)
from .assertion import classify, clinical_status_of
from .evidence_extraction import sentences_of
from ..ingestion.pages import page_span

NEG_ONLY = {A.NEGATED, A.RESOLVED, A.DISCONTINUED}


def locate(chunk_text: str, quote: str) -> Optional[Tuple[int, int]]:
    words = quote.split()
    if not words:
        return None
    m = re.search(r"\s+".join(re.escape(w) for w in words), chunk_text)
    return (m.start(), m.end()) if m else None


def coverage_checks(concept: Concept, verified: List[EvidenceItem], flags: List[ContradictionFlag]) -> Dict[str, object]:
    """The structured facts behind a coverage decision. Shared by assess_coverage and the documentation-gap rules,
    so a gap and a coverage reason can never disagree."""
    statuses = {e.assertion for e in verified}
    text = " ".join(e.quote for e in verified)
    return {
        "missing_elements": [n for n, pats in concept.required_elements.items() if not any(re.search(p, text, re.I) for p in pats)],
        "no_active_statement": A.ACTIVE not in statuses and concept.kind != ConceptKind.POLICY and not flags,
        "problem_list_only": bool(verified) and all((e.section or "").upper() == "PROBLEM LIST" for e in verified),
    }


def assess_coverage(concept: Optional[Concept], ev: List[EvidenceItem], flags: List[ContradictionFlag]) -> Tuple[Coverage, List[str], A]:
    verified = [e for e in ev if e.verified]
    if not verified:
        return Coverage.UNSUPPORTED, ["No citation could be verified against the ingested source text."], A.MENTIONED
    statuses = {e.assertion for e in verified}
    assertion = (A.CONFLICTING if flags else next((s for s in (A.ACTIVE, A.UNCERTAIN, A.MENTIONED, A.ALLOWS, A.DISALLOWS) if s in statuses), next(iter(statuses))))
    if concept is None:
        return Coverage.UNSUPPORTED, ["Concept is outside the verifiable lexicon; the system will not assert it."], assertion
    if statuses <= NEG_ONLY and not flags:
        return Coverage.UNSUPPORTED, [f"Verified evidence documents this only as {', '.join(sorted(s.value.lower() for s in statuses))}; it is not an active finding."], assertion
    checks = coverage_checks(concept, verified, flags)
    reasons: List[str] = []
    cov = Coverage.SUPPORTED
    if checks["missing_elements"]:
        cov = Coverage.PARTIALLY_SUPPORTED
        reasons.append(f"Required element(s) not found in verified quotes: {', '.join(checks['missing_elements'])}.")
    if checks["no_active_statement"]:
        cov = Coverage.PARTIALLY_SUPPORTED
        reasons.append("No quote states the condition as active/assessed (mention or uncertain wording only).")
    if checks["problem_list_only"]:
        cov = Coverage.PARTIALLY_SUPPORTED
        reasons.append("Problem-list-only documentation: no assessment or plan supports it.")
    if not reasons:
        reasons.append(f"{len(verified)} verified verbatim quote(s) from {len({e.doc_id for e in verified})} document(s) cover all required elements.")
    return cov, reasons, assertion


@dataclass
class GroundingResult:
    findings: List[Finding] = field(default_factory=list)
    evidence: List[EvidenceItem] = field(default_factory=list)
    codes: List[CandidateCode] = field(default_factory=list)
    events: List[str] = field(default_factory=list)
    stats: Optional[DraftStats] = None


def ground_draft(draft: LLMDraft, store: InMemoryVectorStore, context_chunk_ids: Set[str], patient_id: Optional[str],
                 scores: Dict[str, float], flags: List[ContradictionFlag], icd_by_concept: Dict[str, Tuple[str, dict]],
                 documents=None) -> GroundingResult:
    g = GroundingResult()
    claims = bad_claims = codes_suggested = codes_rejected = 0
    ev_cache: Dict[Tuple, EvidenceItem] = {}
    for i, df in enumerate(draft.findings, 1):
        claims += 1
        concept = CONCEPTS.get(df.concept)
        fid = f"F-{i:02d}"
        ev_items: List[EvidenceItem] = []
        for ref in df.evidence:
            chunk = store.get(ref.chunk_id)
            note, verified, start, end, sent, sstart = None, False, 0, 0, ref.quote, 0
            if chunk is None:
                note = "chunk_id does not exist in the ingested corpus"
            elif ref.chunk_id not in context_chunk_ids:
                note = "chunk was not part of the context provided to the model"
            elif chunk.patient_id not in (None, patient_id):
                note = "chunk belongs to a different patient"
            else:
                loc = locate(chunk.text, ref.quote)
                if loc is None:
                    note = "quote is not a verbatim substring of the cited chunk"
                else:
                    verified, start, end = True, chunk.char_start + loc[0], chunk.char_start + loc[1]
                    sent = next((chunk.text[u.start - chunk.char_start:u.end - chunk.char_start] for u in sentences_of(chunk) if u.start <= start < u.end), ref.quote)
                    sstart = next((u.section for u in sentences_of(chunk) if u.start <= start < u.end), chunk.section)
            key = (ref.chunk_id, start, end, df.concept) if verified else None
            asrt = classify(sent, concept, sstart) if (verified and concept) else A.MENTIONED
            if key and key in ev_cache:
                ev_items.append(ev_cache[key]); continue
            item = EvidenceItem(
                evidence_id=f"EV-{len(g.evidence) + 1:03d}", doc_id=(chunk.doc_id if chunk else ref.chunk_id.split("#")[0]),
                chunk_id=ref.chunk_id, patient_id=chunk.patient_id if chunk else None, doc_type=chunk.doc_type if chunk else "unknown",
                doc_date=chunk.doc_date if chunk else "1900-01-01", section=(sstart if verified else (chunk.section if chunk else None)),
                # Verified items store the canonical source slice, never the model's rendering of it.
                concept_key=df.concept, quote=(chunk.text[start - chunk.char_start:end - chunk.char_start] if verified else ref.quote), char_start=start, char_end=end, similarity=scores.get(ref.chunk_id),
                assertion=asrt, verified=verified,
                origin="model_citation", verification_note=note,
                clinical_status=clinical_status_of(sent, asrt, verified, concept.kind if concept else ConceptKind.CONDITION, concept),
                # Only a verified quote has a located span, so only it gets a page. An unverified citation gets none.
                **(dict(zip(("page", "page_end"), page_span(documents[chunk.doc_id].page_starts if documents and chunk and chunk.doc_id in documents else None, start, end)))
                   if verified else {}))
            if not verified:
                g.events.append(f"Rejected citation in {fid}: {note}")
            g.evidence.append(item)
            if key:
                ev_cache[key] = item
            ev_items.append(item)
        if any(not e.verified for e in ev_items):
            bad_claims += 1
        if not df.evidence:
            bad_claims += 1
        cflags = [f for f in flags if f.concept_key == df.concept]
        cov, reasons, assertion = assess_coverage(concept, ev_items, cflags)
        if not df.evidence:
            reasons.insert(0, "Model provided no citations.")
        if df.claimed_assertion.upper() != assertion.value:
            reasons.append(f"Model claimed '{df.claimed_assertion}' but verified evidence indicates '{assertion.value}'; system value used.")
        code_ids: List[str] = []
        if df.suggested_code:
            codes_suggested += 1
            call_id, out = icd_by_concept.get(df.concept, (None, None))
            match = next((c for c in (out or {}).get("candidates", []) if c["code"] == df.suggested_code), None)
            if cov == Coverage.UNSUPPORTED or match is None or not match["specificity_supported"]:
                codes_rejected += 1
                g.events.append(f"Discarded model-suggested code {df.suggested_code} for {fid}: " +
                                ("finding unsupported" if cov == Coverage.UNSUPPORTED else "not returned by lookup tool for this concept" if match is None else "evidence does not support its specificity"))
        approvable = cov != Coverage.UNSUPPORTED
        g.findings.append(Finding(
            finding_id=fid, concept_key=df.concept, label=df.label, assertion=assertion, model_claimed_assertion=df.claimed_assertion,
            coverage=cov, coverage_reasons=reasons, evidence_ids=[e.evidence_id for e in ev_items], interpretation=df.interpretation,
            rationale=df.rationale, candidate_code_ids=code_ids, conflict_flag_ids=[f.flag_id for f in cflags], approvable=approvable,
            blocked_reason=None if approvable else "Unsupported by verifiable evidence: " + reasons[0]))
    # candidate codes come only from the tool, only for findings that have supporting evidence
    for f, df in zip(g.findings, draft.findings):
        if f.coverage == Coverage.UNSUPPORTED or f.concept_key not in icd_by_concept:
            continue
        if any("Problem-list-only" in r for r in f.coverage_reasons):
            g.events.append(f"No candidate codes for {f.finding_id}: problem-list-only documentation is not acceptable support (DOC-008 section 3).")
            continue
        call_id, out = icd_by_concept[f.concept_key]
        for c in [c for c in out["candidates"] if c["specificity_supported"]][:2]:
            code = CandidateCode(code=c["code"], description=c["description"], concept_key=f.concept_key, finding_id=f.finding_id,
                                 source_tool_call_id=call_id, lookup_score=c["match_score"], specificity_supported=True,
                                 suggested_by_model=(df.suggested_code == c["code"]),
                                 role=c.get("role"), lookup_source=c.get("lookup_source"), coding_status=c.get("coding_status"),
                                 terminology_release=c.get("terminology_release"))
            g.codes.append(code)
            f.candidate_code_ids.append(c["code"])
    g.stats = DraftStats(claims=claims, claims_failing_verification=bad_claims, codes_suggested=codes_suggested, codes_rejected=codes_rejected)
    return g
