# ICD-10-CM FY2027 snapshot (P2D)

Synthetic-prototype use only. Not legally cleared for commercial use.

## What is here

| File | Purpose |
|---|---|
| `icd10cm-codes-2027.txt` | Official code list and descriptions, copied unchanged from the CDC NCHS release. Checked against `manifest.json` (SHA-256) before every use. |
| `manifest.json` | Source URLs, zip checksums, release, effective period, download and import dates, code count, attribution, licensing notes. |
| `reference_icd10cm-tabular_-2027.xml.sha256.txt` | Checksum of the official Tabular XML used to write `subset_rules.json`. The XML itself is not loaded at runtime. |
| `subset_rules.json` | The project's narrow reading of the official Tabular instructions for five concepts. Every code it names must exist in the code list (checked on load). `reviewed_by` is `null`. |

## Release

- Release: **FY2027 ICD-10-CM**, effective for encounters from 2026-10-01 to 2027-09-30.
- Source: U.S. National Center for Health Statistics (NCHS), CDC. Downloaded from `https://ftp.cdc.gov/pub/Health_Statistics/NCHS/Publications/ICD10CM/2027/`.
- Imported with `scripts/import_icd10cm_snapshot.py --src <folder with the three official zips>`. The script refuses to overwrite an existing snapshot unless `--force` is given.

## Licensing and attribution

- The ICD-10-CM files are published by a U.S. federal agency. Federal government works are generally not subject to domestic U.S. copyright. This has **not** been reviewed by counsel for this project.
- WHO holds copyright in the international ICD-10 classification. This snapshot is the **US clinical modification (ICD-10-CM)**, not WHO ICD-10. Use outside the United States may be subject to other terms.
- No legal clearance for commercial use has been obtained.
- No CPT content (a separate AMA-copyrighted code set) is included or used.

## Immutability

The loader (`backend/app/terminology/snapshot.py`) refuses the snapshot if the code file's checksum differs from the manifest, or if the code count differs. A changed file therefore gives `UNAVAILABLE`, or the labelled curated fallback. A new release needs a new folder and a new manifest.

## Limits of this subset

Only five concepts are covered: `diabetic_ckd`, `ckd`, `heart_failure`, `copd`, `acute_mi`. The rules are documented in `subset_rules.json` with reasons for inclusion and exclusion. Combination codes (I11, I12, I13), site-specific MI codes and uncertain-diagnosis coding are **not** assigned. Where they might apply, the result is `HUMAN_REVIEW_REQUIRED` with the reason.
