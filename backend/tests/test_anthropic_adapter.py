"""Offline tests of the live Anthropic adapter: the real SDK is exercised, only the HTTP transport is mocked.
They prove the request shape and the error mapping; they do NOT prove model quality (no network, no key)."""
import json

import pytest
httpx = pytest.importorskip("httpx2")  # the installed anthropic SDK is built on httpx2
import pytest

anthropic = pytest.importorskip("anthropic")

from app.core.errors import LLMError, LLMRateLimitError, LLMTimeoutError  # noqa: E402
from app.llm.anthropic_provider import AnthropicProvider, LLMRefusalError  # noqa: E402

OK_BODY = {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
           "content": [{"type": "text", "text": "{\"findings\": [], \"abstain\": true}"}],
           "stop_reason": "end_turn", "stop_sequence": None,
           "usage": {"input_tokens": 1200, "output_tokens": 300, "cache_read_input_tokens": 800, "cache_creation_input_tokens": 0}}


def provider(handler):
    seen = []

    def wrapped(request: httpx.Request):
        seen.append(request)
        return handler(request)
    p = AnthropicProvider("test-key-not-real", "claude-opus-5-5", http_client=httpx.Client(transport=httpx.MockTransport(wrapped)))
    return p, seen


def test_request_shape_and_usage_mapping():
    p, seen = provider(lambda r: httpx.Response(200, json=OK_BODY))
    out = p.complete("SYSTEM PROMPT", [{"role": "user", "content": "CONTEXT_JSON:\n{}"}], timeout_s=5)
    body = json.loads(seen[0].content)
    assert body["model"] == "claude-opus-5-5" and body["max_tokens"] == 16000
    assert body["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in seen[0].headers["anthropic-beta"]
    assert not {"temperature", "top_p", "top_k"} & set(body)
    assert body["system"][0]["cache_control"] == {"type": "ephemeral"}
    h = seen[0].headers
    assert "test-key-not-real" in (h.get("x-api-key", "") + h.get("authorization", ""))  # SDK 2.x sends a bearer header
    assert out.prompt_tokens == 2000 and out.completion_tokens == 300 and not out.estimated and out.model == "claude-opus-5-5"


@pytest.mark.parametrize("status,exc", [(429, LLMRateLimitError), (500, LLMTimeoutError), (529, LLMTimeoutError), (400, LLMError)])
def test_http_errors_are_mapped(status, exc):
    p, _ = provider(lambda r: httpx.Response(status, json={"type": "error", "error": {"type": "x", "message": "m"}}))
    with pytest.raises(exc):
        p.complete("s", [{"role": "user", "content": "u"}], timeout_s=5)


def test_timeout_is_mapped():
    def boom(r):
        raise httpx.ReadTimeout("slow", request=r)
    p, _ = provider(boom)
    with pytest.raises(LLMTimeoutError):
        p.complete("s", [{"role": "user", "content": "u"}], timeout_s=1)


def test_refusal_is_a_non_retryable_failure():
    p, _ = provider(lambda r: httpx.Response(200, json={**OK_BODY, "stop_reason": "refusal", "content": []}))
    with pytest.raises(LLMRefusalError) as e:
        p.complete("s", [{"role": "user", "content": "u"}], timeout_s=5)
    assert not isinstance(e.value, (LLMTimeoutError, LLMRateLimitError))


def test_live_provider_output_goes_through_the_same_guardrails(state):
    """A live-provider reply that cites a fabricated quote is blocked exactly like a mock reply."""
    import dataclasses
    from app.agents.pipeline import Pipeline
    from app.schemas.models import AnalyzeRequest
    fake = {"findings": [{"concept": "copd", "label": "COPD", "claimed_assertion": "ACTIVE",
                          "evidence": [{"chunk_id": "DOC-005#c0", "quote": "Severe COPD on home oxygen."}],
                          "interpretation": "x", "rationale": "y", "suggested_code": "J44.9"}],
            "abstain": False, "abstention_reason": None, "missing_information": []}
    p, _ = provider(lambda r: httpx.Response(200, json={**OK_BODY, "content": [{"type": "text", "text": json.dumps(fake)}]}))
    r = Pipeline(dataclasses.replace(state.services, llm=p)).run(AnalyzeRequest(query="Is COPD documented?", patient_id="P-1002"), "req_live1")
    f = r.suggested_findings[0]
    assert f.coverage.value == "UNSUPPORTED" and not f.approvable and not r.candidate_codes
    md = r.processing_metadata
    assert not md.llm_is_mock and md.llm_served_model == "claude-opus-5-5" and md.token_usage.estimated_cost_usd > 0
