import { AI_REQUEST_TIMEOUT_MS, apiDelete, apiGet, apiPatch, apiPost, buildQueryString } from './client';
import type {
  AnalystMode,
  ConversationHistoryResponse,
  FollowUpMessageRequest,
  IncidentAnalyzeRequest,
  IncidentCreateRequest,
  IncidentDeleteResponse,
  IncidentListResponse,
  IncidentPriority,
  IncidentResponse,
  IncidentStatus,
  IncidentUpdateRequest,
  InvestigationResultResponse,
  ResolutionSummaryRequest,
  ResolutionSummaryResponse,
} from '../types/incident';
import type { SAPModule } from '../types/common';

export interface ListIncidentsParams {
  status?: IncidentStatus | '';
  module?: SAPModule | '';
  priority?: IncidentPriority | '';
  search?: string;
  limit?: number;
  offset?: number;
}

export function createIncident(payload: IncidentCreateRequest): Promise<IncidentResponse> {
  return apiPost<IncidentResponse>('/incidents', payload);
}

export function listIncidents(
  params: ListIncidentsParams = {},
  signal?: AbortSignal,
): Promise<IncidentListResponse> {
  const qs = buildQueryString({
    status: params.status,
    module: params.module,
    priority: params.priority,
    search: params.search,
    limit: params.limit ?? 20,
    offset: params.offset ?? 0,
  });
  return apiGet<IncidentListResponse>(`/incidents${qs}`, { signal });
}

export function getIncident(incidentId: string, signal?: AbortSignal): Promise<IncidentResponse> {
  return apiGet<IncidentResponse>(`/incidents/${encodeURIComponent(incidentId)}`, { signal });
}

export function updateIncident(
  incidentId: string,
  payload: IncidentUpdateRequest,
): Promise<IncidentResponse> {
  return apiPatch<IncidentResponse>(`/incidents/${encodeURIComponent(incidentId)}`, payload);
}

export function deleteIncident(incidentId: string): Promise<IncidentDeleteResponse> {
  return apiDelete<IncidentDeleteResponse>(`/incidents/${encodeURIComponent(incidentId)}`);
}

export function analyzeIncident(
  incidentId: string,
  payload: IncidentAnalyzeRequest = {},
): Promise<InvestigationResultResponse> {
  return apiPost<InvestigationResultResponse>(
    `/incidents/${encodeURIComponent(incidentId)}/analyze`,
    payload,
    { timeoutMs: AI_REQUEST_TIMEOUT_MS },
  );
}

export function sendFollowUpMessage(
  incidentId: string,
  payload: FollowUpMessageRequest,
): Promise<InvestigationResultResponse> {
  return apiPost<InvestigationResultResponse>(
    `/incidents/${encodeURIComponent(incidentId)}/messages`,
    payload,
    { timeoutMs: AI_REQUEST_TIMEOUT_MS },
  );
}

export function getConversationHistory(
  incidentId: string,
  params: { limit?: number; offset?: number } = {},
  signal?: AbortSignal,
): Promise<ConversationHistoryResponse> {
  const qs = buildQueryString({
    limit: params.limit ?? 100,
    offset: params.offset ?? 0,
  });
  return apiGet<ConversationHistoryResponse>(
    `/incidents/${encodeURIComponent(incidentId)}/messages${qs}`,
    { signal },
  );
}

export function generateResolutionSummary(
  incidentId: string,
  payload: ResolutionSummaryRequest = {},
): Promise<ResolutionSummaryResponse> {
  return apiPost<ResolutionSummaryResponse>(
    `/incidents/${encodeURIComponent(incidentId)}/summary`,
    payload,
    { timeoutMs: AI_REQUEST_TIMEOUT_MS },
  );
}

export type { AnalystMode };
