"""Typed contracts shared by every pipeline stage and by the HTTP API.

Design rules
------------
* ``extra="forbid"`` everywhere: an unexpected field is a validation error, never silently dropped.
* Enums are ``str`` enums so they serialise to readable JSON.
* The scorecard (`ScoreCard`) deliberately has *no* combined/overall score field.
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------- enums
class ProcessingStatus(str, Enum):
    COMPLETED = "COMPLETED"   # all stages ran, output validated
    DEGRADED = "DEGRADED"     # output produced but a tool or stage failed (see missing_information)
    FAILED = "FAILED"         # no trustworthy output could be produced (graceful failure response)


class ReviewState(str, Enum):
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    NEEDS_MORE_EVIDENCE = "NEEDS_MORE_EVIDENCE"
    CONFLICT_DETECTED = "CONFLICT_DETECTED"
    ABSTAINED = "ABSTAINED"
    APPROVED_BY_REVIEWER = "APPROVED_BY_REVIEWER"
    REJECTED_BY_REVIEWER = "REJECTED_BY_REVIEWER"


class AssertionStatus(str, Enum):
    ACTIVE = "ACTIVE"
    RESOLVED = "RESOLVED"
    NEGATED = "NEGATED"
    DISCONTINUED = "DISCONTINUED"
    UNCERTAIN = "UNCERTAIN"
    MENTIONED = "MENTIONED"       # present in text but with no affirming/negating cue
    ALLOWS = "ALLOWS"             # policy polarity
    DISALLOWS = "DISALLOWS"       # policy polarity
    CONFLICTING = "CONFLICTING"   # derived: evidence disagrees, not resolved by the system


class ClinicalStatus(str, Enum):
    """How the source text presents a concept (P2A). Additive: recorded on evidence, read by no decision logic yet."""
    ACTIVE = "ACTIVE"
    HISTORICAL = "HISTORICAL"          # past or previous condition, or a discontinued use
    RESOLVED = "RESOLVED"
    NEGATED = "NEGATED"
    SUSPECTED = "SUSPECTED"            # possible, suspected or probable wording
    UNCERTAIN = "UNCERTAIN"            # uncertain wording without a suspicion cue
    UNSPECIFIED = "UNSPECIFIED"        # mentioned with no status cue
    UNSUPPORTED = "UNSUPPORTED"        # the citation could not be verified against source text


class Coverage(str, Enum):
    SUPPORTED = "SUPPORTED"
    PARTIALLY_SUPPORTED = "PARTIALLY_SUPPORTED"
    UNSUPPORTED = "UNSUPPORTED"


class ContradictionCategory(str, Enum):
    STATUS_CONFLICT = "STATUS_CONFLICT"          # condition active in one place, resolved/ruled-out in another
    MEDICATION_CONFLICT = "MEDICATION_CONFLICT"  # drug continued in one place, discontinued in another
    POLICY_CONFLICT = "POLICY_CONFLICT"          # two policy/guideline documents give opposite rules


class ConceptKind(str, Enum):
    CONDITION = "CONDITION"
    MEDICATION = "MEDICATION"
    POLICY = "POLICY"


class QueryIntent(str, Enum):
    CONDITION_EVIDENCE = "CONDITION_EVIDENCE"
    MEDICATION_STATUS = "MEDICATION_STATUS"
    POLICY_QUESTION = "POLICY_QUESTION"
    UNSUPPORTED = "UNSUPPORTED"


class ToolStatus(str, Enum):
    OK = "OK"
    ERROR = "ERROR"
    TIMEOUT = "TIMEOUT"


class AbstentionCode(str, Enum):
    EMPTY_RETRIEVAL = "EMPTY_RETRIEVAL"                      # nothing in the corpus scored above threshold
    NO_SUPPORTED_CONCEPT = "NO_SUPPORTED_CONCEPT"            # query does not map to a concept we can verify
    PATIENT_NOT_SPECIFIED = "PATIENT_NOT_SPECIFIED"
    NO_EVIDENCE_FOR_REQUESTED_CONDITION = "NO_EVIDENCE_FOR_REQUESTED_CONDITION"
    EVIDENCE_NEGATES_CONDITION = "EVIDENCE_NEGATES_CONDITION"
    ALL_FINDINGS_UNSUPPORTED = "ALL_FINDINGS_UNSUPPORTED"
    MODEL_ABSTAINED = "MODEL_ABSTAINED"
    PIPELINE_FAILURE = "PIPELINE_FAILURE"                    # not a knowledge abstention: a system failure


# --------------------------------------------------------------------------- corpus
class SourceDocument(StrictModel):
    doc_id: str = Field(pattern=r"^DOC-\d{3}$")
    page_starts: Optional[List[int]] = None   # P2B: 1-based page i starts at page_starts[i-1]; None when pages are not recorded
    doc_type: str
    patient_id: Optional[str] = Field(default=None, pattern=r"^P-\d{4}$")
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    title: str
    text: str = Field(min_length=1)
    source_metadata: Dict[str, str] = Field(default_factory=dict)


class DocumentSummary(StrictModel):
    doc_id: str
    doc_type: str
    patient_id: Optional[str]
    date: str
    title: str
    char_count: int
    chunk_count: int
    source_metadata: Dict[str, str]
    source: str = "synthetic"         # "synthetic" (bundled corpus) | "upload" (added through the upload workflow)


class Chunk(StrictModel):
    chunk_id: str
    doc_id: str
    index: int
    text: str
    page_start: Optional[int] = None   # P2B: pages of this chunk's exact span; None when pages are not recorded
    page_end: Optional[int] = None
    char_start: int
    char_end: int
    section: Optional[str]
    patient_id: Optional[str]
    doc_type: str
    doc_date: str
    sentence_count: int
    overlaps_previous: bool


class DocumentDetail(DocumentSummary):
    text: str
    chunks: List[Chunk]


class RetrievalHit(StrictModel):
    chunk: Chunk
    score: float
    above_threshold: bool            # semantic score >= threshold (unchanged meaning)
    # P2B additive provenance. None on results stored before P2B; hit_used() then falls back to above_threshold.
    used: Optional[bool] = None      # True when evidence extraction looks at this chunk
    reasons: List[str] = Field(default_factory=list)       # why it was retrieved, or why it was not used
    concept_matches: List[str] = Field(default_factory=list)  # requested lexicon concepts whose rule matches the chunk text
    lexical_score: Optional[float] = None                   # share of informative query terms present (1.0 = all)


class RetrievalResult(StrictModel):
    query_used: str
    top_k: int
    threshold: float
    embedding_provider: str
    patient_filter: Optional[str]
    hits: List[RetrievalHit]          # top-k by score, flagged by threshold
    num_above_threshold: int


# --------------------------------------------------------------------------- stage outputs
class ConceptRef(StrictModel):
    key: str
    label: str
    kind: ConceptKind


class QueryUnderstanding(StrictModel):
    normalized_query: str
    patient_id: Optional[str]
    patient_source: Optional[str]     # "request" | "query_text" | None
    intent: QueryIntent
    concepts: List[ConceptRef]
    notes: List[str] = Field(default_factory=list)


class EvidenceItem(StrictModel):
    """One row of the Evidence Ledger: a verbatim quote tied to an exact location."""
    evidence_id: str
    doc_id: str
    chunk_id: str
    patient_id: Optional[str]
    doc_type: str
    doc_date: str
    section: Optional[str]
    concept_key: str
    quote: str
    char_start: int                   # offsets into the ORIGINAL document text
    char_end: int
    similarity: Optional[float]       # similarity of the containing chunk to the query (None if not retrieved)
    assertion: AssertionStatus        # derived by rules from the quote, not claimed by the LLM
    verified: bool                    # True only if quote is a verbatim substring of the cited chunk
    origin: str                       # "extractor" (rule-based candidate) | "model_citation"
    verification_note: Optional[str] = None
    source_available: Optional[bool] = None   # set when a result is read: False once the cited document was deleted
    clinical_status: Optional[ClinicalStatus] = None   # P2A: additive presentation status; None on results stored before P2A
    page: Optional[int] = None       # P2B: 1-based page where the quote starts; None when the document has no recorded pages
    page_end: Optional[int] = None   # P2B: page where the quote ends (differs from page when the quote crosses a page break)


class ConflictStatement(StrictModel):
    doc_id: str
    chunk_id: str
    doc_date: str
    quote: str
    char_start: int
    char_end: int
    status: AssertionStatus


class ContradictionFlag(StrictModel):
    flag_id: str
    category: ContradictionCategory
    concept_key: str
    concept_label: str
    summary: str
    statements: List[ConflictStatement]
    date_gap_days: Optional[int]
    temporal_note: Optional[str]
    resolution: str = "NOT_RESOLVED_BY_SYSTEM"
    requires_human_review: bool = True


class ToolResult(StrictModel):
    tool_call_id: str
    tool_name: str
    status: ToolStatus
    inputs: Dict[str, Any]
    output: Optional[Dict[str, Any]]
    error: Optional[str]
    duration_ms: float
    attempts: int
    note: str


class CandidateCode(StrictModel):
    code: str
    description: str
    concept_key: str
    finding_id: Optional[str]
    source_tool_call_id: str
    lookup_score: float
    specificity_supported: bool
    suggested_by_model: bool
    status: str = "LOOKUP_RESULT_NOT_CLINICALLY_VALIDATED"
    # P2D, additive and optional
    role: Optional[str] = None
    lookup_source: Optional[str] = None
    coding_status: Optional[str] = None
    terminology_release: Optional[str] = None


class Finding(StrictModel):
    finding_id: str
    concept_key: str
    label: str
    assertion: AssertionStatus        # derived from verified evidence
    model_claimed_assertion: Optional[str]
    coverage: Coverage
    coverage_reasons: List[str]
    evidence_ids: List[str]
    interpretation: str               # MODEL INTERPRETATION (clearly separate from evidence)
    rationale: str                    # why the system produced this suggestion
    candidate_code_ids: List[str] = Field(default_factory=list)
    conflict_flag_ids: List[str] = Field(default_factory=list)
    approvable: bool
    blocked_reason: Optional[str] = None


class AbstentionReason(StrictModel):
    code: AbstentionCode
    message: str


# --------------------------------------------------------------------------- scorecard (NOT a clinical probability)
class RetrievalRelevance(StrictModel):
    top_score: float
    mean_score_above_threshold: Optional[float]
    chunks_above_threshold: int
    threshold: float
    level: str                        # NONE | LOW | MEDIUM | HIGH (similarity bands, not clinical correctness)


class EvidenceCoverageStat(StrictModel):
    supported: int
    partially_supported: int
    unsupported: int
    total_findings: int


class CitationCompleteness(StrictModel):
    verified_citations: int
    total_citations: int
    findings_with_verified_citation: int
    total_findings: int


class ContradictionStatus(StrictModel):
    count: int
    status: str                       # NONE | DETECTED
    categories: List[str]


class SchemaValidity(StrictModel):
    valid: bool
    attempts: int
    first_attempt_valid: bool
    repaired: bool
    llm_called: bool


class AbstentionStatus(StrictModel):
    abstained: bool
    code: Optional[str]


class ScoreCard(StrictModel):
    """Six independent engineering measurements. Intentionally NOT combined into one number."""
    retrieval_relevance: RetrievalRelevance
    evidence_coverage: EvidenceCoverageStat
    citation_completeness: CitationCompleteness
    contradiction_status: ContradictionStatus
    schema_validity: SchemaValidity
    abstention_status: AbstentionStatus
    disclaimer: str = (
        "Prototype engineering metrics. Retrieval similarity measures text overlap with the query, "
        "not clinical correctness. These values are not a clinical probability."
    )


# --------------------------------------------------------------------------- metadata
class StageRecord(StrictModel):
    stage: str
    status: str                       # OK | SKIPPED | FAILED | DEGRADED
    duration_ms: float
    summary: str


class TokenUsage(StrictModel):
    prompt_tokens: int
    completion_tokens: int
    estimated: bool                   # True when counted by a char/4 heuristic (mock provider)
    estimated_cost_usd: Optional[float] = None   # live providers only; list-price estimate (data/reference/model_pricing.json)


class DraftStats(StrictModel):
    claims: int
    claims_failing_verification: int
    codes_suggested: int
    codes_rejected: int


class ProcessingMetadata(StrictModel):
    request_id: str
    created_at: datetime
    prompt_version: str
    llm_provider: str
    llm_model: str
    llm_is_mock: bool
    llm_served_model: Optional[str] = None
    embedding_provider: str
    llm_attempts: int
    transport_retries: int
    repair_attempts: int
    max_llm_attempts: int
    token_usage: TokenUsage
    latency_ms: float
    stage_trace: List[StageRecord]
    guardrail_events: List[str] = Field(default_factory=list)
    draft_stats: Optional[DraftStats] = None
    fault_injected: Optional[str] = None
    # Set only when debug capture is enabled (live evaluation). Holds the exact context sent to the model and every
    # raw reply, so claimed-vs-verified differences can be audited. Never set in normal operation.
    debug: Optional[Dict[str, Any]] = None
    config: Dict[str, Any] = Field(default_factory=dict)


class ErrorInfo(StrictModel):
    code: str
    message: str                      # safe, non-sensitive
    stage: Optional[str]
    retryable: bool


class ReviewDecision(StrictModel):
    decision_id: str
    case_id: str
    decision: str                     # APPROVE | REJECT
    reviewer_id: str
    note: str
    approved_finding_ids: List[str]
    decided_at: datetime
    simulated: bool = True


# --------------------------------------------------------------------------- documentation gaps and code lookups (P1)
GAP_NOTE = ("A documentation gap is not evidence that the condition exists or does not exist. "
            "It only records what the verified text does not show. Reviewer approval is never triggered by a gap.")
CODE_NOTE = ("A lookup result is not a coding decision and is not clinically validated. Keyword checks are not clinical validation. "
             "A reviewer approving a finding does not validate the codes suggested for it.")


class GapKind(str, Enum):
    MISSING_REQUIRED_ELEMENT = "MISSING_REQUIRED_ELEMENT"    # a lexicon element is absent from the verified quotes
    NO_ACTIVE_STATEMENT = "NO_ACTIVE_STATEMENT"              # quotes exist, none states the condition as active or assessed
    PROBLEM_LIST_ONLY = "PROBLEM_LIST_ONLY"                  # only problem-list text
    NEGATED_OR_RESOLVED_ONLY = "NEGATED_OR_RESOLVED_ONLY"    # only negated, resolved or discontinued wording
    NO_VERIFIED_CITATION = "NO_VERIFIED_CITATION"            # every cited quote failed verification
    NO_DOCUMENTATION_FOUND = "NO_DOCUMENTATION_FOUND"        # no sentence about the concept in the retrieved context
    LOOKUP_NOT_COMPLETED = "LOOKUP_NOT_COMPLETED"            # the ICD-10 lookup timed out or failed
    MODEL_REPORTED = "MODEL_REPORTED"                        # free text the model wrote; not verified


class DocumentationGap(StrictModel):
    gap_id: str                                   # GAP-01, stable within one case
    kind: GapKind
    source: str                                   # "rule" (verified text) | "system" (tool or retrieval outcome) | "model_reported"
    derived_from_verified_text: bool              # False for model-reported gaps
    concept_key: Optional[str] = None
    concept_label: Optional[str] = None
    finding_ids: List[str] = Field(default_factory=list)
    message: str
    evidence_ids: List[str] = Field(default_factory=list)      # verified evidence the related finding holds for this concept
    insufficiency: str                            # the rule that fired
    missing_elements: List[str] = Field(default_factory=list)  # lexicon element names only
    documents_examined: List[str] = Field(default_factory=list)  # doc ids in the retrieved context
    examined_scope: str = "retrieved context (chunks above the similarity threshold)"
    clarification: Optional[str] = None
    note: str = GAP_NOTE


class CodeValidation(str, Enum):
    KEYWORD_RULES_PASSED = "KEYWORD_RULES_PASSED"    # every required term group matched and no exclusion term is present
    SPECIFICITY_NOT_SHOWN = "SPECIFICITY_NOT_SHOWN"  # a required term group is not in the cited text (lookup limitation)
    EXCLUDED_BY_TERM = "EXCLUDED_BY_TERM"            # an exclusion term is present in the cited text (lookup limitation)
    OFFICIAL_RULES_MET = "OFFICIAL_RULES_MET"        # P2D: official subset rule satisfied by the verified wording (not a coding decision)
    OFFICIAL_SPECIFICITY_INSUFFICIENT = "OFFICIAL_SPECIFICITY_INSUFFICIENT"  # P2D: a more specific code needs an element not documented


class LookupSource(str, Enum):
    OFFICIAL_SNAPSHOT = "OFFICIAL_SNAPSHOT"   # P2D: official FY2027 ICD-10-CM snapshot with the subset rules
    CURATED_FALLBACK = "CURATED_FALLBACK"     # the small synthetic keyword table. Not official.
    UNAVAILABLE = "UNAVAILABLE"               # neither source could produce a result


class CodingStatus(str, Enum):
    CANDIDATE_FOUND = "CANDIDATE_FOUND"                    # the most specific code the documentation supports for the subset rule
    SPECIFICITY_INSUFFICIENT = "SPECIFICITY_INSUFFICIENT"  # a more specific code exists; its element is not documented
    NO_MATCHING_CANDIDATE = "NO_MATCHING_CANDIDATE"        # the wording falls outside the subset codes (for example type 1, or a past MI)
    HUMAN_REVIEW_REQUIRED = "HUMAN_REVIEW_REQUIRED"        # a coder must decide (conflict, combination rule, site, uncertain wording)
    DOCUMENTATION_GAP = "DOCUMENTATION_GAP"                # no verified active wording for the concept
    LOOKUP_UNAVAILABLE = "LOOKUP_UNAVAILABLE"              # the official snapshot could not be used
    OUTSIDE_OFFICIAL_SUBSET = "OUTSIDE_OFFICIAL_SUBSET"    # the concept has no official subset rules yet


TERMINOLOGY_NOTE = ("OFFICIAL_SNAPSHOT results apply documented subset rules to verified wording. CURATED_FALLBACK results come from a "
                    "small synthetic table and are not official. UNAVAILABLE means no lookup result. A code is never validated, "
                    "assigned or approved by the system.")


class CodeCandidate(StrictModel):
    code: str
    description: str                              # from the lookup table or the official snapshot, never generated
    concept_key: str
    finding_ids: List[str] = Field(default_factory=list)
    lookup_status: ToolStatus                     # did the tool run (OK | ERROR | TIMEOUT)
    match_score: float
    matched_terms: List[str] = Field(default_factory=list)
    missing_required_terms: List[str] = Field(default_factory=list)
    excluded_by_terms: List[str] = Field(default_factory=list)
    validation: CodeValidation                    # keyword check only, separate from the lookup status
    why_retrieved: str
    suggested_by_model: bool
    listed_as_candidate: bool                     # True when it also appears in candidate_codes
    source_tool_call_id: str
    note: str = CODE_NOTE
    # P2D, additive and optional
    role: Optional[str] = None                    # "primary" | "additional" (official results only)
    lookup_source: Optional[LookupSource] = None
    coding_status: Optional[CodingStatus] = None
    terminology_release: Optional[str] = None


class CodeLookup(StrictModel):
    concept_key: str
    concept_label: str
    tool_call_id: Optional[str] = None
    lookup_status: ToolStatus
    error: Optional[str] = None
    candidates: List[CodeCandidate] = Field(default_factory=list)   # every lookup candidate, including rejected ones
    note: str = CODE_NOTE
    # P2D, additive and optional
    lookup_source: Optional[LookupSource] = None
    coding_status: Optional[CodingStatus] = None
    primary_code: Optional[str] = None
    additional_code: Optional[str] = None
    terminology: Optional[Dict[str, Any]] = None  # release, snapshot checksum and rules version for official results
    missing_elements: List[str] = Field(default_factory=list)
    missing_element_labels: Dict[str, str] = Field(default_factory=dict)
    review_reasons: List[str] = Field(default_factory=list)
    notes: List[str] = Field(default_factory=list)
    terminology_note: str = TERMINOLOGY_NOTE


# --------------------------------------------------------------------------- structured clinical reasoning (P2C)
REASONING_NOTE = ("Evidence strength describes agreement between verified quotes and the existing rule outcomes. It is not clinical "
                  "certainty and not a probability. A human reviewer decides; nothing here confirms a diagnosis.")


class EvidenceStrength(str, Enum):
    SUPPORTED = "SUPPORTED"                 # verified active wording covers the required elements, no conflict
    PARTIAL = "PARTIAL"                     # some required element or active wording is missing
    CONFLICTING = "CONFLICTING"             # statements about this concept disagree; not resolved by the system
    HISTORICAL_ONLY = "HISTORICAL_ONLY"     # verified wording is negated, resolved or discontinued only
    NOT_ESTABLISHED = "NOT_ESTABLISHED"     # no verified support


class TemporalStatus(str, Enum):
    CURRENT_ACTIVE = "CURRENT_ACTIVE"         # the latest dated statement presents the concept as active
    CHANGED_OVER_TIME = "CHANGED_OVER_TIME"   # dated statements disagree on status; the system does not pick one
    NOT_CURRENT = "NOT_CURRENT"               # the latest dated statement is resolved, negated or historical
    UNCERTAIN_LATEST = "UNCERTAIN_LATEST"     # the latest dated statement is suspected or uncertain
    NO_DATED_STATEMENT = "NO_DATED_STATEMENT" # no statement with a clinical status


class NextReviewAction(str, Enum):
    REVIEW_CONFLICT = "REVIEW_CONFLICT"
    RECHECK_UNVERIFIED_CITATIONS = "RECHECK_UNVERIFIED_CITATIONS"
    REVIEW_HISTORICAL_STATUS = "REVIEW_HISTORICAL_STATUS"
    READ_LIMITATION = "READ_LIMITATION"
    CHECK_SOURCE_BEFORE_DECISION = "CHECK_SOURCE_BEFORE_DECISION"


class ContradictingStatement(StrictModel):
    flag_id: str
    doc_id: str
    doc_date: str            # document date, never an upload time
    quote: str               # exact source text
    char_start: int
    char_end: int
    status: str              # the assertion status of this statement
    source_available: Optional[bool] = None   # set when read: False once the document was deleted


class FindingReasoning(StrictModel):
    finding_id: str
    concept_key: str
    concept_label: str
    evidence_strength: EvidenceStrength
    evidence_strength_basis: str
    temporal_status: TemporalStatus
    latest_document_date: Optional[str] = None
    latest_status: Optional[str] = None
    supporting_evidence_ids: List[str] = Field(default_factory=list)      # verified, presented as active
    historical_evidence_ids: List[str] = Field(default_factory=list)      # verified, presented as historical, resolved or negated
    uncertain_evidence_ids: List[str] = Field(default_factory=list)       # verified, presented as suspected or uncertain
    contradicting_statements: List[ContradictingStatement] = Field(default_factory=list)
    unverified_citation_notes: List[str] = Field(default_factory=list)    # model citations that were not used as evidence
    documentation_limitations: List[str] = Field(default_factory=list)
    related_gap_ids: List[str] = Field(default_factory=list)
    uncertainty_notes: List[str] = Field(default_factory=list)
    needs_human_attention: bool = True
    attention_reasons: List[str] = Field(default_factory=list)
    next_review_action: NextReviewAction
    next_review_text: str
    note: str = REASONING_NOTE


# --------------------------------------------------------------------------- top-level result
class CaseResult(StrictModel):
    case_id: str
    query: str
    patient_id: Optional[str]
    processing_status: ProcessingStatus
    review_state: ReviewState
    suggested_findings: List[Finding]
    evidence: List[EvidenceItem]
    contradiction_flags: List[ContradictionFlag]
    candidate_codes: List[CandidateCode]
    tool_results: List[ToolResult]
    confidence: ScoreCard
    abstention_reason: Optional[AbstentionReason]
    missing_information: List[str]
    gaps: List[DocumentationGap] = Field(default_factory=list)
    code_lookups: List[CodeLookup] = Field(default_factory=list)
    reasoning: List[FindingReasoning] = Field(default_factory=list)
    human_review_required: bool = True
    processing_metadata: ProcessingMetadata
    query_understanding: Optional[QueryUnderstanding] = None
    retrieval: Optional[RetrievalResult] = None
    error: Optional[ErrorInfo] = None
    review_decisions: List[ReviewDecision] = Field(default_factory=list)
    # Derived when the case is read, never a decision input. SOURCE_UNAVAILABLE means a document cited by a finding was deleted.
    source_status: str = "ALL_SOURCES_AVAILABLE"
    unavailable_source_doc_ids: List[str] = Field(default_factory=list)
    disclaimer: str = (
        "Decision-support prototype using synthetic data. Suggestions are not clinically validated "
        "and must be reviewed by a qualified human. Nothing is submitted to any payer or record system."
    )


# --------------------------------------------------------------------------- requests
class AnalyzeRequest(StrictModel):
    query: str = Field(min_length=3, max_length=500)
    patient_id: Optional[str] = Field(default=None, pattern=r"^P-\d{4}$")
    prompt_version: Optional[str] = Field(default=None, pattern=r"^v\d+$")
    top_k: Optional[int] = Field(default=None, ge=1, le=20)
    threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    fault: Optional[str] = Field(default=None, max_length=40)


class RetrieveRequest(StrictModel):
    query: str = Field(min_length=1, max_length=500)
    patient_id: Optional[str] = Field(default=None, pattern=r"^P-\d{4}$")
    top_k: Optional[int] = Field(default=None, ge=1, le=20)
    threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class ChunkPreviewRequest(StrictModel):
    doc_id: str = Field(pattern=r"^DOC-\d{3}$")
    chunk_size: int = Field(ge=80, le=4000)
    overlap: int = Field(ge=0, le=1000)


class ReviewRequest(StrictModel):
    decision: str = Field(pattern=r"^(APPROVE|REJECT)$")
    reviewer_id: str = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9_.-]+$")
    note: str = Field(default="", max_length=1000)
    approved_finding_ids: List[str] = Field(default_factory=list)


class EvalRunRequest(StrictModel):
    prompt_version: str = Field(default="v2", pattern=r"^v\d+$")
