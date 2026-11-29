"""Executes tools with a timeout, bounded retries and full input/output recording."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutTimeout
from typing import Any, Callable, Dict, Optional

from ..core.logging import log_event
from ..core.utils import new_id
from ..schemas.models import ToolResult, ToolStatus


class ToolRunner:
    def __init__(self, tools: Dict[str, Any], timeout_s: float, max_retries: int, fault: Optional[Callable[[str], None]] = None):
        self.tools, self.timeout_s, self.max_retries, self.fault = tools, timeout_s, max_retries, fault
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="tool")

    def execute(self, name: str, note: str, **kwargs) -> ToolResult:
        tool = self.tools[name]
        start, attempts, status, output, error = time.perf_counter(), 0, ToolStatus.ERROR, None, None
        for attempts in range(1, self.max_retries + 2):
            def call():
                if self.fault:
                    self.fault(name)  # may sleep (timeout) or raise (error)
                return tool.run(**kwargs)
            fut = self._pool.submit(call)
            try:
                output, status, error = fut.result(timeout=self.timeout_s), ToolStatus.OK, None
                break
            except FutTimeout:
                status, error = ToolStatus.TIMEOUT, f"tool exceeded {self.timeout_s}s timeout"
            except Exception as exc:  # deterministic failure: do not retry
                status, error = ToolStatus.ERROR, f"{type(exc).__name__}: {str(exc)[:160]}"
                break
        ms = (time.perf_counter() - start) * 1000
        log_event("tool_call", tool=name, status=status.value, attempts=attempts, duration_ms=round(ms, 1))
        return ToolResult(tool_call_id=new_id("tc"), tool_name=name, status=status, inputs=kwargs, output=output,
                          error=error, duration_ms=round(ms, 1), attempts=attempts, note=note)
