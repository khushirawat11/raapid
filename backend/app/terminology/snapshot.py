"""P2D: the immutable official ICD-10-CM snapshot, verified against its manifest before use.

The loader fails closed. A missing manifest, a changed code file (checksum mismatch) or a different code count raises
TerminologyUnavailable. The caller then reports the lookup as unavailable instead of quietly using other data.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict


class TerminologyUnavailable(RuntimeError):
    """The official snapshot or its rules cannot be used. The message says why."""


@dataclass(frozen=True)
class Snapshot:
    directory: str
    codes: Dict[str, str]          # code without dot (as in the official file) -> official description
    release: str
    sha256: str
    code_count: int
    effective_period: str
    manifest_sha256: str

    def has(self, code: str) -> bool:
        return code.replace(".", "") in self.codes

    def description(self, code: str) -> str:
        return self.codes[code.replace(".", "")]


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@lru_cache(maxsize=8)
def _load(directory: str) -> Snapshot:
    root = Path(directory)
    manifest_path = root / "manifest.json"
    if not manifest_path.exists():
        raise TerminologyUnavailable(f"official snapshot manifest not found at {manifest_path}")
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    entry = manifest["snapshot_file"]
    codes_path = root / entry["name"]
    if not codes_path.exists():
        raise TerminologyUnavailable(f"official code file {entry['name']} not found")
    raw = codes_path.read_bytes()
    actual = _sha256_bytes(raw)
    if actual != entry["sha256"]:
        raise TerminologyUnavailable("official code file checksum does not match its manifest; the snapshot is refused")
    codes: Dict[str, str] = {}
    for line in raw.decode("utf-8").splitlines():
        if not line.strip():
            continue
        code, desc = line[:7].strip(), line[8:].strip()
        if code and desc and code not in codes:
            codes[code] = desc
    if len(codes) != manifest["code_count"]:
        raise TerminologyUnavailable(f"code count {len(codes)} does not match the manifest ({manifest['code_count']})")
    return Snapshot(directory=str(root), codes=codes, release=manifest["release"], sha256=actual,
                    code_count=len(codes), effective_period=manifest["effective_period"],
                    manifest_sha256=_sha256_bytes(manifest_bytes))


def load_snapshot(directory: Path) -> Snapshot:
    """Load and verify the snapshot in ``directory``. Raises TerminologyUnavailable on any integrity failure."""
    try:
        return _load(str(Path(directory).resolve()))
    except TerminologyUnavailable:
        raise
    except (OSError, ValueError, KeyError) as exc:
        raise TerminologyUnavailable(f"official snapshot could not be read: {type(exc).__name__}") from exc
