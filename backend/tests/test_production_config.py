import pytest

from app.core.errors import ConfigError
from tests.conftest import make_settings


def prod(**kw):
    # A production process reads APP_ENV before settings are built, so fault injection is off by default there.
    base = dict(app_env="production", allowed_origins="https://clinsure-ai.vercel.app", rate_limit_enabled=True, enable_fault_injection=False)
    base.update(kw)
    return make_settings(**base)


def test_valid_production_config_passes():
    prod().validate()


@pytest.mark.parametrize("kw,fragment", [
    (dict(allowed_origins="*"), "explicit https origins"),
    (dict(allowed_origins="http://clinsure.example"), "explicit https origins"),
    (dict(allowed_origins="", allowed_origin_regex=""), "requires ALLOWED_ORIGINS"),
    (dict(allowed_origin_regex="https://.*vercel.app"), "anchored"),
    (dict(llm_provider="anthropic", anthropic_api_key="x"), "refusing to expose a live LLM"),
    (dict(rate_limit_enabled=False), "RATE_LIMIT_ENABLED"),
    (dict(enable_fault_injection=True), "ENABLE_FAULT_INJECTION must be false in production"),
])
def test_unsafe_production_config_is_rejected(kw, fragment):
    with pytest.raises(ConfigError) as e:
        prod(**kw).validate()
    assert fragment in str(e.value)


@pytest.mark.parametrize("kw,fragment", [
    (dict(llm_provider="openai"), "LLM_PROVIDER"),
    (dict(llm_provider="anthropic", anthropic_api_key=""), "requires ANTHROPIC_API_KEY"),
    (dict(chunk_overlap=500, chunk_size=450), "CHUNK_OVERLAP"),
    (dict(similarity_threshold=1.5), "SIMILARITY_THRESHOLD"),
    (dict(embedding_provider="magic"), "EMBEDDING_PROVIDER"),
    (dict(llm_max_repair_attempts=50), "capped"),
])
def test_invalid_config_is_rejected_anywhere(kw, fragment):
    with pytest.raises(ConfigError) as e:
        make_settings(**kw).validate()
    assert fragment in str(e.value)


def test_config_error_never_echoes_secret():
    with pytest.raises(ConfigError) as e:
        prod(llm_provider="anthropic", anthropic_api_key="fake-key-for-test-SECRET-VALUE").validate()
    assert "SECRET-VALUE" not in str(e.value)


def test_app_refuses_to_start_with_invalid_config():
    from app.main import create_app
    from app.services.app_state import AppState
    from app.storage.db import Database
    s = make_settings()
    state = AppState(s, db=Database(":memory:"))
    state.settings.chunk_overlap = 9999
    with pytest.raises(ConfigError):
        create_app(state)


def _client(**kw):
    from fastapi.testclient import TestClient
    from app.main import create_app
    from app.services.app_state import AppState
    from app.storage.db import Database
    return TestClient(create_app(AppState(make_settings(**kw), db=Database(":memory:"))))


def test_rate_limit_returns_structured_429_with_cors_headers():
    with _client(rate_limit_enabled=True, rate_limit_analyze_per_min=2, allowed_origins="http://localhost:5173") as c:
        body = {"query": "What is the best pizza topping in Rome?"}
        h = {"Origin": "http://localhost:5173"}
        assert [c.post("/api/cases/analyze", json=body, headers=h).status_code for _ in range(2)] == [200, 200]
        r = c.post("/api/cases/analyze", json=body, headers=h)
        assert r.status_code == 429 and r.json()["error"]["code"] == "RATE_LIMITED" and int(r.headers["Retry-After"]) >= 1
        assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"
        assert c.get("/api/health").status_code == 200  # GETs are not limited


def test_cors_allows_only_configured_origin():
    with _client(allowed_origins="https://clinsure-ai.vercel.app") as c:
        ok = c.options("/api/cases/analyze", headers={"Origin": "https://clinsure-ai.vercel.app", "Access-Control-Request-Method": "POST"})
        assert ok.headers.get("access-control-allow-origin") == "https://clinsure-ai.vercel.app"
        bad = c.options("/api/cases/analyze", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
        assert "access-control-allow-origin" not in bad.headers
        assert c.get("/api/health", headers={"Origin": "https://evil.example"}).headers.get("access-control-allow-origin") is None


def test_ready_endpoint():
    with _client() as c:
        r = c.get("/api/ready").json()
        assert r["status"] == "ready" and r["documents"] == 10 and r["chunks"] > 0


def test_fault_injection_defaults_off_in_production_and_on_locally(monkeypatch):
    from app.core.config import Settings
    monkeypatch.delenv("ENABLE_FAULT_INJECTION", raising=False)
    monkeypatch.setenv("APP_ENV", "production")
    assert Settings().enable_fault_injection is False
    monkeypatch.setenv("APP_ENV", "local")
    assert Settings().enable_fault_injection is True  # local demonstration capability is retained


def test_render_blueprint_disables_fault_injection():
    import pathlib
    import yaml
    root = pathlib.Path(__file__).resolve().parents[2]
    svc = yaml.safe_load((root / "render.yaml").read_text())["services"][0]
    env = {e["key"]: e.get("value") for e in svc["envVars"]}
    assert str(env["ENABLE_FAULT_INJECTION"]).lower() == "false"
    assert env["APP_ENV"] == "production"
