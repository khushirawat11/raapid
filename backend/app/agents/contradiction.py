"""Stage 4: contradiction detection. Flags conflicts; NEVER resolves them.

Scans every chunk of the patient's chart (a metadata-filtered exhaustive scan, not just top-k) so that a
contradicting note that retrieval ranked low is still found. Policy concepts scan the policy/guideline documents.
"""
from __future__ import annotations

from typing import List

from ..core.utils import days_between
from ..knowledge.concepts import Concept
from ..retrieval.vector_store import InMemoryVectorStore
from ..schemas.models import (AssertionStatus as A, ConceptKind, ConflictStatement, ContradictionCategory as Cat,
                              ContradictionFlag)
from .assertion import classify
from .evidence_extraction import sentences_of

_POS = {ConceptKind.CONDITION: ({A.ACTIVE}, {A.RESOLVED, A.NEGATED}, Cat.STATUS_CONFLICT),
        ConceptKind.MEDICATION: ({A.ACTIVE}, {A.DISCONTINUED}, Cat.MEDICATION_CONFLICT),
        ConceptKind.POLICY: ({A.ALLOWS}, {A.DISALLOWS}, Cat.POLICY_CONFLICT)}


def _names(statements) -> str:
    """Readable status words for a summary, e.g. 'active' or 'active and resolved' (not a Python list repr)."""
    return " and ".join(sorted({s.status.value.lower() for s in statements}))


def detect_contradictions(store: InMemoryVectorStore, concepts: List[Concept], patient_id) -> List[ContradictionFlag]:
    flags: List[ContradictionFlag] = []
    for concept in concepts:
        pos, neg, category = _POS[concept.kind]
        if concept.kind == ConceptKind.POLICY:
            chunks = store.all_chunks(lambda c: c.patient_id is None)
        else:
            chunks = store.all_chunks(lambda c: c.patient_id == patient_id)
        stmts: List[ConflictStatement] = []
        seen = set()  # overlapping chunks repeat sentences; count each source sentence once
        for ch in chunks:
            for u in sentences_of(ch):
                q = ch.text[u.start - ch.char_start:u.end - ch.char_start]
                if concept.regex().search(q) and (ch.doc_id, u.start) not in seen:
                    seen.add((ch.doc_id, u.start))
                    st = classify(q, concept, u.section)
                    if st in pos | neg:
                        stmts.append(ConflictStatement(doc_id=ch.doc_id, chunk_id=ch.chunk_id, doc_date=ch.doc_date, quote=q,
                                                       char_start=u.start, char_end=u.end, status=st))
        a = [s for s in stmts if s.status in pos]
        b = [s for s in stmts if s.status in neg]
        if not (a and b):
            continue
        stmts.sort(key=lambda s: (s.doc_date, s.doc_id))
        dates = sorted({s.doc_date for s in stmts})
        gap = days_between(dates[0], dates[-1]) if concept.kind != ConceptKind.POLICY else None
        note = None
        if gap:
            note = (f"Statements are {gap} days apart; this may be a legitimate change over time rather than an error. "
                    "The system does not decide which statement is current.")
        flags.append(ContradictionFlag(
            flag_id=f"CF-{len(flags) + 1:02d}", category=category, concept_key=concept.key, concept_label=concept.label,
            summary=f"{len(a)} statement(s) record {_names(a)} but {len(b)} record {_names(b)} for '{concept.label}'.",
            statements=stmts, date_gap_days=gap, temporal_note=note))
    return flags
