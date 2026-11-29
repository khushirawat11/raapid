from __future__ import annotations

from typing import Callable, Dict, List, Optional, Tuple

import threading

import numpy as np

from ..schemas.models import Chunk


class InMemoryVectorStore:
    """Brute-force cosine search over L2-normalised vectors (dot product == cosine)."""

    def __init__(self):
        self._chunks: List[Chunk] = []
        self._matrix: Optional[np.ndarray] = None
        self._by_id: Dict[str, Chunk] = {}
        # Writers (uploads) take this lock; readers take a snapshot so a search never sees a half-updated index.
        self._lock = threading.RLock()

    def snapshot(self) -> Tuple[List[Chunk], Optional[np.ndarray]]:
        with self._lock:
            return list(self._chunks), (None if self._matrix is None else self._matrix.copy())

    def remove_document(self, doc_id: str) -> int:
        with self._lock:
            keep = [i for i, c in enumerate(self._chunks) if c.doc_id != doc_id]
            removed = len(self._chunks) - len(keep)
            if removed:
                self._chunks = [self._chunks[i] for i in keep]
                self._matrix = None if not keep else self._matrix[keep]
                self._by_id = {c.chunk_id: c for c in self._chunks}
            return removed

    def subset(self, predicate: Callable[[Chunk], bool]) -> "InMemoryVectorStore":
        """A new store holding only the chunks that match (used for the synthetic-only evaluation view)."""
        chunks, matrix = self.snapshot()
        out = InMemoryVectorStore()
        idx = [i for i, c in enumerate(chunks) if predicate(c)]
        if idx:
            out.add([chunks[i] for i in idx], matrix[idx])
        return out

    def add(self, chunks: List[Chunk], vectors: np.ndarray) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("chunks/vectors length mismatch")
        with self._lock:
            self._chunks.extend(chunks)
            self._by_id.update({c.chunk_id: c for c in chunks})
            self._matrix = vectors if self._matrix is None else np.vstack([self._matrix, vectors])

    def __len__(self) -> int:
        return len(self._chunks)

    def get(self, chunk_id: str) -> Optional[Chunk]:
        return self._by_id.get(chunk_id)

    def all_chunks(self, predicate: Optional[Callable[[Chunk], bool]] = None) -> List[Chunk]:
        return [c for c in self._chunks if predicate is None or predicate(c)]

    def scores_all(self, qvec: np.ndarray, predicate: Optional[Callable[[Chunk], bool]] = None) -> List[Tuple[Chunk, float]]:
        """Cosine score of every chunk that passes the predicate (used by hybrid retrieval, which needs all scores)."""
        with self._lock:
            if self._matrix is None or not len(self._chunks):
                return []
            scores = self._matrix @ qvec
            return [(c, float(scores[i])) for i, c in enumerate(self._chunks) if predicate is None or predicate(c)]

    def search(self, qvec: np.ndarray, k: int, predicate: Optional[Callable[[Chunk], bool]] = None) -> List[Tuple[Chunk, float]]:
        with self._lock:  # chunks and matrix are read together, so a concurrent upload cannot mismatch them
            if self._matrix is None or not len(self._chunks):
                return []
            scores = self._matrix @ qvec
            idx = [i for i in np.argsort(-scores) if predicate is None or predicate(self._chunks[i])]
            return [(self._chunks[i], float(scores[i])) for i in idx[:k]]
