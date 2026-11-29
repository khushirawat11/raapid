"""Stages 6-7: structured response generation with a *bounded* transport-retry and repair loop.

Budgets (all configurable, all finite):
  * transport errors (timeout / rate limit): up to ``llm_max_transport_retries`` retries, exponential backoff
    ``min(base * 2**n, max)``;
  * parse/schema failures: up to ``llm_max_repair_attempts`` repair turns.
Fabricated citations are NOT retried: they are rejected by the grounding check (validation.py), because asking a
model to try again until it produces something convincing would be the wrong incentive.
"""
from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from pydantic import ValidationError

from ..core.config import Settings
from ..core.errors import LLMError, LLMRateLimitError, LLMTimeoutError
from ..core.logging import log_event
from ..llm.base import LLMProvider
from ..schemas.draft import LLMDraft


def load_prompt(prompts_dir: Path, version: str, name: str) -> str:
    path = prompts_dir / version / f"{name}.md"
    if not path.exists():
        raise FileNotFoundError(f"prompt {version}/{name} not found")
    return path.read_text(encoding="utf-8").strip()


def build_user_message(context: Dict[str, Any]) -> str:
    return ("Answer the question using only the context below.\n"
            "CONTEXT_JSON:\n" + json.dumps(context, indent=1))


def parse_draft(text: str) -> tuple[Optional[LLMDraft], List[str]]:
    """Strict parse: raw JSON only. Markdown fences or prose around the JSON count as a parse failure."""
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as e:
        return None, [f"Reply is not valid JSON ({e.msg} at position {e.pos}). Return the JSON object only."]
    try:
        return LLMDraft.model_validate(obj), []
    except ValidationError as e:
        return None, [f"{'.'.join(str(p) for p in err['loc']) or '<root>'}: {err['msg']}" for err in e.errors()][:8]


@dataclass
class GenerationOutcome:
    draft: Optional[LLMDraft] = None
    error_code: Optional[str] = None
    attempts: int = 0
    transport_retries: int = 0
    repair_attempts: int = 0
    first_attempt_valid: bool = False
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated: bool = False
    served_model: Optional[str] = None
    rate_limit: Optional[Dict[str, Any]] = None   # quota metadata from the last 429, if any
    raw_replies: List[str] = field(default_factory=list)   # every text the provider returned, in order
    events: List[str] = field(default_factory=list)


def retry_delay(attempt: int, s: Settings, err: Exception, rng: Optional[random.Random] = None) -> Optional[float]:
    """Bounded exponential backoff with jitter, floored by the provider's own retryDelay.

    base = min(backoff_base * 2**attempt, backoff_max). If the provider sent RetryInfo.retryDelay, wait at least that.
    Full jitter in [0.8, 1.2] x delay spreads concurrent clients apart. Returns None (do not retry) when the required
    wait exceeds rate_limit_max_wait_s, so a long quota window never blocks a request for minutes.
    """
    rng = rng or random
    retry_after = getattr(err, "retry_after_s", None)
    if retry_after is not None:
        if retry_after > s.rate_limit_max_wait_s:
            return None
        return round(retry_after * rng.uniform(1.0, 1.2), 3)   # never shorter than Google's retryDelay
    base = min(s.backoff_base_s * 2 ** attempt, s.backoff_max_s)
    return round(base * rng.uniform(0.8, 1.2), 3)


def generate(provider: LLMProvider, system: str, repair_template: str, context: Dict[str, Any], s: Settings,
             sleep: Callable[[float], None] = time.sleep) -> GenerationOutcome:
    out = GenerationOutcome()
    messages: List[Dict[str, str]] = [{"role": "user", "content": build_user_message(context)}]
    while True:
        try:
            resp = provider.complete(system, messages, s.llm_timeout_s)
        except (LLMTimeoutError, LLMRateLimitError) as e:
            if isinstance(e, LLMRateLimitError):
                out.rate_limit = {"quota_kind": e.quota_kind, "retry_after_s": e.retry_after_s, "quota_id": e.quota_id}
                if e.quota_kind == "per_day":
                    out.error_code = e.code
                    out.events.append(f"Daily quota exhausted ({e.quota_id}); retrying cannot help today. Not retried.")
                    return out
            if out.transport_retries >= s.llm_max_transport_retries:
                out.error_code = e.code
                out.events.append(f"{e.code} persisted after {out.transport_retries} retries; giving up")
                return out
            delay = retry_delay(out.transport_retries, s, e)
            if delay is None:
                out.error_code = e.code
                out.events.append(f"Provider asked to wait {e.retry_after_s:.0f}s, longer than the {s.rate_limit_max_wait_s:.0f}s cap; not retried.")
                return out
            out.transport_retries += 1
            out.events.append(f"{e.code}: retry {out.transport_retries}/{s.llm_max_transport_retries} after {delay:.1f}s (jittered)")
            log_event("llm_transport_retry", code=e.code, retry=out.transport_retries, delay_s=round(delay, 2),
                      quota_kind=getattr(e, "quota_kind", None))
            sleep(delay)
            continue
        except LLMError as e:
            out.error_code = e.code
            out.events.append(f"LLM provider error {e.code}")
            return out
        out.attempts += 1
        out.prompt_tokens += resp.prompt_tokens
        out.completion_tokens += resp.completion_tokens
        out.estimated = out.estimated or resp.estimated
        out.served_model = resp.model or out.served_model
        out.raw_replies.append(resp.text)
        draft, errors = parse_draft(resp.text)
        if draft is not None:
            out.draft, out.first_attempt_valid = draft, out.repair_attempts == 0 and out.attempts == 1
            if out.repair_attempts:
                out.events.append(f"Repaired after {out.repair_attempts} repair turn(s)")
            return out
        log_event("llm_schema_failure", attempt=out.attempts, n_errors=len(errors))
        if out.repair_attempts >= s.llm_max_repair_attempts:
            out.error_code = "SCHEMA_VALIDATION_FAILED"
            out.events.append(f"Output still invalid after {out.repair_attempts} repair attempts; giving up")
            return out
        out.repair_attempts += 1
        out.events.append(f"Invalid model output ({len(errors)} problem(s)); repair attempt {out.repair_attempts}/{s.llm_max_repair_attempts}")
        messages += [{"role": "assistant", "content": resp.text[:4000]},
                     {"role": "user", "content": repair_template.replace("{errors}", "\n".join(f"- {e}" for e in errors))}]
