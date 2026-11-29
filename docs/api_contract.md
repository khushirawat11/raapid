# MedNexa: HTTP API contract

Base URL (development): `http://127.0.0.1:8000`. Every route is under `/api`. JSON in, JSON out, except the PDF upload
(multipart form). Verified on 2026-11-29 against `backend/app/api/routes.py`, `backend/app/schemas/models.py` and the
services it calls. Field lists were taken from live responses in a throwaway database, not from memory.

The authoritative field types are the Pydantic models in `backend/app/schemas/models.py`. Request bodies and response
models forbid unknown fields (`extra="forbid"`).

## Conventions

- **Request ID.** Every response has an `X-Request-ID` header. A valid incoming value is echoed; otherwise one is generated.
  Error bodies repeat it as `error.request_id`.
- **Errors** always have this shape:
  ```json
  {"error": {"code": "VALIDATION_ERROR", "message": "safe human-readable text", "request_id": "req_ab12cd34ef56"}}
  ```
  Codes observed in this build:

  | HTTP | `error.code` | Meaning |
  |---|---|---|
  | 400 | `BAD_REQUEST` | A business-rule error: unknown fault, fault injection disabled, unknown prompt version, `overlap ≥ chunk_size`. |
  | 400 | `ATTESTATION_REQUIRED` | Upload without `attested=true`. |
  | 400 | `INVALID_METADATA` | Upload metadata fails validation. Rejected before any record is created. |
  | 403 | `UPLOADS_DISABLED` | Upload features are off (`UPLOADS_ENABLED=false`). |
  | 403 | `NOT_DELETABLE` | `DELETE` on a bundled synthetic document. |
  | 404 | `NOT_FOUND` | Unknown document, case, upload, patient (no documents), or stored evaluation. |
  | 404 | `NOT_FOUND` | Unknown route (any path not in this contract). Message `No such endpoint.`; same envelope and `request_id`. |
  | 405 | `METHOD_NOT_ALLOWED` | Wrong HTTP method for an existing route. The `Allow` header is kept. Same envelope and `request_id`. |
  | 409 | `APPROVAL_BLOCKED` | A review rule forbids the decision. |
  | 409 | `DUPLICATE_DOCUMENT` | Upload is already indexed. The body also contains the existing `upload` record. |
  | 409 | `RETRY_UNAVAILABLE` | Retry requested for an upload that is not `FAILED` and retryable, or whose file was dropped. |
  | 413 | `TOO_LARGE` | Upload larger than `UPLOAD_MAX_BYTES` (default 5 MiB). |
  | 422 | `VALIDATION_ERROR` | Request body or query fails the schema (for example, a query shorter than 3 characters). |
  | 429 | `RATE_LIMITED` | Rate limit reached. Response has a `Retry-After` header. |

- **Rate limits** (per minute, configurable): `POST /api/cases/analyze` 30, `POST /api/evaluation/run` 4, other POSTs 60.
- **CORS.** Only the origins in `ALLOWED_ORIGINS` are accepted, and never `*`. Allowed methods are `GET`, `POST` and `DELETE`.
  Allowed request headers are `Content-Type` and `X-Request-ID`. Credentials are not allowed.
- **Null ratios.** A ratio that cannot be computed (zero denominator) is `null`. Render it as "n/a", never as 0 or 100%.

## Endpoints

### Service and configuration

| Method and path | Request | Response |
|---|---|---|
| `GET /api/health` | none | `{"status": "ok"}` (liveness) |
| `GET /api/ready` | none | `{status, documents, chunks, embedding_provider, llm_provider, llm_is_mock}` |
| `GET /api/config` | none | `{llm_provider, llm_model, llm_is_mock, embedding_provider, app_env, rate_limit_enabled, default_prompt_version, prompt_versions[], fault_injection_enabled, fault_options[{key,label,description}], chunk_size, chunk_overlap, top_k, threshold, max_llm_attempts, tool_timeout_s, uploads_enabled, upload_max_bytes, upload_max_pages}`. `fault_options` is empty unless fault injection is enabled. |
| `GET /api/overview` | none | `OverviewStats`: `documents, chunks, patients, cases_processed, findings_total, findings_supported, findings_partial, findings_unsupported, contradictions_detected, abstentions, pipeline_failures, schema_failures_first_attempt, schema_failures_final, latency_ms, review_state_counts, last_eval, mock_mode`. |

