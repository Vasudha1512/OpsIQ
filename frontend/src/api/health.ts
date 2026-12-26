import { apiGet } from './client';
import type { HealthResponse, ReadinessResponse } from '../types/health';

export function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return apiGet<HealthResponse>('/health', { signal });
}

export function fetchReadiness(signal?: AbortSignal): Promise<ReadinessResponse> {
  // Backend returns HTTP 503 with structured JSON diagnostics when MongoDB is unreachable.
  return apiGet<ReadinessResponse>('/health/ready', { allowStatuses: [503], signal });
}
