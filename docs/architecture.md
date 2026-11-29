# Architecture

Status as of 2026-11-29, verified against the code. The pipeline runs the same way for every case. The P2 phases (A–D)
added a concept registry, an optional retrieval strategy, structured reasoning and an official ICD-10 lookup. Each is
described below, with its safety boundary.

```
            ┌──────────────── ingestion (startup, and on each PDF upload) ───────────────────┐
 data/synthetic_documents/*.txt ──┐
 PDF upload (feature flag, PHI-off in production) → text + page starts ──┐
                                  → loader → sentence-aware chunker → embedder → InMemoryVectorStore
                       (default: neural all-MiniLM-L6-v2 via ONNX/fastembed; alternatives: hybrid, lexical hashing)
                       threshold per embedding space, calibrated on a disjoint query set (data/reference/thresholds.json)

 POST /api/cases/analyze
   1 query understanding   rule-based: concepts from the versioned registry (P2A), intent, patient id
   2 evidence retrieval    cosine top-k; metadata filter BEFORE ranking (patient's chart + policy documents;
                           no patient → policy documents only). Strategy: baseline (default) | union | p2b (P2B)
        └─ gates: EMPTY_RETRIEVAL / NO_SUPPORTED_CONCEPT / PATIENT_NOT_SPECIFIED → abstain, LLM never called
   3 evidence extraction   candidate sentences with exact char offsets, rule-derived assertion status, and the page
                           of each quote when the source is a PDF (P2B). Clinical status is recorded as informational (P2A/P2C).
   4 contradiction detect  exhaustive scan of the patient's chart (not just top-k); flags, never resolves
   5 tool invocation       icd10_lookup (official ICD-10-CM subset, labelled fallback: P2D)
                           + policy_eligibility_check, both via ToolRunner (timeout, retry, I/O recorded)
   6 response generation   LLM (mock | Gemini | Anthropic) with prompt vN; bounded transport retries and repair turns
   7 JSON validation       strict Pydantic parse → grounding check (verbatim, in-context, same patient) →
                           coverage (SUPPORTED / PARTIAL / UNSUPPORTED) → code gating (lookup-supported codes only)
   8 confidence/abstention six-part Evidence Integrity Scorecard (no combined score); abstention reasons
   9 human-review decision READY_FOR_REVIEW | NEEDS_MORE_EVIDENCE | CONFLICT_DETECTED | ABSTAINED
   9a derived views       documentation gaps, code lookups and structured reasoning (P1, P2C); deterministic, no model call
   → reviewer: APPROVED_BY_REVIEWER | REJECTED_BY_REVIEWER (server-enforced rules)
   → CaseResult (validated) → SQLite (cases, decisions, audit ids-only, uploads, evaluation reports)
```

Each stage records a `stage_trace` entry with its stage, status (`OK`, `SKIPPED`, `FAILED` or `DEGRADED`), duration and summary (stages 1–7 are named in code;
8, 9 and 9a are assessment and derived views).

**Principle: the model proposes, the code disposes.** The LLM *selects and explains* evidence. It cannot create evidence,
decide whether a condition is active, choose a code, or resolve a conflict. Those are deterministic steps that can be tested.

## P2A: concept registry

- The 13 concepts are defined in one versioned file, `data/knowledge/concepts/v1.json`, and validated by
  `backend/app/knowledge/registry.py` when the module loads. An invalid file stops the app from starting rather than
  silently changing what the system can verify.
- `backend/app/knowledge/concepts.py` exposes `CONCEPTS`, `match_query_concepts` and `REGISTRY_VERSION`
  (currently `1.0.0`, registry `mednexa-concepts`). `GET /api/concepts` returns a read-only view.
- Every concept has `reviewed_by: null` in this build. No coder has reviewed the registry.
- **Clinical status** (ACTIVE, HISTORICAL, RESOLVED, NEGATED, SUSPECTED, UNCERTAIN, UNSPECIFIED, UNSUPPORTED) is recorded on
  each evidence item by `backend/app/agents/assertion.py`. It is **informational only**: it never changes coverage,
  validation, coding, approval or rejection. A test changes every clinical and temporal status and checks that all decision
  fields stay the same (`backend/tests/test_reasoning_p2c.py`).

