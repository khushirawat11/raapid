"""SQLite persistence for cases, reviewer decisions, audit events and evaluation reports.
Audit events store ids and enums only: never query text or clinical quotes."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..schemas.models import CaseResult, ReviewDecision


class Database:
    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._c = sqlite3.connect(str(path), check_same_thread=False)
        self._c.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._c.executescript("""
            CREATE TABLE IF NOT EXISTS cases(case_id TEXT PRIMARY KEY, created_at TEXT, review_state TEXT, result_json TEXT);
            CREATE TABLE IF NOT EXISTS decisions(decision_id TEXT PRIMARY KEY, case_id TEXT, decided_at TEXT, decision_json TEXT);
            CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, request_id TEXT, event TEXT, case_id TEXT, detail TEXT);
            CREATE TABLE IF NOT EXISTS evals(run_id TEXT PRIMARY KEY, prompt_version TEXT, ran_at TEXT, report_json TEXT);
            CREATE TABLE IF NOT EXISTS documents(doc_id TEXT PRIMARY KEY, source TEXT NOT NULL, doc_type TEXT, patient_id TEXT,
                date TEXT, title TEXT, text TEXT NOT NULL, source_metadata_json TEXT, sha256 TEXT, text_sha256 TEXT, created_at TEXT);
            CREATE TABLE IF NOT EXISTS chunks(chunk_id TEXT PRIMARY KEY, doc_id TEXT NOT NULL, chunk_json TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS uploads(upload_id TEXT PRIMARY KEY, filename TEXT, byte_size INTEGER, sha256 TEXT,
                status TEXT NOT NULL, error_code TEXT, error_message TEXT, retryable INTEGER NOT NULL DEFAULT 0,
                page_count INTEGER, doc_id TEXT, metadata_json TEXT, created_at TEXT, updated_at TEXT);
            CREATE INDEX IF NOT EXISTS idx_documents_sha ON documents(sha256);
            CREATE INDEX IF NOT EXISTS idx_documents_text_sha ON documents(text_sha256);
            CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id);
            """)
            # Additive migration: page starts for uploads (NULL for documents stored before this column existed).
            cols = {r["name"] for r in self._c.execute("PRAGMA table_info(documents)")}
            if "page_starts" not in cols:
                self._c.execute("ALTER TABLE documents ADD COLUMN page_starts TEXT")
                self._c.commit()

    def _x(self, sql, args=()):
        with self._lock:
            cur = self._c.execute(sql, args)
            self._c.commit()
            return cur.fetchall()

    def save_case(self, r: CaseResult) -> None:
        self._x("INSERT OR REPLACE INTO cases VALUES(?,?,?,?)", (r.case_id, r.processing_metadata.created_at.isoformat(), r.review_state.value, r.model_dump_json()))

    def get_case(self, case_id: str) -> Optional[CaseResult]:
        rows = self._x("SELECT result_json FROM cases WHERE case_id=?", (case_id,))
        if not rows:
            return None
        r = CaseResult.model_validate_json(rows[0][0])
        r.review_decisions = self.decisions(case_id)
        return r

    def list_cases(self, review_states: Optional[List[str]] = None, limit: int = 200) -> List[CaseResult]:
        # Filter in SQL before LIMIT: a LIMIT applied first would hide pending cases behind newer decided ones.
        if review_states:
            marks = ",".join("?" * len(review_states))
            rows = self._x(f"SELECT result_json FROM cases WHERE review_state IN ({marks}) ORDER BY created_at DESC LIMIT ?", (*review_states, limit))
        else:
            rows = self._x("SELECT result_json FROM cases ORDER BY created_at DESC LIMIT ?", (limit,))
        return [CaseResult.model_validate_json(x[0]) for x in rows]

    def add_decision(self, d: ReviewDecision) -> None:
        self._x("INSERT INTO decisions VALUES(?,?,?,?)", (d.decision_id, d.case_id, d.decided_at.isoformat(), d.model_dump_json()))

    def decisions(self, case_id: str) -> List[ReviewDecision]:
        return [ReviewDecision.model_validate_json(x[0]) for x in self._x("SELECT decision_json FROM decisions WHERE case_id=? ORDER BY decided_at", (case_id,))]

    def audit(self, request_id: str, event: str, case_id: Optional[str] = None, **detail: Any) -> None:
        self._x("INSERT INTO audit(ts,request_id,event,case_id,detail) VALUES(?,?,?,?,?)",
                (datetime.now(timezone.utc).isoformat(), request_id, event, case_id, json.dumps(detail)))

    def audit_rows(self) -> List[Dict[str, Any]]:
        return [dict(r) for r in self._x("SELECT * FROM audit ORDER BY id")]

    def save_eval(self, run_id: str, version: str, ran_at: str, report: Dict[str, Any]) -> None:
        self._x("INSERT OR REPLACE INTO evals VALUES(?,?,?,?)", (run_id, version, ran_at, json.dumps(report)))

    def latest_eval(self, version: str) -> Optional[Dict[str, Any]]:
        rows = self._x("SELECT report_json FROM evals WHERE prompt_version=? ORDER BY ran_at DESC LIMIT 1", (version,))
        return json.loads(rows[0][0]) if rows else None

    def latest_eval_any(self) -> Optional[Dict[str, Any]]:
        rows = self._x("SELECT report_json FROM evals ORDER BY ran_at DESC LIMIT 1")
        return json.loads(rows[0][0]) if rows else None

    # ------------------------------------------------------------------ uploaded documents
    def _tx(self, statements):
        """Run several statements atomically: all commit, or none do."""
        with self._lock:
            try:
                self._c.execute("BEGIN")
                for sql, args in statements:
                    self._c.execute(sql, args)
                self._c.commit()
            except Exception:
                self._c.rollback()
                raise

    def upload_get(self, upload_id: str) -> Optional[Dict[str, Any]]:
        rows = self._x("SELECT * FROM uploads WHERE upload_id=?", (upload_id,))
        return dict(rows[0]) if rows else None

    def upload_list(self, limit: int = 50) -> List[Dict[str, Any]]:
        return [dict(r) for r in self._x("SELECT * FROM uploads ORDER BY created_at DESC LIMIT ?", (limit,))]

    def upload_put(self, rec: Dict[str, Any]) -> None:
        cols = ["upload_id", "filename", "byte_size", "sha256", "status", "error_code", "error_message", "retryable",
                "page_count", "doc_id", "metadata_json", "created_at", "updated_at"]
        self._x(f"INSERT OR REPLACE INTO uploads({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                tuple(rec.get(c) for c in cols))

    def find_duplicate_document(self, sha256: str, text_sha256: str) -> Optional[str]:
        rows = self._x("SELECT doc_id FROM documents WHERE sha256=? OR text_sha256=? LIMIT 1", (sha256, text_sha256))
        return rows[0][0] if rows else None

    def next_upload_doc_number(self, floor: int = 100) -> int:
        # Includes ids of deleted uploads (kept in the uploads table): a reused id would make old citations point at a different document.
        rows = self._x("SELECT doc_id FROM documents WHERE source='upload' UNION SELECT doc_id FROM uploads WHERE doc_id IS NOT NULL")
        nums = [int(r[0][4:]) for r in rows if r[0][4:].isdigit()]
        return max([floor] + nums) + 1

    def index_document(self, doc_row: Dict[str, Any], chunk_rows: List[Dict[str, Any]], upload_id: str, updated_at: str) -> None:
        """Persist a document, its chunks and the upload's INDEXED status in one transaction."""
        stmts = [("INSERT INTO documents(doc_id,source,doc_type,patient_id,date,title,text,source_metadata_json,sha256,text_sha256,created_at,page_starts) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  (doc_row["doc_id"], "upload", doc_row["doc_type"], doc_row["patient_id"], doc_row["date"], doc_row["title"],
                   doc_row["text"], json.dumps(doc_row["source_metadata"]), doc_row["sha256"], doc_row["text_sha256"], doc_row["created_at"],
                   json.dumps(doc_row.get("page_starts")) if doc_row.get("page_starts") else None))]
        stmts += [("INSERT INTO chunks VALUES(?,?,?)", (c["chunk_id"], c["doc_id"], c["chunk_json"])) for c in chunk_rows]
        stmts.append(("UPDATE uploads SET status='INDEXED', doc_id=?, error_code=NULL, error_message=NULL, retryable=0, updated_at=? WHERE upload_id=?",
                      (doc_row["doc_id"], updated_at, upload_id)))
        self._tx(stmts)

    def delete_uploaded_document(self, doc_id: str, updated_at: str) -> bool:
        rows = self._x("SELECT source FROM documents WHERE doc_id=?", (doc_id,))
        if not rows or rows[0][0] != "upload":
            return False
        self._tx([("DELETE FROM chunks WHERE doc_id=?", (doc_id,)),
                  ("DELETE FROM documents WHERE doc_id=?", (doc_id,)),
                  ("UPDATE uploads SET status='DELETED', updated_at=? WHERE doc_id=?", (updated_at, doc_id))])
        return True

    def load_uploaded_documents(self) -> List[Dict[str, Any]]:
        docs = self._x("SELECT * FROM documents WHERE source='upload' ORDER BY doc_id")
        out = []
        for d in docs:
            chunks = self._x("SELECT chunk_json FROM chunks WHERE doc_id=? ORDER BY chunk_id", (d["doc_id"],))
            out.append({"doc": dict(d), "chunks": [c[0] for c in chunks]})
        return out

