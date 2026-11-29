from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Protocol


@dataclass
class LLMResponse:
    text: str
    prompt_tokens: int
    completion_tokens: int
    estimated: bool
    model: Optional[str] = None   # model that actually served the request (may differ after a refusal fallback)


class LLMProvider(Protocol):
    name: str
    model: str
    is_mock: bool

    def complete(self, system: str, messages: List[Dict[str, str]], timeout_s: float) -> LLMResponse: ...