### Corpus

| Method and path | Request | Response |
|---|---|---|
| `GET /api/patients` | none | `[{patient_id, doc_count, doc_ids[]}]`, sorted by patient ID. Patient-less documents are not listed. |
| `GET /api/documents` | none | `DocumentSummary[]`: `doc_id, doc_type, patient_id, date, title, char_count, chunk_count, source_metadata, source` (`"synthetic"` or `"upload"`). |
| `GET /api/documents/{doc_id}` | none | `DocumentSummary` fields plus `text` and `chunks[]`. 404 `NOT_FOUND` if unknown. |
| `POST /api/chunk-preview` | `{doc_id: "DOC-###", chunk_size: 80–4000, overlap: 0–1000}` | `{doc_id, chunk_size, overlap, chunks[]}`. Does not change the stored index. |
| `POST /api/retrieve` | `{query: 1–500 chars, patient_id?: "P-####", top_k?: 1–20, threshold?: 0–1}` | `{query_used, patient_filter, top_k, threshold, num_above_threshold, embedding_provider, hits[]}`. Each hit has `chunk`, `score`, `lexical_score`, `above_threshold`, `used`, `reasons[]` and `concept_matches[]`. |

### Uploads (PDF)

Upload is available only when `UPLOADS_ENABLED=true`, and it is turned off in production. The upload features have no
authentication, so the server does not allow them in production.

| Method and path | Request | Response |
|---|---|---|
| `POST /api/documents/upload` | multipart: `file` (PDF), form fields `patient_id` (`P-####` or empty for a policy document), `doc_type`, `date` (`YYYY-MM-DD`), `title` (3–200 chars), `attested` (must be `true`) | **201** with the upload record. Processing finishes before the response. `doc_type` is one of `progress_note, encounter_summary, discharge_summary, medication_note, payer_policy, coding_guideline`. |
| `GET /api/uploads?limit=` | `limit` 1–200, default 50 | `UploadRecord[]` |
| `GET /api/uploads/{upload_id}` | none | `UploadRecord`. 404 if unknown. |
| `POST /api/uploads/{upload_id}/retry` | none | `UploadRecord` after reprocessing. 409 `RETRY_UNAVAILABLE` unless the upload is `FAILED` and retryable. |
| `DELETE /api/documents/{doc_id}` | none | `{"deleted": doc_id}`. Removes an uploaded document from the index. 403 `NOT_DELETABLE` for synthetic documents, 404 for unknown IDs. |

`UploadRecord` fields: `upload_id, filename, byte_size, status, error_code, error_message, retryable, page_count, doc_id, created_at, updated_at`.
The stored bytes, the stored metadata and any document text are never returned.

`status` follows the lifecycle `UPLOADED → PROCESSING → INDEXED` or `FAILED`. Failures are recorded on the record and
returned with **HTTP 201**, not as an HTTP error. Example: a non-PDF file returns 201 with `status: "FAILED"` and
`error_code: "NOT_PDF"`. Failure codes and their safe messages are defined in `backend/app/services/ingest.py`. Among them
are `EMPTY_FILE`, `UNSUPPORTED_CONTENT`, `ENCRYPTED_PDF`, `CORRUPT_PDF`, `TOO_MANY_PAGES`, `NO_TEXT_LAYER`, `TEXT_TOO_LONG`,
`EXTRACTION_TIMEOUT` (retryable), `STORAGE_FAILED` (retryable) and `PROCESSING_FAILED` (retryable). Only the retryable ones
can be retried. The current upload limits are 5 MiB, 50 pages and 200,000 extracted characters (config defaults).

> **Fixed (2026-11-29).** `DELETE` was missing from the CORS allow-list, so a browser on an allowed origin failed the
> preflight (400) and never sent the request. `DELETE` is now allowed. The browser check ran the UI's Delete upload flow
> across two origins and it succeeded. A cross-origin `DELETE` of a synthetic document gets a 403 that the page can read.

