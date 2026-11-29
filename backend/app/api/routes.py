from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, File, Form, Query, Request, UploadFile
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ..core.errors import ApprovalBlockedError, ClinSureError, NotFoundError
from ..core.logging import request_id_var
from ..ingestion.chunker import chunk_document
from ..llm.faults import FAULTS
from ..schemas.models import (AnalyzeRequest, ChunkPreviewRequest, DocumentDetail, DocumentSummary, EvalRunRequest,
                              RetrieveRequest, ReviewRequest)
from ..services import queries
from ..services.review import apply_review
from ..services.ingest import UploadError, public as public_upload
from ..services import patient_view

router = APIRouter(prefix="/api")
QUEUE_STATES = ["READY_FOR_REVIEW", "NEEDS_MORE_EVIDENCE", "CONFLICT_DETECTED", "ABSTAINED"]


def st(request: Request):
    return request.app.state.clinsure


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/ready")
def ready(request: Request):
    """Readiness: the corpus is ingested and the index is built (Render health check uses /api/health)."""
    s = st(request)
    return {"status": "ready", "documents": len(s.documents), "chunks": len(s.store), "embedding_provider": s.embedder.name,
            "llm_provider": s.settings.llm_provider, "llm_is_mock": s.settings.llm_is_mock}


@router.get("/config")
def config(request: Request):
    s = st(request).settings
    versions = sorted(p.name for p in s.prompts_dir.iterdir() if p.is_dir())
    return {"llm_provider": s.llm_provider, "llm_model": st(request).services.llm.model, "llm_is_mock": s.llm_is_mock,
            "embedding_provider": st(request).embedder.name, "app_env": s.app_env, "rate_limit_enabled": s.rate_limit_enabled,
            "default_prompt_version": s.prompt_version, "prompt_versions": versions,
            "fault_injection_enabled": s.enable_fault_injection,
            "fault_options": [{"key": k, "label": k.replace("_", " "), "description": v} for k, v in FAULTS.items()] if s.enable_fault_injection else [],
            "chunk_size": s.chunk_size, "chunk_overlap": s.chunk_overlap, "top_k": s.top_k, "threshold": s.similarity_threshold,
            "max_llm_attempts": 1 + s.llm_max_repair_attempts, "tool_timeout_s": s.tool_timeout_s,
            "uploads_enabled": s.uploads_enabled, "upload_max_bytes": s.upload_max_bytes, "upload_max_pages": s.upload_max_pages}


@router.get("/patients")
def patients(request: Request):
    out = {}
    for d in st(request).documents.values():
        if d.patient_id:
            out.setdefault(d.patient_id, []).append(d.doc_id)
    return [{"patient_id": p, "doc_count": len(ids), "doc_ids": ids} for p, ids in sorted(out.items())]


def _summary(state, d) -> DocumentSummary:
    return DocumentSummary(doc_id=d.doc_id, doc_type=d.doc_type, patient_id=d.patient_id, date=d.date, title=d.title,
                           char_count=len(d.text), chunk_count=len(state.chunks_by_doc[d.doc_id]), source_metadata=d.source_metadata,
                           source="upload" if d.doc_id in state.upload_doc_ids else "synthetic")


@router.get("/documents")
def documents(request: Request):
    s = st(request)
    return [_summary(s, d) for d in s.documents.values()]


@router.get("/documents/{doc_id}")
def document(doc_id: str, request: Request):
    s = st(request)
    d = s.documents.get(doc_id)
    if not d:
        raise NotFoundError("Document not found.")
    return DocumentDetail(**_summary(s, d).model_dump(), text=d.text, chunks=s.chunks_by_doc[doc_id])


@router.post("/chunk-preview")
def chunk_preview(body: ChunkPreviewRequest, request: Request):
    d = st(request).documents.get(body.doc_id)
    if not d:
        raise NotFoundError("Document not found.")
    if body.overlap >= body.chunk_size:
        raise ClinSureError("overlap must be smaller than chunk_size")
    return {"doc_id": d.doc_id, "chunk_size": body.chunk_size, "overlap": body.overlap, "chunks": chunk_document(d, body.chunk_size, body.overlap)}


@router.post("/retrieve")
def retrieve(body: RetrieveRequest, request: Request):
    s = st(request)
    return s.services.retriever.retrieve(body.query, body.patient_id, body.top_k or s.settings.top_k,
                                         body.threshold if body.threshold is not None else s.settings.similarity_threshold)


