# MedNexa

**Evidence-first clinical decision support for risk adjustment.** MedNexa reads a patient's clinical documents, finds
the passages that answer a question, checks every quotation against the source text, flags missing coding detail, and
leaves the decision to a human reviewer.

> **Prototype with synthetic data only.** It does not approve, code or submit anything. A reviewer makes every decision.
> It is not deployed and has no sign-in.

## 1. Problem and objective

Clinical documentation and risk-adjustment teams need to know which conditions a patient's record actually supports,
with the exact wording from the source, and which coding details are missing. A language model that answers from memory
can invent evidence or add codes the record does not support. MedNexa's objective is narrower: answer one patient-level
question from the documents, show the evidence, and say clearly when the evidence is not enough.

## 2. Key features

- **Verified evidence.** Every quotation must match a retrieved passage word for word. Each evidence item records its
  document, page and character offsets.
- **Assertion and coverage labels.** Findings are marked active, mentioned, negated or uncertain, and as supported,
  partially supported or unsupported. Unsupported findings cannot be approved.
- **Abstention.** If no passage passes the similarity threshold, the system answers without calling the model. Other
  abstention reasons include missing evidence and evidence that negates the condition.
- **Coding lookup with limits.** ICD-10-CM FY2027 code data is used for five conditions under project subset rules. A
  code is suggested only when the required detail is documented; otherwise the missing detail is reported.
- **Contradiction and temporal checks.** Conflicting statements are flagged, and the findings carry a temporal status
  (current, changed over time, not current, uncertain, or no dated statement).
- **Human review.** Reviewers approve or reject findings. Approval never applies to a code. Conflicting findings need a
  note of at least 20 characters, and a rejection needs at least 5.
- **Schema-validated AI output.** Model replies must match a strict schema. Invalid replies get bounded repair attempts,
  then the case ends in a failed state with no partial output.
- **Stage trace and audit events.** Each analysis records its nine pipeline stages, tool calls and events.

## 3. System architecture and workflow

```mermaid
flowchart LR
    UI["React UI<br/>6 pages"] -->|"HTTP / JSON"| API["FastAPI service"]
    API --> ING["Ingestion<br/>validate, extract, chunk, embed"]
    ING --> STORE[("SQLite plus in-memory vector index")]
    API --> PIPE["Pipeline: 9 stages"]
    PIPE --> RET["Retrieve<br/>patient-scoped, top 6, threshold"]
    PIPE --> LLM["LLM provider<br/>mock by default"]
    PIPE --> TOOLS["Tools<br/>ICD-10 lookup, policy check"]
    PIPE --> VAL["Schema and quote verification"]
    VAL --> REV["Review state"]
    REV --> HUMAN["Human reviewer<br/>approve or reject"]
```

**Pipeline stages:** understand the question → retrieve evidence → extract candidate evidence → check contradictions →
run tools → generate a structured answer (provider) → validate schema and quotes → assess coverage and abstention →
set the review state. The model never sets the review state, approves findings or chooses codes.

**Review states:** `READY_FOR_REVIEW` means awaiting a person. It does not mean approved.

## 4. Technology stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12, FastAPI, Pydantic v2 (extra fields forbidden), SQLite, pypdf |
| Retrieval | Local sentence embeddings (`all-MiniLM-L6-v2` through ONNX Runtime, via fastembed); lexical and hybrid options |
| LLM | Mock provider (deterministic, default); Google Gemini adapter (`google-genai`); legacy Anthropic adapter |
| Frontend | React 18, TypeScript, Vite, hand-written CSS |
| Testing | pytest, Vitest, TypeScript type check, Playwright browser smoke test |
| Deployment files | `render.yaml` (backend), `frontend/vercel.json` (frontend). Not deployed |

## 5. Repository structure

```
backend/
  app/
    main.py              FastAPI application, middleware, error envelope
    api/routes.py        HTTP endpoints under /api
    agents/              pipeline stages (understand, retrieve, extract, contradictions, generation, validation, assessment, review)
    llm/                 provider interface and mock, Gemini and Anthropic adapters
    retrieval/           embeddings and vector index
    ingestion/           PDF validation, extraction, chunking
    terminology/         ICD-10-CM snapshot, subset rules and specificity checks
    tools/               icd10_lookup and policy_eligibility_check
    services/            review rules, queries, ledger
    storage/             SQLite schema and access
    core/                configuration, logging, rate limits, errors
  tests/                 pytest suite (370 tests)
frontend/
  src/pages/             Overview, Document Explorer, Case Analysis, Evidence Ledger, Evaluation Center, Human Review
  src/components/        case view, evidence, gap and reasoning panels
  src/lib/               display helpers and their tests
  src/services/          typed API client
  scripts/smoke_ui.mjs   browser smoke test (Playwright)
data/
  synthetic_documents/   10 synthetic clinical documents (text)
  terminology/icd10cm/   official FY2027 code snapshot, manifest and subset rules
  reference/             thresholds, policy rules, concept and pricing reference files
  knowledge/             concept registry (v1)
prompts/                 prompt versions v1, v2 (default) and v3 (candidate, not validated)
evaluations/             labelled test cases, frozen expectations and saved results
scripts/                 setup, evaluation, benchmark and smoke-test scripts
docs/                    architecture, API contract, evaluation, limitations, deployment notes
```

