# RAAPID Task 2: Engineering Responses (MedNexa)

**Synthetic data only · Prototype · Not deployed.** *Measured* means taken from a saved report in the repository. *Estimated* means my own arithmetic on stated assumptions.

## 1. Debug it: a truncated or malformed model reply

**How it happens.** The model is asked for one JSON object. A reply can be cut off mid-object (an output length limit, a timeout, a dropped connection), or it can contain an unexpected field or the wrong type. If the parser accepted whatever it could read, findings would be built from partial text.

**How it is detected.** Each reply is parsed against strict Pydantic models that forbid extra fields. A failure is logged as `llm_schema_failure` with the attempt number and error count, and the generation stage records its repair count in the stage trace. Nothing partial is returned.

**Immediate fix.** The reply goes back once as a repair turn that contains only the validation errors. The demonstration injected a truncated first reply. The repair turn returned valid output on attempt 2, and the case completed with one repair recorded (*measured*, `case_ea6fc950cd23`).

**Underlying design flaw.** A system that trusts any text it can partly parse hides its failures. The model's output has to be treated as untrusted until it passes the schema. A repair turn also does not remove the cause. If the reply was truncated by a length limit, the repair can truncate again, so the number of repairs has to be bounded.

**Prevention.** Strict schema with extra fields forbidden. At most two repair attempts (`LLM_MAX_REPAIR_ATTEMPTS`) and at most three transport retries. A failed case ends as `FAILED` with error code `SCHEMA_VALIDATION_FAILED` and no output, and a failed case cannot be approved. Still missing: no alert fires on repair or failure rates.

## 2. RAG, long context or fine-tuning for HCC risk adjustment

MedNexa does not map to HCC categories. It applies official ICD-10-CM subset rules to five conditions. The reasoning below covers the wider HCC task that RAAPID would run.

**RAG (what MedNexa uses).** Each call stays small, and the answer points to exact source passages that a verbatim check can test. A full chart is usually far longer than one question needs. The risk is retrieval quality. In MedNexa's comparison, a neural retriever matched "pulmonary hypertension" to a related passage, so retrieval relevance is never treated as evidence. The quote check decides.

**Long context.** It is the simplest option for one short document, because nothing is missed in retrieval. Cost and latency grow with every call, and traceability still depends on a verbatim check. It becomes impractical for multi-year charts.

**Fine-tuning.** It suits a narrow, stable behaviour, such as a fixed extraction format, but only after a large clinician-labelled set exists. It is a poor place for coding rules: ICD-10-CM changes each fiscal year, and retraining to change a rule is slow and hard to audit. It does not give citations by itself.

**How the choice shifts.** At low volume and modest accuracy needs, RAG with versioned rule lookups is enough. As volume grows, retrieval beats long context on cost and latency. As accuracy requirements rise, the gains come from better retrieval tests, clinician-labelled data and, later, a narrow extraction model trained on that data. Coding rules should stay in versioned data files at every scale, not in model weights.

## 3. Cost and latency estimate

**Tier and prices.** Gemini 3.5 Flash-Lite, the code default, at $0.30 per million input tokens and $2.50 per million output tokens. These are the paid-tier list prices in the project's `model_pricing.json`, read 2026-11-28. They were not re-checked today, and caching and batch discounts are ignored.

**Assumptions (estimated).** 50,000 documents a month. 2,000 input tokens per document, the assignment's figure, which includes instructions and retrieved passages. 400 output tokens per document for the JSON findings and quotes. One LLM call per document. The ICD-10 lookup uses no LLM tokens.

**Monthly arithmetic.**

- Input: 50,000 × 2,000 = 100 M tokens × $0.30/M = **$30.00**
- Output: 50,000 × 400 = 20 M tokens × $2.50/M = **$50.00**
- Total: **about $80 a month**, or about $0.0016 per document. Gemini 3.8 Flash would cost about $150 a month at current list prices, and about $300 from January 2027.

**Latency per document (estimated).** The LLM call is about 1.9 s, the average per case in the saved live Gemini run (*measured*, 16 cases, 2026-11-28). The ICD-10 lookup is about 0.03 s (*measured* 24.8 ms in an isolated run; the screen showed 36 ms). Its timeout is 2.0 s with one retry. The total is about 2 s per document, dominated by the model. Run one after another, 50,000 documents would take about 26 hours, so they must run concurrently. The average rate is about 1.2 per minute, well under the 30-per-minute analyze limit, but bursts need checking.

**Cost options compared.**

- *Trim output (highest leverage).* Output is 62% of the bill. Dropping free-text fields the reviewer does not need, while keeping quotes and assertion status, would cut output from 400 to 250 tokens (illustrative). Output would fall to $31.25, a saving of about $19 (23%). The accuracy risk is low only if the 16-case evaluation still passes after the change.
- *Cache the fixed prompt and rules.* This reduces repeated input cost without changing outputs. The discount is not in the project's pricing table, so I have not quantified it.
- *Cut retrieval from 6 chunks to 4.* This saves part of the $30 input cost and may lower recall. I have not tested it.
- Questions with no evidence already make zero model calls. That saving is real but not counted above.

