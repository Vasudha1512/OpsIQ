import type { ParsedSAPTokens, SAPModule } from './common';

export type IncidentStatus = 'open' | 'investigating' | 'resolved' | 'escalated' | 'closed';
export type IncidentPriority = 'low' | 'medium' | 'high' | 'critical';
export type AnalystMode = 'junior_guided' | 'senior_concise';
export type EvidenceStatus = 'sufficient' | 'limited' | 'insufficient';
export type MessageRole = 'user' | 'assistant';

export const INCIDENT_STATUSES: IncidentStatus[] = [
  'open',
  'investigating',
  'resolved',
  'escalated',
  'closed',
];

export const INCIDENT_PRIORITIES: IncidentPriority[] = ['low', 'medium', 'high', 'critical'];

export interface DocumentedFact {
  statement: string;
  source_ids: string[];
}

export interface RootCauseHypothesis {
  hypothesis: string;
  likelihood: 'low' | 'medium' | 'high';
  rationale: string;
  source_ids: string[];
}

export interface InvestigationStep {
  step_number: number;
  action: string;
  why_it_matters: string;
  t_code: string | null;
  is_read_only: boolean;
  requires_human_validation: boolean;
  source_ids: string[];
}

export interface GroundedInvestigationOutput {
  summary: string;
  insufficient_evidence: boolean;
  documented_facts: DocumentedFact[];
  likely_causes: RootCauseHypothesis[];
  investigation_steps: InvestigationStep[];
  supported_error_codes: string[];
  supported_t_codes: string[];
  knowledge_gaps: string[];
  escalation_notes: string;
}

export interface ResolutionSummaryOutput {
  executive_summary: string;
  root_cause_status: string;
  key_findings: string[];
  actions_taken_or_recommended: string[];
  next_steps: string[];
  source_ids: string[];
}

export interface CitationSource {
  source_id: string;
  chunk_id: string;
  doc_id: string;
  title: string;
  module: string;
  doc_type: string;
  source_type: string;
  is_sample_material: boolean;
  chunk_index: number;
  page_number: number | null;
  section_title: string | null;
  excerpt: string;
  semantic_score: number;
  exact_match_boost: number;
  final_score: number;
  error_codes: string[];
  t_codes: string[];
}

export interface CitationValidationReport {
  valid_source_ids: string[];
  removed_invalid_citations: string[];
  removed_unverified_t_codes: string[];
  removed_unverified_error_codes: string[];
  flagged_sap_note_mentions: string[];
}

export interface IncidentCreateRequest {
  title: string;
  description: string;
  module?: SAPModule | null;
  environment_label?: string;
  priority?: IncidentPriority;
  analyst_mode?: AnalystMode;
}

export interface IncidentUpdateRequest {
  title?: string;
  status?: IncidentStatus;
  priority?: IncidentPriority;
  module?: SAPModule;
  analyst_mode?: AnalystMode;
  resolution_notes?: string;
}

export interface IncidentResponse {
  id: string;
  title: string;
  description: string;
  module: SAPModule;
  environment_label: string;
  priority: IncidentPriority;
  status: IncidentStatus;
  analyst_mode: AnalystMode;
  error_codes: string[];
  t_codes: string[];
  dump_names: string[];
  idoc_statuses: string[];
  resolution_notes: string | null;
  resolution_summary: ResolutionSummaryOutput | null;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface IncidentListResponse {
  items: IncidentResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface IncidentDeleteResponse {
  deleted: boolean;
  incident_id: string;
  deleted_messages: number;
  message: string;
}

export interface IncidentAnalyzeRequest {
  analyst_mode?: AnalystMode;
  module_override?: SAPModule | null;
  top_k?: number;
}

export interface FollowUpMessageRequest {
  message: string;
  analyst_mode?: AnalystMode;
  module_override?: SAPModule | null;
  top_k?: number;
}

export interface ConversationMessageResponse {
  id: string;
  incident_id: string;
  role: MessageRole;
  content: string;
  analyst_mode: AnalystMode;
  structured_response: GroundedInvestigationOutput | null;
  citations: CitationSource[];
  validation_report: CitationValidationReport | null;
  evidence_status: EvidenceStatus | null;
  parsed_tokens: ParsedSAPTokens | null;
  model_info: Record<string, unknown>;
  created_at: string;
}

export interface ConversationHistoryResponse {
  incident_id: string;
  items: ConversationMessageResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface InvestigationResultResponse {
  incident: IncidentResponse;
  user_message: ConversationMessageResponse;
  assistant_message: ConversationMessageResponse;
  disclaimer: string;
}

export interface ResolutionSummaryRequest {
  analyst_notes?: string;
}

export interface ResolutionSummaryResponse {
  incident_id: string;
  summary: ResolutionSummaryOutput;
  citations: CitationSource[];
  validation_report: CitationValidationReport;
  model_info: Record<string, unknown>;
  generated_at: string;
}