## P2B: retrieval strategies and page provenance

- **Strategy.** `RETRIEVAL_STRATEGY` selects `baseline` (default), `union`, or `p2b`. Any other value is refused at startup
  (`backend/app/core/config.py`). `p2b` (`backend/app/retrieval/p2b.py`) adds concept-aware expansion and three gates:
  G1 (a concept query needs a concept rule match or a verbatim phrase), G2 (a clinical question does not use policy or
  coding-guideline text as evidence) and G3 (a number in the query must appear in a passage before the passage is used).
  The default stays `baseline` because `p2b` raised the median retrieval time from 1.1 ms to 2.7 ms in the latency benchmark
  (`docs/evaluation_results.md` §6). Retrieval quality improved on both frozen sets. Citations stayed exact.
- **Page provenance.** The PDF text extractor records where each page starts (`backend/app/ingestion/pages.py`). A chunk
  or quote then carries `page` and `page_end` (1-based). Documents without recorded pages, including all bundled synthetic
  documents, show no page number. Nothing is inferred.
- **Deleted sources.** A citation whose document was deleted stays in the audit trail, marked `source_available: false`.
  Approval is blocked while a cited source is missing.

## P2C: structured reasoning (stage 9a)

`backend/app/agents/reasoning.py` builds one `FindingReasoning` per suggested finding, with no model call:

- **Evidence strength** (`SUPPORTED`, `PARTIAL`, `CONFLICTING`, `HISTORICAL_ONLY`, `NOT_ESTABLISHED`) is decided only from the
  existing decision fields: coverage, conflict flags and verification. It never reads the clinical status.
- **Temporal status** is computed from document dates and labelled as document dates. It is informational.
- **Next review action** is chosen from a fixed set (`REVIEW_CONFLICT`, `RECHECK_UNVERIFIED_CITATIONS`,
  `REVIEW_HISTORICAL_STATUS`, `READ_LIMITATION`, `CHECK_SOURCE_BEFORE_DECISION`). It depends on the decision-layer outputs
  only, so temporal status cannot steer it.
- Nothing here approves, rejects or confirms a finding. The text states that a human decides.

## P2D: official ICD-10-CM lookup (`backend/app/terminology/`)

This is the only code-lookup source for the five subset concepts. It is **not** a validated coding decision.

- **Official snapshot.** The FY2027 ICD-10-CM code set (CDC NCHS, 74,879 codes) is stored as a file in
  `data/terminology/icd10cm/fy2027/` with a manifest (source URLs, zip checksums, dates, attribution, licensing notes).
  `snapshot.py` checks the file's SHA-256 against the manifest before every use. A mismatch, a missing file or a different
  code count is refused, and the lookup reports `UNAVAILABLE`. The effective period is 2026-10-01 to 2027-09-30.
- **Subset rules.** `subset_rules.json` (`rules_version p2d-subset-1`) holds the codes and the official Tabular notes behind
  five concepts: type 2 diabetes with diabetic CKD (E11.22 with a CKD stage code), CKD (N18), heart failure (I50, by type
  and acuity), COPD (J44, by exacerbation status) and acute MI (I21, by type and site). `rules.py` refuses the file if it
  names a code outside the snapshot, or if it defines a different concept set. The matching logic is in `specificity.py`.
  No coder has reviewed these rules.
- **Safety boundaries of the rules.** The lookup returns the most specific code the documentation supports, or it names the
  element that is missing. More specific codes the documentation does not support are shown with their reason, but they are
  never suggested. Conflicting statements, uncertain-only wording and site-specific MI go to `HUMAN_REVIEW_REQUIRED` with a
  reason. For heart failure and CKD, hypertension in the record also gives `HUMAN_REVIEW_REQUIRED`, because a combination code
  may apply. For diabetic CKD the E11.22 code is kept, with a review reason. Nothing is inferred to fill a missing element.
