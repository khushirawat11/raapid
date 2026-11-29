"""Stage 3: deterministic candidate-evidence extraction (high recall, exact offsets).

The LLM later *selects and explains*; it cannot add evidence that this stage (or chunk text) does not contain.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from ..ingestion.chunker import split_units
from ..ingestion.pages import page_span
from ..knowledge.concepts import Concept
from ..schemas.models import Chunk, EvidenceItem
from .assertion import classify, clinical_status_of


def sentences_of(chunk: Chunk):
    for u in split_units(chunk.text, base=chunk.char_start):
        if not u.is_heading:
            yield u


def extract_candidates(chunks: List[Chunk], concepts: List[Concept], scores: Dict[str, float], documents=None) -> List[EvidenceItem]:
    items: List[EvidenceItem] = []
    seen = set()
    for chunk in chunks:
        pages = documents[chunk.doc_id].page_starts if documents and chunk.doc_id in documents else None
        for u in sentences_of(chunk):
            quote = chunk.text[u.start - chunk.char_start:u.end - chunk.char_start]
            for concept in concepts:
                if not concept.regex().search(quote) or (concept.key, chunk.doc_id, u.start) in seen:
                    continue
                seen.add((concept.key, chunk.doc_id, u.start))
                page, page_end = page_span(pages, u.start, u.end)
                items.append(EvidenceItem(
                    page=page, page_end=page_end,
                    evidence_id=f"EV-{len(items) + 1:03d}", doc_id=chunk.doc_id, chunk_id=chunk.chunk_id,
                    patient_id=chunk.patient_id, doc_type=chunk.doc_type, doc_date=chunk.doc_date, section=u.section,
                    concept_key=concept.key, quote=quote, char_start=u.start, char_end=u.end,
                    similarity=scores.get(chunk.chunk_id), assertion=classify(quote, concept, u.section),
                    verified=True, origin="extractor"))
                items[-1].clinical_status = clinical_status_of(quote, items[-1].assertion, True, concept.kind, concept)
    return items
