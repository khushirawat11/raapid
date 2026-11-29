"""Google Gemini provider (official Google Gen AI SDK, `google-genai`) behind the same LLMProvider interface.

Design notes
* The key is read from GEMINI_API_KEY by config and passed to the SDK, which sends it in the `x-goog-api-key` header
  (never in the URL). No message we raise ever contains it, and SDK exception text is never surfaced.
* SDK-level retries are disabled (`HttpRetryOptions(attempts=1)`); the bounded retry/backoff loop in
  agents/generation.py is the only retry layer, so the two cannot multiply.
* `response_mime_type="application/json"` asks for raw JSON, but the reply is still parsed and validated by the
  same strict Pydantic + grounding path as every other provider. Nothing Gemini-specific is trusted.
* Sampling parameters are left at the model defaults.
* Thinking tokens are counted as completion tokens (they are billed as output).

Error mapping: 429 -> LLMRateLimitError (bounded backoff); 401/403 or API_KEY_INVALID -> LLMAuthError (no retry);
404 -> LLMError (model not available for this key); 5xx, timeouts, connection errors -> LLMTimeoutError (transient);
blocked prompt or safety finish reason -> LLMRefusalError (no retry).
"""
from __future__ import annotations

from typing import Dict, List

from ..core.errors import LLMAuthError, LLMError, LLMRateLimitError, LLMRefusalError, LLMTimeoutError
from .base import LLMResponse

_REFUSAL_FINISH = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION"}


def _timeout_types():
    out = []
    for mod in ("httpx", "httpx2"):
        try:
            m = __import__(mod)
            out.append((m.TimeoutException, m.TransportError))
        except ImportError:
            pass
    return tuple(t for pair in out for t in pair[:1]), tuple(t for pair in out for t in pair[1:])


def classify_quota(quota_id: str) -> str:
    """Google quota ids end in PerMinute... or PerDay... ; per-minute limits (RPM and TPM) recover with time,
    per-day limits (RPD) do not, so retrying them is pointless."""
    q = (quota_id or "").lower()
    if "perday" in q:
        return "per_day"
    if "perminute" in q:
        return "per_minute"
    return "unknown"


def _parse_retry_delay(value) -> "float | None":
    if isinstance(value, str) and value.endswith("s"):
        try:
            return float(value[:-1])
        except ValueError:
            return None
    return None


def _rate_limit_from(e, model: str) -> LLMRateLimitError:
    """Extract ONLY the whitelisted quota fields from the provider's error body. Nothing else is copied."""
    retry_after, quota_id = None, None
    body = e.details if isinstance(e.details, dict) else {}
    for item in (body.get("error", {}).get("details") or []):
        kind = str(item.get("@type", ""))
        if kind.endswith("RetryInfo"):
            retry_after = _parse_retry_delay(item.get("retryDelay"))
        elif kind.endswith("QuotaFailure"):
            for v in item.get("violations") or []:
                quota_id = v.get("quotaId") or quota_id
    kind = classify_quota(quota_id)
    wait = f"{retry_after:.0f}s" if retry_after is not None else "not given"
    msg = f"Gemini rate limit ({kind.replace('_', ' ')} quota) reached for model {model}; Google asked to wait {wait}."
    return LLMRateLimitError(msg, retry_after_s=retry_after, quota_kind=kind, quota_id=quota_id, model=model)


class GeminiProvider:
    name = "gemini"
    is_mock = False

    def __init__(self, api_key: str, model: str, http_client=None):
        if not api_key:
            raise ValueError("GEMINI_API_KEY is not set")
        from google import genai  # lazy: optional dependency
        from google.genai import errors, types
        self._types, self._errors = types, errors
        opts = {"retry_options": types.HttpRetryOptions(attempts=1)}
        if http_client is not None:  # injectable for offline tests
            opts["httpx_client"] = http_client
        self._client = genai.Client(api_key=api_key, http_options=types.HttpOptions(**opts))
        self.model = model
        self._timeouts, self._transport = _timeout_types()

    def complete(self, system: str, messages: List[Dict[str, str]], timeout_s: float) -> LLMResponse:
        t, errors = self._types, self._errors
        contents = [t.Content(role="user" if m["role"] == "user" else "model", parts=[t.Part(text=m["content"])]) for m in messages]
        cfg = t.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            max_output_tokens=16384,
            http_options=t.HttpOptions(timeout=int(timeout_s * 1000), retry_options=t.HttpRetryOptions(attempts=1)),
        )
        try:
            r = self._client.models.generate_content(model=self.model, contents=contents, config=cfg)
        except errors.ClientError as e:
            detail = f"{getattr(e, 'status', '')} {getattr(e, 'details', '')}"
            if e.code == 429:
                raise _rate_limit_from(e, self.model) from None
            if e.code in (401, 403) or "API_KEY_INVALID" in detail:
                raise LLMAuthError("Gemini rejected the API key (missing, invalid or not permitted)") from None
            if e.code == 404:
                raise LLMError("Gemini model not found or not available for this key") from None
            raise LLMError("Gemini rejected the request") from None
        except errors.ServerError:
            raise LLMTimeoutError("Gemini service unavailable") from None  # transient: bounded backoff
        except errors.APIError:
            raise LLMError("Gemini API error") from None
        except self._timeouts:
            raise LLMTimeoutError("Gemini request timed out") from None
        except self._transport:
            raise LLMTimeoutError("Gemini connection failed") from None

        fb = getattr(r, "prompt_feedback", None)
        if fb is not None and getattr(fb, "block_reason", None):
            raise LLMRefusalError("Gemini blocked the request")
        cands = r.candidates or []
        finish = getattr(getattr(cands[0], "finish_reason", None), "name", None) if cands else None
        if finish in _REFUSAL_FINISH:
            raise LLMRefusalError("Gemini declined to answer")
        parts = (cands[0].content.parts or []) if cands and cands[0].content else []
        text = "".join(p.text for p in parts if getattr(p, "text", None) and not getattr(p, "thought", False))
        u = r.usage_metadata
        prompt = (u.prompt_token_count or 0) if u else 0
        completion = ((u.candidates_token_count or 0) + (u.thoughts_token_count or 0)) if u else 0
        return LLMResponse(text, prompt, completion, False, model=getattr(r, "model_version", None) or self.model)
