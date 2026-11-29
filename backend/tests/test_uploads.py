"""PDF upload workflow: validation, duplicates, atomicity, persistence, deletion, evaluation isolation and log safety.
All PDFs are generated here from synthetic text. Nothing real is uploaded in tests."""
from __future__ import annotations

import io
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.app_state import AppState
from app.storage.db import Database
from tests.conftest import make_settings
from tests.pdf_fixtures import make_pdf

NOTE = ("Type 2 diabetes mellitus with diabetic chronic kidney disease, stable, HbA1c 7.4%. "
        "Continue current diabetes therapy and renal monitoring.")
META = {"patient_id": "P-1005", "doc_type": "progress_note", "date": "2025-11-02", "title": "Synthetic diabetes follow-up note"}


def _state(tmp_path, **kw):
    s = make_settings(uploads_enabled=True, upload_dir=tmp_path / "uploads", **kw)
    return AppState(s, db=Database(tmp_path / "c.db"))


@pytest.fixture()
def env(tmp_path):
    state = _state(tmp_path)
    with TestClient(create_app(state)) as c:
        yield c, state, tmp_path


def _upload(client, pdf: bytes, meta=None, name="synthetic-note.pdf", attested="true"):
    data = dict(META if meta is None else meta)
    data["attested"] = attested
    return client.post("/api/documents/upload", data=data, files={"file": (name, pdf, "application/pdf")})


def _ok_upload(client, pdf=None, meta=None):
    r = _upload(client, pdf or make_pdf([NOTE]), meta)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "INDEXED", body
    return body


# ----------------------------------------------------------------- gating and early rejection
def test_uploads_are_disabled_by_default(tmp_path):
    state = AppState(make_settings(upload_dir=tmp_path / "u"), db=Database(tmp_path / "d.db"))
    with TestClient(create_app(state)) as c:
        r = _upload(c, make_pdf([NOTE]))
        assert r.status_code == 403 and r.json()["error"]["code"] == "UPLOADS_DISABLED"
        assert c.get("/api/config").json()["uploads_enabled"] is False


def test_attestation_required_and_no_record_created(env):
    c, state, _ = env
    r = _upload(c, make_pdf([NOTE]), attested="false")
    assert r.status_code == 400 and r.json()["error"]["code"] == "ATTESTATION_REQUIRED"
    assert state.db.upload_list() == []


def test_oversized_file_is_rejected_before_parsing(tmp_path):
    state = _state(tmp_path, upload_max_bytes=2048)
    with TestClient(create_app(state)) as c:
        r = _upload(c, make_pdf([NOTE]) + b"%" * 4096)
        assert r.status_code == 413 and r.json()["error"]["code"] == "TOO_LARGE"
        assert state.db.upload_list() == []


@pytest.mark.parametrize("meta", [
    {"patient_id": "patient one", "doc_type": "progress_note", "date": "2025-11-02", "title": "Synthetic note"},
    {"patient_id": "P-1005", "doc_type": "free_text", "date": "2025-11-02", "title": "Synthetic note"},
    {"patient_id": "P-1005", "doc_type": "progress_note", "date": "02/11/2025", "title": "Synthetic note"},
    {"patient_id": "P-1005", "doc_type": "progress_note", "date": "2025-11-02", "title": "x"},
])
def test_invalid_metadata_is_rejected(env, meta):
    c, state, _ = env
    r = _upload(c, make_pdf([NOTE]), meta=meta)
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_METADATA"
    assert state.db.upload_list() == []


# ----------------------------------------------------------------- file validation (recorded as FAILED with a reason)
def _failed(client, data: bytes, code: str, retryable=False, **kw):
    r = _upload(client, data, **kw)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "FAILED" and body["error_code"] == code, body
    assert body["retryable"] is retryable
    assert body["error_message"]
    return body


def test_not_a_pdf(env):
    c, _, _ = env
    _failed(c, b"plain text, not a pdf at all", "NOT_PDF")


def test_empty_file(env):
    c, _, _ = env
    _failed(c, b"", "EMPTY_FILE")


def test_active_content_is_rejected(env):
    c, _, _ = env
    pdf = make_pdf([NOTE], extra=b"5 0 obj\n<< /S /JavaScript /JS (app.alert(1)) >>\nendobj\n")
    _failed(c, pdf, "UNSUPPORTED_CONTENT")


def test_scanned_or_empty_pdf_has_no_text_layer(env):
    c, _, _ = env
    _failed(c, make_pdf([""]), "NO_TEXT_LAYER")


def test_too_many_pages(tmp_path):
    state = _state(tmp_path, upload_max_pages=2)
    with TestClient(create_app(state)) as c:
        _failed(c, make_pdf([NOTE, NOTE, NOTE]), "TOO_MANY_PAGES")


