"""API smoke test, runnable against local or deployed backends. Writes an actual pass/fail report.

Usage: .venv/bin/python scripts/smoke_api.py http://127.0.0.1:8000 --origin http://localhost:5173 [--label local] [--rate-limit]
  --rate-limit  also exhaust the analyze rate limit (blocks analyze for ~1 minute from this IP; run last).
"""
import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.schemas.models import CaseResult  # noqa: E402

results = []


def check(name, fn):
    t = time.perf_counter()
    try:
        detail = fn() or "ok"
        ok = True
    except AssertionError as e:
        ok, detail = False, f"assertion failed: {e}"
    except Exception as e:  # network etc.
        ok, detail = False, f"{type(e).__name__}: {str(e)[:200]}"
    results.append({"check": name, "passed": ok, "detail": str(detail)[:300], "ms": round((time.perf_counter() - t) * 1000)})
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {detail}"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("api")
    ap.add_argument("--origin", default="http://localhost:5173")
    ap.add_argument("--label", default="local")
    ap.add_argument("--rate-limit", action="store_true")
    a = ap.parse_args()
    api = a.api.rstrip("/")
    c = httpx.Client(base_url=api, timeout=60, headers={"Origin": a.origin})
    analyze = lambda q, p=None, **kw: c.post("/api/cases/analyze", json={"query": q, "patient_id": p, **kw})
    cache = {}

    def health():
        r = c.get("/api/health"); assert r.status_code == 200 and r.json()["status"] == "ok", r.text
        rd = c.get("/api/ready").json(); assert rd["documents"] == 10 and rd["chunks"] > 0, rd
        return f"ready: {rd['documents']} docs, {rd['chunks']} chunks, embedder={rd['embedding_provider']}, mock={rd['llm_is_mock']}"

    def documents():
        docs = c.get("/api/documents").json(); assert len(docs) == 10
        d = c.get("/api/documents/DOC-010").json()
        assert all(d["text"][ch["char_start"]:ch["char_end"]] == ch["text"] for ch in d["chunks"])
        return f"{len(docs)} documents; DOC-010 chunks are exact slices"

    def semantic():
        cfg = c.get("/api/config").json()
        r = c.post("/api/retrieve", json={"query": "weak heart pump with breathlessness on exertion", "patient_id": "P-1001"}).json()
        above = {h["chunk"]["doc_id"] for h in r["hits"] if h["above_threshold"]}
        assert above & {"DOC-002", "DOC-003"}, (r["embedding_provider"], above)
        return f"synonym query hit {sorted(above)} with {r['embedding_provider']} (threshold {cfg['threshold']})"

    def supported():
        r = analyze("Does the patient have type 2 diabetes with diabetic chronic kidney disease? Suggest ICD-10 codes.", "P-1001")
        assert r.status_code == 200, r.text
        d = cache["supported"] = r.json()
        CaseResult.model_validate(d)
        assert d["review_state"] == "READY_FOR_REVIEW" and d["suggested_findings"][0]["coverage"] == "SUPPORTED"
        return f"case {d['case_id']} validated against CaseResult schema"

    def ledger_quotes():
        d = cache["supported"]
        for e in d["evidence"]:
            doc = c.get(f"/api/documents/{e['doc_id']}").json()
            assert e["verified"] and doc["text"][e["char_start"]:e["char_end"]] == e["quote"], e["evidence_id"]
        led = c.get("/api/ledger", params={"patient_id": "P-1001"}).json(); assert led
        return f"{len(d['evidence'])} quotes match source offsets; ledger rows={len(led)}"

    def contradiction():
        d = analyze("Is heart failure an active condition for this patient?", "P-1001").json()
        cache["conflict"] = d
        assert d["review_state"] == "CONFLICT_DETECTED" and d["contradiction_flags"][0]["category"] == "STATUS_CONFLICT"
        assert d["contradiction_flags"][0]["resolution"] == "NOT_RESOLVED_BY_SYSTEM"
        return "STATUS_CONFLICT flagged, not resolved"

    def abstention():
        d = analyze("What is the best pizza topping in Rome?").json()
        assert d["review_state"] == "ABSTAINED" and not d["suggested_findings"] and not d["confidence"]["schema_validity"]["llm_called"]
        return f"abstained with {d['abstention_reason']['code']}; LLM not called"

    def missing_evidence():
        d = analyze("Does the patient have pulmonary hypertension?", "P-1003").json()
        assert d["review_state"] == "ABSTAINED" and not d["candidate_codes"], d["abstention_reason"]
        return f"abstained with {d['abstention_reason']['code']}"

    def tools():
        d = cache["supported"]
        names = {t["tool_name"]: t["status"] for t in d["tool_results"]}
        assert names.get("icd10_lookup") == "OK" and names.get("policy_eligibility_check") == "OK", names
        assert all(k["status"] == "LOOKUP_RESULT_NOT_CLINICALLY_VALIDATED" for k in d["candidate_codes"])
        return f"tools OK; codes {[k['code'] for k in d['candidate_codes']]}"

    def review():
        d = cache["supported"]
        bad = c.post(f"/api/cases/{d['case_id']}/review", json={"decision": "APPROVE", "reviewer_id": "smoke", "approved_finding_ids": []})
        assert bad.status_code == 409 and bad.json()["error"]["code"] == "APPROVAL_BLOCKED"
        fid = d["suggested_findings"][0]["finding_id"]
        ok = c.post(f"/api/cases/{d['case_id']}/review", json={"decision": "APPROVE", "reviewer_id": "smoke", "note": "smoke test", "approved_finding_ids": [fid]})
        assert ok.status_code == 200 and ok.json()["review_state"] == "APPROVED_BY_REVIEWER"
        return "409 on empty approval; approval recorded"

    def errors():
        r = c.post("/api/cases/analyze", json={"query": "x"})
        assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR" and r.headers.get("x-request-id")
        assert c.get("/api/documents/DOC-999").status_code == 404
        return "422 + 404 structured with request ids"

    def faults():
        cfg = c.get("/api/config").json()
        if not cfg["fault_injection_enabled"]:
            return "fault injection disabled on this deployment (skipped)"
        out = []
        for f, status in [("malformed_json_persistent", "FAILED"), ("malformed_json_recovered", "COMPLETED"), ("llm_timeout", "FAILED"),
                          ("rate_limit_recovered", "COMPLETED"), ("tool_timeout", "DEGRADED"), ("retrieval_failure", "FAILED")]:
            d = analyze("Is COPD documented?", "P-1002", fault=f).json()
            assert d["processing_status"] == status, (f, d["processing_status"])
            if status == "FAILED":
                assert not d["suggested_findings"] and d["error"]
            out.append(f"{f}->{status}")
        return "; ".join(out)

    def isolation():
        seen = 0
        for q, p in [("Is heart failure an active condition for this patient?", "P-1002"), ("Is COPD documented?", "P-1001"),
                     ("Does the payer policy accept problem-list-only documentation for HCC capture?", None)]:
            d = analyze(q, p).json()
            for e in d["evidence"]:
                seen += 1
                assert e["patient_id"] in (None, p), (q, e["doc_id"], e["patient_id"])
            for h in (d.get("retrieval") or {}).get("hits", []):
                assert h["chunk"]["patient_id"] in (None, p), h["chunk"]["chunk_id"]
        return f"no cross-patient evidence or hits ({seen} evidence items checked)"

    def cors():
        good = c.options("/api/cases/analyze", headers={"Origin": a.origin, "Access-Control-Request-Method": "POST"})
        assert good.headers.get("access-control-allow-origin") == a.origin, dict(good.headers)
        bad = c.options("/api/cases/analyze", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
        assert "access-control-allow-origin" not in bad.headers
        return f"allowed {a.origin}; rejected https://evil.example"

    def no_secrets():
        blob = json.dumps(c.get("/api/config").json()) + c.get("/openapi.json").text
        assert not re.search(r"sk-ant-[A-Za-z0-9_-]{8,}|api[_-]?key\"?\s*:\s*\"[^\"]{8,}", blob, re.I)
        return "no key-like values in /api/config or OpenAPI"

    def rate_limit():
        codes = [analyze("What is the best pizza topping in Rome?").status_code for _ in range(40)]
        assert 429 in codes, codes
        r = analyze("What is the best pizza topping in Rome?")
        return f"429 after {codes.index(429)} requests; Retry-After={r.headers.get('retry-after')}"

    for name, fn in [("1 health + readiness", health), ("2 document explorer data", documents), ("3 semantic retrieval", semantic),
                     ("4 supported case + schema validation", supported), ("5 evidence ledger quotes match source", ledger_quotes),
                     ("6 contradiction detection", contradiction), ("7 abstention (irrelevant / empty retrieval)", abstention),
                     ("8 abstention (missing evidence)", missing_evidence), ("9 ICD-10 + policy tools", tools),
                     ("10 human review rules", review), ("11 error handling", errors),
                     ("12 failure modes (invalid JSON, timeout, 429 backoff, tool timeout, retrieval failure)", faults),
                     ("13 patient isolation", isolation), ("14 CORS policy", cors), ("15 no exposed secrets", no_secrets)]:
        check(name, fn)
    if a.rate_limit:
        check("16 rate limiting", rate_limit)
    passed = sum(r["passed"] for r in results)
    out = ROOT / "evaluations/results" / f"smoke_{a.label}.json"
    out.write_text(json.dumps({"api": api, "origin": a.origin, "ran_at": datetime.now(timezone.utc).isoformat(),
                               "passed": passed, "total": len(results), "checks": results}, indent=2))
    print(f"\n{passed}/{len(results)} checks passed -> {out}")
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
