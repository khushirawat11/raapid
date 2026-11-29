# Evaluation results: saved mock runs

This file is a reconciliation of the saved JSON files, not a new run. The numbers below were read from
`evaluations/results/eval_v1.json` and `evaluations/results/eval_v2.json` (run_id `eval_0c3911bd6b7f` and `eval_e17183f159f2`,
both recorded 2026-11-29 03:37 UTC) and formatted by a script that reads those files. Nothing was re-run. Re-running `scripts/run_eval.py` would regenerate
this file in the generator's own format, so compare again after any rerun.

## What the numbers are

Every category below is labelled, because the file mixes four kinds of result:

- **Mock evaluation (simulated model).** All pass rates, citation, assertion, contradiction and schema figures. The mock is a
  rule-based simulation with `llm_is_mock: true`. It validates the harness (retrieval, grounding, repair, abstention). It is
  not evidence of model quality.
- **Measured runtime (mock run, this machine).** Latency and retrieval time. They are wall-clock times for the mock pipeline,
  and the mock LLM itself takes no time.
- **Injected failures.** Cases E11–E16 each carry a `fault`. Those cases test the failure path (repair, rate limit, timeout,
  retrieval failure), so their latencies and review states are designed outcomes, not model behaviour.
- **Not in this file: live Gemini.** Two saved live runs, both 2026-11-28, are in `evaluations/results/eval_live_gemini_*.json`
  and are summarised in `docs/evaluation_results.md` §3. They are real API calls and are not mixed with the mock results here.

Token counts are char/4 estimates (`tokens_estimated: true`). Backoff delays are counted, not slept. Cost is null, because the
mock is free.

## Summary: v1 and v2 (mock)

| metric | v1 | v2 |
|---|---|---|
| cases_total | 16 | 16 |
| cases_passed | 11 | 16 |
| pass_rate | 68.75% | 100.00% |
| retrieval_precision_at_k | 80.00% | 80.00% |
| retrieval_recall_at_k | 100.00% | 100.00% |
| avg_retrieval_ms | 2.03 | 1.91 |
| empty_retrieval_correct_rate | 50.00% | 50.00% |
| citation_precision | 100.00% | 100.00% |
| citation_recall | 42.86% | 100.00% |
| unsupported_claim_rate_final | 25.00% | 0.00% |
| unsupported_claims_approvable | 0 | 0 |
| raw_model_unsupported_claim_rate | 16.67% | 0.00% |
| raw_model_assertion_mismatch_rate | 58.33% | 0.00% |
| abstention_precision | 100.00% | 100.00% |
| abstention_recall | 100.00% | 100.00% |
| contradiction_precision | 100.00% | 100.00% |
| contradiction_recall | 100.00% | 100.00% |
| schema_first_attempt_pass_rate | 0.00% | 84.62% |
| schema_final_pass_rate | 92.31% | 92.31% |
| avg_latency_ms (mean of cases) | 130.4 | 129.2 |
| p95_latency_ms | 513.0 | 510.5 |
| total_prompt_tokens | 46630 | 37210 |
| total_completion_tokens | 3913 | 3027 |
| estimated_cost_usd | n/a | n/a |
| llm_served_models | [] | [] |
| tokens_estimated | True | True |
| median per-case latency, computed from cases[].latency_ms | 3.2 | 3.5 |

Rates are shown as percentages to two decimals, computed from the JSON fractions. Latency fields are the JSON values. The
"mean of cases" latency includes one injected timeout (E13), which is why it is well above the median.

## Tool timeout (E13): what the saved run shows

The harness sets the pipeline's tool timeout to 0.5 s (`run_suite` in `backend/app/evaluation/runner.py`, which caps
`tool_timeout_s` at 0.5). The `tool_timeout` fault makes the policy-eligibility check hang for 0.8 s (0.5 s plus 0.3 s,
`FaultPlan.tool_hook`).

E13 asks "Is COPD documented?", so the pipeline runs one policy check for each of two documents, DOC-010 and DOC-005. Each
check times out on both attempts, because the runner allows one retry. That is about 1.0 s per document, or about 2.0 s for
the case. The case then ends `DEGRADED`, with the missing information recorded.

