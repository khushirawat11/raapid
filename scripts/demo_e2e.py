"""Live end-to-end run against the running API: one supported case, one conflict, one abstention.

Usage: (backend running on :8000)  .venv/bin/python scripts/demo_e2e.py
"""
import json
import sys

import httpx

API = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
CASES = [
    ("Does the patient have type 2 diabetes with diabetic chronic kidney disease? Suggest ICD-10 codes.", "P-1001"),
    ("Is heart failure an active condition for this patient?", "P-1001"),
    ("Does the patient have pulmonary hypertension?", "P-1003"),
    ("What is the best pizza topping in Rome?", None),
]
with httpx.Client(base_url=API, timeout=30) as c:
    for q, p in CASES:
        r = c.post("/api/cases/analyze", json={"query": q, "patient_id": p})
        d = r.json()
        print("=" * 100)
        print(f"Q: {q}  [{p or 'no patient'}]   request_id={r.headers.get('X-Request-ID')}")
        print(f"status={d['processing_status']}  review_state={d['review_state']}  mock_llm={d['processing_metadata']['llm_is_mock']}")
        if d["abstention_reason"]:
            print(f"ABSTAINED: {d['abstention_reason']['code']} - {d['abstention_reason']['message']}")
            print("missing:", d["missing_information"])
        ev = {e["evidence_id"]: e for e in d["evidence"]}
        for f in d["suggested_findings"]:
            print(f"FINDING {f['finding_id']}: {f['label']}  assertion={f['assertion']}  coverage={f['coverage']}  approvable={f['approvable']}")
            for eid in f["evidence_ids"]:
                e = ev[eid]
                print(f"   [{e['doc_id']} {e['chunk_id']} chars {e['char_start']}-{e['char_end']} verified={e['verified']}] \"{e['quote']}\"")
        for flag in d["contradiction_flags"]:
            print(f"CONFLICT {flag['category']}: {flag['summary']}")
        for t in d["tool_results"]:
            print(f"TOOL {t['tool_name']} {t['status']} {t['duration_ms']}ms inputs={json.dumps(t['inputs'])[:90]}")
        print("codes:", [(k["code"], k["status"]) for k in d["candidate_codes"]])
