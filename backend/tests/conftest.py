import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("LOG_LEVEL", "WARNING")

from app.core.config import Settings  # noqa: E402
from app.services.app_state import AppState  # noqa: E402
from app.storage.db import Database  # noqa: E402


def make_settings(**kw):
    s = Settings()
    s.llm_provider, s.backoff_base_s, s.tool_timeout_s = "mock", 0.001, 0.3
    # Unit/integration tests pin the deterministic lexical embedder (no model download, stable scores).
    # The neural path is covered separately in test_semantic_retrieval.py.
    s.embedding_provider, s.similarity_threshold = "hashing", 0.12
    s.rate_limit_enabled, s.app_env = False, "test"  # rate limiting has its own tests
    for k, v in kw.items():
        setattr(s, k, v)
    return s


@pytest.fixture(scope="session")
def state():
    return AppState(make_settings(), db=Database(":memory:"))


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient
    from app.main import create_app
    with TestClient(create_app(AppState(make_settings(), db=Database(":memory:")))) as c:
        yield c