## 6. Installation and setup

Requirements: Python 3.12, Node.js 20 or later, and macOS or Linux.

```bash
git clone https://github.com/khushirawat11/clinsure-ai.git
cd clinsure-ai

# Backend: virtual environment and dependencies (development install, no PyTorch)
python3.12 -m venv .venv
.venv/bin/pip install -r backend/requirements-dev.txt

# Configuration: copy the template. The default uses the mock model and needs no API key.
cp .env.example .env

# Frontend dependencies
(cd frontend && npm install)

# One-time: download the local embedding model (about 90 MB)
(cd backend && ../.venv/bin/python -m app.warmup)
```

## 7. Environment variables

`.env.example` lists every setting with a safe default. Copy it to `.env` (git-ignored). **Never commit `.env`, and never
put a real key in `.env.example`.** The keys below are the ones most people change.

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `local` | `local`, `staging` or `production`. Production enables strict startup checks |
| `LLM_PROVIDER` | `mock` | `mock`, `gemini` or `anthropic`. Public deployments must use `mock` |
| `GEMINI_API_KEY` | empty | Backend only. Set it only in your local `.env` if you use Gemini. Empty means mock mode |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini model name |
| `PROMPT_VERSION` | `v2` | Prompt version (`v1`, `v2`, `v3`) |
| `EMBEDDING_PROVIDER` | `fastembed` | Local embeddings (`fastembed`, `hybrid`, `hashing`) |
| `TOP_K` | `6` | Number of passages retrieved per question |
| `ALLOWED_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Allowed browser origins (explicit `https` origins in production) |
| `UPLOADS_ENABLED` | `false` | Enables local PDF upload. Refused in production |
| `ENABLE_FAULT_INJECTION` | `true` outside production | Demonstration failure modes. Refused in production |
| `RATE_LIMIT_ANALYZE_PER_MIN` | `30` | Analysis requests per minute per client |
| `DB_PATH`, `UPLOAD_DIR` | under `data/` | Database and upload locations. Point them at new paths to start fresh |

The frontend reads one variable, `VITE_API_BASE_URL` (see `frontend/.env.example`). Leave it empty for local development;
the Vite dev server forwards `/api` to `http://127.0.0.1:8000`. Frontend variables are public, so never put a secret in them.

## 8. Running locally

```bash
scripts/dev.sh
```

This starts the API at `http://127.0.0.1:8000` (interactive docs at `/docs`) and the UI at `http://localhost:5173`.
Ports 8000 and 5173 must be free. If another server holds port 8000, the UI's `/api` requests reach that server, not
this one. Stop it first.

To run the two parts separately:

```bash
cd backend && ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
cd frontend && npm run dev
```

The app uses `data/clinsure.db` by default. To try it on a fresh database, set `DB_PATH` and `UPLOAD_DIR` to new paths
before starting the backend.

## 9. Tests and checks

```bash
.venv/bin/python -m pytest backend/tests -q            # backend unit and integration tests
(cd frontend && npm test)                              # frontend tests (Vitest)
(cd frontend && npm run build)                         # TypeScript check, then production build
.venv/bin/python scripts/smoke_api.py http://127.0.0.1:8000 --label local   # API checks; needs the backend running
(cd frontend && node scripts/smoke_ui.mjs http://localhost:5173)           # browser checks; needs Playwright Chromium
```

Latest results are listed in section 12. The API smoke script writes its result file to `evaluations/results/`.
Use `--label` to choose the name, and delete the file if you do not want to keep it.

## 10. Example workflow

The repository includes ten synthetic documents. Patient `P-1001` has a progress note that documents type 2 diabetes
with diabetic chronic kidney disease, stage 3b.

1. **Upload.** On the Document Explorer page, upload a synthetic PDF for a patient, with the synthetic-data attestation. This
   needs `UPLOADS_ENABLED=true`. The system validates the file, extracts text by page, de-duplicates by hash, chunks the
   text (450 characters, 120 overlap), embeds the chunks locally and indexes them.
2. **Ask.** On the Case Analysis page, choose a patient and a question, for example *"Does the patient have type 2 diabetes
   with diabetic chronic kidney disease, and what documentation is needed for coding specificity?"* The pipeline retrieves
   passages for that patient and for the policy documents. Questions with no matching passage are answered without
   calling the model.
3. **Check the evidence.** Each finding shows its assertion label, coverage, quotes with page and offsets, and any
   contradictions. The Evidence Ledger lists the same evidence across all analyses.
4. **Coding lookup.** The ICD-10 tool runs under the subset rules. If a required detail (for example, the CKD stage) is
   not documented, the reviewer sees a *coding gap* and the code appears only as a lookup candidate.
