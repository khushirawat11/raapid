"""Framework-level errors (unknown route, wrong method) use the same error envelope as every other API error,
including the request id, and the request id is echoed when a valid one is supplied. Synthetic data only."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.app_state import AppState
from app.storage.db import Database
from tests.conftest import make_settings


@pytest.fixture()
def client(tmp_path):
    state = AppState(make_settings(), db=Database(tmp_path / "c.db"))
    with TestClient(create_app(state)) as c:
        yield c


def test_unknown_route_returns_the_error_envelope_with_request_id(client):
    r = client.get("/api/no-such-endpoint")
    assert r.status_code == 404
    body = r.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["error"]["message"] == "No such endpoint."
    rid = body["error"]["request_id"]
    assert rid.startswith("req_") and r.headers["X-Request-ID"] == rid


def test_unknown_route_outside_api_prefix_uses_the_same_envelope(client):
    r = client.get("/definitely-not-a-page")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
    assert r.json()["error"]["request_id"] == r.headers["X-Request-ID"]


def test_wrong_method_returns_405_envelope_and_keeps_the_allow_header(client):
    r = client.post("/api/health")  # /api/health is GET only
    assert r.status_code == 405
    assert r.json()["error"]["code"] == "METHOD_NOT_ALLOWED"
    assert r.json()["error"]["request_id"] == r.headers["X-Request-ID"]
    assert "GET" in r.headers.get("allow", "")


def test_supplied_valid_request_id_is_echoed_in_the_error_body(client):
    r = client.get("/api/no-such-endpoint", headers={"X-Request-ID": "req_0123456789ab"})
    assert r.status_code == 404
    assert r.json()["error"]["request_id"] == "req_0123456789ab"
    assert r.headers["X-Request-ID"] == "req_0123456789ab"


def test_invalid_request_id_is_replaced_not_echoed(client):
    r = client.get("/api/no-such-endpoint", headers={"X-Request-ID": "bad id with spaces"})
    assert r.json()["error"]["request_id"] == r.headers["X-Request-ID"]
    assert r.headers["X-Request-ID"] != "bad id with spaces"


def test_app_title_is_mednexa(tmp_path):
    app = create_app(AppState(make_settings(), db=Database(tmp_path / "t.db")))
    assert app.title == "MedNexa API"
