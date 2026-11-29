// Mirrors backend/app/schemas/models.py and docs/api_contract.md
export type ProcessingStatus = "COMPLETED" | "DEGRADED" | "FAILED";
export type ReviewState =
  | "READY_FOR_REVIEW" | "NEEDS_MORE_EVIDENCE" | "CONFLICT_DETECTED"
  | "ABSTAINED" | "APPROVED_BY_REVIEWER" | "REJECTED_BY_REVIEWER";
export type AssertionStatus =
  | "ACTIVE" | "RESOLVED" | "NEGATED" | "DISCONTINUED" | "UNCERTAIN" | "MENTIONED"
  | "ALLOWS" | "DISALLOWS" | "CONFLICTING";
export type Coverage = "SUPPORTED" | "PARTIALLY_SUPPORTED" | "UNSUPPORTED";
export type ToolStatus = "OK" | "ERROR" | "TIMEOUT";

export interface Chunk {
  chunk_id: string; doc_id: string; index: number; text: string;
  char_start: number; char_end: number; section: string | null; patient_id: string | null;
  doc_type: string; doc_date: string; sentence_count: number; overlaps_previous: boolean;
}
export interface DocumentSummary {
  doc_id: string; doc_type: string; patient_id: string | null; date: string; title: string;
  char_count: number; chunk_count: number; source_metadata: Record<string, string>;
  source?: "synthetic" | "upload";
}
export interface UploadRecord {
  upload_id: string; filename: string; byte_size: number; status: "UPLOADED" | "PROCESSING" | "INDEXED" | "FAILED" | "DELETED";
  error_code: string | null; error_message: string | null; retryable: boolean; page_count: number | null;
  doc_id: string | null; created_at: string; updated_at: string;
}
export interface DocumentDetail extends DocumentSummary { text: string; chunks: Chunk[]; }
export interface RetrievalHit { chunk: Chunk; score: number; above_threshold: boolean; }
export interface RetrievalResult {
  query_used: string; top_k: number; threshold: number; embedding_provider: string;
  patient_filter: string | null; hits: RetrievalHit[]; num_above_threshold: number;
}
export interface ConceptRef { key: string; label: string; kind: string; }
export interface QueryUnderstanding {
  normalized_query: string; patient_id: string | null; patient_source: string | null;
  intent: string; concepts: ConceptRef[]; notes: string[];
}
export interface EvidenceItem {
  evidence_id: string; doc_id: string; chunk_id: string; patient_id: string | null; doc_type: string;
  doc_date: string; section: string | null; concept_key: string; quote: string;
  char_start: number; char_end: number; similarity: number | null; assertion: AssertionStatus;
  verified: boolean; origin: string; verification_note: string | null;
  source_available?: boolean; // false when the cited document has since been deleted
  page?: number | null;      // P2B: 1-based page of the quote; absent or null when the document has no recorded pages
  page_end?: number | null;  // P2B: page where the quote ends
}
export interface ConflictStatement {
  doc_id: string; chunk_id: string; doc_date: string; quote: string;
  char_start: number; char_end: number; status: AssertionStatus;
}
export interface ContradictionFlag {
  flag_id: string; category: string; concept_key: string; concept_label: string; summary: string;
  statements: ConflictStatement[]; date_gap_days: number | null; temporal_note: string | null;
  resolution: string; requires_human_review: boolean;
}
export interface ToolResult {
  tool_call_id: string; tool_name: string; status: ToolStatus; inputs: Record<string, unknown>;
  output: Record<string, unknown> | null; error: string | null; duration_ms: number;
  attempts: number; note: string;
}
export interface CandidateCode {
  code: string; description: string; concept_key: string; finding_id: string | null;
  source_tool_call_id: string; lookup_score: number; specificity_supported: boolean;
  suggested_by_model: boolean; status: string;
  role?: string | null; lookup_source?: string | null; coding_status?: string | null; terminology_release?: string | null;
}
export type GapKind = "MISSING_REQUIRED_ELEMENT" | "NO_ACTIVE_STATEMENT" | "PROBLEM_LIST_ONLY" | "NEGATED_OR_RESOLVED_ONLY"
  | "NO_VERIFIED_CITATION" | "NO_DOCUMENTATION_FOUND" | "LOOKUP_NOT_COMPLETED" | "MODEL_REPORTED";
