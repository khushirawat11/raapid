from __future__ import annotations

import re
import uuid
from datetime import date


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def days_between(a: str, b: str) -> int:
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def estimate_tokens(text: str) -> int:
    """Rough heuristic (~4 characters per token). Used only when a provider reports no usage."""
    return max(1, len(text) // 4)


def estimate_cost(reference_dir, model: str, prompt_tokens: int, completion_tokens: int):
    """List-price estimate from data/reference/model_pricing.json. Ignores cache and batch discounts. None if unknown model."""
    import json
    prices = json.loads((reference_dir / "model_pricing.json").read_text())["models"].get(model)
    if not prices:
        return None
    return round(prompt_tokens / 1e6 * prices["input_per_mtok"] + completion_tokens / 1e6 * prices["output_per_mtok"], 6)
