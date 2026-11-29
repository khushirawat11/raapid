"""Rule-based assertion classification: what does this sentence say about the concept?

Cue matching is *proximity based*: the cue closest to the concept mention wins, which handles sentences such as
"Acute decompensation resolved with diuresis; chronic systolic heart failure remains active."
Known limitation (docs/limitations.md): lexical cues cannot resolve scope in long, nested or telegraphic sentences.
"""
from __future__ import annotations

import re
from typing import Optional, Tuple

from ..knowledge.concepts import Concept
from ..schemas.models import AssertionStatus as A, ClinicalStatus, ConceptKind

_CUES = [  # (status, regex) — order is the tie-break precedence
    (A.NEGATED, r"no evidence of|ruled out|rule out(?! the)|denies|negative for|no history of|absence of"),
    (A.RESOLVED, r"\bresolved\b|no longer (?:an )?active|resolution of|in remission|removed from the problem list"),
    (A.DISCONTINUED, r"discontinued|\bstopped\b|stopping|\bheld\b|no longer taking|remains discontinued"),
    (A.UNCERTAIN, r"\bpossible\b|\bsuspected\b|\bprobable\b|under evaluation|work-?up pending|\bquery\b"),
    (A.ACTIVE, r"\bongoing\b|\bcontinues?\b|\bcontinued\b|\bactive\b|\bpersistent\b|\bstable\b|\bremains\b|\bcontrolled\b|\bresumed\b|\bstarted\b|\bpoorly controlled\b"),
]
_COMPILED = [(s, re.compile(p, re.I)) for s, p in _CUES]
_ALLOW = re.compile(r"\bis acceptable\b|\bare acceptable\b|\bpermitted\b|\bis sufficient\b", re.I)
_DISALLOW = re.compile(r"not acceptable|not sufficient|not permitted|do(?:es)? not support|\binsufficient\b", re.I)
ACTIVE_SECTIONS = {"ASSESSMENT", "PLAN", "DISCHARGE DIAGNOSES", "DIAGNOSES", "MEDICATIONS", "DISCHARGE MEDICATIONS",
                   "MEDICATION CHANGES", "HOSPITAL COURSE", "ENCOUNTER SUMMARY"}
WINDOW = 90


def classify(sentence: str, concept: Concept, section: Optional[str]) -> AssertionStatus:  # noqa: F821
    if concept.kind == ConceptKind.POLICY:
        if _DISALLOW.search(sentence):
            return A.DISALLOWS
        if _ALLOW.search(sentence):
            return A.ALLOWS
        return A.MENTIONED
    m = concept.regex().search(sentence)
    if not m:
        return A.MENTIONED
    best: Optional[Tuple[int, int, A]] = None
    for rank, (status, rx) in enumerate(_COMPILED):
        for cue in rx.finditer(sentence):
            dist = 0 if cue.start() < m.end() and cue.end() > m.start() else min(abs(cue.start() - m.end()), abs(m.start() - cue.end()))
            if dist <= WINDOW and (best is None or (dist, rank) < (best[0], best[1])):
                best = (dist, rank, status)
    if best:
        return best[2]
    return A.ACTIVE if (section or "").upper() in ACTIVE_SECTIONS else A.MENTIONED


AssertionStatus = A  # alias for type hints above


# P2C: presentation status. It is read from the clause that contains the concept, so a cue about another condition in the
# same sentence cannot change this one ("History of COPD; hypertension stable" is historical for COPD, active for hypertension).
# If the concept's own clause has no cue, the status falls back to the assertion, exactly as before. The assertion, and so
# coverage, validation and approval, is unchanged by this layer.
_CLAUSE_SPLIT = re.compile(r"[,;]|\s[\u2014\u2013]\s|\.\s+")
_CLINICAL_CUES = [  # priority order: the first status whose cue appears in the concept's clause wins
    (ClinicalStatus.NEGATED, re.compile(r"no evidence of|ruled out|rule out(?! the)|denies|negative for|no history of|absence of|excluded\b", re.I)),
    (ClinicalStatus.RESOLVED, re.compile(r"\bresolved\b|no longer (?:an )?active|resolution of|in remission|removed from the problem list", re.I)),
    (ClinicalStatus.HISTORICAL, re.compile(r"\bhistory of\b|\bpreviously\b|\bprevious\b|\bprior\b|\bpast\b|\bhistorical\b|\bdiscontinued\b|\bstopped\b|\bno longer taking\b|\bheld\b", re.I)),
    (ClinicalStatus.SUSPECTED, re.compile(r"\bpossible\b|\bsuspected\b|\bprobable\b", re.I)),
    (ClinicalStatus.UNCERTAIN, re.compile(r"under evaluation|work-?up pending", re.I)),
    (ClinicalStatus.ACTIVE, re.compile(r"\bongoing\b|\bcontinues?\b|\bcontinued\b|\bactive\b|\bpersistent\b|\bstable\b|\bremains\b|\bcontrolled\b|\bresumed\b|\bstarted\b", re.I)),
]


def _concept_clause(sentence: str, concept: Optional[Concept]) -> str:
    if concept is None:
        return sentence
    for clause in _CLAUSE_SPLIT.split(sentence):
        if clause and concept.regex().search(clause):
            return clause
    return sentence


def _from_assertion(sentence: str, assertion: A) -> ClinicalStatus:
    if assertion == A.ACTIVE:
        return ClinicalStatus.ACTIVE
    if assertion == A.RESOLVED:
        return ClinicalStatus.RESOLVED
    if assertion == A.NEGATED:
        return ClinicalStatus.NEGATED
    if assertion == A.DISCONTINUED:
        return ClinicalStatus.HISTORICAL
    if assertion == A.UNCERTAIN:
        return ClinicalStatus.SUSPECTED if re.search(r"\bpossible\b|\bsuspected\b|\bprobable\b", sentence, re.I) else ClinicalStatus.UNCERTAIN
    if assertion == A.MENTIONED:
        return ClinicalStatus.HISTORICAL if re.search(r"\bhistory of\b|\bpreviously\b|\bprevious\b|\bprior history\b|\bpast medical\b|\bhistorical\b", sentence, re.I) else ClinicalStatus.UNSPECIFIED
    return ClinicalStatus.UNSPECIFIED


def clinical_status_of(sentence: str, assertion: A, verified: bool = True, kind: ConceptKind = ConceptKind.CONDITION,
                       concept: Optional[Concept] = None) -> Optional[ClinicalStatus]:
    """Presentation status of one evidence sentence for one concept. Policy text has none; an unverifiable citation is UNSUPPORTED."""
    if not verified:
        return ClinicalStatus.UNSUPPORTED
    if kind == ConceptKind.POLICY or assertion in (A.ALLOWS, A.DISALLOWS):
        return None
    clause = _concept_clause(sentence, concept)
    for status, rx in _CLINICAL_CUES:
        if rx.search(clause):
            return status
    return _from_assertion(sentence, assertion)
