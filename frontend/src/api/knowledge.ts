import { apiDelete, apiGet, apiPost, apiUpload, buildQueryString } from './client';
import type { SAPModule } from '../types/common';
import type {
  KBChunkListResponse,
  KBDeleteResponse,
  KBDocStatus,
  KBDocType,
  KBDocumentListResponse,
  KBDocumentResponse,
  KBSearchRequest,
  KBSearchResponse,
} from '../types/knowledge';

export interface ListDocumentsParams {
  module?: SAPModule | '';
  doc_type?: KBDocType | '';
  status?: KBDocStatus | '';
  search?: string;
  limit?: number;
  offset?: number;
}

export interface UploadDocumentParams {
  file: File;
  title?: string;
  module?: SAPModule | '';
  doc_type: KBDocType;
  tags?: string;
  is_sample_material?: boolean;
}

export function listDocuments(
  params: ListDocumentsParams = {},
  signal?: AbortSignal,
): Promise<KBDocumentListResponse> {
  const qs = buildQueryString({
    module: params.module,
    doc_type: params.doc_type,
    status: params.status,
    search: params.search,
    limit: params.limit ?? 20,
    offset: params.offset ?? 0,
  });
  return apiGet<KBDocumentListResponse>(`/knowledge${qs}`, { signal });
}

export function getDocument(docId: string, signal?: AbortSignal): Promise<KBDocumentResponse> {
  return apiGet<KBDocumentResponse>(`/knowledge/${encodeURIComponent(docId)}`, { signal });
}

export function uploadDocument(params: UploadDocumentParams): Promise<KBDocumentResponse> {
  const formData = new FormData();
  formData.append('file', params.file);
  if (params.title?.trim()) {
    formData.append('title', params.title.trim());
  }
  if (params.module) {
    formData.append('module', params.module);
  }
  formData.append('doc_type', params.doc_type);
  if (params.tags?.trim()) {
    formData.append('tags', params.tags.trim());
  }
  formData.append('is_sample_material', String(Boolean(params.is_sample_material)));
  return apiUpload<KBDocumentResponse>('/knowledge/upload', formData);
}

export function previewDocumentChunks(
  docId: string,
  params: { limit?: number; offset?: number } = {},
  signal?: AbortSignal,
): Promise<KBChunkListResponse> {
  const qs = buildQueryString({
    limit: params.limit ?? 50,
    offset: params.offset ?? 0,
  });
  return apiGet<KBChunkListResponse>(`/knowledge/${encodeURIComponent(docId)}/chunks${qs}`, {
    signal,
  });
}

export function reindexDocument(docId: string): Promise<KBDocumentResponse> {
  return apiPost<KBDocumentResponse>(
    `/knowledge/${encodeURIComponent(docId)}/reindex`,
    undefined,
    { timeoutMs: 60_000 },
  );
}

export function deleteDocument(docId: string): Promise<KBDeleteResponse> {
  return apiDelete<KBDeleteResponse>(`/knowledge/${encodeURIComponent(docId)}`);
}

export function searchKnowledge(payload: KBSearchRequest): Promise<KBSearchResponse> {
  return apiPost<KBSearchResponse>('/knowledge/search', payload);
}
