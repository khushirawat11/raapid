def analyze(client, q, p=None, **kw):
    r = client.post("/api/cases/analyze", json={"query": q, "patient_id": p, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_health_config_and_request_id(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.headers["X-Request-ID"].startswith("req_")
    assert client.get("/api/health", headers={"X-Request-ID": "trace-abc123"}).headers["X-Request-ID"] == "trace-abc123"
    cfg = client.get("/api/config").json()
    assert cfg["llm_is_mock"] and set(cfg["prompt_versions"]) >= {"v1", "v2"}


def test_documents_chunks_and_retrieve(client):
    docs = client.get("/api/documents").json()
    assert len(docs) == 10
    d = client.get("/api/documents/DOC-010").json()
    assert d["chunks"] and d["text"]
    prev = client.post("/api/chunk-preview", json={"doc_id": "DOC-010", "chunk_size": 200, "overlap": 50}).json()
    assert len(prev["chunks"]) > len(d["chunks"])
    r = client.post("/api/retrieve", json={"query": "COPD exacerbation", "patient_id": "P-1002"}).json()
    assert r["hits"][0]["score"] >= r["hits"][-1]["score"]


def test_validation_errors_are_safe_and_structured(client):
    r = client.post("/api/cases/analyze", json={"query": "SECRET-CLINICAL-TEXT " * 40})
    body = r.json()
    assert r.status_code == 422 and body["error"]["code"] == "VALIDATION_ERROR" and "SECRET-CLINICAL-TEXT" not in r.text
    assert client.get("/api/documents/DOC-999").status_code == 404
    assert client.post("/api/cases/analyze", json={"query": "x is ok?", "fault": "nope"}).status_code == 400


def test_review_workflow_rules(client):
    ok = analyze(client, "Does the patient have type 2 diabetes with diabetic chronic kidney disease?", "P-1001")
    fid = ok["suggested_findings"][0]["finding_id"]
    queue = [c["case_id"] for c in client.get("/api/review-queue").json()]
    assert ok["case_id"] in queue
    bad = client.post(f"/api/cases/{ok['case_id']}/review", json={"decision": "APPROVE", "reviewer_id": "rev1", "approved_finding_ids": []})
    assert bad.status_code == 409 and bad.json()["error"]["code"] == "APPROVAL_BLOCKED"
    good = client.post(f"/api/cases/{ok['case_id']}/review", json={"decision": "APPROVE", "reviewer_id": "rev1", "note": "evidence checked", "approved_finding_ids": [fid]})
    assert good.status_code == 200 and good.json()["review_state"] == "APPROVED_BY_REVIEWER" and good.json()["review_decisions"][0]["simulated"]
    again = client.post(f"/api/cases/{ok['case_id']}/review", json={"decision": "REJECT", "reviewer_id": "rev1", "note": "changed mind"})
    assert again.status_code == 409

    ab = analyze(client, "What is the best pizza topping in Rome?")
    r = client.post(f"/api/cases/{ab['case_id']}/review", json={"decision": "APPROVE", "reviewer_id": "rev1", "approved_finding_ids": ["F-01"]})
    assert r.status_code == 409

    cf = analyze(client, "Is heart failure an active condition for this patient?", "P-1001")
    fid = cf["suggested_findings"][0]["finding_id"]
    short = client.post(f"/api/cases/{cf['case_id']}/review", json={"decision": "APPROVE", "reviewer_id": "rev1", "note": "ok", "approved_finding_ids": [fid]})
    assert short.status_code == 409 and "conflicting" in short.json()["error"]["message"]
    rej = client.post(f"/api/cases/{cf['case_id']}/review", json={"decision": "REJECT", "reviewer_id": "rev1", "note": "needs chart pull"})
    assert rej.json()["review_state"] == "REJECTED_BY_REVIEWER"


def test_approved_case_leaves_queue_and_is_listed_as_decided(client):
    ok = analyze(client, "Does the patient have type 2 diabetes with diabetic chronic kidney disease?", "P-1001")
    fid = ok["suggested_findings"][0]["finding_id"]
    before = [c["case_id"] for c in client.get("/api/review-queue").json()]
    assert ok["case_id"] in before
    r = client.post(f"/api/cases/{ok['case_id']}/review", json={"decision": "APPROVE", "reviewer_id": "rev1", "note": "evidence checked", "approved_finding_ids": [fid]})
    assert r.status_code == 200
    after = [c["case_id"] for c in client.get("/api/review-queue").json()]
    assert ok["case_id"] not in after and len(after) == len(before) - 1
    decided = [c["case_id"] for c in client.get("/api/cases", params={"review_state": "APPROVED_BY_REVIEWER", "limit": 500}).json()]
    assert ok["case_id"] in decided
    refetched = client.get(f"/api/cases/{ok['case_id']}").json()
    assert refetched["review_state"] == "APPROVED_BY_REVIEWER" and len(refetched["review_decisions"]) == 1
    assert refetched["review_decisions"][0]["reviewer_id"] == "rev1"


def test_pending_queue_is_not_hidden_by_newer_decided_cases():
    """Regression: list_cases used to apply LIMIT before filtering, so >limit decided cases hid pending ones."""
    from datetime import datetime, timedelta, timezone
    from app.schemas.models import ReviewState
    from app.storage.db import Database
    from app.core.utils import new_id
    from app.services.app_state import AppState
    from tests.conftest import make_settings
    db = Database(":memory:")
    st = AppState(make_settings(), db=db)
    from fastapi.testclient import TestClient
    from app.main import create_app
    with TestClient(create_app(st)) as client:
        pending = analyze(client, "Does the patient have type 2 diabetes with diabetic chronic kidney disease?", "P-1001")
        base = db.get_case(pending["case_id"])
        assert base.review_state in (ReviewState.READY_FOR_REVIEW, ReviewState.NEEDS_MORE_EVIDENCE, ReviewState.CONFLICT_DETECTED)
        base.processing_metadata.created_at = datetime(2020, 1, 1, tzinfo=timezone.utc)  # oldest, so newer decided rows come first
        db.save_case(base)
        now = datetime.now(timezone.utc)
        for i in range(205):
            c = base.model_copy(deep=True)
            c.case_id = new_id("case")
            c.review_state = ReviewState.APPROVED_BY_REVIEWER
            c.processing_metadata.created_at = now + timedelta(seconds=i)
            db.save_case(c)
        pending_ids = [c.case_id for c in db.list_cases([base.review_state.value])]
        assert base.case_id in pending_ids
        assert len(db.list_cases(["APPROVED_BY_REVIEWER"], limit=500)) == 205


def test_overview_ledger_and_eval_endpoints(client):
    analyze(client, "Is heart failure an active condition for this patient?", "P-1001")
    ov = client.get("/api/overview").json()
    assert ov["cases_processed"] >= 1 and ov["contradictions_detected"] >= 1 and ov["mock_mode"]
    led = client.get("/api/ledger", params={"conflicts_only": True}).json()
    assert led and all(row["conflicts"] for row in led)
    assert client.get("/api/evaluation/latest", params={"prompt_version": "v2"}).status_code == 404
    rep = client.post("/api/evaluation/run", json={"prompt_version": "v2"}).json()
    assert rep["summary"]["cases_total"] >= 10
    assert client.get("/api/evaluation/compare").json()["v2"]["run_id"] == rep["run_id"]


def test_logs_and_audit_contain_no_clinical_text(client):
    import io
    import logging
    from app.core.logging import _JsonFormatter
    buf, log = io.StringIO(), logging.getLogger("clinsure")
    h = logging.StreamHandler(buf); h.setFormatter(_JsonFormatter())
    log.addHandler(h); old = log.level; log.setLevel(logging.INFO)
    try:
        analyze(client, "Is heart failure an active condition for this patient?", "P-1001")
    finally:
        log.removeHandler(h); log.setLevel(old)
    out = buf.getvalue()
    assert "pipeline_end" in out and "heart failure" not in out.lower() and "ejection" not in out.lower()
    rows = client.app.state.clinsure.db.audit_rows()
    assert rows and "heart failure" not in str(rows).lower()
