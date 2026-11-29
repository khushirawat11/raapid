from __future__ import annotations

from typing import Optional

from ..schemas.models import RetrievalHit, RetrievalResult
from .embeddings import EmbeddingProvider, embed_query
from .p2b import retrieve_p2b
from .vector_store import InMemoryVectorStore


class Retriever:
    """Single-query retrieval is the baseline. ``retrieve_union`` (experimental) merges the hits of two queries:
    the normalised clinical question and the verifiable concept label. Each hit keeps its own score, the threshold
    is applied to each score unchanged, and nothing is re-scaled, so no threshold is altered by merging."""

    def retrieve_union(self, queries, patient_id, top_k, threshold, strict_scope=True):
        best = {}
        for q in queries:
            r = self.retrieve(q, patient_id, top_k, threshold, strict_scope=strict_scope)
            for h in r.hits:
                if h.above_threshold and (h.chunk.chunk_id not in best or h.score > best[h.chunk.chunk_id].score):
                    best[h.chunk.chunk_id] = h
        hits = sorted(best.values(), key=lambda h: -h.score)
        for h in hits:
            h.used = True
        return RetrievalResult(query_used=" | ".join(queries), top_k=top_k, threshold=threshold,
                               embedding_provider=self.embedder.name, patient_filter=patient_id, hits=hits,
                               num_above_threshold=len(hits))

    def __init__(self, store: InMemoryVectorStore, embedder: EmbeddingProvider):
        self.store, self.embedder = store, embedder

    def retrieve(self, query: str, patient_id: Optional[str], top_k: int, threshold: float,
                 strict_scope: bool = False) -> RetrievalResult:
        """Metadata filter applied BEFORE ranking: the patient's own chart plus patient-less policy/guideline docs.
        With ``strict_scope`` (always used by the case pipeline) a request without a patient sees ONLY patient-less
        documents, so no patient's note can appear in a case it does not belong to. The Document Explorer's
        corpus-inspection endpoint leaves it off."""
        qvec = embed_query(self.embedder, query)
        if patient_id:
            pred = lambda c: c.patient_id in (None, patient_id)  # noqa: E731
        elif strict_scope:
            pred = lambda c: c.patient_id is None  # noqa: E731
        else:
            pred = None
        hits = [RetrievalHit(chunk=c, score=round(s, 4), above_threshold=s >= threshold, used=s >= threshold,
                             reasons=["semantic similarity {:.3f} meets the threshold".format(s) if s >= threshold
                                      else "semantic similarity {:.3f} is below the threshold".format(s)])
                for c, s in self.store.search(qvec, top_k, pred)]
        return RetrievalResult(query_used=query, top_k=top_k, threshold=threshold, embedding_provider=self.embedder.name,
                               patient_filter=patient_id, hits=hits,
                               num_above_threshold=sum(h.above_threshold for h in hits))

    def retrieve_p2b(self, normalized_query: str, concepts, intent, patient_id, top_k: int, threshold: float,
                     strict_scope: bool = True) -> RetrievalResult:
        """P2B: exact phrase, registry-expanded semantic, term-coverage and concept channels with two gates. See p2b.py."""
        return retrieve_p2b(self, normalized_query, concepts, intent, patient_id, top_k, threshold, strict_scope)