export interface DocumentationGap {
  gap_id: string; kind: GapKind; source: "rule" | "system" | "model_reported"; derived_from_verified_text: boolean;
  concept_key: string | null; concept_label: string | null; finding_ids: string[]; message: string; evidence_ids: string[];
  insufficiency: string; missing_elements: string[]; documents_examined: string[]; examined_scope: string;
  clarification: string | null; note: string;
}
export type CodeValidation = "KEYWORD_RULES_PASSED" | "SPECIFICITY_NOT_SHOWN" | "EXCLUDED_BY_TERM"
  | "OFFICIAL_RULES_MET" | "OFFICIAL_SPECIFICITY_INSUFFICIENT";
/** P2D: where a lookup result came from. Official results are never shown as curated results, or the reverse. */
export type LookupSource = "OFFICIAL_SNAPSHOT" | "CURATED_FALLBACK" | "UNAVAILABLE";
export type CodingStatus = "CANDIDATE_FOUND" | "SPECIFICITY_INSUFFICIENT" | "NO_MATCHING_CANDIDATE" | "HUMAN_REVIEW_REQUIRED"
  | "DOCUMENTATION_GAP" | "LOOKUP_UNAVAILABLE" | "OUTSIDE_OFFICIAL_SUBSET";
export interface TerminologyInfo {
  name: string; release: string; effective_period: string; snapshot_sha256: string; code_count: number; rules_version: string;
}
export interface CodeCandidate {
  code: string; description: string; concept_key: string; finding_ids: string[]; lookup_status: ToolStatus;
  match_score: number; matched_terms: string[]; missing_required_terms: string[]; excluded_by_terms: string[];
  validation: CodeValidation; why_retrieved: string; suggested_by_model: boolean; listed_as_candidate: boolean;
  source_tool_call_id: string; note: string;
  // P2D, optional (absent on older responses)
  role?: string | null; lookup_source?: LookupSource | null; coding_status?: CodingStatus | null; terminology_release?: string | null;
}
export interface CodeLookup {
  concept_key: string; concept_label: string; tool_call_id: string | null; lookup_status: ToolStatus; error: string | null;
  candidates: CodeCandidate[]; note: string;
  // P2D, optional (absent on older responses)
  lookup_source?: LookupSource | null; coding_status?: CodingStatus | null; primary_code?: string | null; additional_code?: string | null;
  terminology?: TerminologyInfo | null; missing_elements?: string[]; missing_element_labels?: Record<string, string>;
  review_reasons?: string[]; notes?: string[]; terminology_note?: string;
}
export interface Finding {
  finding_id: string; concept_key: string; label: string; assertion: AssertionStatus;
  model_claimed_assertion: string | null; coverage: Coverage; coverage_reasons: string[];
  evidence_ids: string[]; interpretation: string; rationale: string; candidate_code_ids: string[];
  conflict_flag_ids: string[]; approvable: boolean; blocked_reason: string | null;
}
export interface AbstentionReason { code: string; message: string; }
export interface ScoreCard {
  retrieval_relevance: { top_score: number; mean_score_above_threshold: number | null; chunks_above_threshold: number; threshold: number; level: string };
  evidence_coverage: { supported: number; partially_supported: number; unsupported: number; total_findings: number };
  citation_completeness: { verified_citations: number; total_citations: number; findings_with_verified_citation: number; total_findings: number };
  contradiction_status: { count: number; status: string; categories: string[] };
  schema_validity: { valid: boolean; attempts: number; first_attempt_valid: boolean; repaired: boolean; llm_called: boolean };
  abstention_status: { abstained: boolean; code: string | null };
  disclaimer: string;
}
export interface StageRecord { stage: string; status: string; duration_ms: number; summary: string; }
export interface ProcessingMetadata {
  request_id: string; created_at: string; prompt_version: string; llm_provider: string; llm_model: string;
  llm_is_mock: boolean; embedding_provider: string; llm_attempts: number; transport_retries: number;
  repair_attempts: number; max_llm_attempts: number;
  token_usage: { prompt_tokens: number; completion_tokens: number; estimated: boolean; estimated_cost_usd: number | null };
  llm_served_model: string | null;
  latency_ms: number; stage_trace: StageRecord[]; guardrail_events: string[];
  draft_stats: { claims: number; claims_failing_verification: number; codes_suggested: number; codes_rejected: number } | null;
  fault_injected: string | null; config: Record<string, unknown>;
}
export interface ReviewDecision {
  decision_id: string; case_id: string; decision: string; reviewer_id: string; note: string;
  approved_finding_ids: string[]; decided_at: string; simulated: boolean;
}
export type EvidenceStrength = "SUPPORTED" | "PARTIAL" | "CONFLICTING" | "HISTORICAL_ONLY" | "NOT_ESTABLISHED";
export type TemporalStatus = "CURRENT_ACTIVE" | "CHANGED_OVER_TIME" | "NOT_CURRENT" | "UNCERTAIN_LATEST" | "NO_DATED_STATEMENT";
export type NextReviewAction = "REVIEW_CONFLICT" | "RECHECK_UNVERIFIED_CITATIONS" | "REVIEW_HISTORICAL_STATUS" | "READ_LIMITATION" | "CHECK_SOURCE_BEFORE_DECISION";
export interface ContradictingStatement {
  flag_id: string; doc_id: string; doc_date: string; quote: string; char_start: number; char_end: number;
  status: string; source_available: boolean | null;
}
export interface FindingReasoning {
  finding_id: string; concept_key: string; concept_label: string; evidence_strength: EvidenceStrength;
  evidence_strength_basis: string; temporal_status: TemporalStatus; latest_document_date: string | null; latest_status: string | null;
  supporting_evidence_ids: string[]; historical_evidence_ids: string[]; uncertain_evidence_ids: string[];
  contradicting_statements: ContradictingStatement[]; unverified_citation_notes: string[]; documentation_limitations: string[];
  related_gap_ids: string[]; uncertainty_notes: string[]; needs_human_attention: boolean; attention_reasons: string[];
  next_review_action: NextReviewAction; next_review_text: string; note: string;
}
export interface CaseResult {
  case_id: string; query: string; patient_id: string | null; processing_status: ProcessingStatus;
  review_state: ReviewState; suggested_findings: Finding[]; evidence: EvidenceItem[];
  contradiction_flags: ContradictionFlag[]; candidate_codes: CandidateCode[]; tool_results: ToolResult[];
  confidence: ScoreCard; abstention_reason: AbstentionReason | null; missing_information: string[];
  human_review_required: boolean; processing_metadata: ProcessingMetadata;
  query_understanding: QueryUnderstanding | null; retrieval: RetrievalResult | null;
  error: { code: string; message: string; stage: string | null; retryable: boolean } | null;
  review_decisions: ReviewDecision[]; disclaimer: string;
  gaps: DocumentationGap[]; code_lookups: CodeLookup[]; reasoning: FindingReasoning[];
  /** Derived at read time from the current index; never a decision input. */
  source_status?: SourceStatus; unavailable_source_doc_ids?: string[];
}
export type SourceStatus = "ALL_SOURCES_AVAILABLE" | "SOURCE_UNAVAILABLE";
export interface CaseSummary {
  case_id: string; query: string; patient_id: string | null; processing_status: ProcessingStatus;
  review_state: ReviewState; created_at: string; n_findings: number; n_supported: number;
  n_unsupported: number; n_conflicts: number; abstention_code: string | null; latency_ms: number;
  prompt_version: string; llm_is_mock: boolean;
  source_status?: SourceStatus; unavailable_source_doc_ids?: string[];
}
export interface AppConfig {
  llm_provider: string; llm_model: string; llm_is_mock: boolean; embedding_provider: string;
  default_prompt_version: string; prompt_versions: string[]; fault_injection_enabled: boolean;
  fault_options: { key: string; label: string; description: string }[];
  chunk_size: number; chunk_overlap: number; top_k: number; threshold: number;
  uploads_enabled?: boolean; upload_max_bytes?: number; upload_max_pages?: number;
  max_llm_attempts: number; tool_timeout_s: number;
  app_env: string; rate_limit_enabled: boolean;
}
export interface Patient { patient_id: string; doc_count: number; doc_ids: string[]; }
export interface LatencyStats { avg: number; p50: number; p95: number; max: number; }
export interface EvalSummaryLite { prompt_version: string; ran_at: string; passed: number; total: number; [k: string]: unknown; }
export interface OverviewStats {
  documents: number; chunks: number; patients: number; cases_processed: number; findings_total: number;
  findings_supported: number; findings_partial: number; findings_unsupported: number;
  contradictions_detected: number; abstentions: number; pipeline_failures: number;
  schema_failures_first_attempt: number; schema_failures_final: number; latency_ms: LatencyStats | null;
  review_state_counts: Record<ReviewState, number>; last_eval: EvalSummaryLite | null; mock_mode: boolean;
}
export interface LedgerEntry {
  case_id: string; created_at: string; query: string; patient_id: string | null; finding: Finding;
  evidence: EvidenceItem[]; conflicts: ContradictionFlag[]; candidate_codes: CandidateCode[];
  tool_results: ToolResult[]; review_state: ReviewState;
}
export interface EvalCheck { name: string; expected: unknown; actual: unknown; passed: boolean; }
export interface EvalCaseResult {
  id: string; category: string; query: string; patient_id: string | null; fault: string | null;
  passed: boolean; checks: EvalCheck[]; review_state: string; processing_status: string;
  abstention_code: string | null; latency_ms: number; case_id: string;
}
export interface EvalSummary {
  cases_total: number; cases_passed: number; pass_rate: number | null;
  retrieval_precision_at_k: number | null; empty_retrieval_correct_rate: number | null;
  citation_precision: number | null; citation_recall: number | null;
  unsupported_claim_rate_final: number | null; unsupported_claims_approvable: number | null;
  raw_model_unsupported_claim_rate: number | null;
  abstention_precision: number | null; abstention_recall: number | null;
  contradiction_precision: number | null; contradiction_recall: number | null;
  schema_first_attempt_pass_rate: number | null; schema_final_pass_rate: number | null;
  avg_latency_ms: number | null; p95_latency_ms: number | null;
  total_prompt_tokens: number; total_completion_tokens: number; tokens_estimated: boolean;
  retrieval_recall_at_k: number | null; avg_retrieval_ms: number | null;
  estimated_cost_usd: number | null; llm_served_models: string[];
}
export interface EvalReport {
  run_id: string; prompt_version: string; ran_at: string; llm_provider: string; llm_is_mock: boolean;
  embedding_provider: string; similarity_threshold: number; note: string; summary: EvalSummary; cases: EvalCaseResult[];
}
export interface RetrievalComparisonRow {
  config: string; embedder: string; threshold: number; startup_s: number; cases_passed: number;
  retrieval_precision_at_k: number | null; retrieval_recall_at_k: number | null;
  citation_precision: number | null; citation_recall: number | null;
  unsupported_claim_rate_final: number | null; unsupported_claims_approvable: number | null;
  abstention_precision: number | null; abstention_recall: number | null; contradiction_recall: number | null;
  avg_retrieval_ms: number | null; avg_latency_ms: number | null;
  probe_recall_at_k: number | null; probe_mrr: number | null; probe_query_ms: number | null;
  failed_cases: string[];
}
export interface RetrievalComparison { source: string; llm: string; active_embedder: string; rows: RetrievalComparisonRow[]; }
export interface ReadyStatus {
  status: string; documents: number; chunks: number; embedding_provider: string; llm_provider: string; llm_is_mock: boolean;
}

