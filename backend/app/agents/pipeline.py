"""Nine explicit stages with typed boundaries. Each stage's outcome is recorded in ``stage_trace``.

 1 query understanding   2 evidence retrieval     3 evidence extraction   4 contradiction detection
 5 tool invocation       6 response generation    7 JSON validation (+ grounding)
 8 confidence & abstention assessment             9 human-review decision
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from ..core.config import Settings
from ..core.errors import ClinSureError
from ..core.logging import log_event
from ..core.utils import estimate_cost, new_id
from ..knowledge.concepts import CONCEPTS, REGISTRY_VERSION
from ..llm.base import LLMProvider
from ..llm.faults import FaultPlan
from ..retrieval.retriever import Retriever
from ..retrieval.vector_store import InMemoryVectorStore
from ..schemas.models import (AbstentionCode, AbstentionReason, AssertionStatus as A, CandidateCode, CaseResult, ConceptKind, ContradictionFlag,
                              ErrorInfo, EvidenceItem, Finding, ProcessingMetadata, ProcessingStatus, QueryIntent, RetrievalResult,
                              ReviewState, SourceDocument, StageRecord, TokenUsage, ToolResult, ToolStatus, AnalyzeRequest, DraftStats)
from ..tools.runner import ToolRunner
from . import assessment as asm
from .contradiction import detect_contradictions
from .evidence_extraction import extract_candidates
from .gaps import coding_documentation_notes, derive_code_lookups, derive_gaps
from ..terminology.specificity import guard_snippets
from .reasoning import build_reasoning
from .generation import generate, load_prompt
from .query_understanding import understand
from .validation import ground_draft
from ..retrieval.p2b import hit_used


_FAILURE_MESSAGES = {
    "LLM_RATE_LIMITED": "The LLM provider rate limit was reached and the bounded retries were exhausted. No model output was produced, so nothing was checked or suggested. Retry later.",
    "LLM_TIMEOUT": "The LLM provider timed out or was unavailable after bounded retries. No model output was produced.",
    "LLM_AUTH_ERROR": "The LLM provider rejected the API key. Check the server configuration. No model output was produced.",
    "LLM_REFUSAL": "The LLM provider declined to answer this request. No output was produced.",
    "SCHEMA_VALIDATION_FAILED": "The model returned output that failed schema validation after the repair attempts. No output was accepted.",
    "LLM_ERROR": "The LLM provider returned an error. No model output was produced.",
}


def _failure_message(code: str, gen) -> str:
    msg = _FAILURE_MESSAGES.get(code, "The LLM step failed. No output was accepted.")
    rl = getattr(gen, "rate_limit", None) if gen else None
    if code == "LLM_RATE_LIMITED" and rl and rl.get("quota_kind") == "per_day":
        msg = "The daily Gemini quota is exhausted. Retrying cannot help until it resets. No model output was produced."
    return msg


@dataclass
class Services:
    settings: Settings
    store: InMemoryVectorStore
    retriever: Retriever
    documents: Dict[str, SourceDocument]
    llm: LLMProvider
    icd: Any
    policy: Any


class Pipeline:
    def __init__(self, svc: Services, sleep: Callable[[float], None] = time.sleep, capture_debug: bool = False):
        self.svc, self.sleep, self.capture_debug = svc, sleep, capture_debug

    def run(self, req: AnalyzeRequest, request_id: str) -> CaseResult:
        s = self.svc.settings
        t0 = time.perf_counter()
        version = req.prompt_version or s.prompt_version
        fault_name = req.fault if (req.fault and s.enable_fault_injection) else None
        plan = FaultPlan(fault_name, s.tool_timeout_s)
        llm = plan.wrap_llm(self.svc.llm)
        trace: List[StageRecord] = []
        events: List[str] = []
        st: Dict[str, Any] = dict(retrieval=None, flags=[], tools=[], findings=[], evidence=[], codes=[], missing=[], gen=None,
                                  draft_stats=None, abstention=None, error=None, status=ProcessingStatus.COMPLETED)

        def stage(name: str, fn: Callable[[], Tuple[str, str]]):
            t = time.perf_counter()
            try:
                status, summary = fn()
            except Exception as exc:  # recorded, then re-raised to the stage-specific handler
                trace.append(StageRecord(stage=name, status="FAILED", duration_ms=round((time.perf_counter() - t) * 1000, 1), summary=type(exc).__name__))
                raise
            trace.append(StageRecord(stage=name, status=status, duration_ms=round((time.perf_counter() - t) * 1000, 1), summary=summary))

        def skipped(name: str, why: str):
            trace.append(StageRecord(stage=name, status="SKIPPED", duration_ms=0.0, summary=why))

        log_event("pipeline_start", prompt_version=version, fault=fault_name, query_len=len(req.query))
        # ---- 1 query understanding
        qu = None
        def s1():
            nonlocal qu
            qu = understand(req.query, req.patient_id)
            return "OK", f"intent={qu.intent.value}; concepts={[c.key for c in qu.concepts]}; patient={qu.patient_id}"
        stage("1_query_understanding", s1)
        concepts = [CONCEPTS[c.key] for c in qu.concepts]
        top_k, thr = req.top_k or s.top_k, req.threshold if req.threshold is not None else s.similarity_threshold
        candidates: List[EvidenceItem] = []
        context_chunks: Dict[str, Any] = {}
        icd_by_concept: Dict[str, Tuple[str, dict]] = {}
        gen = None
        debug_ctx = None
        pre_abstain: Optional[AbstentionReason] = None

        # ---- 2 retrieval
        try:
            def s2():
                plan.retrieval_hook()
                if s.retrieval_strategy == "p2b":
                    st["retrieval"] = self.svc.retriever.retrieve_p2b(qu.normalized_query, concepts, qu.intent, qu.patient_id, top_k, thr, strict_scope=True)
                elif s.retrieval_strategy == "union" and concepts and qu.intent == QueryIntent.CONDITION_EVIDENCE:
                    st["retrieval"] = self.svc.retriever.retrieve_union(
                        [qu.normalized_query, " ; ".join(c.label for c in qu.concepts)], qu.patient_id, top_k, thr, strict_scope=True)
                else:
                    st["retrieval"] = self.svc.retriever.retrieve(qu.normalized_query, qu.patient_id, top_k, thr, strict_scope=True)
                r: RetrievalResult = st["retrieval"]
                return "OK", f"{r.num_above_threshold}/{len(r.hits)} chunks above threshold {thr}"
            stage("2_evidence_retrieval", s2)
        except ClinSureError as e:
            st["status"], st["error"] = ProcessingStatus.FAILED, ErrorInfo(code=e.code, message=e.safe_message, stage="2_evidence_retrieval", retryable=True)
            st["abstention"] = AbstentionReason(code=AbstentionCode.PIPELINE_FAILURE, message="Retrieval failed; no answer was produced.")
        except Exception:
            st["status"], st["error"] = ProcessingStatus.FAILED, ErrorInfo(code="RETRIEVAL_FAILURE", message="Retrieval backend failed.", stage="2_evidence_retrieval", retryable=True)
            st["abstention"] = AbstentionReason(code=AbstentionCode.PIPELINE_FAILURE, message="Retrieval failed; no answer was produced.")

        # ---- abstention gates (LLM is never called when these fire)
        if st["error"] is None:
            r = st["retrieval"]
            if concepts and qu.intent != QueryIntent.POLICY_QUESTION and not qu.patient_id:
                pre_abstain = AbstentionReason(code=AbstentionCode.PATIENT_NOT_SPECIFIED, message="A clinical question needs a patient context. Select a patient or include a patient id.")
            elif r.num_above_threshold == 0:
                pre_abstain = AbstentionReason(code=AbstentionCode.EMPTY_RETRIEVAL, message=f"No chunk in the ingested corpus scored above the similarity threshold ({round(thr, 4)}); the question cannot be answered from the documents.")
            elif not concepts:
                pre_abstain = AbstentionReason(code=AbstentionCode.NO_SUPPORTED_CONCEPT, message="The question does not map to a concept this system can verify against evidence, so it will not answer from general knowledge.")
            if pre_abstain:
                st["abstention"] = pre_abstain
                for n in ("3_evidence_extraction", "4_contradiction_detection", "5_tool_invocation", "6_response_generation", "7_json_validation"):
                    skipped(n, f"Skipped: {pre_abstain.code.value}")

        if st["error"] is None and pre_abstain is None:
            r = st["retrieval"]
            scores = {h.chunk.chunk_id: h.score for h in r.hits}
            # ---- 3 extraction
            def s3():
                # Scope guard: only the selected patient's chart plus patient-less policy/guideline documents may
                # become evidence. (Found by eval E05: an unscoped policy question pulled a P-1001 note into context.)
                in_scope = [h.chunk for h in r.hits if hit_used(h) and h.chunk.patient_id in (None, qu.patient_id)]
                candidates.extend(extract_candidates(in_scope, concepts, scores, self.svc.documents))
                return "OK", f"{len(candidates)} candidate sentence(s) from {len(in_scope)} in-scope chunk(s)"
            stage("3_evidence_extraction", s3)
            # ---- 4 contradictions
            def s4():
                st["flags"] = detect_contradictions(self.svc.store, concepts, qu.patient_id)
                return "OK", f"{len(st['flags'])} contradiction flag(s)"
            stage("4_contradiction_detection", s4)
            flags: List[ContradictionFlag] = st["flags"]
            for h in r.hits:
                if hit_used(h) and h.chunk.patient_id in (None, qu.patient_id):
                    context_chunks[h.chunk.chunk_id] = h.chunk
            for f in flags:
                for stmt in f.statements:
                    context_chunks.setdefault(stmt.chunk_id, self.svc.store.get(stmt.chunk_id))
            # ---- 5 tools
            runner = ToolRunner({"icd10_lookup": self.svc.icd, "policy_eligibility_check": self.svc.policy}, s.tool_timeout_s, s.tool_max_retries, plan.tool_hook)
            def s5():
                tools: List[ToolResult] = st["tools"]
                active = {A.ACTIVE, A.MENTIONED, A.UNCERTAIN}
                # P2D: hypertension sentences from the patient's whole record (not only retrieved chunks) for combination-code guards
                guard = guard_snippets([d.text for d in self.svc.documents.values() if d.patient_id in (None, qu.patient_id)])
                for c in concepts:
                    if c.kind != ConceptKind.CONDITION:
                        continue
                    ev = [e for e in candidates if e.concept_key == c.key and e.assertion in active]
                    if not ev:
                        continue
                    tr = runner.execute("icd10_lookup", "Lookup result only; not validated clinical coding.", concept_label=c.label,
                                        evidence_text=" ".join(e.quote for e in ev)[:900], concept_key=c.key,
                                        evidence=[e.quote for e in ev if e.assertion != A.UNCERTAIN],
                                        uncertain=[e.quote for e in ev if e.assertion == A.UNCERTAIN], context=guard,
                                        conflict=any(f.concept_key == c.key for f in flags))
                    tools.append(tr)
                    if tr.status == ToolStatus.OK:
                        icd_by_concept[c.key] = (tr.tool_call_id, tr.output)
                    else:
                        st["missing"].append(f"ICD-10 lookup for '{c.label}' did not complete ({tr.status.value}); no candidate codes are available.")
                docs = []
                for e in candidates:
                    if e.assertion in active and e.doc_id not in docs and self.svc.documents[e.doc_id].source_metadata.get("encounter_type"):
                        docs.append(e.doc_id)
                for d in docs[:4]:
                    doc = self.svc.documents[d]
                    tr = runner.execute("policy_eligibility_check", f"Rule-based check of {d} against synthetic policy DOC-007.",
                                        encounter_type=doc.source_metadata["encounter_type"], service_date=doc.date,
                                        provider_type=doc.source_metadata.get("provider_type", "unknown"))
                    tools.append(tr)
                    if tr.status != ToolStatus.OK:
                        st["missing"].append(f"Policy eligibility check for {d} did not complete ({tr.status.value}); encounter eligibility is unverified.")
                    elif not tr.output["eligible"]:
                        failed = [x["rule"] for x in tr.output["rule_results"] if not x["passed"]]
                        st["missing"].append(f"Encounter in {d} is not eligible under the synthetic policy (failed: {', '.join(failed)}).")
                bad = [t for t in tools if t.status != ToolStatus.OK]
                if bad:
                    st["status"] = ProcessingStatus.DEGRADED
                return ("DEGRADED" if bad else "OK"), f"{len(tools)} tool call(s), {len(bad)} failed"
            stage("5_tool_invocation", s5)
            # ---- 6/7 generation + validation
            ctx = {
                "query": qu.normalized_query, "intent": qu.intent.value,
                "requested_concepts": [c.model_dump(mode="json") for c in qu.concepts],
                "retrieved_chunks": [{"chunk_id": c.chunk_id, "doc_id": c.doc_id, "doc_type": c.doc_type, "date": c.doc_date, "section": c.section, "text": c.text} for c in context_chunks.values()],
                "candidate_evidence": [{"chunk_id": e.chunk_id, "doc_id": e.doc_id, "concept": e.concept_key, "status": e.assertion.value, "quote": e.quote} for e in candidates],
                "contradiction_flags": [{"flag_id": f.flag_id, "concept": f.concept_key, "category": f.category.value,
                                         "statements": [{"doc_id": x.doc_id, "chunk_id": x.chunk_id, "date": x.doc_date, "status": x.status.value, "quote": x.quote} for x in f.statements]} for f in flags],
                # P2D: unsupported family codes are shown to reviewers only; they are not sent to the model
                "tool_results": [{"tool": t.tool_name, "status": t.status.value,
                                  "output": ({k: v for k, v in t.output.items() if k != "not_supported"} if t.output else t.output)}
                                 for t in st["tools"]],
                "allowed_codes_by_concept": {k: [c["code"] for c in out["candidates"] if c["specificity_supported"]] for k, (_, out) in icd_by_concept.items()},
            }
            debug_ctx = ctx
            try:
                system, repair = load_prompt(s.prompts_dir, version, "system"), load_prompt(s.prompts_dir, version, "repair")
            except FileNotFoundError:
                raise ClinSureError(f"Unknown prompt version {version}")
            def s6():
                nonlocal gen
                gen = generate(llm, system, repair, ctx, s, self.sleep)
                events.extend(gen.events)
                st["gen"] = gen
                return ("OK" if gen.draft else "FAILED"), f"attempts={gen.attempts}; transport_retries={gen.transport_retries}; repairs={gen.repair_attempts}"
            stage("6_response_generation", s6)
            if gen.draft is None:
                st["status"] = ProcessingStatus.FAILED
                code = gen.error_code or "LLM_ERROR"
                st["error"] = ErrorInfo(code=code, message=_failure_message(code, gen), stage="6_response_generation",
                                        retryable=code in {"LLM_RATE_LIMITED", "LLM_TIMEOUT"})
                st["abstention"] = AbstentionReason(code=AbstentionCode.PIPELINE_FAILURE, message="Generation failed validation; nothing was suggested. A human must review the source documents directly.")
                skipped("7_json_validation", "No valid draft to ground")
            else:
                def s7():
                    g = ground_draft(gen.draft, self.svc.store, set(context_chunks), qu.patient_id, scores, flags, icd_by_concept, self.svc.documents)
                    st.update(findings=g.findings, evidence=g.evidence, codes=g.codes, draft_stats=g.stats)
                    events.extend(g.events)
                    return "OK", f"{len(g.findings)} finding(s); {len(g.events)} guardrail event(s)"
                stage("7_json_validation", s7)
                for m in gen.draft.missing_information:
                    if m not in st["missing"]:
                        st["missing"].append(m)
                cand_status = {e.assertion for e in candidates}
                st["abstention"] = asm.decide_abstention(st["findings"], gen.draft.abstain, cand_status, bool(candidates))
                if st["abstention"] and not st["findings"]:
                    for c in qu.concepts:
                        if not any(e.concept_key == c.key for e in candidates):
                            msg = f"No documentation of '{c.label}' found for {qu.patient_id or 'the selected scope'}."
                            if msg not in st["missing"] and not any(c.label in m for m in st["missing"]):
                                st["missing"].append(msg)

        # ---- 8/9 assessment
        t = time.perf_counter()
        gen = st["gen"]
        scorecard = asm.build_scorecard(st["retrieval"], st["findings"], st["evidence"], st["flags"], gen is not None, gen.attempts if gen else 0,
                                        bool(gen and gen.first_attempt_valid), bool(gen and gen.repair_attempts), bool(gen and gen.draft is not None), st["abstention"])
        if st["abstention"] and st["abstention"].code != AbstentionCode.PIPELINE_FAILURE and not st["missing"]:
            st["missing"].append("Documentation supporting the request was not found in the ingested corpus.")
        state = asm.decide_review_state(st["status"], st["abstention"], st["flags"], st["findings"], st["missing"])
        trace.append(StageRecord(stage="8_confidence_abstention", status="OK", duration_ms=round((time.perf_counter() - t) * 1000, 1),
                                 summary=f"abstained={st['abstention'] is not None}; coverage={scorecard.evidence_coverage.supported}/{scorecard.evidence_coverage.partially_supported}/{scorecard.evidence_coverage.unsupported}"))
        trace.append(StageRecord(stage="9_human_review_decision", status="OK", duration_ms=0.0, summary=f"review_state={state.value}; human_review_required=true"))
        # ---- 8b documentation gaps and code-lookup transparency. Informational only: nothing here feeds review_state or approval.
        requested = [CONCEPTS[c.key] for c in qu.concepts]
        ret = st["retrieval"]
        retrieved_docs = sorted({h.chunk.doc_id for h in ret.hits if hit_used(h) and h.chunk.patient_id in (None, qu.patient_id)}) if ret else []
        check_absence = st["error"] is None and ret is not None and qu.patient_id is not None
        gaps = derive_gaps(st["findings"], st["evidence"], requested, candidates, st["flags"], st["tools"],
                           list(gen.draft.missing_information) if gen and gen.draft else [], retrieved_docs, check_absence)
        code_lookups = derive_code_lookups(st["tools"], requested, st["findings"], st["codes"])
        reasoning = build_reasoning(st["findings"], st["evidence"], st["flags"], gaps)
        latency = round((time.perf_counter() - t0) * 1000, 1)
        log_event("pipeline_end", status=st["status"].value, review_state=state.value, latency_ms=latency, n_findings=len(st["findings"]), n_flags=len(st["flags"]))
        return CaseResult(
            case_id=new_id("case"), query=req.query, patient_id=qu.patient_id, processing_status=st["status"], review_state=state,
            suggested_findings=st["findings"], evidence=st["evidence"], contradiction_flags=st["flags"], candidate_codes=st["codes"],
            tool_results=st["tools"], confidence=scorecard, abstention_reason=st["abstention"],
            # st["missing"] alone drives review_state and abstention; coding notes are appended for display only.
            missing_information=list(st["missing"]) + coding_documentation_notes(st["tools"]),
            gaps=gaps, code_lookups=code_lookups, reasoning=reasoning,
            processing_metadata=ProcessingMetadata(
                request_id=request_id, created_at=datetime.now(timezone.utc), prompt_version=version, llm_provider=self.svc.llm.name,
                llm_model=self.svc.llm.model, llm_is_mock=self.svc.llm.is_mock, embedding_provider=self.svc.retriever.embedder.name,
                llm_attempts=gen.attempts if gen else 0, transport_retries=gen.transport_retries if gen else 0,
                repair_attempts=gen.repair_attempts if gen else 0, max_llm_attempts=1 + s.llm_max_repair_attempts,
                token_usage=TokenUsage(prompt_tokens=gen.prompt_tokens if gen else 0, completion_tokens=gen.completion_tokens if gen else 0,
                                       estimated=bool(gen and gen.estimated),
                                       estimated_cost_usd=(estimate_cost(s.reference_dir, gen.served_model or self.svc.llm.model, gen.prompt_tokens, gen.completion_tokens)
                                                           if gen and not self.svc.llm.is_mock else None)),
                llm_served_model=gen.served_model if gen else None,
                latency_ms=latency, stage_trace=trace, guardrail_events=events, draft_stats=st["draft_stats"], fault_injected=fault_name,
                debug=({"context_sent": debug_ctx, "raw_replies": gen.raw_replies if gen else [],
                        "claims": [{"finding_id": f.finding_id, "concept": f.concept_key, "model_claimed": f.model_claimed_assertion,
                                    "verified": f.assertion.value, "coverage": f.coverage.value} for f in st["findings"]]}
                       if self.capture_debug else None),
                config={"top_k": top_k, "threshold": thr, "chunk_size": s.chunk_size, "chunk_overlap": s.chunk_overlap,
                        "concept_registry_version": REGISTRY_VERSION}),
            query_understanding=qu, retrieval=st["retrieval"], error=st["error"])
