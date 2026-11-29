"""P2B page provenance for uploaded PDFs.

Ground truth is built in: each generated PDF has known text on known pages, so the expected page of every quote is known
before the pipeline runs. Synthetic data only.
"""
from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.ingestion.chunker import chunk_document
from app.ingestion.pages import assign_chunk_pages, page_of, page_span
from app.main import create_app
from app.schemas.models import AnalyzeRequest, SourceDocument
from app.services.app_state import AppState
from app.storage.db import Database
from tests.conftest import make_settings
from tests.pdf_fixtures import make_pdf

PAGES = [
    "Synthetic cover page. Patient identifiers are fictional.",
    "Assessment: Heart failure, ongoing, on carvedilol.",
    "Assessment: Type 2 diabetes with diabetic chronic kidney disease, stable.",
]
PATIENT = "P-1031"


@pytest.fixture()
def world(tmp_path):
    state = AppState(make_settings(uploads_enabled=True, upload_dir=tmp_path / "u"), db=Database(tmp_path / "d.db"))
    with TestClient(create_app(state)) as c:
        yield c, state, tmp_path


def upload(c, pages, pid=PATIENT, date="2025-03-04"):
    r = c.post("/api/documents/upload", data={"patient_id": pid, "doc_type": "progress_note", "date": date,
                                              "title": "Synthetic multi-page note", "attested": "true"},
               files={"file": ("pages.pdf", make_pdf(pages), "application/pdf")})
    assert r.status_code == 201, r.text
    return r.json()["doc_id"]


def analyze(c, query, pid=PATIENT):
    r = c.post("/api/cases/analyze", json={"query": query, "patient_id": pid})
    assert r.status_code == 200, r.text
    return r.json()


def stored(state, doc_id):
    return state.documents[doc_id]


# ------------------------------------------------------------------ extraction records every page start
def test_each_page_start_is_recorded_and_slices_back_to_its_page(world):
    c, state, _ = world
    doc_id = upload(c, PAGES)
    doc = stored(state, doc_id)
    assert doc.page_starts is not None and len(doc.page_starts) == len(PAGES)
    assert doc.page_starts[0] == 0
    for i, text in enumerate(PAGES):
        start = doc.page_starts[i]
        end = doc.page_starts[i + 1] if i + 1 < len(PAGES) else len(doc.text)
        assert doc.text[start:end].strip() == text, i + 1


def test_evidence_page_matches_the_page_its_exact_offsets_fall_on(world):
    c, state, _ = world
    doc_id = upload(c, PAGES)
    case = analyze(c, "Is heart failure an active condition for this patient?")
    ev = [e for e in case["evidence"] if e["doc_id"] == doc_id and e["verified"]]
    assert ev, "the uploaded heart failure note must be cited"
    for e in ev:
        assert e["page"] == 2 and e["page_end"] == 2, e
        doc = stored(state, doc_id)
        assert doc.text[e["char_start"]:e["char_end"]] == e["quote"], "exact quote relationship"
        assert page_of(doc.page_starts, e["char_start"]) == e["page"]
        assert e["quote"] in PAGES[e["page"] - 1], "the quote is on the page the citation names"


def test_diabetes_evidence_is_on_page_three(world):
    c, state, _ = world
    doc_id = upload(c, PAGES)
    case = analyze(c, "Does the patient have type 2 diabetes with diabetic chronic kidney disease?")
    ev = [e for e in case["evidence"] if e["doc_id"] == doc_id and e["verified"]]
    assert ev and all(e["page"] == 3 for e in ev)


def test_chunks_carry_the_pages_of_their_exact_span(world):
    c, state, _ = world
    doc_id = upload(c, PAGES)
    doc = stored(state, doc_id)
    for ch in state.store.all_chunks(lambda x: x.doc_id == doc_id):
        assert ch.page_start == page_of(doc.page_starts, ch.char_start)
        assert ch.page_end == page_of(doc.page_starts, ch.char_end - 1)


# ------------------------------------------------------------------ no page is ever invented
def test_bundled_synthetic_documents_have_no_pages_and_their_evidence_has_none():
    st = AppState(Settings(), db=Database(":memory:"))
    case = st.pipeline.run(AnalyzeRequest(query="Is heart failure an active condition for this patient?", patient_id="P-1001"), "t")
    assert case.evidence and all(e.page is None and e.page_end is None for e in case.evidence)
    assert all(st.documents[d].page_starts is None for d in st.synthetic_doc_ids)


def test_a_document_without_recorded_pages_yields_no_page_numbers():
    text = "Assessment: Heart failure, ongoing."
    doc = SourceDocument(doc_id="DOC-901", doc_type="progress_note", patient_id="P-1001", date="2025-01-01", title="x", text=text)
    chunks = chunk_document(doc)
    assert chunks and all(c.page_start is None and c.page_end is None for c in chunks)
    assert page_span(None, 0, 10) == (None, None)


def test_offsets_before_the_first_page_or_negative_have_no_page():
    assert page_of([], 5) is None and page_of(None, 5) is None and page_of([0, 10], -1) is None


# ------------------------------------------------------------------ span helpers
def test_a_span_crossing_a_page_break_reports_both_pages():
    starts = [0, 40, 90]
    assert page_span(starts, 35, 45) == (1, 2)
    assert page_span(starts, 40, 50) == (2, 2)
    assert page_span(starts, 85, 95) == (2, 3)


def test_an_empty_page_keeps_its_number_and_never_absorbs_a_neighbour():
    starts = [0, 10, 10, 25]   # page 2 is empty
    assert page_of(starts, 9) == 1 and page_of(starts, 10) == 3 and page_of(starts, 30) == 4


