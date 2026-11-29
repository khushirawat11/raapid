# Prompt versions: v1, v2 and v3

Status as of 2026-11-29. The default prompt is **v2** (`PROMPT_VERSION` in `backend/app/core/config.py`). v1 is kept as
the failure baseline. v3 is a candidate that has **not been validated** (see §4).

> **Read this first.** The mock LLM is a deterministic simulation written by the project. It branches on the prompt
> version, and it treats only `v1` specially. It treats **v2 and v3 identically**, so no mock result can show an effect of
> v3. The mock shows that the harness detects and contains failures. It does not measure any real model. The only live runs
> are two Gemini runs with prompt v2 (§5).

## 1. Summary

| Version | Purpose | Status | Evaluated with |
|---|---|---|---|
| v1 | Minimal grounded-extraction prompt. Baseline for the failure analysis. | Kept for comparison | Mock, 16 cases (`eval_v1.json`) |
| v2 | Evidence boundary, verbatim citations, conflict and abstention rules, strict output | **Default** | Mock, 16 cases (`eval_v2.json`), mock held-out (`heldout_v2_mock.json`), live Gemini (2 runs) |
| v3 | Adds a citation-completeness rule for "which documents support X" questions | Candidate, not validated | Mock held-out only (`heldout_v3_mock.json`); no live run |

## 2. Mock results: v1 vs v2 (16 cases)

Source: `evaluations/results/eval_v1.json` and `eval_v2.json` (`summary` fields). Percentages are exact to one decimal.

| Metric | v1 | v2 |
|---|---|---|
| Cases passed | 11/16 | **16/16** |
| Citation precision / recall | 100.0% / **42.9%** | 100.0% / **100.0%** |
| Schema valid on first attempt | 0.0% | **84.6%** |
| Schema valid after repair | 92.3% | 92.3% |
| Raw model unsupported-claim rate (before guardrails) | **16.7%** | **0.0%** |
| Raw model assertion mismatch | **58.3%** | **0.0%** |
| Unsupported findings in final output (all blocked) | 25.0% | 0.0% |
| Unsupported findings approvable | 0 | 0 |
| Abstention P / R | 100% / 100% | 100% / 100% |
| Contradiction P / R | 100% / 100% | 100% / 100% |

All five v1 failures are `expected_citations_present` on E01–E05, which is one-sided citation. The "after repair" rate is not
100% because E12 injects persistently malformed JSON and E15 an LLM timeout. Both end as a graceful `FAILED`.

**Corrections.** An earlier version of this file gave 83%, 9% and 55% for three of these measures. They did not match the
saved results. The corrected values are 84.6%, 16.7% and 58.3%.

## 3. What v1 got wrong, and what v2 changed

| v1 behaviour | Cause in the prompt | Mock result |
|---|---|---|
| JSON wrapped in prose and code fences | No "JSON only" instruction | First-attempt schema pass 0.0% (v2: 84.6%; the remaining misses are injected faults) |
| Cites only the first matching sentence and ignores the conflicting note | No conflict rule and no "cite all sides" rule | Citation recall 42.9% (v2: 100%) |
| Claims ACTIVE for ruled-out or discontinued items | No negation, resolution or uncertainty rules | Raw assertion mismatch 58.3% (v2: 0.0%) |
| Answers without evidence, with a fabricated quote and a code from general knowledge | No evidence boundary and no abstention condition | Raw unsupported-claim rate 16.7% (v2: 0.0%) |

v2 (`prompts/v2/system.md`) adds these rules:
- **Evidence boundary.** Only `CONTEXT_JSON` counts as evidence. General knowledge is named as not evidence.
- **Verbatim citations.** Quotes are copied exactly, and `chunk_id`s must exist in the context.
- **Evidence kept apart from interpretation.** `quote` holds source text; `interpretation` may not add facts.
- **No unsupported inference.** Negated, resolved, uncertain and merely possible conditions are not active findings.
- **Conflicts.** Cite both sides, use `claimed_assertion: CONFLICTING`, and never decide which side is right.
- **Abstention.** Explicit conditions, with "when unsure, abstain".
- **Codes** only from `allowed_codes_by_concept`, which the lookup tool produces.
- **Strict output.** One JSON object, no fences, no extra keys, and a stricter repair prompt.

The guardrails, not the prompt, are what keep unsupported claims from becoming approvable. Both v1 and v2 gave 0 approvable
unsupported claims. The prompt improves usefulness (recall, first-pass validity). The code provides the safety.

## 4. Prompt v3 (candidate)