### Cases (analysis and review)

| Method and path | Request | Response |
|---|---|---|
| `POST /api/cases/analyze` | `{query: 3–500 chars, patient_id?: "P-####", prompt_version?: "v\d+", top_k?: 1–20, threshold?: 0–1, fault?: string}` | `CaseResult`, also stored. An unknown `fault` or fault injection while disabled returns 400 `BAD_REQUEST`. |
| `GET /api/cases?review_state=&limit=` | `limit` 1–500, default 100 | `CaseSummary[]` |
| `GET /api/cases/{case_id}` | none | `CaseResult` including `review_decisions[]`. 404 if unknown. |
| `GET /api/review-queue` | none | `CaseSummary[]` where `review_state` is `READY_FOR_REVIEW`, `NEEDS_MORE_EVIDENCE`, `CONFLICT_DETECTED` or `ABSTAINED`. |
| `POST /api/cases/{case_id}/review` | `{decision: "APPROVE" or "REJECT", reviewer_id: 2–40 chars of [A-Za-z0-9_.-], note: ≤1000 chars, approved_finding_ids: []}` | Updated `CaseResult`. 409 `APPROVAL_BLOCKED` with a safe message when a rule forbids the decision. |
| `GET /api/ledger?patient_id=&coverage=&conflicts_only=` | all optional | `LedgerEntry[]`: `case_id, created_at, query, patient_id, finding, evidence[], conflicts[], candidate_codes[], tool_results[], review_state`. Evidence whose source was deleted is marked `source_available: false`. |

**`CaseResult` (top level):** `case_id, query, patient_id, processing_status, review_state, suggested_findings[], evidence[],
contradiction_flags[], candidate_codes[], code_lookups[], tool_results[], gaps[], reasoning[], confidence, abstention_reason,
missing_information[], human_review_required, processing_metadata, query_understanding, retrieval, error, review_decisions[],
disclaimer`.

- `confidence` is the six-part `ScoreCard`: `retrieval_relevance, evidence_coverage, citation_completeness, contradiction_status,
  schema_validity, abstention_status`. It is **not** a single score.
- `evidence[]` items carry `doc_id, chunk_id, char_start, char_end, quote, verified, page, page_end, clinical_status,
  assertion, source_available` and related fields. `page` and `page_end` are set only for uploaded PDFs with recorded pages.
- `code_lookups[]` (one per condition concept): `concept_key, concept_label, lookup_status, lookup_source, coding_status,
  primary_code, additional_code, candidates[], missing_elements[], missing_element_labels, review_reasons[], notes[],
  terminology, terminology_note, error, tool_call_id, note`. `lookup_source` is `OFFICIAL_SNAPSHOT`, `CURATED_FALLBACK` or
  `UNAVAILABLE`. See the coding section of `docs/architecture.md`.
- `candidate_codes[]`: `code, description, concept_key, finding_id, source_tool_call_id, lookup_score, specificity_supported,
  suggested_by_model, status, role, lookup_source, coding_status, terminology_release`. `status` is always
  `LOOKUP_RESULT_NOT_CLINICALLY_VALIDATED`.
- `reasoning[]` (one per suggested finding, deterministic): `finding_id, concept_key, evidence_strength, temporal_status,
  supporting_evidence_ids, contradicting_statements[], next_review_action, next_review_text, needs_human_attention, ...`.
  Temporal and clinical statuses are informational only; they never change a decision.
- `gaps[]`: `DocumentationGap` objects with `gap_id, kind, source, concept_key, message, insufficiency, missing_elements[], ...`.
- `processing_metadata`: `request_id, created_at, prompt_version, llm_provider, llm_model, llm_is_mock, llm_served_model,
  embedding_provider, llm_attempts, max_llm_attempts, repair_attempts, transport_retries, latency_ms, stage_trace[], draft_stats,
  guardrail_events[], token_usage, fault_injected, config, debug`. `stage_trace` items are `{stage, status, duration_ms, summary}`.

**`CaseSummary`:** `case_id, query, patient_id, processing_status, review_state, created_at, n_findings, n_supported,
n_unsupported, n_conflicts, abstention_code, latency_ms, prompt_version, llm_is_mock`.