- **Labelled fallback.** The other eight concepts use the 25-entry curated table (`data/reference/icd10_mock.json`). That
  table is not ICD-10-CM. Its results are labelled `CURATED_FALLBACK` and never presented as official.
- **Sources, always shown.** Every lookup result carries `lookup_source` (`OFFICIAL_SNAPSHOT`, `CURATED_FALLBACK` or
  `UNAVAILABLE`) and, for official results, the release, the checksum and the rules version.
- **Only lookup-supported codes can be suggested.** Stage 7 accepts a model-suggested code only if the lookup returned it as
  supported for that concept. The model's allowed-code list contains only supported codes, and unsupported official codes are
  removed from the context it receives.
- **Decisions do not depend on coding.** Coverage, approval and evidence strength do not change with the coding result. A
  test runs the pipeline under several lookup outcomes and compares the decision fields (`backend/tests/test_terminology_p2d.py`).

## Tools

- `icd10_lookup`: the official subset for five concepts, with the curated table as a labelled fallback (P2D above).
  `ToolRunner` applies a timeout and records inputs and outputs.
- `policy_eligibility_check`: rule-based checks derived from the payer policy document. Each rule carries a verbatim policy
  quote, and a test fails if the rule and the document drift apart.
- `ToolRunner` runs each call on a thread pool with a timeout. It retries a timeout once. It does not retry a deterministic
  error. A failed tool degrades the case (`DEGRADED` with `missing_information`) instead of failing it.

## Failure handling and review

- Bounded budgets: at most 2 repair turns for malformed or invalid JSON, and at most 3 LLM transport retries with backoff
  from 0.5 s to 4 s. Exhausted budgets end in `FAILED` with a structured error, and no partial output is accepted.
- Fabricated or unverifiable citations are rejected and their finding is `UNSUPPORTED`. They are not retried.
- Approval rules are enforced by the server (`backend/app/services/review.py`): see `docs/api_contract.md`.
- Upload and retrieval errors use safe messages. Log events record identifiers, enums and counts, and the query only by length.

## Layers

| Layer | Path |
|---|---|
| Typed schemas (`extra="forbid"`) | `backend/app/schemas/models.py`, `backend/app/schemas/draft.py` (the LLM reply schema) |
| Concept registry (P2A) | `backend/app/knowledge/registry.py`, `backend/app/knowledge/concepts.py`, `data/knowledge/concepts/v1.json` |
| Ingestion and PDF upload | `backend/app/ingestion/loader.py`, `chunker.py`, `pages.py`; `backend/app/services/ingest.py` |
| Retrieval (P2B) | `backend/app/retrieval/retriever.py`, `p2b.py`, `vector_store.py`, `embeddings.py` |
| Stages | `backend/app/agents/*.py`; `pipeline.py` orchestrates and records `stage_trace` |
| Structured reasoning (P2C) | `backend/app/agents/reasoning.py`; gaps in `backend/app/agents/gaps.py` |
| Official coding lookup (P2D) | `backend/app/terminology/` (`snapshot.py`, `rules.py`, `specificity.py`, `service.py`); data in `data/terminology/icd10cm/fy2027/` |
| Tools | `backend/app/tools/` (`icd10.py` is the curated fallback, `policy_check.py`, `runner.py`) |
| LLM providers | `backend/app/llm/` (`mock.py`, `gemini_provider.py`, `anthropic_provider.py`, `faults.py`) |
| Services | `backend/app/services/` (`app_state.py` wiring, `review.py`, `queries.py`, `patient_view.py`, `ingest.py`) |
| Storage | `backend/app/storage/db.py` (SQLite) |
| Evaluation | `backend/app/evaluation/runner.py`, `reasoning_eval.py`; cases in `evaluations/test_cases/`; results in `evaluations/results/` |
| API | `backend/app/api/routes.py`, `backend/app/main.py` (request IDs, safe errors, CORS, rate limits) |
| Frontend | `frontend/src` (React and Vite, hash router, no UI kit) |

The API contract is in `docs/api_contract.md`. Interactive OpenAPI docs are at `http://127.0.0.1:8000/docs`.
