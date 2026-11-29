"""Offline tests of the Gemini adapter. The real google-genai SDK runs; only the HTTP transport is mocked, so no
network call is made and no key is needed. These prove request shape, response parsing and error mapping - not
model quality."""
import json

import pytest

pytest.importorskip("google.genai")
httpx = pytest.importorskip("httpx")

from app.core.errors import LLMAuthError, LLMError, LLMRateLimitError, LLMRefusalError, LLMTimeoutError  # noqa: E402
from app.llm.gemini_provider import GeminiProvider  # noqa: E402
from app.llm.base import LLMResponse  # noqa: E402

FAKE_KEY = "fake-gemini-key-for-tests-0000"
DRAFT = {"findings": [], "abstain": True, "abstention_reason": "none", "missing_information": []}


def ok_body(text=json.dumps(DRAFT), **extra):
    body = {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP", "index": 0}],
            "usageMetadata": {"promptTokenCount": 1500, "candidatesTokenCount": 200, "thoughtsTokenCount": 300, "totalTokenCount": 2000},
            "modelVersion": "gemini-3.8-flash", "responseId": "r1"}
    body.update(extra)
    return body


def err_body(code, status, message, reason=None):
    e = {"code": code, "message": message, "status": status}
    if reason:
        e["details"] = [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": reason}]
    return {"error": e}


def provider(handler):
    seen = []

    def wrapped(req):
        seen.append(req)
        return handler(req)
    return GeminiProvider(FAKE_KEY, "gemini-3.8-flash", http_client=httpx.Client(transport=httpx.MockTransport(wrapped))), seen


def call(p):
    return p.complete("SYSTEM PROMPT v2", [{"role": "user", "content": "CONTEXT_JSON:\n{}"}], timeout_s=5)


def test_request_shape_key_handling_and_usage():
    p, seen = provider(lambda r: httpx.Response(200, json=ok_body()))
    out = call(p)
    req = seen[0]
    assert req.method == "POST" and req.url.path.endswith("/models/gemini-3.8-flash:generateContent")
    assert req.headers["x-goog-api-key"] == FAKE_KEY and FAKE_KEY not in str(req.url)  # key in header, never URL
    body = json.loads(req.content)
    assert body["systemInstruction"]["parts"][0]["text"] == "SYSTEM PROMPT v2"
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert "temperature" not in body["generationConfig"]
    assert body["contents"][0]["role"] == "user"
    assert json.loads(out.text) == DRAFT and not out.estimated
    assert out.prompt_tokens == 1500 and out.completion_tokens == 500  # thinking tokens count as output
    assert out.model == "gemini-3.8-flash"
    assert len(seen) == 1  # SDK retries disabled: our bounded loop owns retries


def test_repair_turn_maps_assistant_role_to_model():
    p, seen = provider(lambda r: httpx.Response(200, json=ok_body()))
    p.complete("s", [{"role": "user", "content": "u"}, {"role": "assistant", "content": "{bad"}, {"role": "user", "content": "fix"}], 5)
    assert [c["role"] for c in json.loads(seen[0].content)["contents"]] == ["user", "model", "user"]


@pytest.mark.parametrize("status,body,exc", [
    (429, err_body(429, "RESOURCE_EXHAUSTED", "Quota exceeded"), LLMRateLimitError),
    (400, err_body(400, "INVALID_ARGUMENT", "API key not valid. Please pass a valid API key.", "API_KEY_INVALID"), LLMAuthError),
    (403, err_body(403, "PERMISSION_DENIED", "Permission denied"), LLMAuthError),
    (404, err_body(404, "NOT_FOUND", "models/x is not found"), LLMError),
    (400, err_body(400, "INVALID_ARGUMENT", "Bad request"), LLMError),
    (500, err_body(500, "INTERNAL", "Internal"), LLMTimeoutError),
    (503, err_body(503, "UNAVAILABLE", "Overloaded"), LLMTimeoutError),
])
def test_http_errors_are_mapped_safely(status, body, exc):
    p, seen = provider(lambda r: httpx.Response(status, json=body))
    with pytest.raises(exc) as e:
        call(p)
    assert FAKE_KEY not in str(e.value) and e.value.__cause__ is None  # no SDK text or key leaks into our errors
    assert len(seen) == 1
    if status == 404 or (status == 400 and "API_KEY" not in json.dumps(body)):
        assert not isinstance(e.value, (LLMRateLimitError, LLMTimeoutError, LLMAuthError))


def test_timeout_and_connection_errors_are_transient():
    def slow(r):
        raise httpx.ReadTimeout("slow", request=r)

    def down(r):
        raise httpx.ConnectError("refused", request=r)
    for h in (slow, down):
        p, _ = provider(h)
        with pytest.raises(LLMTimeoutError):
            call(p)


def test_blocked_prompt_and_safety_finish_are_refusals():
    p, _ = provider(lambda r: httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}, "usageMetadata": {"promptTokenCount": 10}}))
    with pytest.raises(LLMRefusalError):
        call(p)
    body = ok_body()
    body["candidates"][0]["finishReason"] = "SAFETY"
    p, _ = provider(lambda r: httpx.Response(200, json=body))
    with pytest.raises(LLMRefusalError):
        call(p)


