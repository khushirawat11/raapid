"""Tool 2: encounter eligibility check against the rules of the synthetic payer policy (DOC-007)."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any, Dict


class PolicyEligibilityCheck:
    name = "policy_eligibility_check"

    def __init__(self, path: Path):
        self.rules = json.loads(path.read_text(encoding="utf-8"))

    def run(self, encounter_type: str, service_date: str, provider_type: str) -> Dict[str, Any]:
        r = self.rules
        d = date.fromisoformat(service_date)  # raises ValueError on malformed input -> tool ERROR
        start, end = date.fromisoformat(r["service_period"]["start"]), date.fromisoformat(r["service_period"]["end"])

        def res(name, ok, detail):
            return {"rule": name, "passed": ok, "detail": detail, "policy_doc_id": r["policy_doc_id"],
                    "policy_quote": r["rules"][name]["quote"]}
        results = [
            res("service_date", start <= d <= end, f"service date {service_date}; policy period {start}..{end}"),
            res("encounter_type", encounter_type in r["eligible_encounter_types"], f"encounter type '{encounter_type}'"),
            res("provider_type", provider_type in r["acceptable_provider_types"], f"provider type '{provider_type}'"),
        ]
        return {"eligible": all(x["passed"] for x in results), "rule_results": results,
                "note": "Rule-based check against a synthetic policy excerpt; not a real eligibility determination."}
