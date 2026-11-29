# Retrieval comparison (actual run, prompt v2, MOCK LLM)

Same 16 evaluation cases for every row; thresholds calibrated on a disjoint set (`scripts/calibrate_thresholds.py`).

| config | threshold | cases_passed | retrieval_precision_at_k | retrieval_recall_at_k | probe_recall_at_k | probe_mrr | citation_precision | citation_recall | unsupported_claim_rate_final | abstention_recall | avg_retrieval_ms | startup_s | failed_cases |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| lexical (legacy hand-tuned 0.12) | 0.120 | 16 | 1.000 | 0.867 | 0.433 | 0.500 | 1.000 | 1.000 | 0.000 | 1.000 | 0.050 | 0.000 |  |
| lexical (calibrated) | 0.046 | 16 | 0.787 | 1.000 | 0.967 | 0.900 | 1.000 | 1.000 | 0.000 | 1.000 | 0.090 | 0.000 |  |
| neural all-MiniLM-L6-v2 | 0.282 | 16 | 0.800 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 1.880 | 0.370 |  |
| neural bge-small-en-v1.5 | 0.643 | 16 | 0.817 | 1.000 | 0.950 | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 3.530 | 0.310 |  |
| neural bge-base-en-v1.5 | 0.590 | 16 | 0.867 | 1.000 | 0.950 | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 7.830 | 0.920 |  |
| hybrid all-MiniLM-L6-v2 | 0.169 | 16 | 0.833 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 1.970 | 0.160 |  |
| hybrid bge-small-en-v1.5 | 0.365 | 16 | 0.860 | 1.000 | 0.917 | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 2.850 | 0.290 |  |
| hybrid bge-base-en-v1.5 | 0.330 | 16 | 0.840 | 1.000 | 0.950 | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 10.710 | 0.990 |  |
