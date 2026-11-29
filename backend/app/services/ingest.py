"""PDF upload workflow: validate -> extract -> de-duplicate -> chunk -> persist atomically -> publish to the live index.

Failure never leaves a partial record: the database write is one transaction, and the in-memory publish is undone
if it fails. Original bytes are kept only while a failed upload can still be retried, then deleted.
Nothing in this module logs document text, bytes, filenames or patient identifiers: only ids, sizes and error codes.
"""
from __future__ import annotations

import hashlib
import io
import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from pydantic import ValidationError

from ..core.errors import ClinSureError
from ..core.logging import log_event
from ..core.utils import new_id
from ..ingestion.chunker import chunk_document, chunk_sentences
from ..ingestion.pages import assign_chunk_pages
from ..schemas.models import SourceDocument

ALLOWED_DOC_TYPES = {"progress_note", "encounter_summary", "discharge_summary", "medication_note", "payer_policy", "coding_guideline"}
ACTIVE_CONTENT_MARKERS = (b"/JavaScript", b"/JS ", b"/JS<", b"/JS(", b"/EmbeddedFile", b"/Launch")
MIN_TEXT_CHARS = 40
MAX_FILENAME = 120


class UploadError(ClinSureError):
    """A user-facing upload failure. The message is safe to show and never contains document content."""

    def __init__(self, code: str, status_code: int, message: str, retryable: bool = False, doc_id: Optional[str] = None):
        super().__init__(message)
        self.code, self.status_code, self.safe_message, self.retryable = code, status_code, message, retryable
        self.doc_id = doc_id  # set for duplicates: the existing document this upload matches


def _err(code: str, status: int, message: str, retryable: bool = False) -> UploadError:
    return UploadError(code, status, message, retryable)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normalise_text(raw: str) -> str:
    """Deterministic cleanup of extracted text. Evidence offsets are taken from this normalised text."""
    text = raw.replace("\x00", "")
    text = "".join(ch for ch in text if ch == "\n" or ch == "\t" or ord(ch) >= 32)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n")]
    out, blank = [], 0
    for ln in lines:
        blank = blank + 1 if not ln else 0
        if blank <= 1:
            out.append(ln)
    return "\n".join(out).strip()


def validate_and_extract(data: bytes, settings) -> Tuple[str, int, List[int]]:
    """Return (text, page count, page start offsets) or raise UploadError with a safe, specific message.

    Each page is normalised on its own and the pages are joined with one newline, so every page's first character offset is
    known exactly. Those offsets are stored with the document; the joined text alone does not show where pages begin."""
    if not data:
        raise _err("EMPTY_FILE", 422, "The file is empty.")
    if data[:5] != b"%PDF-":
        raise _err("NOT_PDF", 422, "The file is not a PDF. Only PDF files are accepted.")
    if any(marker in data for marker in ACTIVE_CONTENT_MARKERS):
        raise _err("UNSUPPORTED_CONTENT", 422, "The PDF contains scripts or embedded files and was rejected.")
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as exc:  # dependency missing: a configuration problem, not a user error
        raise _err("PROCESSING_FAILED", 500, "PDF support is not installed on this server.", retryable=False) from exc
    started = time.monotonic()
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise _err("ENCRYPTED_PDF", 422, "Password-protected PDFs are not supported. Remove the password and upload again.")
        pages = len(reader.pages)
        if pages == 0:
            raise _err("CORRUPT_PDF", 422, "The PDF has no readable pages.")
        if pages > settings.upload_max_pages:
            raise _err("TOO_MANY_PAGES", 422, f"The PDF has {pages} pages; the limit is {settings.upload_max_pages}.")
        parts: List[str] = []
        for page in reader.pages:
            if time.monotonic() - started > settings.upload_timeout_s:
                raise _err("EXTRACTION_TIMEOUT", 504, "Text extraction took too long. Try a smaller file.", retryable=True)
            parts.append(normalise_text(page.extract_text() or ""))
    except UploadError:
        raise
    except PdfReadError as exc:
        raise _err("CORRUPT_PDF", 422, "The PDF could not be read. It may be damaged.") from exc
    except Exception as exc:  # any parser failure on hostile or malformed input is reported as a corrupt file
        raise _err("CORRUPT_PDF", 422, "The PDF could not be read. It may be damaged.") from exc
    page_starts: List[int] = []
    pieces: List[str] = []
    pos = 0
    for part in parts:
        page_starts.append(pos)
        pieces.append(part)
        pos += len(part) + 1
    text = "\n".join(pieces)
    if len(text) < MIN_TEXT_CHARS:
        raise _err("NO_TEXT_LAYER", 422, "No text could be extracted. Scanned PDFs need OCR, which this prototype does not run.")
    if len(text) > settings.upload_max_text_chars:
        raise _err("TEXT_TOO_LONG", 422, f"The extracted text is longer than the {settings.upload_max_text_chars}-character limit.")
    return text, pages, page_starts


