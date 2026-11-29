"""Builds the long-lived application services (ingest -> chunk -> embed -> index)."""
from __future__ import annotations

import dataclasses
from typing import Optional

from ..agents.pipeline import Pipeline, Services
from ..core.config import Settings
from ..core.logging import log_event
from ..ingestion.chunker import chunk_document, chunk_sentences
from ..ingestion.loader import load_documents
from ..llm.anthropic_provider import AnthropicProvider
from ..llm.mock import MockLLM
from ..retrieval.embeddings import build_embedder
from ..retrieval.retriever import Retriever
from ..retrieval.vector_store import InMemoryVectorStore
from ..storage.db import Database


def calibrated_threshold(reference_dir, embedder_name: str) -> float:
    """Thresholds are per embedding space (score scales differ). They come from scripts/calibrate_thresholds.py,
    which uses a calibration query set that is disjoint from the evaluation cases."""
    import json
    table = json.loads((reference_dir / "thresholds.json").read_text())["thresholds"]
    if embedder_name not in table:
        raise ValueError(f"No calibrated threshold for embedder {embedder_name!r}; run scripts/calibrate_thresholds.py "
                         "or set SIMILARITY_THRESHOLD explicitly.")
    return float(table[embedder_name]["threshold"])
from ..tools.icd10 import ICD10Lookup
from ..terminology.service import TerminologyService, TerminologyTool
from ..tools.policy_check import PolicyEligibilityCheck


class AppState:
    def __init__(self, settings: Settings, db: Optional[Database] = None, documents_dir=None, llm=None):
        self.settings = settings
        self.db = db or Database(settings.db_path)
        docs = load_documents(documents_dir or settings.documents_dir)
        self.embedder = build_embedder(settings.embedding_provider, settings.embedding_model,
                                       settings.embedding_cache_dir, settings.hybrid_alpha)
        if settings.similarity_threshold is None:
            settings.similarity_threshold = calibrated_threshold(settings.reference_dir, self.embedder.name)
        self.store = InMemoryVectorStore()
        self.chunks_by_doc = {}
        for d in docs:
            if settings.chunk_mode == "sentence":  # EXPERIMENTAL; default is the window chunker
                cs = chunk_sentences(d, settings.sentences_per_chunk)
            else:
                cs = chunk_document(d, settings.chunk_size, settings.chunk_overlap)
            self.chunks_by_doc[d.doc_id] = cs
            self.store.add(cs, self.embedder.embed([c.text for c in cs]))
        self.documents = {d.doc_id: d for d in docs}
        self.synthetic_doc_ids = set(self.documents)
        self.upload_doc_ids: set = set()
        self._load_persisted_uploads()
        if llm is None:
            if settings.llm_provider == "mock":
                llm = MockLLM()
            elif settings.llm_provider == "gemini":
                from ..llm.gemini_provider import GeminiProvider
                llm = GeminiProvider(settings.gemini_api_key, settings.gemini_model)
            else:
                llm = AnthropicProvider(settings.anthropic_api_key, settings.llm_model)
        self.services = Services(settings, self.store, Retriever(self.store, self.embedder), self.documents, llm,
                                 TerminologyTool(TerminologyService(settings.terminology_dir, fallback=ICD10Lookup(settings.reference_dir / "icd10_mock.json"))),
                                 PolicyEligibilityCheck(settings.reference_dir / "policy_rules.json"))
        self.pipeline = Pipeline(self.services)
        from ..services.ingest import UploadService
        self.uploads = UploadService(self)
        log_event("ingestion_complete", documents=len(docs), chunks=len(self.store), embedding=self.embedder.name)

    def _load_persisted_uploads(self) -> None:
        """Re-index uploads saved by earlier runs, so they survive a restart. Vectors are recomputed with the active embedder."""
        from ..schemas.models import Chunk
        from ..schemas.models import SourceDocument
        import json
        rows = self.db.load_uploaded_documents()
        if not rows:
            return
        for row in rows:
            d = row["doc"]
            doc = SourceDocument(doc_id=d["doc_id"], doc_type=d["doc_type"], patient_id=d["patient_id"], date=d["date"], title=d["title"],
                                 text=d["text"], source_metadata=json.loads(d["source_metadata_json"] or "{}"),
                                 page_starts=json.loads(d["page_starts"]) if d.get("page_starts") else None)
            chunks = [Chunk.model_validate_json(c) for c in row["chunks"]]
            self.store.add(chunks, self.embedder.embed([c.text for c in chunks]))
            self.documents[doc.doc_id] = doc
            self.chunks_by_doc[doc.doc_id] = chunks
            self.upload_doc_ids.add(doc.doc_id)
        log_event("uploads_restored", documents=len(rows))

    def synthetic_services(self):
        """Services restricted to the synthetic corpus. Evaluation uses this view, so uploaded documents never change its numbers."""
        from ..retrieval.retriever import Retriever
        excluded = self.upload_doc_ids
        store = self.store.subset(lambda c: c.doc_id not in excluded)
        docs = {k: v for k, v in self.documents.items() if k not in excluded}
        return dataclasses.replace(self.services, store=store, retriever=Retriever(store, self.embedder), documents=docs)