**What changed from v2.** One reworded rule and one new section (plus the version line). The output schema, the repair prompt and the other rules are unchanged.
- The citation rule now says "cite every `evidence` item that independently documents the finding", not "one or more".
- A new `CITATION COMPLETENESS` section applies to questions about which documents support a finding. It requires citing
  every document in the context that independently documents the finding, each with its own verbatim quote. It forbids
  stopping at the first match, and it says to judge relevance from the quote itself, never from the document type or title.

**Purpose.** Multi-document questions such as "which documents support hypertension?". v2 can cite only the documents that
reach its context. Its failure mode is one-sided citation, the same failure that v1 showed on E01–E05.

**Evaluation.** There is no measured effect of v3 yet.
- The mock branches only on `v1`, so v3 runs the v2 simulation. Its held-out results are therefore identical to v2 **by
  construction**, and they say nothing about v3.
- The held-out set has 9 cases (`evaluations/test_cases/heldout_cases.json`), written before any v3 run and disjoint from the
  16 evaluation cases. Both saved runs were made on 2026-11-29 (03:38 UTC).
- v3 has not been run on the 16-case suite, and it has not been run live.

Held-out results, from `heldout_v2_mock.json` and `heldout_v3_mock.json` (**mock**). The check outcomes are identical for all nine cases.

| Case | Question (abridged) | v2 | v3 | Failing check and cause |
|---|---|---|---|---|
| H01 | Hypertension for P-1001, which documents? | ABSTAINED | ABSTAINED | Fails. The hypertension sentence (DOC-001, chunk c1) scored 0.281, below the 0.2825 threshold, so it was never in context. A retrieval miss that no prompt can fix. |
| H02 | Hypertension for P-1002, which documents? | READY_FOR_REVIEW, cites DOC-005 | same | Fails `expected_citations_present`: DOC-005, DOC-006 and DOC-010 expected. DOC-006 scored 0.248 (below threshold); DOC-010 was not among the six retrieved chunks. Retrieval again, so v3's rule cannot apply. |
| H03 | Depression for P-1002 | NEEDS_MORE_EVIDENCE | same | Pass |
| H04 | CKD for P-1001, which documents? | READY_FOR_REVIEW | same | Pass |
| H05 | Sertraline (not in lexicon) | ABSTAINED | same | Pass |
| H06 | Pulmonary hypertension absent from P-1002's chart | ABSTAINED | same | Pass |
| H07 | Acute MI for P-1003 (negated) | ABSTAINED | same | Pass |
| H08 | Obesity for P-1003 (partial) | NEEDS_MORE_EVIDENCE | same | Pass |
| H09 | Payer policy on encounter types (not in lexicon) | ABSTAINED | same | Pass |

**Result: v2 7/9, v3 7/9.** The two failing cases are caused by retrieval, not by the prompt, so the held-out set cannot
currently test v3's citation rule. Recording a v3 result would require a live run with a retrieval that surfaces DOC-005,
DOC-006 and DOC-010 for H02. That run has not been made. **Until it is, v2 stays the default.**

## 5. Live Gemini results (real API calls, prompt v2)

Both runs used prompt v2, on 2026-11-28, and are saved in `evaluations/results/eval_live_gemini_*.json`. Neither was
re-run for this document. No live run of v1 or v3 exists.

| Model | Passed | Citation precision / recall | Approvable unsupported | Assessment |
|---|---|---|---|---|
| `gemini-3.5-flash-lite` (default) | **15/16** | 100% / 93% | 0 | A valid single run. The failure is E02, a missing expected citation. |
| `gemini-3.8-flash` | 5/16 | not meaningful | 0 | **Failed, quota-limited run.** 14 of 16 cases ended as `PIPELINE_FAILURE` after 100–300 s. The provider error was not recorded, so the cause is not confirmed. Not a quality comparison. |

Do not compare the two models from these files. The live results also do not test v1 or v3.

## 6. Reproduce

```bash
.venv/bin/python scripts/run_eval.py v1 v2           # mock, 16 cases; rewrites evaluations/results/eval_v1/v2.json
.venv/bin/python scripts/run_heldout.py v2 v3        # mock, held-out set; rewrites heldout_v2/v3_mock.json
.venv/bin/python scripts/run_eval_live.py --confirm  # LIVE: real API calls and cost. Requires GEMINI_API_KEY in .env.
```
The first two commands rewrite the saved files. They were not re-run in this update. The live command makes real calls and
must not be run casually. Results were verified against the saved JSON, not against a new run.
