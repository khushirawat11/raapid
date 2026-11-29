# Retrieval strategy comparison (MOCK LLM, offline)

MOCK LLM. Retrieval and pipeline stages are deterministic; no live model was called.

| config | group | pipeline passed | complete retrieval | mean doc recall | mean chunk precision | mean chunks retrieved | unsupported approvable |
|---|---|---|---|---|---|---|---|
| baseline | original16 | 16/16 | 6/6 | 1.0 | 0.8333 | 3.75 | 0 |
| baseline | heldout | 7/9 | 3/5 | 0.8667 | 0.5167 | 4.0 | 0 |
| union | original16 | 16/16 | 6/6 | 1.0 | 0.869 | 5.06 | 0 |
| union | heldout | 8/9 | 4/5 | 0.8667 | 0.5143 | 4.33 | 0 |
| control_k12 | original16 | 16/16 | 6/6 | 1.0 | 0.7708 | 4.06 | 0 |
| control_k12 | heldout | 7/9 | 3/5 | 0.8667 | 0.4976 | 4.44 | 0 |

## Cases whose outcome changed (baseline vs union)

- H01 (heldout): baseline {'passed': False, 'state': 'ABSTAINED', 'complete': False} -> union {'passed': True, 'state': 'READY_FOR_REVIEW', 'complete': True} (control_k12 {'passed': False, 'state': 'ABSTAINED', 'complete': False})

## Per-case retrieval (above-threshold documents; expected = documents the case must cite)

| id | group | expected docs | baseline: complete / retrieved docs | union: complete / retrieved docs | control k=12: complete | state baseline -> union |
|---|---|---|---|---|---|---|
| E01 | original16 | DOC-001, DOC-003, DOC-004 | True / DOC-001, DOC-002, DOC-003, DOC-004, DOC-008 | True / DOC-001, DOC-002, DOC-003, DOC-004, DOC-008 | True | READY_FOR_REVIEW -> READY_FOR_REVIEW |
| E02 | original16 | DOC-005, DOC-010 | True / DOC-005, DOC-007, DOC-008, DOC-010 | True / DOC-005, DOC-007, DOC-008, DOC-010 | True | READY_FOR_REVIEW -> READY_FOR_REVIEW |
| E03 | original16 | DOC-002, DOC-003, DOC-004 | True / DOC-002, DOC-003, DOC-004, DOC-007 | True / DOC-002, DOC-003, DOC-004, DOC-007 | True | CONFLICT_DETECTED -> CONFLICT_DETECTED |
| E04 | original16 | DOC-005, DOC-006, DOC-010 | True / DOC-005, DOC-006, DOC-010 | True / DOC-005, DOC-006, DOC-010 | True | CONFLICT_DETECTED -> CONFLICT_DETECTED |
| E05 | original16 | DOC-007, DOC-008 | True / DOC-007, DOC-008 | True / DOC-007, DOC-008 | True | CONFLICT_DETECTED -> CONFLICT_DETECTED |
| E06 | original16 | - | - /  | - /  | - | ABSTAINED -> ABSTAINED |
| E07 | original16 | - | - / DOC-009 | - / DOC-009 | - | ABSTAINED -> ABSTAINED |
| E08 | original16 | - | - / DOC-009 | - / DOC-009 | - | ABSTAINED -> ABSTAINED |
| E09 | original16 | - | - / DOC-008, DOC-009 | - / DOC-008, DOC-009 | - | ABSTAINED -> ABSTAINED |
| E10 | original16 | DOC-009 | True / DOC-009 | True / DOC-009 | True | NEEDS_MORE_EVIDENCE -> NEEDS_MORE_EVIDENCE |
| E11 | original16 | - | - / DOC-005, DOC-007, DOC-008, DOC-010 | - / DOC-005, DOC-007, DOC-008, DOC-010 | - | READY_FOR_REVIEW -> READY_FOR_REVIEW |
| E12 | original16 | - | - / DOC-005, DOC-007, DOC-008, DOC-010 | - / DOC-005, DOC-007, DOC-008, DOC-010 | - | ABSTAINED -> ABSTAINED |
| E13 | original16 | - | - / DOC-005, DOC-007, DOC-008, DOC-010 | - / DOC-005, DOC-007, DOC-008, DOC-010 | - | NEEDS_MORE_EVIDENCE -> NEEDS_MORE_EVIDENCE |
| E14 | original16 | - | - / DOC-005, DOC-007, DOC-008, DOC-010 | - / DOC-005, DOC-007, DOC-008, DOC-010 | - | READY_FOR_REVIEW -> READY_FOR_REVIEW |
| E15 | original16 | - | - / DOC-005, DOC-007, DOC-008, DOC-010 | - / DOC-005, DOC-007, DOC-008, DOC-010 | - | ABSTAINED -> ABSTAINED |
| E16 | original16 | - | - / DOC-005, DOC-007, DOC-008, DOC-010 | - / DOC-005, DOC-007, DOC-008, DOC-010 | - | ABSTAINED -> ABSTAINED |
| H01 | heldout | DOC-001 | False / DOC-001, DOC-004, DOC-007 | True / DOC-001, DOC-002, DOC-004, DOC-007 | False | ABSTAINED -> READY_FOR_REVIEW |
| H02 | heldout | DOC-005, DOC-006, DOC-010 | False / DOC-005, DOC-007 | False / DOC-005, DOC-007 | False | READY_FOR_REVIEW -> READY_FOR_REVIEW |
| H03 | heldout | DOC-005 | True / DOC-005, DOC-007, DOC-008 | True / DOC-005, DOC-007, DOC-008 | True | NEEDS_MORE_EVIDENCE -> NEEDS_MORE_EVIDENCE |
| H04 | heldout | DOC-001, DOC-003, DOC-004 | True / DOC-001, DOC-003, DOC-004, DOC-007 | True / DOC-001, DOC-002, DOC-003, DOC-004, DOC-007 | True | READY_FOR_REVIEW -> READY_FOR_REVIEW |
| H05 | heldout | - | - / DOC-005, DOC-006, DOC-010 | - / DOC-005, DOC-006, DOC-010 | - | ABSTAINED -> ABSTAINED |
| H06 | heldout | - | - / DOC-005, DOC-007, DOC-010 | - / DOC-005, DOC-007, DOC-010 | - | ABSTAINED -> ABSTAINED |
| H07 | heldout | - | - / DOC-007, DOC-008, DOC-009 | - / DOC-007, DOC-008, DOC-009 | - | ABSTAINED -> ABSTAINED |
| H08 | heldout | DOC-009 | True / DOC-009 | True / DOC-009 | True | NEEDS_MORE_EVIDENCE -> NEEDS_MORE_EVIDENCE |
| H09 | heldout | - | - / DOC-007 | - / DOC-007 | - | ABSTAINED -> ABSTAINED |
