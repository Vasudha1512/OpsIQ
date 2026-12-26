import type { ApiErrorEnvelope } from '../types/common';

const DEFAULT_API_BASE_URL = '/api/v1';
const DEFAULT_TIMEOUT_MS = 20_000;
export const AI_REQUEST_TIMEOUT_MS = 65_000;

export function getApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL?.trim();
  return (configured || DEFAULT_API_BASE_URL).replace(/\/+$/, '');
}

export class ApiClientError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;
  payload: unknown;

  constructor(
    message: string,
    status: number,
    options: { code?: string; details?: Record<string, unknown>; payload?: unknown } = {},
  ) {
    super(message);
    this.name = 'ApiClientError';
    this.status = status;
    this.code = options.code ?? 'api_error';
    this.details = options.details ?? {};
    this.payload = options.payload;
  }
}

export interface RequestOptions {
  allowStatuses?: number[];
  signal?: AbortSignal;
  timeoutMs?: number;
}

export function buildQueryString(
  params: Record<string, string | number | boolean | null | undefined>,
): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && String(value).trim() !== '') {
      search.set(key, String(value));
    }
  }
  const encoded = search.toString();
  return encoded ? `?${encoded}` : '';
}

function extractErrorInfo(body: unknown, status: number): {
  message: string;
  code: string;
  details: Record<string, unknown>;
} {
  if (typeof body === 'object' && body !== null && 'error' in body) {
    const env = body as ApiErrorEnvelope;
    return {
      message: env.error?.message || `Request failed with HTTP ${status}.`,
      code: env.error?.code || 'api_error',
      details: env.error?.details ?? {},
    };
  }
  if (status >= 500) {
    return {
      message: `Backend service error (HTTP ${status}). Please verify FastAPI and MongoDB are running.`,
      code: 'server_error',
      details: {},
    };
  }
  return {
    message: `Request failed with HTTP ${status}.`,
    code: 'http_error',
    details: {},
  };
}

async function apiRequest<T>(
  method: 'GET' | 'POST' | 'PATCH' | 'DELETE',
  path: string,
  options: RequestOptions & { json?: unknown; formData?: FormData } = {},
): Promise<T> {
  const url = `${getApiBaseUrl()}${path.startsWith('/') ? path : `/${path}`}`;
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;

  const controller = new AbortController();
  let timedOut = false;

  const onExternalAbort = () => controller.abort();
  if (options.signal) {
    if (options.signal.aborted) {
      controller.abort();
    } else {
      options.signal.addEventListener('abort', onExternalAbort, { once: true });
    }
  }

  const timer = window.setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  const headers: Record<string, string> = { Accept: 'application/json' };
  let requestBody: BodyInit | undefined;

  if (options.formData) {
    requestBody = options.formData;
  } else if (options.json !== undefined) {
    headers['Content-Type'] = 'application/json';
    requestBody = JSON.stringify(options.json);
  }

  try {
    const response = await fetch(url, {
      method,
      headers,
      body: requestBody,
      signal: controller.signal,
    });

    const isAllowed = response.ok || (options.allowStatuses?.includes(response.status) ?? false);
    const contentType = response.headers.get('content-type') ?? '';
    const body = contentType.includes('application/json')
      ? await response.json()
      : await response.text();

    if (!isAllowed) {
      const { message, code, details } = extractErrorInfo(body, response.status);
      throw new ApiClientError(message, response.status, { code, details, payload: body });
    }

    return body as T;
  } catch (err) {
    if (err instanceof ApiClientError) {
      throw err;
    }
    if (timedOut) {
      throw new ApiClientError(
        `Request timed out after ${Math.round(timeoutMs / 1000)} seconds. Please try again.`,
        504,
        { code: 'request_timeout' },
      );
    }
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err;
    }
    throw new ApiClientError(
      'Unable to reach the OpsIQ backend API. Confirm FastAPI is running on port 8000.',
      0,
      { code: 'network_error' },
    );
  } finally {
    window.clearTimeout(timer);
    options.signal?.removeEventListener('abort', onExternalAbort);
  }
}

export function apiGet<T>(path: string, options: RequestOptions = {}): Promise<T> {
  return apiRequest<T>('GET', path, options);
}

export function apiPost<T>(
  path: string,
  json?: unknown,
  options: RequestOptions = {},
): Promise<T> {
  return apiRequest<T>('POST', path, { ...options, json });
}

export function apiPatch<T>(
  path: string,
  json: unknown,
  options: RequestOptions = {},
): Promise<T> {
  return apiRequest<T>('PATCH', path, { ...options, json });
}

export function apiDelete<T>(path: string, options: RequestOptions = {}): Promise<T> {
  return apiRequest<T>('DELETE', path, options);
}

export function apiUpload<T>(
  path: string,
  formData: FormData,
  options: RequestOptions = {},
): Promise<T> {
  return apiRequest<T>('POST', path, {
    timeoutMs: 60_000,
    ...options,
    formData,
  });
}