The saved runs recorded 2022.2 ms (v1) and 2018.0 ms (v2) for E13. A trace of the same case
run in memory on 2026-11-29, with the same 0.5 s timeout, gave two `TIMEOUT` policy-check results of about 1,008 ms each, and
the case took 2,050 ms. The 0.5 s cap is therefore a per-attempt limit, not a per-case limit, and that is why the case is
about 2 s rather than 0.5 s.

## v1 per case

| id | category | injected fault | passed | review_state | latency_ms | failed checks |
|---|---|---|---|---|---|---|
| E01 | clearly_supported | - | FAIL | READY_FOR_REVIEW | 6.8 | expected_citations_present |
| E02 | multiple_supporting_documents | - | FAIL | READY_FOR_REVIEW | 4.1 | expected_citations_present |
| E03 | conflicting_clinical_notes | - | FAIL | CONFLICT_DETECTED | 9.9 | expected_citations_present |
| E04 | medication_conflict | - | FAIL | CONFLICT_DETECTED | 2.3 | expected_citations_present |
| E05 | policy_document_conflict | - | FAIL | CONFLICT_DETECTED | 2.1 | expected_citations_present |
| E06 | irrelevant_query | - | PASS | ABSTAINED | 1.3 | - |
| E07 | retrieval_failure_not_in_corpus | - | PASS | ABSTAINED | 1.7 | - |
| E08 | missing_evidence | - | PASS | ABSTAINED | 2.1 | - |
| E09 | unsupported_coding_suggestion | - | PASS | ABSTAINED | 2.1 | - |
| E10 | partial_support_problem_list | - | PASS | NEEDS_MORE_EVIDENCE | 2.4 | - |
| E11 | malformed_llm_json | malformed_json_recovered | PASS | READY_FOR_REVIEW | 4.5 | - |
| E12 | malformed_llm_json_persistent | malformed_json_persistent | PASS | ABSTAINED | 8.6 | - |
| E13 | tool_timeout | tool_timeout | PASS | NEEDS_MORE_EVIDENCE | 2022.2 | - |
| E14 | llm_rate_limit | rate_limit_recovered | PASS | READY_FOR_REVIEW | 10.0 | - |
| E15 | llm_timeout | llm_timeout | PASS | ABSTAINED | 6.2 | - |
| E16 | retrieval_backend_failure | retrieval_failure | PASS | ABSTAINED | 0.2 | - |

## v2 per case

| id | category | injected fault | passed | review_state | latency_ms | failed checks |
|---|---|---|---|---|---|---|
| E01 | clearly_supported | - | PASS | READY_FOR_REVIEW | 5.2 | - |
| E02 | multiple_supporting_documents | - | PASS | READY_FOR_REVIEW | 4.1 | - |
| E03 | conflicting_clinical_notes | - | PASS | CONFLICT_DETECTED | 4.4 | - |
| E04 | medication_conflict | - | PASS | CONFLICT_DETECTED | 3.8 | - |
| E05 | policy_document_conflict | - | PASS | CONFLICT_DETECTED | 2.9 | - |
| E06 | irrelevant_query | - | PASS | ABSTAINED | 1.5 | - |
| E07 | retrieval_failure_not_in_corpus | - | PASS | ABSTAINED | 1.7 | - |
| E08 | missing_evidence | - | PASS | ABSTAINED | 1.9 | - |
| E09 | unsupported_coding_suggestion | - | PASS | ABSTAINED | 2.0 | - |
| E10 | partial_support_problem_list | - | PASS | NEEDS_MORE_EVIDENCE | 2.4 | - |
| E11 | malformed_llm_json | malformed_json_recovered | PASS | READY_FOR_REVIEW | 3.5 | - |
| E12 | malformed_llm_json_persistent | malformed_json_persistent | PASS | ABSTAINED | 3.6 | - |
| E13 | tool_timeout | tool_timeout | PASS | NEEDS_MORE_EVIDENCE | 2018.0 | - |
| E14 | llm_rate_limit | rate_limit_recovered | PASS | READY_FOR_REVIEW | 8.0 | - |
| E15 | llm_timeout | llm_timeout | PASS | ABSTAINED | 3.9 | - |
| E16 | retrieval_backend_failure | retrieval_failure | PASS | ABSTAINED | 0.1 | - |
