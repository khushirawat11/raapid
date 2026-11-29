# Engineering decisions

## Chunking (`backend/app/ingestion/chunker.py`)
- **Size: 450 characters, overlap: 120.** A clinical statement plus its status cue is usually one or two sentences
  (80–250 characters). Chunks of about 3–6 sentences keep a section's statements together, while each chunk stays
  specific enough that cosine similarity isn't diluted by unrelated text. Both values are set in `.env`, and the
  Document Explorer sliders preview other values live.
- **Sentence-aligned boundaries.** A cut never falls mid-sentence, so "Heart failure: resolved…" can't lose its cue.
  Headings are glued to the following text and never end a chunk. Only a single sentence longer than the chunk size
  is hard-split, at `;`, `,` or a space. Tests check that every boundary is a sentence boundary.
- **Overlap is whole trailing sentences.** The previous chunk's tail repeats without cutting text. Duplicate
  sentences from overlap are de-duplicated by `(doc_id, offset)` in extraction and contradiction detection.
- **Exact offsets.** `chunk.text == document.text[char_start:char_end]`, which is what lets every ledger quote point at
  exact characters.
- **Documents larger than the context window.** Chunking is per document and streaming, and only
  `top_k × chunk_size` characters (~2.7k by default) reach the model. A 500-page chart costs the same per question as
  a one-page note. For whole-chart summarisation, the plan is map-reduce: per-encounter extraction, then a dated
  timeline merge. Contradictions are found by a metadata-filtered scan, not by stuffing the chart into a prompt.

## Retrieval
- **Embeddings.** The default is the neural `sentence-transformers/all-MiniLM-L6-v2` sentence-embedding model, run
  with ONNX Runtime through `fastembed`: 90 MB, CPU-only, no PyTorch, no API. Of three small models (MiniLM,
  bge-small, bge-base) it was the only one with full recall *and* a clean margin between answerable and unanswerable
  questions (`docs/evaluation_results.md` §2). Queries use the model's query encoder.
- **Hybrid option.** `EMBEDDING_PROVIDER=hybrid` concatenates √α·neural and √(1−α)·lexical unit vectors, so the dot
  product is *exactly* α·cos_neural + (1−α)·cos_lexical. No vector-store change is needed, and patient filtering is
  unchanged. On this corpus it didn't materially improve recall (+0.03 precision in the saved file, +0.05 in the 2026-11-29 re-run), so it isn't the default.
- **Lexical fallback.** `hashing` is deterministic and offline, using unigrams, bigrams and abbreviation expansion.
  The unit tests pin it for stable scores.
- **Thresholds are per embedding space,** because cosine scales differ (MiniLM 0.28, bge-small 0.64, lexical 0.05).
  `scripts/calibrate_thresholds.py` chooses each one with a fixed rule (maximise balanced accuracy, widest margin) on
  `evaluations/calibration/queries.json`, which is **disjoint from the evaluation cases**, and writes
  `data/reference/thresholds.json`. The earlier hand-tuned lexical 0.12 is kept only as a comparison row.
- **Patient isolation is a pre-ranking filter.** The patient's chart plus patient-less policy documents. Case requests
  without a patient see policy documents only (a regression found by the smoke test).
- **Retrieval relevance ≠ clinical correctness.** The scorecard reports similarity bands and labels them as such.

## Why rules around the LLM
Assertion status (negation, resolution, uncertainty), coverage, code specificity and contradictions are
deterministic, so they can be **tested** and give the same answer every run. The model's claimed status is recorded
(`model_claimed_assertion`) but never trusted, and the scorecard shows the mismatch. The cost is limited lexical
recall (see `limitations.md`).

## Tools
- `icd10_lookup` has three distinct layers, and each result says which one produced it:
  1. **The official FY2027 ICD-10-CM code set** (74,879 codes from CDC NCHS, `data/terminology/icd10cm/fy2027/`). It is
     checksum-verified against its manifest before every use, and a mismatch is refused.
  2. **A project-written subset of five concepts**: type 2 diabetes with diabetic CKD, CKD, heart failure, COPD and acute MI
     (`subset_rules.json`). The rules map documented wording to codes and cite the official Tabular notes. No coder has
     reviewed them. A result is `OFFICIAL_SNAPSHOT` only when the rule ran on the official code set.
  3. **A 25-entry curated fallback** (`data/reference/icd10_mock.json`), with keyword matching and explicit `requires` and
     `excluded_if` terms. It is not ICD-10-CM. It serves the other eight concepts, and it is used when the snapshot is
     unavailable. Its results are labelled `CURATED_FALLBACK`.
  A result can be `UNAVAILABLE` when neither source produces one. No result is a validated code, and the system never
  assigns, approves or finalises one.
- **Why these choices.** The official code set is the source of truth for code validity. Its licensing is documented in the
  manifest, and it has not been cleared for commercial use. A small subset is tested against a frozen benchmark before any
  expansion, so the rules can be checked by a coder before they are relied on.
- `policy_eligibility_check`: rules from DOC-007. Each rule carries a verbatim policy quote, and a unit test fails if
  the code and the document drift apart.
- `ToolRunner`: thread-pool timeout, one retry for timeouts only (deterministic errors aren't retried), and inputs,
  outputs, duration and attempts recorded on every call. A failed tool degrades the case (`DEGRADED`,
  `missing_information`) instead of failing it.

## Reliability budgets
- **LLM transport:** at most 3 retries, with backoff of `min(0.5 · 2ⁿ, 4)` seconds.
- **Schema repair:** at most 2 repair turns, after which the case gets `FAILED`.
- **Tools:** timeout of 2 s per attempt, plus 1 retry (`TOOL_TIMEOUT_S`, `TOOL_MAX_RETRIES`). The evaluation harness caps the
  per-attempt timeout at 0.5 s, so the injected tool-timeout case takes about 2 s (two policy checks, each with two attempts).
  See `evaluations/results/summary.md`.

All budgets are configurable and finite. Fabricated citations are **not** retried, because re-asking until the output
looks plausible is the wrong incentive. They're rejected and the finding is blocked.

## Mock LLM honesty
The mock is a rule-based simulation that receives the same `CONTEXT_JSON` a real model would. Its "v1" mode
reproduces documented failure patterns of a minimal prompt: fenced JSON, one-sided citations, gap-filling from general
knowledge, and claiming "active" for everything. That exercises the guardrails. Every output carries
`llm_is_mock: true`, the UI shows a MOCK badge, and evaluation reports carry a caveat.