## 4. Failure-mode audit

**Workflow.** An analysis runs nine stages: understand the question, retrieve (patient-scoped, top 6, threshold 0.2825), extract, check contradictions, run tools (ICD-10 lookup), generate (strict JSON with bounded repairs), ground (verbatim quote check), assess (abstention and coverage) and set the review state. A person makes every approval.

1. **Malformed or incomplete output.** *Controls:* strict schema, two bounded repairs, `FAILED` with no partial output, and no approval for failed cases. *Added control:* alert when the repair or failure rate passes a set threshold.
2. **Irrelevant or insufficient retrieval.** *Controls:* a similarity threshold that abstains with `EMPTY_RETRIEVAL` without calling the model; patient isolation, with a regression test added after an early run leaked another patient's note; verbatim checks; and unsupported findings blocked from approval. *Gap:* a related but off-topic passage can still pass the threshold, as in the pulmonary hypertension case. *Added control:* track the abstention rate and sample abstentions for human review.
3. **ICD-10 tool failure or unsupported specificity.** *Controls:* a 2-second timeout with one retry; a `DEGRADED` status that lists the failed lookup and offers no codes; `SPECIFICITY_INSUFFICIENT` when a required element, such as the CKD stage, is missing; and codes shown only as lookup candidates. *Gap:* review state does not read coding results, so a case with a coding gap can still show "Ready for review." *Added control:* a coder sign-off checkpoint for coding gaps.

## 5. Evaluating suggested codes when "correct" needs judgement

**Design.** A clinician-labelled reference set of charts, with expected findings, assertion status, required coding elements and acceptable codes. Two or more coders label each chart independently, with an adjudicator for disagreements. Scoring has four parts:

- *Evidence and citations:* citation precision and recall against labelled spans. MedNexa checks that each quote is verbatim, but a verified quote can still support the wrong reading.
- *Clinical and coding correctness:* judged by coders against the official subset rules, separating "the finding is correct" from "the code is allowed."
- *Hallucination and unsupported claims:* the share of findings without a verified quote, and of assertions that do not match the source wording.
- *Abstention:* missed abstentions (answering without evidence) and over-abstention, both tracked.

Inter-reviewer agreement is measured with Cohen's κ per concept, and the model is judged against human–human agreement, not against 100%. Release gates come from the frozen suite. Examples: zero unsupported findings approvable, and citation recall at or above the saved baseline.

**What MedNexa has measured.**

- *Mock harness, 16 cases (measured):* prompt v2 passed 16 of 16. Citation recall was 1.00, and the unsupported-claim rate before guardrails was 0.00 (v1: 0.17). Unsupported findings approvable: 0. **This is a deterministic mock. It tests the harness and guardrails, not clinical accuracy.**
- *Held-out set, 9 cases (measured, mock):* 7 of 9 for both v2 and v3. The two failures are recorded.
- *Live Gemini 3.5 Flash-Lite (measured, one saved run, 2026-11-28, not re-run):* 15 of 16, citation precision 1.00, recall 0.93, no unsupported claim approvable. One run gives no variance estimate. The Gemini 3.8 run failed on quota and cannot be compared.
- *Coding benchmark (measured):* 46 of 47, with 0 unsafe suggestions. The one miss (F04) is recorded. One author wrote the labels, and no coder has reviewed them.
- *Inter-reviewer agreement:* not yet measured.

## 6. Deployment call

**Direct answer: no.** The current build should not be used by real users or with real clinical data. It is a single-user prototype with no authentication. The reviewer ID is supplied by the client, so decisions are not tied to a signed-in person. The decision records are labelled simulated.

**What exists.**

- *Hosting:* the production startup guard refuses uploads, a live model without an explicit flag, wildcard origins and fault injection.
- *Secrets:* API keys come from environment variables, not from code. The Gemini adapter sends the key in a header, not the URL, and this is tested.
- *PHI:* uploads are local only and need a synthetic-data attestation. Logs record lengths rather than text.
- *Audit and limits:* an audit table holds events with request and case IDs. Analysis requests are limited to 30 per minute per client IP, with an in-process counter.
- *Versioning:* prompt versions v1 to v3, and settings by environment.

**What must be built and validated first.**

- Sign-in, roles, and reviewer identity taken from the session. TLS and encryption at rest (SQLite is not encrypted).
- A business associate agreement with any model provider, minimum-necessary context, and a retention policy.
- A tamper-evident audit log, dashboards, and alerts on repair, failure, degraded-tool and rejection rates.
- Release gates and a named rollback owner, plus a security review.
- A clinician-labelled reference set with agreement measured.

**Phased plan.**

- *Phase 0 (now):* internal demonstration with synthetic data and the mock model only.
- *Phase 1:* the security and PHI work above, with an independent security review.
- *Phase 2:* shadow mode on de-identified past records. Coders compare outputs, and nothing changes in the documentation.
- *Phase 3:* a small reviewer team, with decisions logged and reviewed weekly.
- *Phase 4:* wider use by service line, once agreement and error rates meet thresholds set in advance.
