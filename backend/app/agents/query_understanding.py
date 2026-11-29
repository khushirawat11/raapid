"""Stage 1: rule-based query understanding (deterministic, testable, no LLM)."""
from __future__ import annotations

import re
from typing import Optional

from ..core.utils import norm_ws
from ..knowledge.concepts import match_query_concepts
from ..schemas.models import ConceptKind, ConceptRef, QueryIntent, QueryUnderstanding

_PID = re.compile(r"\bP-\d{4}\b", re.I)
# Meta-questions about WHERE the answer is documented. They describe the answer format, not the clinical concept, and
# they dominate the similarity score (they match policy text about "documentation" and "support"), which pushes the
# clinical chunk below threshold. They are removed from the RETRIEVAL query only; the original query is kept as is.
_VERB = r"(?:support|document|show|mention|record|contain|cover)s?"
_OBJ = r"(?:it|this|that|them)"
_META = [
    re.compile(r",?\s*\band which (?:documents?|notes?|records?|sources?|encounters?) " + _VERB + r" " + _OBJ + r"\b\??", re.I),
    re.compile(r"\bwhich (?:documents?|notes?|records?|sources?|encounters?) " + _VERB + r" " + _OBJ + r"\b\??", re.I),
    re.compile(r"\b(?:what|which) (?:documents?|notes?|sources?) (?:are|is) (?:this|it|that) (?:documented|supported) (?:in|by)\b\??", re.I),
]


def strip_meta(text: str) -> tuple:
    """Return (retrieval_text, removed_flag). Keeps the original if stripping would leave almost nothing."""
    out = text
    for rx in _META:
        out = rx.sub(" ", out)
    out = norm_ws(out).rstrip(" ,")
    out = re.sub(r"\s+(?:for|in|of|by)$", "", out)  # dangling preposition left after removal
    if len(re.sub(r"[^A-Za-z]", "", out)) < 6:
        return text, False
    return out, out != norm_ws(text)


def understand(query: str, patient_id: Optional[str]) -> QueryUnderstanding:
    concepts = match_query_concepts(query)
    pid, src = patient_id, ("request" if patient_id else None)
    m = _PID.search(query)
    if not pid and m:
        pid, src = m.group(0).upper(), "query_text"
    notes = []
    if not concepts:
        intent = QueryIntent.UNSUPPORTED
        notes.append("No supported concept recognised in the query.")
    else:
        kinds = {c.kind for c in concepts}
        intent = (QueryIntent.POLICY_QUESTION if ConceptKind.POLICY in kinds else
                  QueryIntent.MEDICATION_STATUS if ConceptKind.MEDICATION in kinds else QueryIntent.CONDITION_EVIDENCE)
        if intent != QueryIntent.POLICY_QUESTION and not pid:
            notes.append("Clinical question without a patient context.")
    base = norm_ws(_PID.sub("", query))
    retrieval_text, stripped = strip_meta(base)
    if stripped:
        notes.append("Retrieval query normalised: meta-question about documentation sources removed; the original query is unchanged.")
    return QueryUnderstanding(normalized_query=retrieval_text, patient_id=pid, patient_source=src, intent=intent,
                              concepts=[ConceptRef(key=c.key, label=c.label, kind=c.kind) for c in concepts], notes=notes)
