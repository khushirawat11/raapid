# Evaluation results

Every number below comes from a saved run in `evaluations/results/`, or from a check recorded here with its date.
Nothing here is a model benchmark unless it is labelled LIVE.

| Label | Meaning |
|---|---|
| **MOCK** | The deterministic mock LLM, a rule-based simulation of prompt-following. It validates the harness, not model quality. |
| **LIVE** | Real Google Gemini API calls. Two saved runs, both from 2026-11-28 (§3). One is a valid comparison; the other failed (quota-limited). |
| **RULE** | Deterministic rule-based benchmarks on synthetic sentences, labelled by the project author (§6). Not model results. |

## 1. Prompt v1 vs v2: MOCK, neural retrieval (MiniLM), 16 cases
Reproduce with `.venv/bin/python scripts/run_eval.py v1 v2` (this rewrites the result files).

| Metric | v1 | v2 |
|---|---|---|
| Cases passed | 11/16 | **16/16** |
| Retrieval precision@k / recall@k | 0.80 / 1.00 | 0.80 / 1.00 |
| Citation precision / recall | 1.00 / **0.43** | 1.00 / **1.00** |
| Raw model unsupported-claim rate (before guardrails) | 0.17 | 0.00 |
| Raw model assertion mismatch | 0.58 | 0.00 |
| Unsupported findings in final output (all blocked) | 0.25 | 0.00 |
| **Unsupported findings approvable** | **0** | **0** |
| Abstention P / R | 1.00 / 1.00 | 1.00 / 1.00 |
| Contradiction P / R | 1.00 / 1.00 | 1.00 / 1.00 |
| Schema valid on first attempt / after repair | 0.00 / 0.92 | 0.85 / 0.92 |

Notes:
- Every v1 failure is `expected_citations_present` on E01–E05, which is one-sided citation.
- The "after repair" rate is 92%, not 100%, because E12 injects persistently malformed JSON and E15 an LLM timeout.
  Both correctly end as graceful `FAILED`.
- The guardrails, not the prompt, keep unsupported claims from becoming approvable.
- Latency: the v2 per-case median is about 3.5 ms. The reported average (about 130 ms) is pulled up by one injected
  2-second tool-timeout case (E13).

## 2. Retrieval comparison: same 16 cases, prompt v2, MOCK
> **Status (2026-11-29).** The table below is the saved `evaluations/results/retrieval_comparison.json` (run 2026-11-28).
> It was not regenerated. A re-run of `compare_retrieval.py` on the current code and corpus, in a scratch copy, matches it
> on every other non-timing field (recall, pass counts, probe and citation/abstention metrics). Precision@k differs on three
> rows: lexical calibrated 0.79 saved vs 0.87 re-run; hybrid MiniLM 0.83 vs 0.85; hybrid bge-small 0.86 vs 0.96.
> Not re-measured: the calibration margins and the bge model sizes (67 MB, 210 MB). Checked: MiniLM `model.onnx` is 90.4 MB.

Reproduce with `scripts/calibrate_thresholds.py` then `scripts/compare_retrieval.py`.

**How thresholds were set (no tuning on the evaluation set).** A fixed rule was applied to
`evaluations/calibration/queries.json`: 12 answerable and 10 unanswerable questions, disjoint from the 16 cases and
from the probe. The threshold maximises balanced accuracy of "top-1 score ≥ t"; ties go to the largest margin.
The "legacy" row keeps the lexical threshold of 0.12 that was hand-tuned earlier.

| Config | Threshold | Calibration separation | Cases | P@k | R@k | Synonym-probe recall | Probe MRR | Retrieval ms | Model size |
|---|---|---|---|---|---|---|---|---|---|
| lexical, legacy hand-tuned | 0.120 | – | 16/16 | **1.00** | 0.87 | **0.43** | 0.50 | 0.05 | – |
| lexical, calibrated | 0.046 | 0.85 (overlap) | 16/16 | 0.79 | 1.00 | 0.97 | 0.90 | 0.09 | – |
| **neural all-MiniLM-L6-v2 (default)** | 0.282 | **1.00**, margin 0.09 | 16/16 | 0.80 | **1.00** | **1.00** | 1.00 | 1.9 | 90 MB |
| neural bge-small-en-v1.5 | 0.643 | 0.96 (overlap) | 16/16 | 0.82 | 1.00 | 0.95 | 1.00 | 3.5 | 67 MB |
| neural bge-base-en-v1.5 | 0.590 | 1.00, margin 0.03 | 16/16 | 0.87 | 1.00 | 0.95 | 1.00 | 7.8 | 210 MB |
| hybrid MiniLM + lexical (α 0.5) | 0.169 | 1.00 | 16/16 | 0.83 | 1.00 | 1.00 | 1.00 | 2.0 | 90 MB |
| hybrid bge-small + lexical | 0.365 | 0.96 | 16/16 | 0.86 | 1.00 | 0.92 | 1.00 | 2.9 | 67 MB |
| hybrid bge-base + lexical | 0.330 | 1.00 | 16/16 | 0.84 | 1.00 | 0.95 | 1.00 | 10.7 | 210 MB |

