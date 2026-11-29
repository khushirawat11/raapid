"""Live provider behind the same interface. Requires `pip install anthropic` and ANTHROPIC_API_KEY.

NOT exercised by the offline test-suite (no key in CI); the mock provider is what tests and the demo use.

Notes
* No sampling parameters: current API versions reject `temperature`/`top_p`/`top_k`.
* SDK retries are disabled (`max_retries=0`): the bounded retry/backoff loop in agents/generation.py owns retries,
  so the two layers cannot multiply each other.
* Server-side refusal fallback is enabled (`fallbacks="default"`). A refusal that survives the fallback is surfaced
  as a non-retryable error, so the pipeline fails gracefully instead of parsing an empty reply.
* The system prompt is stable across requests, so it carries a cache breakpoint; the per-case context follows it.
"""
from __future__ import annotations

from typing import Dict, List

from ..core.errors import LLMError, LLMRateLimitError, LLMRefusalError, LLMTimeoutError  # noqa: F401 (re-export)
from .base import LLMResponse


class AnthropicProvider:
    name = "anthropic"
    is_mock = False

    def __init__(self, api_key: str, model: str, http_client=None):
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY is not set")
        import anthropic  # lazy: optional dependency
        self._anthropic = anthropic
        kw = {"http_client": http_client} if http_client is not None else {}  # injectable for offline tests
        self._client = anthropic.Anthropic(api_key=api_key, max_retries=0, **kw)
        self.model = model

    def complete(self, system: str, messages: List[Dict[str, str]], timeout_s: float) -> LLMResponse:
        a = self._anthropic
        try:
            r = self._client.with_options(timeout=timeout_s).beta.messages.create(
                model=self.model,
                max_tokens=16000,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=messages,
            )
        except a.APITimeoutError as e:
            raise LLMTimeoutError("LLM request timed out") from e
        except a.RateLimitError as e:
            raise LLMRateLimitError("LLM rate limit hit") from e
        except a.APIStatusError as e:
            if e.status_code >= 500:
                raise LLMTimeoutError("LLM provider unavailable") from e  # transient: bounded retry with backoff
            raise LLMError("LLM provider rejected the request") from e
        except a.APIConnectionError as e:
            raise LLMTimeoutError("LLM connection failed") from e
        if r.stop_reason == "refusal":
            raise LLMRefusalError("The model declined the request")
        text = "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
        u = r.usage
        prompt = u.input_tokens + (u.cache_read_input_tokens or 0) + (u.cache_creation_input_tokens or 0)
        return LLMResponse(text, prompt, u.output_tokens, False, model=getattr(r, "model", None))
