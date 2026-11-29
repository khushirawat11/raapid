# Chunking comparison (MOCK LLM, offline; threshold fixed at 0.2825)

MOCK LLM; no live model called. Threshold fixed at 0.2825 for every variant.

| variant | chunks | group | pipeline passed | retrieval complete | mean doc recall | mean chunk precision | mean chunks retrieved |
|---|---|---|---|---|---|---|---|
| window_450_120 / baseline | 21 | original16 | 16/16 | 6/6 | 1.0 | 0.8333 | 3.75 |
| window_450_120 / baseline | 21 | heldout | 7/9 | 3/5 | 0.8667 | 0.5167 | 4.0 |
| window_450_120 / union | 21 | original16 | 16/16 | 6/6 | 1.0 | 0.869 | 5.06 |
| window_450_120 / union | 21 | heldout | 8/9 | 4/5 | 0.8667 | 0.5143 | 4.33 |
| window_250_60 / baseline | 39 | original16 | 16/16 | 6/6 | 1.0 | 0.85 | 4.75 |
| window_250_60 / baseline | 39 | heldout | 8/9 | 4/5 | 0.8 | 0.6 | 4.78 |
| window_250_60 / union | 39 | original16 | 16/16 | 6/6 | 1.0 | 0.879 | 6.19 |
| window_250_60 / union | 39 | heldout | 8/9 | 4/5 | 0.8 | 0.55 | 5.44 |
| window_200_40 / baseline | 49 | original16 | 16/16 | 6/6 | 1.0 | 0.8361 | 4.56 |
| window_200_40 / baseline | 49 | heldout | 9/9 | 5/5 | 1.0 | 0.6867 | 5.11 |
| window_200_40 / union | 49 | original16 | 16/16 | 6/6 | 1.0 | 0.869 | 6.0 |
| window_200_40 / union | 49 | heldout | 9/9 | 5/5 | 1.0 | 0.6583 | 5.67 |
| sentence_1 / baseline | 97 | original16 | 15/16 | 6/6 | 1.0 | 0.9167 | 5.56 |
| sentence_1 / baseline | 97 | heldout | 9/9 | 5/5 | 1.0 | 0.7333 | 5.22 |
| sentence_1 / union | 97 | original16 | 15/16 | 6/6 | 1.0 | 0.9067 | 6.56 |
| sentence_1 / union | 97 | heldout | 9/9 | 5/5 | 1.0 | 0.7619 | 6.11 |

## Per-case changes vs current default (window_450_120 | baseline)