Citation precision and recall are 1.00, the unsupported-claim rate is 0, and abstention recall is 1.00 in every row.

**Reading it honestly**
- **The 16 cases don't separate the retrievers.** All configurations pass, because the grounding and abstention
  layers do not depend on retrieval. The differences show up in recall, synonym recall and off-corpus rejection.
- **Legacy lexical** is precise but brittle. It missed 13% of relevant documents and 57% of synonym probes. Calibrating
  it fixes recall only by lowering the threshold to 0.046, which admits nearly everything (P@k 0.79) and still cannot
  separate answerable from unanswerable questions (0.85).
- **MiniLM** is the only small model with full recall on both sets *and* a clean off-corpus margin (0.09). bge-base is
  slightly more precise but 2.3× larger, 4× slower and has a 0.03 margin. **Chosen: MiniLM, ONNX, CPU.**
- **Hybrid MiniLM** adds +0.03 P@k in the saved file (+0.05 in the 2026-11-29 re-run), with identical recall. It stays an option
  (`EMBEDDING_PROVIDER=hybrid`), not the default.
- **The neural trade-off.** Semantically related text now passes the threshold for "pulmonary hypertension" (P-1003),
  so `empty_retrieval_correct_rate` falls from 1.0 to 0.5. The case still abstains, as
  `NO_EVIDENCE_FOR_REQUESTED_CONDITION`, because evidence extraction finds no documentation.
  **Retrieval relevance is not evidence.**
- **Caveat.** These are 10 short documents and 16 + 10 + 22 hand-written queries: smoke-test scale, not a benchmark.
  Concept recognition is still lexical (`limitations.md`). Better retrieval surfaces the right chunk; it doesn't widen
  the 13-concept lexicon.

## 3. Real model (LIVE): Google Gemini
Two live runs are saved. Both used real API calls, the same 16 cases and prompt v2. Neither was re-run for this document.

