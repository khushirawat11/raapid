# Productionizing inside RAAPID

**Human in the loop: where and why.** Every case ends in a review state. Nothing is approved, written to a chart or
submitted to a payer by the system. Approval is gated server-side:
- `UNSUPPORTED` findings can't be approved.
- Abstained or failed cases can't be approved.
- A conflicting finding needs a written resolution note.

The reason is that risk-adjustment submissions are audited (RADV). An unsupported code is a compliance liability,
and conflicts usually need chart context or a provider query that the model doesn't have.

**PHI/PII handling if pointed at real data:**
- Run only on HIPAA-eligible infrastructure under BAAs, including the LLM vendor (zero-retention or BAA-covered
  terms). Keep data in-region. **The Gemini API free tier is never acceptable for PHI**: Google's pricing page states
  that free-tier content is used to improve its products. Real data needs a paid, BAA-covered offering (for example
  Gemini on Vertex AI under a BAA) with data-use terms reviewed by compliance.
- Minimum necessary: send only the retrieved chunks, never whole charts, and strip direct identifiers (name, MRN,
  DOB) before the LLM call. The synthetic ids here stand in for tokenised ids.
- Logging: already structural. `log_event` redacts any free-text value, and the audit table stores ids and enums
  only. Keep it that way, add log-retention limits, and never log prompts or responses in production.
- Encryption at rest and in transit, role-based access, an audit trail per reviewer action, and break-glass
  procedures.

**Scaling to thousands of documents a day:**
- Ingestion becomes an async queue: document → chunk → embed (batch) → a pgvector or OpenSearch index with
  patient-id partitioning.
- Pipeline workers are stateless containers.
- The LLM step goes through the Batch API for backlog work and the standard API for interactive review.
- Pre-LLM abstention gates skip the model for many cases.
- Per-stage traces are already emitted, so they can feed metrics.

**Cost and latency:**
- **[Measured]** The non-LLM stages take about 1–5 ms per case. Context per LLM call is about 2–4k tokens.
- **[Estimate]** Monthly costs are in `task2_answers.md` §C: on Opus 5.5, about $0.03 per chart standard, or about
  $0.016 with batch.

**Rollout:**
1. Shadow mode against coders.
2. Reviewer-facing pilot with override tracking.
3. Promotion gated on the eval suite plus a reviewer-agreement threshold.

Prompt, model and threshold are versioned config, and rollback is a config flip.