def test_thought_parts_are_excluded_and_empty_reply_goes_to_repair():
    body = ok_body()
    body["candidates"][0]["content"]["parts"] = [{"text": "internal reasoning", "thought": True}, {"text": json.dumps(DRAFT)}]
    p, _ = provider(lambda r: httpx.Response(200, json=body))
    assert json.loads(call(p).text) == DRAFT
    empty = ok_body()
    empty["candidates"][0]["content"]["parts"] = []
    p, _ = provider(lambda r: httpx.Response(200, json=empty))
    assert call(p).text == ""  # parse_draft rejects it -> bounded repair path


def _pipeline(state, handler):
    import dataclasses
    from app.agents.pipeline import Pipeline
    p, seen = provider(handler)
    return Pipeline(dataclasses.replace(state.services, llm=p), sleep=lambda _: None), seen


def test_gemini_output_goes_through_the_same_guardrails(state):
    from app.schemas.models import AnalyzeRequest
    fake = {"findings": [{"concept": "copd", "label": "COPD", "claimed_assertion": "ACTIVE",
                          "evidence": [{"chunk_id": "DOC-005#c0", "quote": "Severe COPD requiring home oxygen."}],
                          "interpretation": "x", "rationale": "y", "suggested_code": "J44.9"}],
            "abstain": False, "abstention_reason": None, "missing_information": []}
    pipe, _ = _pipeline(state, lambda r: httpx.Response(200, json=ok_body(json.dumps(fake))))
    r = pipe.run(AnalyzeRequest(query="Is COPD documented?", patient_id="P-1002"), "req_gem1")
    f = r.suggested_findings[0]
    assert f.coverage.value == "UNSUPPORTED" and not f.approvable and not r.candidate_codes
    md = r.processing_metadata
    assert md.llm_provider == "gemini" and not md.llm_is_mock and md.llm_served_model == "gemini-3.8-flash"
    assert md.token_usage.estimated_cost_usd is not None and md.token_usage.estimated_cost_usd > 0


def test_invalid_key_fails_gracefully_without_retry(state):
    from app.schemas.models import AnalyzeRequest
    pipe, seen = _pipeline(state, lambda r: httpx.Response(400, json=err_body(400, "INVALID_ARGUMENT", "API key not valid.", "API_KEY_INVALID")))
    r = pipe.run(AnalyzeRequest(query="Is COPD documented?", patient_id="P-1002"), "req_gem2")
    assert r.processing_status.value == "FAILED" and r.error.code == "LLM_AUTH_ERROR" and not r.suggested_findings
    assert len(seen) == 1 and FAKE_KEY not in r.model_dump_json()


def test_rate_limit_backs_off_then_fails_gracefully(state):
    from app.schemas.models import AnalyzeRequest
    pipe, seen = _pipeline(state, lambda r: httpx.Response(429, json=err_body(429, "RESOURCE_EXHAUSTED", "Quota exceeded")))
    r = pipe.run(AnalyzeRequest(query="Is COPD documented?", patient_id="P-1002"), "req_gem3")
    assert r.processing_status.value == "FAILED" and r.error.code == "LLM_RATE_LIMITED"
    assert len(seen) == 1 + state.settings.llm_max_transport_retries  # bounded: original + 3 retries


def test_config_requires_key_and_blocks_public_live_gemini():
    from app.core.errors import ConfigError
    from tests.conftest import make_settings
    with pytest.raises(ConfigError, match="GEMINI_API_KEY"):
        make_settings(llm_provider="gemini", gemini_api_key="").validate()
    with pytest.raises(ConfigError, match="refusing to expose a live LLM"):
        make_settings(llm_provider="gemini", gemini_api_key=FAKE_KEY, app_env="production",
                      allowed_origins="https://x.vercel.app", rate_limit_enabled=True, enable_fault_injection=False).validate()
    make_settings(llm_provider="gemini", gemini_api_key=FAKE_KEY).validate()  # local use is fine