| | `gemini-3.5-flash-lite` (code default) | `gemini-3.8-flash` |
|---|---|---|
| Run recorded | 2026-11-28, 13:13 UTC | 2026-11-28, 12:41 UTC |
| Pacing between cases (from the file's note) | 20 s | 6 s |
| Cases passed | **15/16** | 5/16 |
| Citation precision / recall | 1.00 / 0.93 | not meaningful (14 cases produced no valid reply) |
| Unsupported findings approvable | 0 | 0 |
| Schema pass after repair | 0.92 | 1.00 (not meaningful, see below) |
| Cases ending `PIPELINE_FAILURE` | 3 | **14** |
| Average latency per case | 1.9 s | 63.9 s (13 of the 14 failed cases took 3.5 s to 300 s; one failed in under a millisecond) |
| Prompt / completion tokens | 42,604 / 3,167 | 1,215 / 349 |
| Estimated cost (paid-tier list price; free tier $0 within quota) | $0.0207 | $0.0022 |
| Status | **Valid single run.** The one failure is E02, a missing expected citation. | **Failed, quota-limited run. Not a quality comparison.** |

**What the 3.8 run does and does not show.** Most of its cases ended in a pipeline failure after long latencies, which is
consistent with rate-limit backoff and quota exhaustion. The saved file does not record the provider's error type, so
that cause is **not confirmed**. Because most cases never produced a model reply, its "schema pass" and "approvable"
numbers say nothing about model quality. Do not use this run to rank the two models.

**What the 3.5 run shows.** On 15 of 16 cases, the model's output passed the same schema, verbatim-citation,
contradiction and abstention checks as the mock. Citation precision was 1.00 and no unsupported claim was approvable.
The single failure (E02) is a missing expected citation. This is one run, so it gives no variance estimate.

**Model choice.** The code and `.env.example` default to `gemini-3.5-flash-lite`. `.env.example` notes that it has a
higher free-tier request quota (15 RPM / 500 RPD) than `gemini-3.8-flash` (5 RPM / 20 RPD). The 2026-11-28 notes also
recorded Google's stated free-tier status for each model. Those external claims were not re-checked in this update.

**Verified offline** (`backend/tests/test_gemini_adapter.py`: 18 test functions, 24 collected tests, all passing on 2026-11-29; no network, no key). The real
google-genai SDK runs over a mocked HTTP transport. The tests cover:
- the request shape: key in the `x-goog-api-key` header and never in the URL, system instruction, JSON response type,
  no sampling overrides, and SDK retries disabled;
- parsing: thought parts excluded, thinking tokens counted as output, served model recorded;
- error mapping: 429 → bounded backoff then graceful `FAILED`; invalid key or 403 → `LLM_AUTH_ERROR` with no retry and
  the key never in the output; 404 → model unavailable; 5xx, timeouts and connection errors → transient; a safety block →
  refusal; and a fabricated quote from Gemini is blocked exactly like a mock reply.

The paid-tier cost ceiling for one run is about $0.54; on the free tier it is $0 within quota. The legacy Anthropic path
(`--provider anthropic`) is unchanged and needs paid credits. It has not been run live.

## 4. End-to-end smoke tests
- **API, fresh isolated database** (10 synthetic documents), 2026-11-29: **15/15** checks passed
  (`evaluations/results/smoke_isolated_p2d.json`).
- **API, development database** (59 documents: 10 synthetic plus 49 uploads from earlier checks), 2026-11-29: **13/15**
  (`evaluations/results/smoke_p2d.json`). Checks 1 and 2 assert exactly 10 documents, so they fail on the extra uploads.
  The retrieval, citation, contradiction, abstention, tool, review and isolation checks all pass. This is a fixture
  assumption in the smoke script, not a code failure.
- **API, earlier local run** (`evaluations/results/smoke_local_dev.json`): 15/15. Its first run had **failed check 13
  (patient isolation)**: a policy question with no patient listed another patient's note among its retrieval hits. Strict
  retrieval scoping fixed it, and the regression test `test_case_without_patient_never_retrieves_patient_documents` was added.
- **Browser, fresh isolated database**, 2026-11-29: **10/10** checks (`evaluations/results/smoke_ui_isolated_p2d.json`).
  The script covers loading, document explorer, case and drawer, contradiction timeline, abstention, evidence ledger,
  evaluation center, review-queue load, console errors and secrets in shipped JavaScript. It does **not** click approve or
  reject. The approve and reject rules were checked with direct API calls on 2026-11-29 (a 409 for a short conflict note,
  200 for a note of 20 or more characters, and a 409 for a rejection without a note). Those calls were not saved to a file, and the rules
  are covered by backend tests.

## 5. Live audit outputs
From P1 on, each live run writes `evaluations/results/live_outputs_<provider>_<model>.json` with the context sent to the
model, every raw reply, and each finding's claimed and verified status. **Neither saved Gemini run has such a file**, so
their raw replies cannot be inspected from the repository.

## 6. Additional frozen benchmarks (RULE, not model results)
These checks were added after the assignment core. Each has a frozen expectation file and a saved result.

**Retrieval strategy, P2B.** `p2b` (`RETRIEVAL_STRATEGY=p2b`) against the default `baseline`. The tuning set was used
during design, so the holdout set is the honest check. Its 15 positive cases are a small sample.

| Set | Strategy | Mean precision | Mean recall | Fully recalled | Negative cases: false-positive docs | Citation exact |
|---|---|---|---|---|---|---|
| Tuning (22 positive, 4 negative) | baseline | 0.796 | 0.886 | 18/22 | 4 | 1.00 |
| Tuning | p2b | 0.909 | 1.000 | 22/22 | 0 | 1.00 |
| Holdout (15 positive, 4 negative) | baseline | 0.711 | 0.767 | 11/15 | 3 | 1.00 |
| Holdout | p2b | 0.844 | 0.967 | 14/15 | 3 | 1.00 |

Retrieval latency (5 repeats × 45 queries, `retrieval_latency_p2b.json`): median 1.1 ms for `baseline` and 2.7 ms for
`p2b`. Pipeline median 1.3 ms and 2.9 ms. Because the change regressed latency, **the default stays `baseline`**.

**Clinical-status classification, P2C.** Rule-based. Tuning set 27/30 before and 29/30 after the rule change. Holdout set
22/23 before and after, so the holdout gain is zero. The one holdout error remains and is reported, not tuned away.

**Structured reasoning, P2C.** Seven frozen expectations (`reasoning_p2c_final.json`). All seven pass. The frozen expectations
were written before the reasoning module was implemented.

**ICD-10-CM coding lookup, P2D.** A 47-case frozen benchmark (`coding_p2d_cases.json`), written before the official
provider was implemented.

| Run | Passed | Unsafe suggestions |
|---|---|---|
| Before: curated table only (`coding_p2d_before.json`) | 0/47 | 21 |
| After: official subset plus labelled fallback (`coding_p2d_after.json`) | 46/47 | 0 |

The one miss (F04) is the curated table not returning I10 for "Hypertension, stable on amlodipine." It fails the same way in
the baseline, and the fallback was deliberately left unchanged. The case set was extended once, after the first
implementation run. The addition (H10) is logged in the file's `revision_log`. Most cases test the five subset concepts;
four test fallback behaviour for concepts outside the subset. The labels were written by one author and have not been
reviewed by a coder.
