"""Regression: a browser on an allowed origin must be able to send DELETE (the UI deletes uploads).

The CORS preflight (OPTIONS) decides whether a browser sends a DELETE at all. Before this fix only GET and POST were
allowed, so the preflight returned 400 and the browser never sent the request. The API itself deleted correctly.
Synthetic data only.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.app_state import AppState
from app.storage.db import Database
from tests.conftest import make_settings
from tests.pdf_fixtures import make_pdf

ALLOWED = "https://clinsure-ai.vercel.app"
OTHER = "https://evil.example"
NOTE = ("Type 2 diabetes mellitus with diabetic chronic kidney disease, stable, HbA1c 7.4%. "
        "Continue current diabetes therapy and renal monitoring.")
META = {"patient_id": "P-1031", "doc_type": "progress_note", "date": "2025-03-04", "title": "Synthetic CORS test note"}


@pytest.fixture()
def client(tmp_path):
    settings = make_settings(uploads_enabled=True, upload_dir=tmp_path / "uploads", allowed_origins=ALLOWED)
    state = AppState(settings, db=Database(tmp_path / "c.db"))
    with TestClient(create_app(state)) as c:
        yield c


def _preflight(c, path, origin):
    return c.options(path, headers={"Origin": origin, "Access-Control-Request-Method": "DELETE"})


def test_preflight_for_delete_is_allowed_from_the_configured_origin(client):
    r = _preflight(client, "/api/documents/DOC-101", ALLOWED)
    assert r.status_code == 200, r.text
    assert r.headers.get("access-control-allow-origin") == ALLOWED
    methods = {m.strip() for m in r.headers.get("access-control-allow-methods", "").split(",")}
    assert {"DELETE", "GET", "POST"} <= methods


def test_preflight_for_delete_is_refused_for_an_unlisted_origin(client):
    r = _preflight(client, "/api/documents/DOC-101", OTHER)
    assert "access-control-allow-origin" not in r.headers


def test_cors_never_uses_a_wildcard_or_credentials(client):
    r = _preflight(client, "/api/documents/DOC-101", ALLOWED)
    assert r.headers.get("access-control-allow-origin") != "*"
    assert r.headers.get("access-control-allow-credentials") is None
    get = client.get("/api/health", headers={"Origin": ALLOWED})
    assert get.headers.get("access-control-allow-origin") == ALLOWED
    assert get.headers.get("access-control-allow-credentials") is None


def test_uploaded_document_is_deleted_by_a_request_from_the_allowed_origin(client):
    r = client.post("/api/documents/upload", data={**META, "attested": "true"},
                    files={"file": ("note.pdf", make_pdf([NOTE]), "application/pdf")}, headers={"Origin": ALLOWED})
    assert r.status_code == 201 and r.json()["status"] == "INDEXED", r.text
    doc_id = r.json()["doc_id"]
    d = client.delete(f"/api/documents/{doc_id}", headers={"Origin": ALLOWED})
    assert d.status_code == 200, d.text
    assert d.json() == {"deleted": doc_id}
    assert d.headers.get("access-control-allow-origin") == ALLOWED
    assert doc_id not in {x["doc_id"] for x in client.get("/api/documents").json()}


def test_synthetic_document_delete_is_refused_and_the_refusal_is_readable_by_the_browser(client):
    r = client.delete("/api/documents/DOC-001", headers={"Origin": ALLOWED})
    assert r.status_code == 403 and r.json()["error"]["code"] == "NOT_DELETABLE"
    assert r.headers.get("access-control-allow-origin") == ALLOWED
