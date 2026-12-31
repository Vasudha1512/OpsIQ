import {
  SESSION_START_TIMEOUT_MS,
  apiGet,
  apiPost,
  setCsrfToken,
} from './client';
import type { SessionResponse } from '../types/session';

// Deduplicates concurrent POST /api/v1/session/start requests so rapid clicks
// or simultaneous effects never trigger duplicate session creation flows.
let inFlightStart: Promise<SessionResponse> | null = null;

export async function getSession(signal?: AbortSignal): Promise<SessionResponse> {
  const response = await apiGet<SessionResponse>('/session', {
    signal,
    skipUnauthorizedHandler: true,
  });
  setCsrfToken(response.active ? response.csrf_token : null);
  return response;
}

export function startSession(signal?: AbortSignal): Promise<SessionResponse> {
  if (inFlightStart) {
    return inFlightStart;
  }

  inFlightStart = apiPost<SessionResponse>('/session/start', undefined, {
    signal,
    timeoutMs: SESSION_START_TIMEOUT_MS,
    skipUnauthorizedHandler: true,
  })
    .then((response) => {
      setCsrfToken(response.active ? response.csrf_token : null);
      return response;
    })
    .finally(() => {
      inFlightStart = null;
    });

  return inFlightStart;
}