def test_truncated_pdf_is_reported_as_unreadable(env):
    c, _, _ = env
    pdf = make_pdf([NOTE])
    r = _upload(c, pdf[: len(pdf) // 2])
    assert r.status_code == 201
    got = r.json()
    assert got["status"] == "FAILED" and got["error_code"] in {"CORRUPT_PDF", "NO_TEXT_LAYER"}


def test_error_messages_never_echo_document_text(env):
    c, _, _ = env
    secret = "SYNTHETIC-MARKER-7731"
    pdf = make_pdf([f"{secret} " * 3])  # no active content, has text
    r = _upload(c, pdf)
    body = r.json()
    assert secret not in json.dumps(body)


# ----------------------------------------------------------------- happy path and availability in the app
def test_upload_is_indexed_and_available_everywhere(env):
    c, state, _ = env
    body = _ok_upload(c)
    doc_id = body["doc_id"]
    assert doc_id.startswith("DOC-") and body["page_count"] == 1
    docs = {d["doc_id"]: d for d in c.get("/api/documents").json()}
    assert docs[doc_id]["source"] == "upload" and docs[doc_id]["chunk_count"] > 0
    assert docs["DOC-001"]["source"] == "synthetic"
    detail = c.get(f"/api/documents/{doc_id}").json()
    assert "diabetic chronic kidney disease" in detail["text"]
    assert any(p["patient_id"] == "P-1005" for p in c.get("/api/patients").json())
    case = c.post("/api/cases/analyze", json={"query": "Does the patient have type 2 diabetes with diabetic chronic kidney disease?",
                                              "patient_id": "P-1005"}).json()
    assert any(e["doc_id"] == doc_id and e["verified"] for e in case["evidence"]), "uploaded evidence should be cited"
    ledger = c.get("/api/ledger", params={"patient_id": "P-1005"}).json()
    assert any(e["doc_id"] == doc_id for row in ledger for e in row["evidence"])


def test_status_endpoint_and_list(env):
    c, _, _ = env
    body = _ok_upload(c)
    got = c.get(f"/api/uploads/{body['upload_id']}").json()
    assert got["status"] == "INDEXED" and got["doc_id"] == body["doc_id"]
    assert body["upload_id"] in [u["upload_id"] for u in c.get("/api/uploads").json()]
    assert c.get("/api/uploads/upl_doesnotexist").status_code == 404


def test_api_never_returns_stored_metadata_or_bytes(env):
    c, _, _ = env
    body = _ok_upload(c)
    text = json.dumps(c.get(f"/api/uploads/{body['upload_id']}").json())
    assert "metadata_json" not in text and "%PDF" not in text and "sha256" not in text


# ----------------------------------------------------------------- duplicates
def test_same_bytes_are_detected_as_duplicate(env):
    c, _, _ = env
    first = _ok_upload(c)
    r = _upload(c, make_pdf([NOTE]))
    assert r.status_code == 409 and r.json()["error"]["code"] == "DUPLICATE_DOCUMENT"
    assert first["doc_id"] in r.json()["error"]["message"]
    assert r.json()["upload"]["doc_id"] == first["doc_id"], "the duplicate record must point at the existing document"


def test_same_text_in_different_bytes_is_detected_as_duplicate(env):
    c, _, _ = env
    _ok_upload(c)
    variant = make_pdf([NOTE]).replace(b"%PDF-1.4", b"%PDF-1.5")  # different bytes, identical extracted text
    r = _upload(c, variant)
    assert r.status_code == 409 and r.json()["error"]["code"] == "DUPLICATE_DOCUMENT"


# ----------------------------------------------------------------- atomicity and retry
def test_publish_failure_leaves_no_partial_record_and_retry_succeeds(env, monkeypatch):
    c, state, tmp = env
    original_add = state.store.add
    calls = {"n": 0}

    def flaky_add(chunks, vectors):
        calls["n"] += 1
        raise RuntimeError("simulated index failure")

    monkeypatch.setattr(state.store, "add", flaky_add)
    r = _upload(c, make_pdf([NOTE]))
    body = r.json()
    assert body["status"] == "FAILED" and body["error_code"] == "STORAGE_FAILED" and body["retryable"] is True
    # nothing half-indexed: no document, no chunks in memory or in the database
    assert all(d["source"] != "upload" for d in c.get("/api/documents").json())
    conn = sqlite3.connect(tmp / "c.db")
    assert conn.execute("SELECT COUNT(*) FROM documents WHERE source='upload'").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM chunks WHERE doc_id LIKE 'DOC-1%'").fetchone()[0] == 0
    conn.close()
    assert (tmp / "uploads" / f"{body['upload_id']}.pdf").exists(), "bytes are kept while the upload is retryable"

    monkeypatch.setattr(state.store, "add", original_add)
    retried = c.post(f"/api/uploads/{body['upload_id']}/retry").json()
    assert retried["status"] == "INDEXED" and retried["doc_id"]
    assert not (tmp / "uploads" / f"{body['upload_id']}.pdf").exists(), "bytes are deleted once indexed"
    again = c.post(f"/api/uploads/{body['upload_id']}/retry")
    assert again.status_code == 409 and again.json()["error"]["code"] == "RETRY_UNAVAILABLE"


def test_non_retryable_failure_deletes_the_kept_bytes(env):
    c, _, tmp = env
    body = _upload(c, b"not a pdf").json()
    assert body["status"] == "FAILED" and body["retryable"] is False
    assert not (tmp / "uploads" / f"{body['upload_id']}.pdf").exists()
    r = c.post(f"/api/uploads/{body['upload_id']}/retry")
    assert r.status_code == 409 and r.json()["error"]["code"] == "RETRY_UNAVAILABLE"


def test_retry_after_missing_bytes_asks_for_reupload(env, monkeypatch):
    c, state, tmp = env
    monkeypatch.setattr(state.store, "add", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    body = _upload(c, make_pdf([NOTE])).json()
    (tmp / "uploads" / f"{body['upload_id']}.pdf").unlink()
    r = c.post(f"/api/uploads/{body['upload_id']}/retry")
    assert r.status_code == 409 and "upload it again" in r.json()["error"]["message"].lower()


# ----------------------------------------------------------------- persistence across restarts
def test_uploads_survive_a_restart(tmp_path):
    state = _state(tmp_path)
    with TestClient(create_app(state)) as c:
        doc_id = _ok_upload(c)["doc_id"]
    restarted = _state(tmp_path)  # same database and upload folder
    with TestClient(create_app(restarted)) as c:
        docs = {d["doc_id"]: d for d in c.get("/api/documents").json()}
        assert doc_id in docs and docs[doc_id]["source"] == "upload"
        assert any(ch.doc_id == doc_id for ch in restarted.store.all_chunks())


# ----------------------------------------------------------------- deletion
def test_delete_removes_document_chunks_and_index_entries(env):
    c, state, tmp = env
    doc_id = _ok_upload(c)["doc_id"]
    assert c.delete(f"/api/documents/{doc_id}").json() == {"deleted": doc_id}
    assert doc_id not in {d["doc_id"] for d in c.get("/api/documents").json()}
    assert not any(ch.doc_id == doc_id for ch in state.store.all_chunks())
    conn = sqlite3.connect(tmp / "c.db")
    assert conn.execute("SELECT COUNT(*) FROM chunks WHERE doc_id=?", (doc_id,)).fetchone()[0] == 0
    conn.close()


def test_synthetic_documents_cannot_be_deleted(env):
    c, _, _ = env
    r = c.delete("/api/documents/DOC-001")
    assert r.status_code == 403 and r.json()["error"]["code"] == "NOT_DELETABLE"


def test_production_refuses_uploads():
    from app.core.config import Settings
    s = make_settings(uploads_enabled=True, app_env="production", allowed_origins="https://example.org")
    with pytest.raises(Exception) as exc:
        s.validate()
    assert "UPLOADS_ENABLED must be false in production" in str(exc.value)


# ----------------------------------------------------------------- evaluation isolation
def test_uploads_do_not_change_evaluation_results(env):
    c, _, _ = env
    before = c.post("/api/evaluation/run", json={"prompt_version": "v2"}).json()
    _ok_upload(c)
    after = c.post("/api/evaluation/run", json={"prompt_version": "v2"}).json()
    timing = {"avg_latency_ms", "p95_latency_ms", "avg_retrieval_ms"}  # wall-clock values vary between runs by design
    keep = lambda r: {k: v for k, v in r["summary"].items() if k not in timing}
    assert keep(before) == keep(after)
    assert [x["passed"] for x in before["cases"]] == [x["passed"] for x in after["cases"]]


# ----------------------------------------------------------------- privacy in logs
def test_logs_contain_ids_and_codes_only(env, caplog):
    c, _, _ = env
    marker = "SYNTHETIC-LOG-MARKER-42"
    caplog.set_level("INFO")
    _upload(c, make_pdf([f"{marker} " + NOTE]), name="Patient Jane Example.pdf")
    _upload(c, b"not a pdf")
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert marker not in text and "Jane Example" not in text and "%PDF" not in text
