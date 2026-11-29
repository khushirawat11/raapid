"""Page provenance for uploaded PDFs.

Page starts are recorded when the PDF text is extracted: the page boundaries cannot be recovered from the joined text later.
Page numbers are 1-based, computed from character offsets into the stored text, and are never guessed. A document without
recorded page starts (every bundled synthetic document, and uploads stored before this change) has no page numbers at all.
"""
from __future__ import annotations

import bisect
from typing import List, Optional, Sequence, Tuple


def page_of(page_starts: Optional[Sequence[int]], offset: int) -> Optional[int]:
    """1-based page containing ``offset``, or None when the document has no recorded pages."""
    if not page_starts or offset < 0:
        return None
    idx = bisect.bisect_right(list(page_starts), offset)
    return idx if idx >= 1 else None


def page_span(page_starts: Optional[Sequence[int]], start: int, end: int) -> Tuple[Optional[int], Optional[int]]:
    """Pages of a span [start, end). A span crossing a page boundary returns its first and last page."""
    if not page_starts:
        return None, None
    last = end - 1 if end > start else start
    return page_of(page_starts, start), page_of(page_starts, last)


def assign_chunk_pages(page_starts: Optional[Sequence[int]], chunks) -> None:
    """Set page_start and page_end on each chunk from its exact span. Used by ingestion, so every chunk path agrees."""
    for c in chunks:
        c.page_start, c.page_end = page_span(page_starts, c.char_start, c.char_end)
