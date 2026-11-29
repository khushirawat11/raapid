"""Embedding providers.

``hashing`` (default) is a deterministic, offline, *lexical* embedding: stop-word-filtered, lightly stemmed
unigrams + bigrams with abbreviation expansion, feature-hashed into a fixed-width signed vector and L2-normalised.
It is NOT a neural semantic model: it will not match true synonyms it has no rule for. It exists so the
prototype is reproducible with no downloads or API keys. ``sentence-transformers`` is available as an optional
neural provider (EMBEDDING_PROVIDER=sentence-transformers) behind the same interface.
"""
from __future__ import annotations

import math
import re
import zlib
from typing import List, Optional, Protocol

import numpy as np

STOPWORDS = set("""a an the and or of to in on at for with by from as is are was were be been being this that these those it its
does do did has have had having what which who whom how when where why can could should would may might will shall
patient please suggest tell me show any there their his her he she they them than then so if not no yes about into over
under per via also still documented document documentation""".split())
ABBREV = {"chf": "heart failure", "htn": "hypertension", "t2dm": "type 2 diabetes mellitus",
          "ckd": "chronic kidney disease", "copd": "chronic obstructive pulmonary disease",
          "mdd": "major depressive disorder", "mi": "myocardial infarction", "hfref": "heart failure reduced ejection fraction",
          "dm": "diabetes mellitus", "hcc": "risk adjustment"}
_PID = re.compile(r"\bp-\d{4}\b", re.I)


def tokenize(text: str) -> List[str]:
    text = _PID.sub(" ", text.lower())
    words = re.findall(r"[a-z0-9]+", text)
    expanded: List[str] = []
    for w in words:
        expanded.extend(ABBREV.get(w, w).split())
    return [_stem(w) for w in expanded if w not in STOPWORDS and len(w) > 1]


def _stem(w: str) -> str:
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith(("ing", "ed")):
        return w[:-3] if w.endswith("ing") else w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


class EmbeddingProvider(Protocol):
    name: str

    def embed(self, texts: List[str]) -> np.ndarray: ...


class HashingEmbedder:
    def __init__(self, dim: int = 2048):
        self.dim = dim
        self.name = f"hashing-lexical-{dim}"

    def embed(self, texts: List[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            toks = tokenize(text)
            feats: dict = {}
            for t in toks:
                feats[t] = feats.get(t, 0) + 1
            for a, b in zip(toks, toks[1:]):
                feats[f"{a}_{b}"] = feats.get(f"{a}_{b}", 0) + 0.7
            for f, c in feats.items():
                h = zlib.crc32(f.encode())
                sign = 1.0 if zlib.crc32(("s#" + f).encode()) & 1 else -1.0
                out[row, h % self.dim] += sign * (1 + math.log(c) if c >= 1 else c)
            n = np.linalg.norm(out[row])
            if n > 0:
                out[row] /= n
        return out


class FastEmbedEmbedder:
    """Neural sentence-embedding model run with ONNX Runtime (fastembed): no PyTorch, ~70-210 MB models,
    CPU-only, fully local after a one-time model download. Queries and passages are embedded with the model's
    own query/passage conventions (e.g. the BGE retrieval instruction prefix for queries)."""

    def __init__(self, model: str, cache_dir: Optional[str] = None):
        from fastembed import TextEmbedding  # lazy: optional dependency
        self._m = TextEmbedding(model_name=model, cache_dir=cache_dir)
        self.model = model
        self.name = f"fastembed:{model}"

    @staticmethod
    def _norm(vs) -> np.ndarray:
        a = np.asarray(list(vs), dtype=np.float32)
        return a / np.clip(np.linalg.norm(a, axis=1, keepdims=True), 1e-12, None)

    def embed(self, texts: List[str]) -> np.ndarray:
        return self._norm(self._m.passage_embed(texts))

    def embed_query(self, text: str) -> np.ndarray:
        return self._norm(self._m.query_embed([text]))[0]


class HybridEmbedder:
    """Hybrid lexical + neural retrieval with an *exact* convex score combination.

    Each part is L2-normalised, then scaled by sqrt(weight) and concatenated, so for a query q and chunk c:
        dot(q, c) = alpha * cos_neural(q, c) + (1 - alpha) * cos_lexical(q, c)
    and every vector still has unit norm. The vector store, patient filter and threshold logic are unchanged.
    """

    def __init__(self, neural: "FastEmbedEmbedder", lexical: "HashingEmbedder", alpha: float = 0.5):
        if not 0.0 < alpha < 1.0:
            raise ValueError("HYBRID_ALPHA must be strictly between 0 and 1")
        self.neural, self.lexical, self.alpha = neural, lexical, alpha
        self.name = f"hybrid(alpha={alpha}):{neural.name}+{lexical.name}"

    def _join(self, n: np.ndarray, l: np.ndarray) -> np.ndarray:
        return np.hstack([np.sqrt(self.alpha) * n, np.sqrt(1 - self.alpha) * l]).astype(np.float32)

    def embed(self, texts: List[str]) -> np.ndarray:
        return self._join(self.neural.embed(texts), self.lexical.embed(texts))

    def embed_query(self, text: str) -> np.ndarray:
        return self._join(self.neural.embed_query(text)[None, :], self.lexical.embed([text]))[0]


class SentenceTransformerEmbedder:  # pragma: no cover - optional heavy dependency (PyTorch)
    def __init__(self, model: str):
        from sentence_transformers import SentenceTransformer
        self._m = SentenceTransformer(model)
        self.name = f"st:{model}"

    def embed(self, texts: List[str]) -> np.ndarray:
        return np.asarray(self._m.encode(texts, normalize_embeddings=True), dtype=np.float32)


def embed_query(embedder, text: str) -> np.ndarray:
    """Use the provider's query-side encoder when it has one (asymmetric retrieval models)."""
    return embedder.embed_query(text) if hasattr(embedder, "embed_query") else embedder.embed([text])[0]


def build_embedder(provider: str, model: str, cache_dir: Optional[str] = None, alpha: float = 0.5) -> EmbeddingProvider:
    if provider == "hashing":
        return HashingEmbedder()
    if provider == "fastembed":
        return FastEmbedEmbedder(model, cache_dir)
    if provider == "hybrid":
        return HybridEmbedder(FastEmbedEmbedder(model, cache_dir), HashingEmbedder(), alpha)
    if provider == "sentence-transformers":
        return SentenceTransformerEmbedder(model)
    raise ValueError(f"unknown embedding provider {provider!r}")