def _annotate(s, c):
    """Every citation says whether its source document still exists. A deleted source stays in the audit trail, marked unavailable."""
    for e in c.evidence:
        e.source_available = e.doc_id in s.documents
    for r in c.reasoning:
        for st_ in r.contradicting_statements:
            st_.source_available = st_.doc_id in s.documents
    c.source_status, c.unavailable_source_doc_ids = queries.source_availability(c, s.documents)
    return c


@router.post("/cases/analyze")
def analyze(body: AnalyzeRequest, request: Request):
    s = st(request)
    if body.fault and body.fault not in FAULTS:
        raise ClinSureError("Unknown fault option.")
    if body.fault and not s.settings.enable_fault_injection:
        raise ClinSureError("Fault injection is disabled in this environment.")
    rid = request_id_var.get()
    result = s.pipeline.run(body, rid)
    s.db.save_case(result)
    s.db.audit(rid, "case_processed", result.case_id, review_state=result.review_state.value, status=result.processing_status.value)
    return _annotate(s, result)


@router.get("/cases")
def cases(request: Request, review_state: Optional[str] = None, limit: int = Query(100, ge=1, le=500)):
    s = st(request)
    return [queries.summarize(c, s.documents) for c in s.db.list_cases([review_state] if review_state else None, limit)]


@router.get("/cases/{case_id}")
def case(case_id: str, request: Request):
    s = st(request)
    c = s.db.get_case(case_id)
    if not c:
        raise NotFoundError("Case not found.")
    return _annotate(s, c)


@router.get("/concepts")
def concepts_registry():
    """Read-only view of the versioned concept registry (P2A). The UI displays it; it never edits terminology."""
    from ..knowledge.concepts import CONCEPTS, REGISTRY_ID, REGISTRY_VERSION
    return {"registry_id": REGISTRY_ID, "version": REGISTRY_VERSION, "count": len(CONCEPTS),
            "reviewed_count": sum(1 for c in CONCEPTS.values() if c.reviewed_by),
            "concepts": [{"key": c.key, "label": c.label, "kind": c.kind.value, "synonyms": c.synonyms,
                          "required_elements": list(c.required_elements), "subsumes": c.subsumes,
                          "exclusion_notes": c.exclusion_notes, "source_ref": c.source_ref, "reviewed_by": c.reviewed_by}
                         for c in CONCEPTS.values()]}


@router.get("/review-queue")
def review_queue(request: Request):
    s = st(request)
    return [queries.summarize(c, s.documents) for c in s.db.list_cases(QUEUE_STATES)]


@router.post("/cases/{case_id}/review")
def review(case_id: str, body: ReviewRequest, request: Request):
    s = st(request)
    c = s.db.get_case(case_id)
    if not c:
        raise NotFoundError("Case not found.")
    rid = request_id_var.get()
    if body.decision == "APPROVE":
        # Safety: a finding may only be approved while every citation it relies on is still in the index.
        cited = {e.evidence_id: e for e in c.evidence}
        gone = sorted({cited[i].doc_id for f in c.suggested_findings if f.finding_id in body.approved_finding_ids
                       for i in f.evidence_ids if i in cited and cited[i].doc_id not in s.documents})
        if gone:
            s.db.audit(rid, "review_blocked", case_id, decision=body.decision, reason="SOURCE_DELETED")
            raise ApprovalBlockedError(f"Approval is blocked: the source document(s) {', '.join(gone)} for this finding were deleted. Re-run the analysis.")
    try:
        decision = apply_review(c, body)
    except ClinSureError:
        s.db.audit(rid, "review_blocked", case_id, decision=body.decision)
        raise
    s.db.add_decision(decision)
    c.review_decisions = []
    s.db.save_case(c)
    s.db.audit(rid, "review_recorded", case_id, decision=body.decision, reviewer=body.reviewer_id)
    return _annotate(s, s.db.get_case(case_id))


@router.get("/ledger")
def ledger(request: Request, patient_id: Optional[str] = None, coverage: Optional[str] = None, conflicts_only: bool = False):
    s = st(request)
    rows = queries.ledger(s.db.list_cases(), patient_id, coverage, conflicts_only)
    for row in rows:  # a citation whose document was deleted stays in the audit trail but is marked as unavailable
        for e in row["evidence"]:
            e["source_available"] = e["doc_id"] in s.documents
    return rows


@router.get("/overview")
def overview(request: Request):
    s = st(request)
    return queries.overview(s, s.db.list_cases(limit=10000))


@router.post("/evaluation/run")
def eval_run(body: EvalRunRequest, request: Request):
    from ..evaluation.runner import run_suite
    s = st(request)
    if not (s.settings.prompts_dir / body.prompt_version).is_dir():
        raise ClinSureError("Unknown prompt version.")
    report = run_suite(s, body.prompt_version)
    s.db.save_eval(report["run_id"], body.prompt_version, report["ran_at"], report)
    return report