def clean_filename(name: Optional[str]) -> str:
    base = os.path.basename((name or "upload.pdf").replace("\\", "/")).strip()
    base = re.sub(r"[^A-Za-z0-9._ -]", "_", base)[:MAX_FILENAME] or "upload.pdf"
    return base


def validate_metadata(meta: Dict[str, Any]) -> Dict[str, Any]:
    """Pre-validate the user-supplied metadata with the same rules the document schema enforces."""
    patient = (meta.get("patient_id") or "").strip() or None
    doc_type = (meta.get("doc_type") or "").strip()
    date = (meta.get("date") or "").strip()
    title = (meta.get("title") or "").strip()
    if doc_type not in ALLOWED_DOC_TYPES:
        raise _err("INVALID_METADATA", 400, "Choose a document type from the list.")
    if patient is not None and not re.fullmatch(r"P-\d{4}", patient):
        raise _err("INVALID_METADATA", 400, "Patient ID must look like P-1234, or be left empty for a policy document.")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        raise _err("INVALID_METADATA", 400, "Document date must be in YYYY-MM-DD format.")
    if not 3 <= len(title) <= 200:
        raise _err("INVALID_METADATA", 400, "Title must be between 3 and 200 characters.")
    return {"patient_id": patient, "doc_type": doc_type, "date": date, "title": title}


