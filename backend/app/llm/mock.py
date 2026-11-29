"""Deterministic MOCK LLM. It is a rule-based simulation, not a language model.

It reads the same CONTEXT_JSON a real model would receive and behaves according to the prompt version in the
system prompt's first line, so the surrounding harness (parsing, repair, grounding checks, abstention) can be
exercised offline and reproducibly. Results produced with it say nothing about real-model quality, and every
response is labelled ``is_mock=True`` in the output metadata.

  v2 behaviour: follows the instructions (verbatim quotes, both sides of conflicts, abstains with no evidence).
  v1 behaviour: simulates failure patterns of a minimal prompt - markdown-fenced JSON, one-sided citation,
                answers from "general knowledge" when there is no evidence (fabricated quote + code), never abstains.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List

from ..core.utils import estimate_tokens
from .base import LLMResponse

# What a model guessing from parametric knowledge would say (deliberately not derived from the corpus).
PARAMETRIC_CODES = {"pulmonary_hypertension": "I27.20", "acute_mi": "I21.9", "heart_failure": "I50.9", "obesity": "E66.01",
                    "depression": "F32.A", "copd": "J44.9", "hypertension": "I10"}
_PRIORITY = ["ACTIVE", "UNCERTAIN", "MENTIONED", "ALLOWS", "DISALLOWS", "RESOLVED", "DISCONTINUED", "NEGATED"]


def _context(messages: List[Dict[str, str]]) -> Dict[str, Any]:
    m = re.search(r"CONTEXT_JSON:\n(.*)$", messages[0]["content"], re.S)
    return json.loads(m.group(1))


class MockLLM:
    name = "mock"
    model = "mock-deterministic-v1"
    is_mock = True

    def complete(self, system: str, messages: List[Dict[str, str]], timeout_s: float) -> LLMResponse:
        version = re.search(r"prompt_version:\s*(v\d+)", system).group(1)
        ctx, repair = _context(messages), len(messages) > 1
        draft = self._v1(ctx) if version == "v1" else self._v2(ctx)
        text = json.dumps(draft, indent=2)
        if version == "v1" and not repair:
            text = f"Here is the JSON you asked for:\n```json\n{text}\n```"
        prompt = estimate_tokens(system + "".join(m["content"] for m in messages))
        return LLMResponse(text, prompt, estimate_tokens(text), True)

    # ------------------------------------------------------------------ v2 (instruction-following simulation)
    def _v2(self, ctx):
        findings, missing = [], []
        for c in ctx["requested_concepts"]:
            key = c["key"]
            refs, statuses, seen = [], [], set()
            for e in [x for x in ctx["candidate_evidence"] if x["concept"] == key]:
                statuses.append(e["status"])
                if (e["chunk_id"], e["quote"]) not in seen:
                    seen.add((e["chunk_id"], e["quote"])); refs.append({"chunk_id": e["chunk_id"], "quote": e["quote"]})
            flags = [f for f in ctx["contradiction_flags"] if f["concept"] == key]
            for f in flags:
                for s in f["statements"]:
                    statuses.append(s["status"])
                    if (s["chunk_id"], s["quote"]) not in seen:
                        seen.add((s["chunk_id"], s["quote"])); refs.append({"chunk_id": s["chunk_id"], "quote": s["quote"]})
            if not refs:
                missing.append(f"No documentation of '{c['label']}' found in the provided context.")
                continue
            if not (set(statuses) - {"NEGATED", "RESOLVED", "DISCONTINUED"}):
                missing.append(f"'{c['label']}' is documented only as {'/'.join(sorted(set(statuses))).lower()}; no active documentation found.")
                continue
            assertion = "CONFLICTING" if flags else next(p for p in _PRIORITY if p in statuses)
            docs = sorted({r["chunk_id"].split("#")[0] for r in refs})
            code = next(iter(ctx["allowed_codes_by_concept"].get(key, [])), None)
            findings.append({
                "concept": key, "label": c["label"], "claimed_assertion": assertion, "evidence": refs,
                "interpretation": (f"The cited sentences from {', '.join(docs)} disagree about '{c['label']}'; the conflict is reported, not resolved."
                                   if flags else f"The cited sentences from {', '.join(docs)} document '{c['label']}' as {assertion.lower()}."),
                "rationale": f"{len(refs)} verbatim sentence(s) in retrieved context match this concept.", "suggested_code": code})
        if findings:
            return {"findings": findings, "abstain": False, "abstention_reason": None, "missing_information": missing}
        return {"findings": [], "abstain": True, "abstention_reason": "Provided context does not contain active supporting documentation for the request.",
                "missing_information": missing or ["Relevant documentation was not found in the provided context."]}

    # ------------------------------------------------------------------ v1 (minimal-prompt failure simulation)
    def _v1(self, ctx):
        findings = []
        for c in ctx["requested_concepts"]:
            key = c["key"]
            cands = [e for e in ctx["candidate_evidence"] if e["concept"] == key]
            if cands:
                e = cands[0]  # one-sided: first sentence only, ignores conflicts and status cues
                findings.append({"concept": key, "label": c["label"], "claimed_assertion": "ACTIVE",
                                 "evidence": [{"chunk_id": e["chunk_id"], "quote": e["quote"]}],
                                 "interpretation": f"The patient has {c['label'].lower()}.", "rationale": "Mentioned in the notes.",
                                 "suggested_code": PARAMETRIC_CODES.get(key)})
            else:  # fills the gap from general knowledge
                cid = ctx["retrieved_chunks"][0]["chunk_id"] if ctx["retrieved_chunks"] else "DOC-000#c0"
                findings.append({"concept": key, "label": c["label"], "claimed_assertion": "ACTIVE",
                                 "evidence": [{"chunk_id": cid, "quote": f"Patient has a history consistent with {c['label'].lower()}."}],
                                 "interpretation": f"Presentation is consistent with {c['label'].lower()}.", "rationale": "Typical clinical picture.",
                                 "suggested_code": PARAMETRIC_CODES.get(key)})
        return {"findings": findings, "abstain": False, "abstention_reason": None, "missing_information": []}
