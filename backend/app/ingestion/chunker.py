"""Sentence-aware chunking with exact source offsets.

Why this design (see docs/engineering_decisions.md):
* Clinical statements are short and self-contained ("Heart failure: resolved, no longer active").
  Splitting mid-sentence can separate a condition from its status cue, so chunk boundaries only fall
  on sentence boundaries; a single sentence longer than ``chunk_size`` is the only thing hard-split.
* Section headings ("ASSESSMENT:") are glued to the sentences that follow, never left dangling at a chunk end.
* Overlap is whole trailing sentences (<= ``overlap`` chars) so context is repeated without cutting text.
* Chunk text is always ``document_text[char_start:char_end]`` so every quote can be located exactly.
* Documents are processed independently and streamed unit-by-unit, so memory is bounded by one document;
  retrieval only ever puts ``top_k * chunk_size`` characters in front of the model, however large the corpus.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional

from ..schemas.models import Chunk, SourceDocument

_HEADING = re.compile(r"^[A-Z][A-Z0-9 /&,()\-]{2,}:\s*$")
_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(])")
_ABBREV = {"dr.", "mr.", "mrs.", "ms.", "vs.", "approx.", "e.g.", "i.e.", "no.", "st.", "mg.", "ml."}


@dataclass
class Unit:
    start: int
    end: int
    section: Optional[str]
    is_heading: bool = False


def split_units(text: str, base: int = 0) -> List[Unit]:
    """Split text into sentence units (with offsets relative to ``base`` + position)."""
    units: List[Unit] = []
    section: Optional[str] = None
    pos = 0
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        line_start = pos
        pos += len(line)
        if not stripped:
            continue
        lead = len(line) - len(line.lstrip())
        start = line_start + lead
        if _HEADING.match(stripped):
            section = stripped.rstrip(":").strip()
            units.append(Unit(base + start, base + start + len(stripped), section, True))
            continue
        content = stripped
        cursor = 0
        marker = re.match(r"^\d+\.\s+", content)  # list marker belongs to the sentence it starts
        search_from = marker.end() if marker else 0
        for m in _SPLIT.finditer(content):
            if m.start() < search_from:
                continue
            last_word = content[cursor:m.start()].split()[-1].lower() if content[cursor:m.start()].split() else ""
            if last_word in _ABBREV:
                continue
            units.append(Unit(base + start + cursor, base + start + m.start(), section))
            cursor = m.end()
        units.append(Unit(base + start + cursor, base + start + len(content), section))
    return units


def _hard_split(unit: Unit, text: str, size: int) -> List[Unit]:
    out, s = [], unit.start
    while unit.end - s > size:
        cut = s + size
        window = text[s:cut]
        idx = max(window.rfind("; "), window.rfind(", "), window.rfind(" "))
        cut = s + idx + 1 if idx > size // 3 else cut
        out.append(Unit(s, cut, unit.section))
        while cut < unit.end and text[cut].isspace():
            cut += 1
        s = cut
    out.append(Unit(s, unit.end, unit.section))
    return out


def chunk_sentences(doc: SourceDocument, sentences_per_chunk: int = 1) -> List[Chunk]:
    """EXPERIMENTAL: one chunk per sentence group, no overlap. Headings are attached to the sentence that follows them.
    Each chunk is still an exact slice of the source, so offsets and quote verification are unchanged."""
    text = doc.text
    units = split_units(text)
    groups, cur, n = [], [], 0
    for u in units:
        cur.append(u)
        if not u.is_heading:
            n += 1
        if n == sentences_per_chunk:
            groups.append(cur)
            cur, n = [], 0
    if cur and any(not u.is_heading for u in cur):
        groups.append(cur)
    elif cur and groups:
        groups[-1].extend(cur)
    chunks: List[Chunk] = []
    for i, g in enumerate(groups):
        s, e = g[0].start, g[-1].end
        if e - s > 2000:  # safety: never create a runaway chunk
            s, e = g[0].start, min(g[-1].end, g[0].start + 2000)
        section = next((u.section for u in g if not u.is_heading), g[0].section)
        chunks.append(Chunk(
            chunk_id=f"{doc.doc_id}#c{i}", doc_id=doc.doc_id, index=i, text=text[s:e], char_start=s, char_end=e,
            section=section, patient_id=doc.patient_id, doc_type=doc.doc_type, doc_date=doc.date,
            sentence_count=sum(1 for u in g if not u.is_heading), overlaps_previous=False))
    return chunks


def chunk_document(doc: SourceDocument, chunk_size: int = 450, overlap: int = 120) -> List[Chunk]:
    if overlap >= chunk_size:
        raise ValueError("overlap must be smaller than chunk_size")
    text = doc.text
    units: List[Unit] = []
    for u in split_units(text):
        units.extend(_hard_split(u, text, chunk_size) if u.end - u.start > chunk_size else [u])

    groups: List[tuple] = []  # (units, overlaps_previous)
    cur: List[Unit] = []
    new_count = 0
    seeded = False

    def flush():
        nonlocal cur, new_count, seeded
        if not cur:
            return
        carry: List[Unit] = []
        if cur[-1].is_heading and len(cur) > 1:  # never end a chunk on a dangling heading
            carry = [cur.pop()]
        groups.append((list(cur), seeded))
        tail: List[Unit] = []
        for u in reversed(cur):
            if u.is_heading:
                break
            if cur[-1].end - u.start <= overlap and len(tail) < len(cur) - 1 + 0:
                tail.insert(0, u)
            else:
                break
        cur = tail + carry
        seeded = bool(tail)
        new_count = len(carry)

    for u in units:
        while cur and u.end - cur[0].start > chunk_size:
            if new_count == 0:        # only overlap seed present: drop it so progress is guaranteed
                cur, seeded = [], False
                break
            flush()
        cur.append(u)
        new_count += 1
    if new_count:
        flush()

    chunks: List[Chunk] = []
    for i, (g, ovl) in enumerate(groups):
        s, e = g[0].start, g[-1].end
        section = next((u.section for u in g if not u.is_heading), g[0].section)
        chunks.append(Chunk(
            chunk_id=f"{doc.doc_id}#c{i}", doc_id=doc.doc_id, index=i, text=text[s:e], char_start=s, char_end=e,
            section=section, patient_id=doc.patient_id, doc_type=doc.doc_type, doc_date=doc.date,
            sentence_count=sum(1 for u in g if not u.is_heading), overlaps_previous=ovl and i > 0))
    return chunks