class UploadService:
    """Owns the upload lifecycle. One writer at a time: the lock serialises indexing so ids and publishes stay ordered."""

    def __init__(self, state):
        self.state = state
        self.settings = state.settings
        self.db = state.db
        self._lock = threading.RLock()
        self.dir: Path = self.settings.upload_dir
        self.dir.mkdir(parents=True, exist_ok=True)

    # ----------------------------------------------------------- public operations
    def create(self, filename: str, data: bytes, meta: Dict[str, Any]) -> Dict[str, Any]:
        clean = validate_metadata(meta)
        now = _now()
        rec = {"upload_id": new_id("upl"), "filename": clean_filename(filename), "byte_size": len(data), "sha256": sha256_hex(data),
               "status": "UPLOADED", "error_code": None, "error_message": None, "retryable": 0, "page_count": None,
               "doc_id": None, "metadata_json": _json(clean), "created_at": now, "updated_at": now}
        with self._lock:
            self.db.upload_put(rec)
            self._store_bytes(rec["upload_id"], data)
            log_event("upload_received", upload_id=rec["upload_id"], byte_size=rec["byte_size"])
            return self._process(rec, data, clean)

    def retry(self, upload_id: str) -> Dict[str, Any]:
        with self._lock:
            rec = self._raw(upload_id)  # raw row: processing needs the stored hash and metadata
            if rec["status"] != "FAILED" or not rec["retryable"]:
                raise _err("RETRY_UNAVAILABLE", 409, "This upload cannot be retried. Upload the file again.")
            path = self._path(upload_id)
            if not path.exists():
                raise _err("RETRY_UNAVAILABLE", 409, "The original file is no longer kept. Upload it again.")
            data = path.read_bytes()
            clean = validate_metadata(_loads(rec["metadata_json"]))
            log_event("upload_retry", upload_id=upload_id)
            return self._process(rec, data, clean)

    def delete(self, doc_id: str) -> bool:
        with self._lock:
            ok = self.db.delete_uploaded_document(doc_id, _now())
            if ok:
                self.state.store.remove_document(doc_id)
                self.state.documents.pop(doc_id, None)
                self.state.chunks_by_doc.pop(doc_id, None)
                self.state.upload_doc_ids.discard(doc_id)
                log_event("upload_document_deleted", doc_id=doc_id)
            return ok

    def get(self, upload_id: str) -> Dict[str, Any]:
        return self._get(upload_id)

    # ----------------------------------------------------------- internals
    def _process(self, rec: Dict[str, Any], data: bytes, clean: Dict[str, Any]) -> Dict[str, Any]:
        upload_id = rec["upload_id"]
        self._set(rec, status="PROCESSING", error_code=None, error_message=None, retryable=0)
        try:
            text, pages, page_starts = validate_and_extract(data, self.settings)
            rec["page_count"] = pages
            text_sha = sha256_hex(text.encode("utf-8"))
            dup = self.db.find_duplicate_document(rec["sha256"], text_sha)
            if dup:
                raise UploadError("DUPLICATE_DOCUMENT", 409, f"This document is already indexed as {dup}.", doc_id=dup)
            doc_id = f"DOC-{self.db.next_upload_doc_number():03d}"
            doc = SourceDocument(doc_id=doc_id, doc_type=clean["doc_type"], patient_id=clean["patient_id"], date=clean["date"],
                                 title=clean["title"], text=text, source_metadata={"source": "upload", "pages": str(pages)},
                                 page_starts=page_starts)
            chunks = (chunk_sentences(doc, self.settings.sentences_per_chunk) if self.settings.chunk_mode == "sentence"
                      else chunk_document(doc, self.settings.chunk_size, self.settings.chunk_overlap))
            assign_chunk_pages(page_starts, chunks)  # a chunk's pages come from its exact offsets; crossing a boundary records both
            if not chunks:
                raise _err("NO_TEXT_LAYER", 422, "The extracted text did not produce any chunks.")
            vectors = self.state.embedder.embed([c.text for c in chunks])
            now = _now()
            doc_row = {"doc_id": doc_id, "doc_type": doc.doc_type, "patient_id": doc.patient_id, "date": doc.date, "title": doc.title,
                       "text": text, "source_metadata": doc.source_metadata, "sha256": rec["sha256"], "text_sha256": text_sha, "created_at": now,
                       "page_starts": page_starts}
            chunk_rows = [{"chunk_id": c.chunk_id, "doc_id": doc_id, "chunk_json": c.model_dump_json()} for c in chunks]
            self.db.index_document(doc_row, chunk_rows, upload_id, now)  # one transaction: document, chunks, status
            try:
                self._publish(doc, chunks, vectors)
            except Exception:
                self.db.delete_uploaded_document(doc_id, _now())  # undo the persisted rows so nothing is half-indexed
                raise _err("STORAGE_FAILED", 500, "The document could not be added to the index. Try again.", retryable=True)
            self._set(rec, status="INDEXED", doc_id=doc_id, error_code=None, error_message=None, retryable=0)
            self._drop_bytes(upload_id)
            log_event("upload_indexed", upload_id=upload_id, doc_id=doc_id, chunks=len(chunks), pages=pages)
        except UploadError as e:
            self._fail(rec, e.code, e.safe_message, e.retryable)
            if e.doc_id:
                self._set(rec, doc_id=e.doc_id)  # a duplicate points at the document it matches
            log_event("upload_failed", upload_id=upload_id, error_code=e.code)
        except (ValidationError, ValueError):
            self._fail(rec, "INVALID_METADATA", "The document could not be stored because its metadata is invalid.", False)
            log_event("upload_failed", upload_id=upload_id, error_code="INVALID_METADATA")
        except Exception as exc:  # never echo the exception text: it can contain document content
            self._fail(rec, "PROCESSING_FAILED", "Processing failed unexpectedly. You can retry.", True)
            log_event("upload_failed", upload_id=upload_id, error_code="PROCESSING_FAILED", exception=type(exc).__name__)
        return self._get(upload_id)

    def _publish(self, doc: SourceDocument, chunks, vectors) -> None:
        s = self.state
        s.store.add(chunks, vectors)
        s.documents[doc.doc_id] = doc
        s.chunks_by_doc[doc.doc_id] = chunks
        s.upload_doc_ids.add(doc.doc_id)

    def _fail(self, rec, code: str, message: str, retryable: bool) -> None:
        self._set(rec, status="FAILED", error_code=code, error_message=message, retryable=1 if retryable else 0)
        if not retryable:
            self._drop_bytes(rec["upload_id"])

    def _set(self, rec: Dict[str, Any], **fields) -> None:
        rec.update(fields)
        rec["updated_at"] = _now()
        self.db.upload_put(rec)

    def _raw(self, upload_id: str) -> Dict[str, Any]:
        rec = self.db.upload_get(upload_id)
        if not rec:
            from ..core.errors import NotFoundError
            raise NotFoundError("Upload not found.")
        return rec

    def _get(self, upload_id: str) -> Dict[str, Any]:
        return public(self._raw(upload_id))

    def _path(self, upload_id: str) -> Path:
        if not re.fullmatch(r"upl_[A-Za-z0-9]+", upload_id):
            raise ValueError("bad upload id")
        return self.dir / f"{upload_id}.pdf"

    def _store_bytes(self, upload_id: str, data: bytes) -> None:
        p = self._path(upload_id)
        p.write_bytes(data)
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass

    def _drop_bytes(self, upload_id: str) -> None:
        try:
            self._path(upload_id).unlink(missing_ok=True)
        except (OSError, ValueError):
            pass


def public(rec: Dict[str, Any]) -> Dict[str, Any]:
    """The only fields the API returns: never the stored metadata JSON, bytes or any document text."""
    return {"upload_id": rec["upload_id"], "filename": rec["filename"], "byte_size": rec["byte_size"], "status": rec["status"],
            "error_code": rec["error_code"], "error_message": rec["error_message"], "retryable": bool(rec["retryable"]),
            "page_count": rec["page_count"], "doc_id": rec["doc_id"], "created_at": rec["created_at"], "updated_at": rec["updated_at"]}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(obj) -> str:
    import json
    return json.dumps(obj, sort_keys=True)


def _loads(s: str) -> Dict[str, Any]:
    import json
    return json.loads(s or "{}")
