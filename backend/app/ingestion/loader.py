"""Load synthetic documents (``.txt`` with a simple ``key: value`` front-matter block)."""
from __future__ import annotations

from pathlib import Path
from typing import List

from ..schemas.models import SourceDocument

_CORE = {"doc_id", "doc_type", "patient_id", "date", "title"}


def parse_document(raw: str) -> SourceDocument:
    if not raw.startswith("---"):
        raise ValueError("document is missing front matter")
    _, header, body = raw.split("---", 2)
    meta = {}
    for line in header.strip().splitlines():
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip()
    return SourceDocument(
        doc_id=meta["doc_id"],
        doc_type=meta["doc_type"],
        patient_id=meta.get("patient_id") or None,
        date=meta["date"],
        title=meta["title"],
        text=body.strip("\n"),
        source_metadata={k: v for k, v in meta.items() if k not in _CORE and v},
    )


def load_documents(directory: Path) -> List[SourceDocument]:
    docs = [parse_document(p.read_text(encoding="utf-8")) for p in sorted(directory.glob("*.txt"))]
    ids = [d.doc_id for d in docs]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate doc_id in corpus")
    return docs