// ---- Patient record (read models built from stored documents and stored analyses) ----
export interface PatientEvidenceRef {
  evidence_id: string; doc_id: string; chunk_id: string; doc_date: string; doc_type: string; section: string | null;
  quote: string; char_start: number; char_end: number; verified: boolean; assertion: string; source_available: boolean;
}
export interface PatientStatement {
  doc_id: string; chunk_id: string; doc_date: string; quote: string; char_start: number; char_end: number;
  status: string; source_available: boolean;
}
export interface PatientContradiction {
  flag_id: string; category: string; summary: string; temporal_note: string | null; date_gap_days: number | null;
  resolution: string; requires_human_review: boolean; statements: PatientStatement[];
}
export interface PatientFinding {
  case_id: string; query: string; created_at: string; review_state: string; coverage: string; assertion: string;
  approvable: boolean; blocked_reason: string | null; evidence: PatientEvidenceRef[]; has_conflict: boolean;
}
export type ConditionStatus = "SUPPORTED" | "PARTIALLY_SUPPORTED" | "CONFLICTING" | "NOT_ESTABLISHED";
export interface PatientGap {
  gap_id: string; kind: GapKind; source: string; derived_from_verified_text: boolean; concept_key: string | null;
  message: string; insufficiency: string; missing_elements: string[]; clarification: string | null;
  documents_examined: string[]; note: string; case_id: string; created_at: string; seen_in_cases: number;
  evidence: PatientEvidenceRef[];
}
export interface PatientCodeFinding {
  finding_id: string; label: string; coverage: string; review_status: string; evidence: PatientEvidenceRef[];
}
export interface PatientCode {
  code: string; description: string; concept_key: string; lookup_status: ToolStatus; validation: CodeValidation;
  matched_terms: string[]; missing_required_terms: string[]; excluded_by_terms: string[]; why_retrieved: string;
  listed_as_candidate: boolean; suggested_by_model: boolean; case_id: string; created_at: string;
  findings: PatientCodeFinding[]; note: string;
}
export interface ConditionGroup {
  concept_key: string; label: string; status: ConditionStatus; findings: PatientFinding[];
  contradictions: PatientContradiction[]; counts: { supported: number; partially_supported: number; not_established: number };
  open_reviews: string[]; gaps: PatientGap[]; gap_count: number; codes: PatientCode[];
}
export interface PatientOverview {
  patient_id: string; documents: number; date_range: [string, string] | null; conditions: number;
  status_counts: Record<ConditionStatus, number>; contradictions: number; cases: number; decided_cases: number;
  pending_reviews: { case_id: string; query: string; review_state: string }[]; deleted_source_citations: number;
  unresolved: { concept_key: string; label: string; status: ConditionStatus }[]; disclaimer: string;
  gaps_total: number; case_gaps: (PatientGap & { concept_label: string | null; query: string })[]; condition_groups: ConditionGroup[];
}
export interface TimelineEvent {
  kind: "document" | "evidence"; date: string; date_basis: "document_date"; doc_id: string; doc_type: string;
  title?: string; chunk_id?: string; char_start?: number; char_end?: number; quote?: string; concept_key?: string;
  concept_label?: string; assertion?: string; verified?: boolean; basis?: "verbatim_quote" | "not_verified"; source_available: boolean;
}
export interface PatientTimeline {
  patient_id: string; date_range: [string, string] | null; date_basis: "document_date"; coverage_note: string; events: TimelineEvent[];
}
