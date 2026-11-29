import json

from app.agents.generation import generate, parse_draft
from app.agents.validation import ground_draft
from app.core.errors import LLMRateLimitError, LLMTimeoutError
from app.llm.base import LLMResponse
from app.schemas.draft import LLMDraft
from tests.conftest import make_settings

GOOD = {"findings": [], "abstain": True, "abstention_reason": "none", "missing_information": []}


class Scripted:
    name, model, is_mock = "scripted", "s", True

    def __init__(self, replies):
        self.replies, self.calls = list(replies), 0

    def complete(self, system, messages, timeout_s):
        self.calls += 1
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return LLMResponse(r, 10, 5, True)


def run(replies, **kw):
    p = Scripted(replies)
    sleeps = []
    out = generate(p, "sys", "fix: {errors}", {"x": 1}, make_settings(**kw), sleep=sleeps.append)
    return p, out, sleeps


def test_parse_rejects_fences_partial_and_extra_fields():
    assert parse_draft("```json\n" + json.dumps(GOOD) + "\n```")[0] is None
    assert parse_draft(json.dumps(GOOD)[:20])[0] is None
    d, errs = parse_draft(json.dumps({**GOOD, "confidence": 0.99}))
    assert d is None and any("confidence" in e for e in errs)
    d, errs = parse_draft(json.dumps({"abstain": True}))
    assert d is None and any("findings" in e for e in errs)
    assert parse_draft(json.dumps(GOOD))[0] is not None


def test_repair_path_recovers():
    p, out, _ = run(["{bad", json.dumps(GOOD)])
    assert out.draft is not None and out.repair_attempts == 1 and not out.first_attempt_valid and p.calls == 2


def test_repair_is_bounded():
    p, out, _ = run(["{bad"] * 10, llm_max_repair_attempts=2)
    assert out.draft is None and out.error_code == "SCHEMA_VALIDATION_FAILED" and p.calls == 3


def test_rate_limit_exponential_backoff_then_success():
    p, out, sleeps = run([LLMRateLimitError(), LLMRateLimitError(), json.dumps(GOOD)], backoff_base_s=0.5, backoff_max_s=4)
    assert out.draft is not None and out.transport_retries == 2
    assert 0.4 <= sleeps[0] <= 0.6 and 0.8 <= sleeps[1] <= 1.2  # exponential schedule with +-20% jitter


def test_timeout_retries_are_bounded():
    p, out, sleeps = run([LLMTimeoutError()] * 10, llm_max_transport_retries=3, backoff_base_s=1, backoff_max_s=2)
    assert out.draft is None and out.error_code == "LLM_TIMEOUT" and p.calls == 4
    assert [round(x) for x in sleeps] == [1, 2, 2] or all(0.8 * b <= x <= 1.2 * b for x, b in zip(sleeps, [1, 2, 2]))


def _draft(chunk_id, quote, concept="copd", code=None):
    return LLMDraft.model_validate({"findings": [{"concept": concept, "label": "finding", "claimed_assertion": "ACTIVE",
                                                  "evidence": [{"chunk_id": chunk_id, "quote": quote}], "interpretation": "i",
                                                  "rationale": "r", "suggested_code": code}], "abstain": False, "missing_information": []})


def test_fabricated_quote_is_rejected_and_blocked(state):
    g = ground_draft(_draft("DOC-005#c0", "Patient has severe COPD requiring home oxygen."), state.store, {"DOC-005#c0"}, "P-1002", {}, [], {})
    assert not g.evidence[0].verified and g.findings[0].coverage.value == "UNSUPPORTED" and not g.findings[0].approvable


def test_invented_chunk_and_out_of_context_and_cross_patient_rejected(state):
    q = "Chronic obstructive pulmonary disease, moderate severity, ongoing symptoms."
    assert ground_draft(_draft("DOC-555#c9", q), state.store, {"DOC-555#c9"}, "P-1002", {}, [], {}).evidence[0].verification_note.startswith("chunk_id does not exist")
    assert "not part of the context" in ground_draft(_draft("DOC-005#c0", q), state.store, set(), "P-1002", {}, [], {}).evidence[0].verification_note
    assert "different patient" in ground_draft(_draft("DOC-005#c0", q), state.store, {"DOC-005#c0"}, "P-1001", {}, [], {}).evidence[0].verification_note


def test_verbatim_quote_verified_with_offsets_and_whitespace_tolerance(state):
    q = "Chronic   obstructive pulmonary disease,\nmoderate severity, ongoing symptoms."
    g = ground_draft(_draft("DOC-005#c0", q), state.store, {"DOC-005#c0"}, "P-1002", {}, [], {})
    e = g.evidence[0]
    assert e.verified and state.documents["DOC-005"].text[e.char_start:e.char_end].startswith("Chronic obstructive")
    assert g.findings[0].coverage.value == "SUPPORTED"


def test_model_code_not_from_tool_is_discarded(state):
    q = "Chronic obstructive pulmonary disease, moderate severity, ongoing symptoms."
    g = ground_draft(_draft("DOC-005#c0", q, code="J44.0"), state.store, {"DOC-005#c0"}, "P-1002", {}, [], {"copd": ("tc_1", {"candidates": []})})
    assert not g.codes and any("J44.0" in e for e in g.events) and g.stats.codes_rejected == 1


def test_model_claimed_status_overridden_by_evidence(state):
    q = "Myocardial infarction ruled out by serial troponin testing."
    g = ground_draft(_draft("DOC-009#c1", q, concept="acute_mi", code="I21.9"), state.store, {"DOC-009#c1"}, "P-1003", {}, [], {})
    f = g.findings[0]
    assert f.assertion.value == "NEGATED" and f.coverage.value == "UNSUPPORTED" and not g.codes
