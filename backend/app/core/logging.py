"""PHI-conscious structured logging.

Policy: log *events and counts*, never clinical text. ``log_event`` only emits values that are numbers,
booleans, or short identifier-like strings (request ids, doc ids, enum names). Any other string — a query,
a quote, a note — is replaced by ``<redacted len=N>``. This makes it structurally hard to leak free text.
"""
from __future__ import annotations

import contextvars
import json
import logging
import re
import sys
from typing import Any

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")
_SAFE_STR = re.compile(r"^[A-Za-z0-9_.:#/\-]{1,64}$")


def _safe(value: Any) -> Any:
    if isinstance(value, (bool, int, float)) or value is None:
        return value
    if isinstance(value, str):
        return value if _SAFE_STR.match(value) else f"<redacted len={len(value)}>"
    if isinstance(value, (list, tuple)):
        return [_safe(v) for v in value][:20]
    return f"<{type(value).__name__}>"


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "request_id": request_id_var.get(),
            "event": record.getMessage(),
        }
        payload.update(getattr(record, "fields", {}))
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger("clinsure")
    if root.handlers:
        root.setLevel(level)
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_JsonFormatter())
    root.addHandler(handler)
    root.setLevel(level)
    root.propagate = False


def log_event(event: str, level: int = logging.INFO, **fields: Any) -> None:
    logging.getLogger("clinsure").log(level, event, extra={"fields": {k: _safe(v) for k, v in fields.items()}})
