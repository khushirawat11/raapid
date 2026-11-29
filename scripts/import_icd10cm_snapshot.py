"""P2D: import the official ICD-10-CM release into the repository as an immutable, checksummed snapshot.

Reads the three official zip files from a source directory (downloaded from the CDC NCHS server, see the URLs in the
manifest), extracts the code list and the Tabular XML, copies the code list into the snapshot folder, and writes
manifest.json with checksums, dates, attribution and licensing notes. Nothing is fetched over the network here.

Usage (from the repository root):
  .venv/bin/python scripts/import_icd10cm_snapshot.py --src <dir containing the three zips> [--force]

Refuses to overwrite an existing snapshot unless --force is given, so the imported file stays immutable by default.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "terminology" / "icd10cm" / "fy2027"
RELEASE = "FY2027"
BASE_URL = "https://ftp.cdc.gov/pub/Health_Statistics/NCHS/Publications/ICD10CM/2027/"
ZIPS = {
    "descriptions": "icd10cm-code-descriptions-2027.zip",
    "table_and_index": "icd10cm-table-and-index-2027.zip",
    "addenda": "icd10cm-addenda-2027.zip",
}
CODES_MEMBER = "icd10cm-code-descriptions-2027/icd10cm-codes-2027.txt"
TABULAR_MEMBER = "icd10cm-table-and-index-2027/icd10cm-tabular_-2027.xml"
DOWNLOAD_DATE = "2026-11-29"  # date the official zips were fetched into the scratch directory for this import


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_codes(text: str):
    """Fixed-width official code file: code in columns 1-7 (space padded), description from column 9."""
    codes, bad = {}, 0
    for line in text.splitlines():
        if not line.strip():
            continue
        code, desc = line[:7].strip(), line[8:].strip()
        if not code or not desc or code in codes:
            bad += 1
            continue
        codes[code] = desc
    return codes, bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, type=Path)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    if (OUT / "manifest.json").exists() and not args.force:
        sys.exit(f"snapshot already exists at {OUT}; use --force only to re-import a new release")
    OUT.mkdir(parents=True, exist_ok=True)

    zip_info = {}
    for key, name in ZIPS.items():
        p = args.src / name
        if not p.exists():
            sys.exit(f"missing official file: {p}")
        zip_info[key] = {"file": name, "url": BASE_URL + name, "bytes": p.stat().st_size, "sha256": sha256(p)}

    with zipfile.ZipFile(args.src / ZIPS["descriptions"]) as z:
        codes_text = z.read(CODES_MEMBER).decode("utf-8")
    codes, bad = parse_codes(codes_text)
    if bad:
        sys.exit(f"{bad} malformed or duplicate code lines; refusing to import")
    (OUT / "icd10cm-codes-2027.txt").write_bytes(codes_text.encode("utf-8"))

    with zipfile.ZipFile(args.src / ZIPS["table_and_index"]) as z:
        tabular = z.read(TABULAR_MEMBER)
    tab_path = OUT / "reference_icd10cm-tabular_-2027.xml.sha256.txt"
    tab_path.write_text(f"{hashlib.sha256(tabular).hexdigest()}  icd10cm-tabular_-2027.xml ({len(tabular)} bytes), "
                        f"from {ZIPS['table_and_index']}\n", encoding="utf-8")

    manifest = {
        "terminology": "ICD-10-CM",
        "release": RELEASE,
        "effective_period": "2026-10-01 to 2027-09-30 (encounters in this period)",
        "publisher": "U.S. National Center for Health Statistics (NCHS), Centers for Disease Control and Prevention; "
                     "CMS publishes the companion coding guidance",
        "download_date": DOWNLOAD_DATE,
        "import_date": dt.date.today().isoformat(),
        "source_zips": zip_info,
        "snapshot_file": {"name": "icd10cm-codes-2027.txt", "from": CODES_MEMBER,
                          "sha256": sha256(OUT / "icd10cm-codes-2027.txt"),
                          "bytes": (OUT / "icd10cm-codes-2027.txt").stat().st_size},
        "code_count": len(codes),
        "tabular_reference": {"name": "icd10cm-tabular_-2027.xml", "from": TABULAR_MEMBER,
                              "sha256": hashlib.sha256(tabular).hexdigest(), "bytes": len(tabular),
                              "use": "Source of the official Tabular notes quoted in subset_rules.json. Not loaded at runtime."},
        "attribution": ("ICD-10-CM code set and descriptions: U.S. National Center for Health Statistics, CDC, "
                        f"{RELEASE} release, downloaded from {BASE_URL}. Descriptions are reproduced unchanged."),
        "licensing_notes": [
            "The ICD-10-CM files are distributed by a U.S. federal agency. In the United States, federal government works "
            "are generally not subject to domestic copyright, but this has not been legally reviewed for this project.",
            "The World Health Organization holds copyright in the international ICD-10 classification. This snapshot is the "
            "US clinical modification (ICD-10-CM), not WHO ICD-10. Use outside the United States may be subject to other terms.",
            "No legal clearance for commercial use has been obtained. This file is for the synthetic prototype only.",
            "No CPT content (a separate AMA-copyrighted code set) is included in this snapshot, and no CPT code is used by the rules."
        ],
        "immutability": ("The snapshot is treated as immutable. The loader refuses to load it if the checksum of "
                         "icd10cm-codes-2027.txt differs from this manifest. A new release needs a new folder and a new manifest."),
        "not_included": ["Addenda text (the FY2027 code file already reflects the addenda)", "Index and drug tables"],
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"imported {len(codes)} codes into {OUT}")
    print("snapshot sha256", manifest["snapshot_file"]["sha256"])


if __name__ == "__main__":
    main()
