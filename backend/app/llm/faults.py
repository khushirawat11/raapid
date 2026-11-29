"""Fault injection for demonstrating and testing failure handling. Disabled unless ENABLE_FAULT_INJECTION=true."""
from __future__ import annotations

import json
import time
from typing import Dict, List, Optional

from ..core.errors import LLMRateLimitError, LLMTimeoutError, RetrievalError
from .base import LLMProvider, LLMResponse

FAULTS: Dict[str, str] = {
    "llm_timeout": "Every LLM call times out (bounded backoff, then graceful failure).",
    "rate_limit_recovered": "First two LLM calls return HTTP-429-style errors, third succeeds (exponential backoff).",
    "malformed_json_recovered": "First LLM reply is truncated JSON; the repair turn succeeds.",
    "malformed_json_persistent": "Every LLM reply is truncated JSON; repair budget is exhausted (graceful failure).",
    "schema_invalid_recovered": "First reply is valid JSON missing a required field; repair turn succeeds.",
    "tool_timeout": "The policy-eligibility tool hangs past its timeout (degraded result).",
    "tool_error": "The ICD-10 lookup tool raises an error (degraded result).",
    "retrieval_failure": "The embedding/retrieval backend raises (graceful failure).",
}


class FaultPlan:
    def __init__(self, name: Optional[str], tool_timeout_s: float = 2.0):
        if name and name not in FAULTS:
            raise ValueError(f"unknown fault {name!r}")
        self.name, self.tool_timeout_s, self._calls = name, tool_timeout_s, 0

    def wrap_llm(self, provider: LLMProvider) -> LLMProvider:
        return _FaultyLLM(provider, self) if self.name and self.name.split("_")[0] in {"llm", "rate", "malformed", "schema"} else provider

    def tool_hook(self, tool_name: str) -> None:
        if self.name == "tool_timeout" and tool_name == "policy_eligibility_check":
            time.sleep(self.tool_timeout_s + 0.3)
        if self.name == "tool_error" and tool_name == "icd10_lookup":
            raise RuntimeError("injected tool failure")

    def retrieval_hook(self) -> None:
        if self.name == "retrieval_failure":
            raise RetrievalError("injected retrieval failure")


class _FaultyLLM:
    def __init__(self, inner: LLMProvider, plan: FaultPlan):
        self.inner, self.plan = inner, plan
        self.name, self.model, self.is_mock = inner.name, inner.model, inner.is_mock

    def complete(self, system: str, messages: List[Dict[str, str]], timeout_s: float) -> LLMResponse:
        self.plan._calls += 1
        n, f = self.plan._calls, self.plan.name
        if f == "llm_timeout":
            raise LLMTimeoutError("injected LLM timeout")
        if f == "rate_limit_recovered" and n <= 2:
            raise LLMRateLimitError("injected rate limit")
        r = self.inner.complete(system, messages, timeout_s)
        if f == "malformed_json_persistent" or (f == "malformed_json_recovered" and n == 1):
            r.text = r.text[: len(r.text) // 2]
        if f == "schema_invalid_recovered" and n == 1:
            obj = json.loads(r.text.strip().strip("`").removeprefix("json").strip()) if not r.text.startswith("{") else json.loads(r.text)
            obj.pop("findings", None)
            r.text = json.dumps(obj)
        return r
