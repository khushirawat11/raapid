import json

from app.ingestion.chunker import chunk_document, split_units
from app.ingestion.loader import parse_document
from app.retrieval.embeddings import HashingEmbedder
from app.retrieval.retriever import Retriever
from app.retrieval.vector_store import InMemoryVectorStore


def test_corpus_loaded_with_metadata(state):
    assert 8 <= len(state.documents) <= 10
    for d in state.documents.values():
        assert d.doc_id and d.doc_type and d.date and d.text
    assert {d.doc_type for d in state.documents.values()} >= {"progress_note", "discharge_summary", "payer_policy", "coding_guideline", "medication_note"}


def test_chunks_are_exact_slices_with_metadata(state):
    for doc_id, chunks in state.chunks_by_doc.items():
        text = state.documents[doc_id].text
        for c in chunks:
            assert c.text == text[c.char_start:c.char_end]
            assert c.doc_id == doc_id and c.patient_id == state.documents[doc_id].patient_id


def test_chunks_respect_size_and_never_split_sentences(state):
    for doc_id, chunks in state.chunks_by_doc.items():
        text = state.documents[doc_id].text
        bounds = {u.start for u in split_units(text)} | {u.end for u in split_units(text)}
        for c in chunks:
            assert len(c.text) <= 450
            assert c.char_start in bounds and c.char_end in bounds


def test_overlap_and_configurable_size(state):
    doc = state.documents["DOC-010"]
    small = chunk_document(doc, chunk_size=200, overlap=80)
    assert len(small) > len(chunk_document(doc, 450, 120))
    assert any(c.overlaps_previous for c in small)
    no_ovl = chunk_document(doc, chunk_size=200, overlap=0)
    assert not any(c.overlaps_previous for c in no_ovl)


def test_heading_never_ends_a_chunk(state):
    for chunks in state.chunks_by_doc.values():
        for c in chunks:
            assert not c.text.rstrip().endswith(":")


def test_oversized_sentence_is_hard_split():
    doc = parse_document("---\ndoc_id: DOC-999\ndoc_type: progress_note\npatient_id: P-9999\ndate: 2025-01-01\ntitle: t\n---\nNOTE:\n" + "word " * 300 + "end.")
    chunks = chunk_document(doc, 200, 50)
    assert len(chunks) > 3 and all(len(c.text) <= 200 for c in chunks)


def test_retrieval_scores_sorted_and_thresholded(state):
    r = state.services.retriever.retrieve("chronic obstructive pulmonary disease", "P-1002", 5, 0.12)
    scores = [h.score for h in r.hits]
    assert scores == sorted(scores, reverse=True)
    assert r.hits[0].chunk.doc_id in {"DOC-005", "DOC-010"}
    assert all(h.above_threshold == (h.score >= 0.12) for h in r.hits)


def test_patient_filter_excludes_other_patients(state):
    r = state.services.retriever.retrieve("heart failure ejection fraction", "P-1002", 20, 0.0)
    assert all(h.chunk.patient_id in (None, "P-1002") for h in r.hits)


def test_cannot_retrieve_documents_never_ingested(state):
    """A fact that exists only in a document we did NOT ingest must be unretrievable."""
    emb = HashingEmbedder()
    store = InMemoryVectorStore()
    ingested = [state.documents["DOC-007"]]
    for d in ingested:
        cs = chunk_document(d)
        store.add(cs, emb.embed([c.text for c in cs]))
    r = Retriever(store, emb).retrieve("type 2 diabetes with diabetic chronic kidney disease stage 3b", None, 5, 0.12)
    assert r.num_above_threshold == 0
    assert all(h.chunk.doc_id == "DOC-007" for h in r.hits)


def test_retrieval_only_answer_for_never_ingested_doc_abstains(state):
    from app.agents.pipeline import Pipeline, Services
    import dataclasses
    emb = HashingEmbedder(); store = InMemoryVectorStore()
    for d in [state.documents["DOC-005"]]:
        cs = chunk_document(d); store.add(cs, emb.embed([c.text for c in cs]))
    svc = dataclasses.replace(state.services, store=store, retriever=Retriever(store, emb))
    from app.schemas.models import AnalyzeRequest
    r = Pipeline(svc).run(AnalyzeRequest(query="Does the patient have type 2 diabetes with diabetic chronic kidney disease?", patient_id="P-1001"), "req_t")
    assert r.abstention_reason is not None and not r.suggested_findings and not r.candidate_codes
