"""Small in-process sliding-window rate limiter for the POST endpoints (one uvicorn worker by design).

Keys are the client IP. Behind a trusted proxy (TRUST_PROXY=true, e.g. Render) the first X-Forwarded-For entry is
used; otherwise the socket peer. For multiple instances, replace with a shared store (Redis) or the platform's limits.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Tuple


class SlidingWindowLimiter:
    def __init__(self, window_s: float = 60.0, clock=time.monotonic):
        self.window_s, self.clock = window_s, clock
        self._hits: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, client: str, bucket: str, limit: int) -> Tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        now = self.clock()
        with self._lock:
            q = self._hits[(client, bucket)]
            while q and now - q[0] >= self.window_s:
                q.popleft()
            if len(q) >= limit:
                return False, max(1, int(self.window_s - (now - q[0])) + 1)
            q.append(now)
            if len(self._hits) > 10000:  # bound memory under address churn
                for k in [k for k, v in self._hits.items() if not v][:5000]:
                    del self._hits[k]
            return True, 0
