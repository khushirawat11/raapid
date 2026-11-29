"""Upload validation: encrypted PDFs and the extracted-text limit are refused before anything is indexed. Synthetic data only."""
from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter

from app.main import create_app
from app.services.app_state import AppState
from app.services.ingest import UploadError, validate_and_extract
from app.storage.db import Database
from tests.conftest import make_settings
from tests.pdf_fixtures import make_pdf

META = {"patient_id": "P-1031", "doc_type": "progress_note", "date": "2025-03-04", "title": "Limit probe note", "attested": "true"}
SHORT = "Assessment: Heart failure, stable on carvedilol."
LONG = "Assessment: Heart failure, stable on carvedilol and lisinopril. " * 6  # well over the test limit below


def encrypted_pdf() -> bytes:
    writer = PdfWriter()
    for page in PdfReader(io.BytesIO(make_pdf([SHORT]))).pages:
        writer.add_page(page)
    writer.encrypt("synthetic-password")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.fixture()
def client(tmp_path):
    state = AppState(make_settings(uploads_enabled=True, upload_dir=tmp_path / "uploads", upload_max_text_chars=120),
                     db=Database(tmp_path / "c.db"))
    with TestClient(create_app(state)) as c:
        yield c, state


def upload(c, data: bytes):
    r = c.post("/api/documents/upload", data=META, files={"file": ("probe.pdf", data, "application/pdf")})
    assert r.status_code == 201, r.text
    return r.json()


def test_encrypted_pdf_is_refused_and_nothing_is_indexed(client):
    c, state = client
    before = {d["doc_id"] for d in c.get("/api/documents").json()}
    rec = upload(c, encrypted_pdf())
    assert rec["status"] == "FAILED" and rec["error_code"] == "ENCRYPTED_PDF"
    assert rec["doc_id"] is None
    assert {d["doc_id"] for d in c.get("/api/documents").json()} == before
    assert "password" in rec["error_message"].lower()  # the safe message tells the user what to do


def test_encrypted_pdf_is_rejected_by_the_extractor_directly():
    with pytest.raises(UploadError) as exc:
        validate_and_extract(encrypted_pdf(), make_settings(upload_max_text_chars=120))
    assert exc.value.code == "ENCRYPTED_PDF"


def test_text_over_the_limit_is_refused_and_nothing_is_indexed(client):
    c, state = client
    before = {d["doc_id"] for d in c.get("/api/documents").json()}
    rec = upload(c, make_pdf([LONG]))
    assert rec["status"] == "FAILED" and rec["error_code"] == "TEXT_TOO_LONG"
    assert rec["doc_id"] is None
    assert {d["doc_id"] for d in c.get("/api/documents").json()} == before


def test_text_under_the_limit_is_indexed(client):
    c, _ = client
    rec = upload(c, make_pdf([SHORT]))
    assert rec["status"] == "INDEXED", rec
    assert rec["doc_id"] is not None


def test_text_limit_is_enforced_by_the_extractor_at_the_configured_size():
    with pytest.raises(UploadError) as exc:
        validate_and_extract(make_pdf([LONG]), make_settings(upload_max_text_chars=120))
    assert exc.value.code == "TEXT_TOO_LONG"
    text, pages, _ = validate_and_extract(make_pdf([SHORT]), make_settings(upload_max_text_chars=120))
    assert pages == 1 and len(text) <= 120