5. **Human review.** On the Human Review page, a reviewer selects findings and approves or rejects them, with a note where
   required. Approval records the finding only. The reviewer ID is entered on the page and is not verified by sign-in.

## 11. Evaluation approach and verified results

The evaluation harness compares prompt versions and retrieval methods on labelled cases. It reports citation recall,
unsupported findings that could be approved, abstention, and schema validity.

**Important:** the headline results use a **deterministic mock model**, a rule-based simulation. They test the harness and
the guardrails. They are not evidence of clinical accuracy or of real-model quality.

| Measure (mock harness) | Prompt v1 | Prompt v2 (default) |
|---|---|---|
| Labelled cases passed (16 cases) | 11 / 16 | **16 / 16** |
| Citation recall | 0.43 | **1.00** |
| Unsupported findings approvable after guardrails | 0 | 0 |

| Other saved results | Result |
|---|---|
| Held-out set, 9 cases (prompt v2 and v3, mock) | 7 / 9 for each; two known failures recorded |
| ICD-10 coding benchmark, 47 cases (rule-based, author-labelled) | 46 / 47 passed; 0 unsafe suggestions; one known miss recorded |
| Live Gemini `gemini-3.5-flash-lite`, one saved run, 2026-11-28 | 15 / 16; citation recall 0.93; not re-run |

The Gemini `gemini-3.8-flash` run from the same date failed on quota and is not a valid comparison. Details are in
[docs/evaluation_results.md](docs/evaluation_results.md).

## 12. Latest verification

Run on 2026-11-29 for this repository version:

| Check | Result |
|---|---|
| Backend tests (`pytest`) | 370 passed |
| Frontend tests (Vitest, 5 files) | 113 passed |
| Frontend type check and production build | Passed |
| API smoke check, isolated fresh database | 15 / 15 passed |
| Browser smoke check (Playwright) | Last recorded 10 / 10; not re-run for this version |
| Frozen evaluation files (53) | Hash-checked, unchanged |

## 13. Safety guardrails and human-in-the-loop design

- **Synthetic data only.** Uploads require an attestation that the document is synthetic or de-identified.
- **Local uploads.** Upload is refused in production. PDFs with embedded active content, encryption or too many pages are
  rejected before any text is read.
- **Quote verification.** A quotation that does not match the source is rejected. Findings without verified evidence are
  blocked from approval.
- **Abstention first.** Questions without matching evidence never reach the model.
- **Bounded automation.** Schema repairs are capped (2 by default). Transport retries are capped (3). Tool calls have a
  timeout (2 seconds) and one retry. Analysis requests are rate limited.
- **No automatic decisions.** The model cannot approve, reject or assign codes. `READY_FOR_REVIEW` means awaiting a person.
- **Production guard.** With `APP_ENV=production`, startup refuses uploads, a live model without an explicit flag,
  wildcard CORS origins and fault injection.
- **Logging.** Logs record identifiers, counts and enumerated values, not question text or clinical wording.

## 14. Current limitations and future improvements

**Current limitations**
- **No authentication or access control.** The API is single-user. The reviewer ID is entered by the client. Do not use
  real patient data.
- **Mock model only in verified results.** The Gemini results are from one saved 2026-11-28 run and were not re-run.
- **Narrow concept coverage.** Concept detection and assertion checks use rules over a 13-concept lexicon.
- **Coding rules are unreviewed.** The official FY2027 code data is used for five conditions with project subset rules
  that no coder has reviewed. There is no HCC mapping.
- **Review state does not read coding results.** A case with a coding gap can still show "Ready for review". The gap is
  shown next to the finding.
- **Small evaluation set.** Ten synthetic documents and 16 labelled cases.
- **Single-process prototype.** SQLite, an in-memory vector index and one worker.
- **No OCR.** Scanned PDFs are not supported.
- **Retrieval relevance is not evidence.** Similar wording can be retrieved; quotes and the reviewer decide.

**Planned improvements**
- Sign-in, roles, and reviewer identity from the session, with an audit trail.
- Clinician-labelled gold set with inter-rater agreement for coding.
- Evaluation of a live model under the same guardrails, on a separate held-out set.
- PostgreSQL, multiple workers and a shared rate limiter.
- OCR for scanned documents, with an explicit review step.

More detail: [docs/limitations.md](docs/limitations.md), [docs/productionization.md](docs/productionization.md) and
[docs/engineering_decisions.md](docs/engineering_decisions.md).

## Documentation

- [Technical architecture](docs/MedNexa_Technical_Architecture.md)
- [RAAPID Task 2 responses](docs/RAAPID_Task_2_Responses.md)
- [Architecture](docs/architecture.md) and [API contract](docs/api_contract.md)
- [Evaluation results](docs/evaluation_results.md)
- [Deployment notes](docs/deployment_backend.md) and [frontend deployment](docs/deployment_vercel.md) (not deployed)
- [Prompt versions](prompts/README.md)