def test_a_chunk_crossing_a_page_break_records_both_pages():
    text = "Assessment: Heart failure, ongoing.\n" + "Assessment: Hypertension, stable on current therapy.\n" * 3
    starts = [0, 36]
    doc = SourceDocument(doc_id="DOC-902", doc_type="progress_note", patient_id="P-1001", date="2025-01-01", title="x", text=text,
                         page_starts=starts)
    chunks = chunk_document(doc, chunk_size=450, overlap=0)
    assign_chunk_pages(starts, chunks)
    assert len(chunks) == 1 and (chunks[0].page_start, chunks[0].page_end) == (1, 2), "one chunk spanning the break"
    for c in chunks:
        assert c.page_start == page_of(starts, c.char_start) and c.page_end == page_of(starts, c.char_end - 1)


# ------------------------------------------------------------------ persistence, migration and restart
def test_pages_survive_a_restart(tmp_path):
    settings = make_settings(uploads_enabled=True, upload_dir=tmp_path / "u")
    st1 = AppState(settings, db=Database(tmp_path / "d.db"))
    with TestClient(create_app(st1)) as c:
        doc_id = upload(c, PAGES)
        before = analyze(c, "Is heart failure an active condition for this patient?")
    st2 = AppState(make_settings(uploads_enabled=True, upload_dir=tmp_path / "u"), db=Database(tmp_path / "d.db"))
    assert st2.documents[doc_id].page_starts == st1.documents[doc_id].page_starts
    with TestClient(create_app(st2)) as c:
        after = analyze(c, "Is heart failure an active condition for this patient?")
    pages_before = sorted((e["quote"], e["page"]) for e in before["evidence"] if e["doc_id"] == doc_id)
    pages_after = sorted((e["quote"], e["page"]) for e in after["evidence"] if e["doc_id"] == doc_id)
    assert pages_before == pages_after and pages_after


def test_an_existing_database_without_the_column_is_migrated_and_old_uploads_have_no_page(tmp_path):
    path = tmp_path / "old.db"
    con = sqlite3.connect(str(path))
    con.executescript("""
        CREATE TABLE documents(doc_id TEXT PRIMARY KEY, source TEXT NOT NULL, doc_type TEXT, patient_id TEXT,
            date TEXT, title TEXT, text TEXT NOT NULL, source_metadata_json TEXT, sha256 TEXT, text_sha256 TEXT, created_at TEXT);
        INSERT INTO documents VALUES('DOC-950','upload','progress_note','P-1031','2025-01-01','old','Assessment: Heart failure.','{}','a','b','c');
    """)
    con.commit(); con.close()
    db = Database(path)
    cols = {r["name"] for r in db._c.execute("PRAGMA table_info(documents)")}
    assert "page_starts" in cols
    rows = db.load_uploaded_documents()
    assert rows and rows[0]["doc"]["page_starts"] is None
    st = AppState(make_settings(uploads_enabled=True, upload_dir=tmp_path / "u"), db=db)
    assert st.documents["DOC-950"].page_starts is None


# ------------------------------------------------------------------ deleted sources
def test_deleted_upload_keeps_its_recorded_pages_in_the_audit_trail_but_is_not_retrievable(world):
    c, state, _ = world
    doc_id = upload(c, PAGES)
    case = analyze(c, "Is heart failure an active condition for this patient?")
    assert c.delete(f"/api/documents/{doc_id}").status_code == 200
    stored_case = c.get(f"/api/cases/{case['case_id']}").json()
    ev = [e for e in stored_case["evidence"] if e["doc_id"] == doc_id]
    assert ev and all(e["page"] == 2 and e["source_available"] is False for e in ev)
    assert not state.store.all_chunks(lambda x: x.doc_id == doc_id)
    fresh = analyze(c, "Is heart failure an active condition for this patient?")
    assert all(e["doc_id"] != doc_id for e in fresh["evidence"])


def test_other_documents_keep_their_pages_when_one_is_deleted(world):
    c, state, _ = world
    gone = upload(c, PAGES)
    kept = upload(c, ["Assessment: Hypertension, stable.", "Plan: continue current therapy."], date="2025-04-01")
    assert c.delete(f"/api/documents/{gone}").status_code == 200
    case = analyze(c, "Does the patient have hypertension?")
    ev = [e for e in case["evidence"] if e["doc_id"] == kept and e["verified"]]
    assert ev and all(e["page"] == 1 and e["source_available"] is True for e in ev)


# ------------------------------------------------------------------ every quote's relationships hold
def test_document_id_page_chunk_and_quote_agree_for_every_citation(world):
    c, state, _ = world
    doc_id = upload(c, PAGES)
    case = analyze(c, "Is heart failure an active condition for this patient?")
    doc = stored(state, doc_id)
    chunks = {ch.chunk_id: ch for ch in state.store.all_chunks(lambda x: x.doc_id == doc_id)}
    for e in case["evidence"]:
        if e["doc_id"] != doc_id or not e["verified"]:
            continue
        assert doc.text[e["char_start"]:e["char_end"]] == e["quote"]
        assert page_of(doc.page_starts, e["char_start"]) == e["page"] == page_of(doc.page_starts, e["char_end"] - 1) == e["page_end"]
        ch = chunks[e["chunk_id"]]
        assert ch.char_start <= e["char_start"] and e["char_end"] <= ch.char_end
        assert ch.page_start <= e["page"] <= ch.page_end