**Review rules** (enforced server-side in `backend/app/services/review.py`, and checked by the API):
- `REJECT` needs a note of at least 5 characters. Verified: without a note the response is 409.
- `APPROVE` requires `review_state` of `READY_FOR_REVIEW`, `NEEDS_MORE_EVIDENCE` or `CONFLICT_DETECTED`. It also requires at
  least one id in `approved_finding_ids`. Each id must exist and be approvable (never `UNSUPPORTED`).
- A finding with conflicting evidence needs a note of at least 20 characters. Verified: a short note gives 409, and a longer note gives 200.
- `APPROVE` is blocked when a cited source document has been deleted. The response is 409 with `APPROVAL_BLOCKED`.
- `ABSTAINED` and `FAILED` cases cannot be approved. Reviewer decisions are simulated and never leave the system.

### Concepts and patient record

| Method and path | Request | Response |
|---|---|---|
| `GET /api/concepts` | none | `{registry_id, version, count, reviewed_count, concepts[]}`. Each concept: `key, label, kind, synonyms[], required_elements[], subsumes[], exclusion_notes, source_ref, reviewed_by`. Read-only. In this build `count` is 13 and `reviewed_count` is 0. |
| `GET /api/patients/{patient_id}/overview` | `patient_id` must match `P-####` | Patient summary: `patient_id, documents, cases, decided_cases, pending_reviews[], status_counts, conditions, condition_groups[], contradictions, unresolved, gaps_total, case_gaps, deleted_source_citations, date_range, disclaimer`. 404 `NOT_FOUND` if no documents are recorded for the patient. |
| `GET /api/patients/{patient_id}/timeline` | as above | `{patient_id, date_range, date_basis, coverage_note, events[]}`. Each event: `date, date_basis, doc_id, doc_type, title, kind, source_available`. 404 for an unknown patient. |

### Evaluation

| Method and path | Request | Response |
|---|---|---|
| `POST /api/evaluation/run` | `{prompt_version: "v\d+", default "v2"}` | `EvalReport`. Runs synchronously and stores the report in the database. Unknown version: 400 `BAD_REQUEST`. |
| `GET /api/evaluation/latest?prompt_version=` | default `v2` | The latest stored `EvalReport`. 404 `NOT_FOUND` if none is stored for that version. |
| `GET /api/evaluation/compare` | none | `{v1: EvalReport or null, v2: EvalReport or null}` |
| `GET /api/evaluation/retrieval-comparison` | none | `{source, llm, active_embedder, rows[]}`, read from `evaluations/results/retrieval_comparison.json`. 404 if that file does not exist. |

`EvalReport`: `run_id, prompt_version, ran_at, llm_provider, llm_is_mock, embedding_provider, similarity_threshold, note, summary,
cases[]`. `summary` holds the metrics named in `evaluations/results/summary.md`. Each case has `id, category, query,
patient_id, fault, passed, checks[{name, expected, actual, passed}], review_state, processing_status, abstention_code,
latency_ms, case_id`.

## Fault injection

`fault` on the analyze request is honoured only when `ENABLE_FAULT_INJECTION=true`. Keys come from `GET /api/config`:
`llm_timeout`, `rate_limit_recovered`, `malformed_json_recovered`, `malformed_json_persistent`,
`schema_invalid_recovered`, `tool_timeout`, `tool_error` and `retrieval_failure`. Each key is defined in
`backend/app/llm/faults.py`. Injected faults are labelled in the response (`fault_injected`).
Fault injection is on by default for local runs and **off in production**: startup refuses `ENABLE_FAULT_INJECTION=true`
when `APP_ENV=production`.

## Source availability (read-only, derived)

`CaseResult` and `CaseSummary` carry `source_status` (`ALL_SOURCES_AVAILABLE` or `SOURCE_UNAVAILABLE`) and
`unavailable_source_doc_ids`. They are computed at read time from the current index: a case is `SOURCE_UNAVAILABLE` when
a finding cites evidence from a document that has since been deleted. The recorded review decision is kept unchanged as an
audit record. These fields are never a decision input; the approval gate (409 `APPROVAL_BLOCKED`) is unchanged.
