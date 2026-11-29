# Known limitations

Status as of 2026-11-29. Each item says what is and is not verified.

1. **Headline numbers come from the mock LLM.** The mock validates the harness, not real-model quality. Two live Gemini
   runs are saved (`evaluations/results/eval_live_gemini_*.json`, 2026-11-28). Only `gemini-3.5-flash-lite` produced a
   valid comparison: 15/16 in one run, with no repeats. The `gemini-3.8-flash` run failed (14 of 16 cases ended as
   `PIPELINE_FAILURE`, most likely quota-limited; the provider error was not recorded), so it is not a quality result.
   The Gemini free tier may use content to improve Google's products, so use synthetic data only.
2. **Semantic retrieval does not widen concept recognition.** MiniLM retrieves paraphrases, but evidence extraction and
   assertion detection are still lexical, over the concept lexicon. A synonym-only chart sentence can be retrieved but not
   extracted, and the system then abstains rather than guess. Retrieval thresholds were calibrated on 22 queries
   (12 answerable, 10 unanswerable), which is enough to be principled, not enough to be robust on real charts.
3. **Assertion detection is cue-and-proximity based.** It handles the corpus patterns and a mixed-scope test sentence.
   Nested negation, long telegraphic notes, family history ("mother had CHF") and templated text are not handled.
   Production would need a trained assertion model with its own evaluation.
4. **The concept lexicon is small (13 concepts).** Anything outside it abstains with `NO_SUPPORTED_CONCEPT`. That is safe,
   but recall is low.
5. **Contradictions are status-based.** Numeric conflicts (for example EF 30% vs 55%), dose conflicts and date-window reasoning
   ("which statement is in the service year") are not detected. Temporal gaps are reported, not interpreted.
6. **ICD-10 coding is partial.**
   - The official ICD-10-CM FY2027 code list (74,879 codes, checksum-verified) is used for **five concepts only**: type 2
     diabetes with diabetic CKD, CKD, heart failure, COPD and acute MI.
   - The subset rules in `data/terminology/icd10cm/fy2027/subset_rules.json` were written by the project. **No coder has
     reviewed them**, and they are not a complete reading of the ICD-10-CM guidelines.
   - Combination codes (I11, I12, I13), site-specific MI codes and uncertain-diagnosis coding are **not assigned**. Where
     they might apply, the result is `HUMAN_REVIEW_REQUIRED` with a reason.
   - Simplifications: the diabetic-CKD link follows the ICD-10-CM "with" convention, which a coder must confirm. A diabetes
     type must be stated, which is stricter than the official "diabetes NOS" default. Roman-numeral CKD stages (for example
     "stage III") are not parsed. Excludes1/Excludes2 rules are not implemented in general.
   - The other eight concepts use the 25-entry curated table. It is **not** ICD-10-CM, has no HCC mapping, and is labelled
     as a fallback in every result.
   - Licensing: the code set is published by a U.S. federal agency. WHO holds copyright in the international ICD-10. No legal
     review has been done, and no clearance for commercial use has been obtained.
7. **Small synthetic corpus and evaluation sets.** There are 10 short documents and 16 evaluation cases. The P2 frozen
   benchmarks are also small, and their labels were written by one author. Treat them as smoke tests, not as statistical estimates.
8. **Single-process prototype.** The vector store is in memory, storage is SQLite (ephemeral on Render's free plan), the evaluation
   endpoint runs synchronously, and the rate limiter runs in process. There is **no authentication**, so the public deployment
   must stay on the mock LLM (enforced at startup).
9. **Token counts.** In mock mode they are character-count estimates and are labelled as such. Live runs use the provider's
   reported usage, which is still a paid-tier list-price estimate.
10. **Review-queue counter.** The "decided" count reads at most 500 decided cases. That is enough for the demo, not for a
    large queue.
11. **Browser coverage of review.** The browser smoke check does not click approve or reject. The approve and reject rules were
    checked with API calls and are covered by backend tests.
12. **Retrieval strategy.** The default is `baseline`. The `p2b` strategy improves precision and recall on the frozen sets but
    adds about 1.6 ms of median retrieval time, so it is opt-in (`RETRIEVAL_STRATEGY=p2b`).