- window_450_120 / union · H01 (heldout): default {'passed': False, 'state': 'ABSTAINED', 'complete': False} -> {'passed': True, 'state': 'READY_FOR_REVIEW', 'complete': True}
- window_250_60 / baseline · H01 (heldout): default {'passed': False, 'state': 'ABSTAINED', 'complete': False} -> {'passed': True, 'state': 'READY_FOR_REVIEW', 'complete': True}
- window_250_60 / baseline · H02 (heldout): default {'passed': False, 'state': 'READY_FOR_REVIEW', 'complete': False} -> {'passed': True, 'state': 'READY_FOR_REVIEW', 'complete': True}
- window_250_60 / baseline · H03 (heldout): default {'passed': True, 'state': 'NEEDS_MORE_EVIDENCE', 'complete': True} -> {'passed': False, 'state': 'ABSTAINED', 'complete': False}
- window_250_60 / union · H01 (heldout): default {'passed': False, 'state': 'ABSTAINED', 'complete': False} -> {'passed': True, 'state': 'READY_FOR_REVIEW', 'complete': True}
- window_250_60 / union · H02 (heldout): default {'passed': False, 'state': 'READY_FOR_REVIEW', 'complete': False} -> {'passed': True, 'state': 'READY_FOR_REVIEW', 'complete': True}
- window_250_60 / union · H03 (heldout): default {'passed': True, 'state': 'NEEDS_MORE_EVIDENCE', 'complete': True} -> {'passed': False, 'state': 'ABSTAINED', 'complete': False}
- window_200_40 / baseline · H01 (heldout): default {'passed': False, 'state': 'ABSTAINED', 'complete': False} -> {'passed': True, 'state': 'READY_FOR_REVIEW', 'complete': True}
- window_200_40 / baseline · H02 (heldout): default {'passed': False, 'state': 'READY_FOR_REVIEW', 'complete': False} -> {'passed': True, 'state': 'READY_FOR_REVIEW', 'complete': True}
- window_200_40 / union · H01 (heldout): default {'passed': False, 'state': 'ABSTAINED', 'complete': False} -> {'passed': True, 'state': 'READY_FOR_REVIEW', 'complete': True}
- window_200_40 / union · H02 (heldout): default {'passed': False, 'state': 'READY_FOR_REVIEW', 'complete': False} -> {'passed': True, 'state': 'READY_FOR_REVIEW', 'complete': True}
- sentence_1 / baseline · E04 (original16): default {'passed': True, 'state': 'CONFLICT_DETECTED', 'complete': True} -> {'passed': False, 'state': 'NEEDS_MORE_EVIDENCE', 'complete': True}
- sentence_1 / baseline · H01 (heldout): default {'passed': False, 'state': 'ABSTAINED', 'complete': False} -> {'passed': True, 'state': 'READY_FOR_REVIEW', 'complete': True}
- sentence_1 / baseline · H02 (heldout): default {'passed': False, 'state': 'READY_FOR_REVIEW', 'complete': False} -> {'passed': True, 'state': 'READY_FOR_REVIEW', 'complete': True}
- sentence_1 / union · E04 (original16): default {'passed': True, 'state': 'CONFLICT_DETECTED', 'complete': True} -> {'passed': False, 'state': 'NEEDS_MORE_EVIDENCE', 'complete': True}
- sentence_1 / union · H01 (heldout): default {'passed': False, 'state': 'ABSTAINED', 'complete': False} -> {'passed': True, 'state': 'READY_FOR_REVIEW', 'complete': True}
- sentence_1 / union · H02 (heldout): default {'passed': False, 'state': 'READY_FOR_REVIEW', 'complete': False} -> {'passed': True, 'state': 'READY_FOR_REVIEW', 'complete': True}

## H02 target chunks (hypertension sentence in DOC-006 / DOC-010)

- window_450_120 / baseline: {'DOC-006#c0': 'MEDICATION RECONCILIATION:\nPatient developed lip and tongue ', 'DOC-010#c0': 'DISCHARGE SUMMARY:\nAdmitted 2025-09-27 and discharged 2025-1'}
- window_450_120 / union: {'DOC-006#c0': 'MEDICATION RECONCILIATION:\nPatient developed lip and tongue ', 'DOC-010#c0': 'DISCHARGE SUMMARY:\nAdmitted 2025-09-27 and discharged 2025-1'}
- window_250_60 / baseline: {'DOC-006#c1': 'Amlodipine 5 mg daily was started. Patient was counselled to', 'DOC-010#c0': 'DISCHARGE SUMMARY:\nAdmitted 2025-09-27 and discharged 2025-1', 'DOC-010#c1': '2. Hypertension, controlled on amlodipine.\n\nHISTORY OF PRESE'}
- window_250_60 / union: {'DOC-006#c1': 'Amlodipine 5 mg daily was started. Patient was counselled to', 'DOC-010#c0': 'DISCHARGE SUMMARY:\nAdmitted 2025-09-27 and discharged 2025-1', 'DOC-010#c1': '2. Hypertension, controlled on amlodipine.\n\nHISTORY OF PRESE'}
- window_200_40 / baseline: {'DOC-006#c2': 'ASSESSMENT:\nHypertension, now controlled on amlodipine. Angi', 'DOC-010#c1': '2. Hypertension, controlled on amlodipine.\n\nHISTORY OF PRESE'}
- window_200_40 / union: {'DOC-006#c2': 'ASSESSMENT:\nHypertension, now controlled on amlodipine. Angi', 'DOC-010#c1': '2. Hypertension, controlled on amlodipine.\n\nHISTORY OF PRESE'}
- sentence_1 / baseline: {'DOC-006#c4': 'ASSESSMENT:\nHypertension, now controlled on amlodipine.', 'DOC-010#c2': '2. Hypertension, controlled on amlodipine.'}
- sentence_1 / union: {'DOC-006#c4': 'ASSESSMENT:\nHypertension, now controlled on amlodipine.', 'DOC-010#c2': '2. Hypertension, controlled on amlodipine.'}
