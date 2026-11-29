"""P2B evidence retrieval (strategy ``p2b``). Deterministic apart from the embedding model, which is the existing one.

Channels. Each one is recorded on the hit, so every retrieved passage says why it was retrieved:
  semantic   cosine of the normalised query, and of the query expanded with the registry synonyms of the requested
             concepts; the larger of the two is compared with the threshold, as before (similarity is never proof)
  phrase     the whole normalised query occurs verbatim in the chunk (case-insensitive)
  coverage   share of the query's informative terms (IDF weighted) present in the chunk
  concept    a requested lexicon concept's own rule matches the chunk text, the same rule extraction uses

Gates. They decide what extraction may look at; they never change a chunk's text, offsets or assertion:
  G1  when the query names a lexicon concept, a chunk is used only if it contains a requested concept rule match or the
      verbatim query. Wording similarity alone is not enough, and neither is every term appearing somewhere in the chunk
      (\"pulmonary\" and \"hypertension\" can each occur in an unrelated sentence).
  G2  a clinical question does not use policy or coding-guideline text as evidence.
  G3  a specific number in the query (for example 7.4 in \"HbA1c 7.4%\") must appear in a passage before it is used.
      Code-system names such as \"ICD-10\", and numbers inside a requested concept's own name (\"type 2\"), are not values. The
      tokenizer discards numbers, so without this rule \"HbA1c 7.4%\" would match a note reporting 8.2%.

Contradictory and historical evidence is not filtered by status here. Chunks that state a condition as resolved, negated
or historical are used like any other mention, so the existing assertion and contradiction stages can see them.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Dict, List, Optional, Sequence, Tuple

from ..schemas.models import ConceptKind, QueryIntent, RetrievalHit, RetrievalResult, Chunk
from .embeddings import embed_query, tokenize

POLICY_TYPES = {"payer_policy", "coding_guideline"}
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_CODE_SYSTEM = re.compile(r"\bICD-?\s?\d+[A-Z]*\b", re.I)  # "ICD-10" names a code system; it is not a clinical value
COVERAGE_ONLY_MIN = 0.5  # coverage needed to use a passage when the query names no concept (no gate G1 applies then)


def hit_used(h: RetrievalHit) -> bool:
    """What extraction looks at. Falls back to the threshold for results stored before P2B."""
    return h.above_threshold if h.used is None else bool(h.used)


def expanded_query(normalized: str, concepts: Sequence) -> Tuple[str, Dict[str, List[str]]]:
    """Append the registry synonyms of every requested concept to the query used for semantic search."""
    terms = {c.key: list(c.synonyms) for c in concepts}
    extra = [s for syns in terms.values() for s in syns if s.lower() not in normalized.lower()]
    return (normalized if not extra else normalized + " ; " + " ; ".join(extra)), terms


def _idf(chunks: Sequence[Chunk]) -> Tuple[Dict[str, float], float]:
    df: Counter = Counter()
    for c in chunks:
        df.update(set(tokenize(c.text)))
    n = max(1, len(chunks))
    idf = {t: math.log((n + 1) / (k + 1)) + 1.0 for t, k in df.items()}
    return idf, math.log(n + 1) + 1.0  # unseen terms get the largest weight, so a missing term costs the most


def _coverage(q_tokens: List[str], chunk_tokens: set, idf: Dict[str, float], unseen: float) -> float:
    if not q_tokens:
        return 0.0
    total = sum(idf.get(t, unseen) for t in q_tokens)
    got = sum(idf.get(t, unseen) for t in q_tokens if t in chunk_tokens)
    return got / total if total else 0.0


def retrieve_p2b(retriever, normalized: str, concepts: Sequence, intent: QueryIntent, patient_id: Optional[str],
                 top_k: int, threshold: float, strict_scope: bool = True) -> RetrievalResult:
    store, embedder = retriever.store, retriever.embedder
    if patient_id:
        pred = lambda c: c.patient_id in (None, patient_id)  # noqa: E731
    elif strict_scope:
        pred = lambda c: c.patient_id is None  # noqa: E731
    else:
        pred = None
    chunks = store.all_chunks(pred)
    scored = {c.chunk_id: s for c, s in store.scores_all(embed_query(embedder, normalized), pred)}
    exp_text, _ = expanded_query(normalized, concepts)
    if exp_text != normalized:
        expanded_scores = {c.chunk_id: s for c, s in store.scores_all(embed_query(embedder, exp_text), pred)}
    else:
        expanded_scores = scored
    idf, unseen = _idf(chunks)
    q_tokens = list(dict.fromkeys(tokenize(normalized)))
    phrase = " ".join(normalized.lower().split()).rstrip("?.! ")
    phrase_ok = len(phrase) >= 3 and any(ch.isalnum() for ch in phrase)
    requested = [c for c in concepts if c.kind in (ConceptKind.CONDITION, ConceptKind.MEDICATION, ConceptKind.POLICY)]
    rules = [(c, c.regex()) for c in requested]
    # Numbers that belong to a requested concept's own name (\"type 2\" in \"type 2 diabetes\") are governed by that concept's
    # rule, so they are not patient values. Every other number in the query is a value that a passage must contain.
    concept_numbers = {n for c in requested for n in _NUMBER.findall(" ".join([c.label, *c.synonyms]))}
    q_values = [n for n in _NUMBER.findall(_CODE_SYSTEM.sub(" ", normalized)) if n not in concept_numbers]
    gated = bool(requested)

    rows = []
    for c in chunks:
        sem_q = scored.get(c.chunk_id, 0.0)
        sem_x = expanded_scores.get(c.chunk_id, sem_q)
        sem = max(sem_q, sem_x)
        text_lower = " ".join(c.text.lower().split())
        matches = [k.key for k, rx in rules if rx.search(c.text)]
        has_phrase = phrase_ok and phrase in text_lower
        cov = _coverage(q_tokens, set(tokenize(c.text)), idf, unseen)
        reasons: List[str] = []
        reasons.append(("semantic similarity {:.3f} meets the threshold".format(sem) if sem >= threshold
                        else "semantic similarity {:.3f} is below the threshold".format(sem)))
        if sem_x > sem_q and sem_x >= threshold:
            reasons.append("matched through the registry-expanded query")
        if matches:
            reasons.append("requested concept text: " + ", ".join(matches))
        if has_phrase:
            reasons.append("verbatim query phrase present")
        if cov >= 1.0:
            reasons.append("all informative query terms present")
        elif cov > 0:
            reasons.append("{:.2f} of informative query terms present".format(cov))

        if gated:
            concept_ok = bool(matches) or has_phrase
            used = concept_ok
            if not concept_ok and sem >= threshold:
                reasons.append("not used: similar in wording only; no requested concept in the text")
        else:
            used = sem >= threshold or has_phrase or cov >= COVERAGE_ONLY_MIN
        numbers_ok = all(n in set(_NUMBER.findall(c.text)) for n in q_values)
        if used and not numbers_ok:
            used = False
            reasons.append("not used: a number in the query is not in the passage")
        if used and intent == QueryIntent.CONDITION_EVIDENCE and c.doc_type in POLICY_TYPES:
            used = False
            reasons.append("not used: policy or guideline text is not clinical evidence for a clinical question")
        if not used and not any(r.startswith("not used") for r in reasons):
            reasons.append("not used: no threshold, phrase, concept or term-coverage match")
        rows.append({"chunk": c, "sem": sem, "used": used, "reasons": reasons, "matches": matches,
                     "cov": cov, "phrase": has_phrase})

    rows.sort(key=lambda r: (r["used"], len(r["matches"]), r["phrase"], r["cov"], r["sem"]), reverse=True)
    n_used = sum(r["used"] for r in rows)
    keep = rows[:max(top_k, min(n_used, 2 * top_k))]
    hits = [RetrievalHit(chunk=r["chunk"], score=round(r["sem"], 4), above_threshold=r["sem"] >= threshold,
                         used=r["used"], reasons=r["reasons"], concept_matches=r["matches"],
                         lexical_score=round(r["cov"], 4)) for r in keep]
    # num_above_threshold keeps its meaning (semantic hits at or above threshold). The pipeline's EMPTY_RETRIEVAL gate reads it,
    # so a query that retrieves text which is not used still gets the same abstention reason as before ("retrieved, but the
    # condition is not documented"), not "nothing retrieved". Evidence extraction reads the used flag instead.
    return RetrievalResult(query_used=normalized, top_k=top_k, threshold=threshold, embedding_provider=embedder.name,
                           patient_filter=patient_id, hits=hits, num_above_threshold=sum(h.above_threshold for h in hits))