# ---- rate-limit diagnostics (offline; mocked Google error bodies in the documented format) ----
import random as _random  # noqa: E402

from app.agents.generation import generate, retry_delay  # noqa: E402
from tests.conftest import make_settings  # noqa: E402


def quota_body(quota_id, retry_delay=None):
    details = [{"@type": "type.googleapis.com/google.rpc.QuotaFailure",
                "violations": [{"quotaMetric": "generativelanguage.googleapis.com/generate_content_free_tier_requests",
                                "quotaId": quota_id, "quotaDimensions": {"model": "gemini-3.8-flash"}, "quotaValue": "5"}]}]
    if retry_delay:
        details.append({"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry_delay})
    return {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "Quota exceeded.", "details": details}}


def test_429_captures_only_safe_quota_fields():
    p, _ = provider(lambda r: httpx.Response(429, json=quota_body("GenerateContentFreeTierRequestsPerMinutePerProjectPerModel", "42s")))
    with pytest.raises(LLMRateLimitError) as e:
        call(p)
    x = e.value
    assert x.retry_after_s == 42.0 and x.quota_kind == "per_minute"
    assert x.quota_id == "GenerateContentFreeTierRequestsPerMinutePerProjectPerModel" and x.model == "gemini-3.8-flash"
    assert "42" in str(x) and FAKE_KEY not in str(x) and "Quota exceeded" not in str(x)  # no raw provider message


def test_daily_quota_is_classified_and_not_retried(state):
    from app.schemas.models import AnalyzeRequest
    pipe, seen = _pipeline(state, lambda r: httpx.Response(429, json=quota_body("GenerateContentFreeTierRequestsPerDayPerProjectPerModel")))
    r = pipe.run(AnalyzeRequest(query="Is COPD documented?", patient_id="P-1002"), "req_day")
    assert len(seen) == 1 and r.processing_metadata.transport_retries == 0
    assert "daily" in r.error.message.lower() and "retry" in r.error.message.lower()


def test_retry_respects_google_retry_delay_with_jitter_only_upward():
    s = make_settings(rate_limit_max_wait_s=90)
    err = LLMRateLimitError("x", retry_after_s=42.0, quota_kind="per_minute")
    for seed in range(50):
        d = retry_delay(0, s, err, rng=_random.Random(seed))
        assert 42.0 <= d <= 42.0 * 1.2 + 1e-9


def test_long_retry_delay_fails_fast_instead_of_blocking():
    s = make_settings(rate_limit_max_wait_s=90)
    assert retry_delay(0, s, LLMRateLimitError("x", retry_after_s=600.0)) is None


def test_generation_sleeps_for_provider_delay_then_succeeds():
    s = make_settings(rate_limit_max_wait_s=90, llm_max_transport_retries=3)
    calls, sleeps = [], []

    class P:
        name, model, is_mock = "g", "m", False

        def complete(self, system, messages, timeout_s):
            calls.append(1)
            if len(calls) == 1:
                raise LLMRateLimitError("x", retry_after_s=20.0, quota_kind="per_minute")
            return LLMResponse(json.dumps(DRAFT), 1, 1, False)
    out = generate(P(), "s", "r: {errors}", {"x": 1}, s, sleep=sleeps.append)
    assert out.draft is not None and out.transport_retries == 1
    assert 20.0 <= sleeps[0] <= 24.0 and out.rate_limit["quota_kind"] == "per_minute"


def test_rate_limit_failure_message_is_not_a_schema_message(state):
    from app.schemas.models import AnalyzeRequest
    pipe, _ = _pipeline(state, lambda r: httpx.Response(429, json=quota_body("GenerateContentFreeTierRequestsPerMinutePerProjectPerModel")))
    r = pipe.run(AnalyzeRequest(query="Is COPD documented?", patient_id="P-1002"), "req_msg")
    assert r.error.code == "LLM_RATE_LIMITED" and r.error.retryable
    assert "rate limit" in r.error.message.lower() and "schema" not in r.error.message.lower()


def test_observed_daily_quota_id_is_classified_per_day():
    from app.llm.gemini_provider import classify_quota
    assert classify_quota("GenerateRequestsPerDayPerProjectPerModel-FreeTier") == "per_day"
    assert classify_quota("GenerateContentFreeTierRequestsPerMinutePerProjectPerModel") == "per_minute"
    assert classify_quota("") == "unknown"


def test_default_model_is_the_dashboard_confirmed_lite_model():
    from app.core.config import Settings
    import os
    os.environ.pop("GEMINI_MODEL", None)
    assert Settings().gemini_model == "gemini-3.5-flash-lite"