@router.get("/evaluation/latest")
def eval_latest(request: Request, prompt_version: str = "v2"):
    r = st(request).db.latest_eval(prompt_version)
    if not r:
        raise NotFoundError("No evaluation run stored for this prompt version.")
    return r


@router.get("/evaluation/retrieval-comparison")
def retrieval_comparison(request: Request):
    """Serves the artifact written by scripts/compare_retrieval.py (an actual run), never computed numbers."""
    import json
    path = st(request).settings.eval_dir / "results" / "retrieval_comparison.json"
    if not path.exists():
        raise NotFoundError("No retrieval comparison has been run yet (scripts/compare_retrieval.py).")
    return {"source": "evaluations/results/retrieval_comparison.json", "llm": "mock (deterministic simulation)",
            "active_embedder": st(request).embedder.name, "rows": json.loads(path.read_text())}


@router.get("/evaluation/compare")
def eval_compare(request: Request):
    db = st(request).db
    return {"v1": db.latest_eval("v1"), "v2": db.latest_eval("v2")}


# --------------------------------------------------------------------------- document upload (PDF)
def _uploads_gate(s) -> None:
    if not s.settings.uploads_enabled:
        raise UploadError("UPLOADS_DISABLED", 403, "Document upload is turned off on this server.")


@router.post("/documents/upload", status_code=201)
async def upload_document(request: Request, file: UploadFile = File(...), doc_type: str = Form(""), date: str = Form(""),
                          title: str = Form(""), patient_id: str = Form(""), attested: str = Form("")):
    """Upload one PDF. Processing runs before the response: the returned status is INDEXED or FAILED (with a safe reason).
    Early rejections (disabled, not attested, too large) create no record. A duplicate returns 409 with the existing document."""
    s = st(request)
    _uploads_gate(s)
    if attested.strip().lower() not in {"true", "1", "yes", "on"}:
        raise UploadError("ATTESTATION_REQUIRED", 400, "Confirm the document is synthetic or de-identified before uploading.")
    limit = s.settings.upload_max_bytes
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise UploadError("TOO_LARGE", 413, f"The file is larger than the {limit / (1024 * 1024):.1f} MB limit.")
    meta = {"doc_type": doc_type, "date": date, "title": title, "patient_id": patient_id}
    rec = await run_in_threadpool(s.uploads.create, file.filename or "", data, meta)
    if rec["error_code"] == "DUPLICATE_DOCUMENT":
        return JSONResponse(status_code=409, content={"error": {"code": "DUPLICATE_DOCUMENT", "message": rec["error_message"],
                                                              "request_id": request_id_var.get()}, "upload": rec})
    return rec


@router.get("/uploads")
def list_uploads(request: Request, limit: int = Query(50, ge=1, le=200)):
    return [public_upload(r) for r in st(request).db.upload_list(limit)]


@router.get("/uploads/{upload_id}")
def get_upload(upload_id: str, request: Request):
    return st(request).uploads.get(upload_id)


@router.post("/uploads/{upload_id}/retry")
async def retry_upload(upload_id: str, request: Request):
    s = st(request)
    _uploads_gate(s)
    return await run_in_threadpool(s.uploads.retry, upload_id)


@router.delete("/documents/{doc_id}")
def delete_uploaded_document(doc_id: str, request: Request):
    s = st(request)
    _uploads_gate(s)
    if doc_id in s.synthetic_doc_ids:
        raise UploadError("NOT_DELETABLE", 403, "Bundled synthetic documents cannot be deleted.")
    if not s.uploads.delete(doc_id):
        raise NotFoundError("Uploaded document not found.")
    return {"deleted": doc_id}


# --------------------------------------------------------------------------- patient record (read-only views)
def _patient_id_or_404(patient_id: str) -> str:
    import re
    if not re.fullmatch(r"P-\d{4}", patient_id):
        raise NotFoundError("No documents are recorded for this patient.")
    return patient_id


@router.get("/patients/{patient_id}/overview")
def patient_overview(patient_id: str, request: Request):
    """Patient summary, conditions grouped with their states, conflicts shown in full, and the reviewer handoff."""
    s = st(request)
    pid = _patient_id_or_404(patient_id)
    return {**patient_view.overview(s, pid), "condition_groups": patient_view.conditions(s, pid)}


@router.get("/patients/{patient_id}/timeline")
def patient_timeline(patient_id: str, request: Request):
    """Documents and verified evidence in date order, each with its document id and exact character span."""
    return patient_view.timeline(st(request), _patient_id_or_404(patient_id))

