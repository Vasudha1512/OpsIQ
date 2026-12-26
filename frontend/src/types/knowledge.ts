import type { ParsedSAPTokens, SAPModule } from './common';

export type KBDocType = 'runbook' | 'error_guide' | 'sop' | 'rca' | 'faq' | 'reference';
export type KBDocStatus = 'pending' | 'indexed' | 'failed';
export type KBSourceType = 'uploaded' | 'cli' | 'sample_runbook';

export const KB_DOC_TYPES: KBDocType[] = [
  'runbook',
  'error_guide',
  'sop',
  'rca',
  'faq',
  'reference',
];

export const KB_DOC_STATUSES: KBDocStatus[] = ['indexed', 'pending', 'failed'];

export const ALLOWED_UPLOAD_EXTENSIONS = ['.pdf', '.md', '.markdown', '.txt', '.csv', '.json'];
export const MAX_UPLOAD_SIZE_MB = 20;

export interface KBDocumentResponse {
  id: string;
  title: string;
  filename: string;
  file_type: string;
  mime_type: string;
  size_bytes: number;
  content_hash: string;
  module: SAPModule;
  doc_type: KBDocType;
  tags: string[];
  error_codes: string[];
  t_codes: string[];
  page_count: number | null;
  chunk_count: number;
  status: KBDocStatus;
  error_message: string | null;
  source_type: KBSourceType;
  is_sample_material: boolean;
  embedding_model: string;
  created_at: string;
  updated_at: string;
}

export interface KBDocumentListResponse {
  items: KBDocumentResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface KBChunkResponse {
  chunk_id: string;
  doc_id: string;
  chunk_index: number;
  text: string;
  char_count: number;
  page_number: number | null;
  section_title: string | null;
  module: string;
  error_codes: string[];
  t_codes: string[];
  metadata: Record<string, unknown>;
}

export interface KBChunkListResponse {
  doc_id: string;
  title: string;
  items: KBChunkResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface KBDeleteResponse {
  deleted: boolean;
  doc_id: string;
  deleted_chunks: number;
  message: string;
}

export interface KBSearchRequest {
  query: string;
  module?: SAPModule | null;
  top_k?: number;
  include_below_threshold?: boolean;
}

export interface KBSearchHit {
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
  text: string;
  semantic_score: number;
  exact_match_boost: number;
  final_score: number;
  matched_error_codes: string[];
  matched_t_codes: string[];
  matched_dump_names: string[];
  matched_idoc_statuses: string[];
  error_codes: string[];
  t_codes: string[];
}

export interface KBSearchResponse {
  query: string;
  parsed_query: ParsedSAPTokens;
  module_filter: SAPModule | null;
  total_hits: number;
  min_relevance_score: number;
  below_threshold: boolean;
  hits: KBSearchHit[];
}
