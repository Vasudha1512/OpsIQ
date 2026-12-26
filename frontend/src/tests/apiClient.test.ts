import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiClientError, apiGet, apiPost, apiUpload, buildQueryString } from '../api/client';

describe('API client', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it('builds clean query strings skipping blank values', () => {
    const qs = buildQueryString({ status: 'open', module: '', search: '  ', limit: 20, offset: 0 });
    expect(qs).toBe('?status=open&limit=20&offset=0');
    expect(buildQueryString({ status: '' })).toBe('');
  });

  it('parses structured backend error envelopes cleanly', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          error: {
            code: 'duplicate_document',
            message: 'Duplicate document detected.',
            details: { existing_doc_id: 'abc' },
          },
        }),
        { status: 409, headers: { 'Content-Type': 'application/json' } },
      ),
    );

    await expect(apiPost('/knowledge/upload', {})).rejects.toMatchObject({
      name: 'ApiClientError',
      status: 409,
      code: 'duplicate_document',
      message: 'Duplicate document detected.',
    });
  });

  it('maps network errors to a clear user-friendly ApiClientError', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('Failed to fetch'));
    await expect(apiGet('/health')).rejects.toBeInstanceOf(ApiClientError);
    await expect(apiGet('/health')).rejects.toMatchObject({
      status: 0,
      code: 'network_error',
    });
  });

  it('allows explicit non-2xx statuses such as 503 readiness payload', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ status: 'degraded' }), {
        status: 503,
        headers: { 'Content-Type': 'application/json' },
      }),
    );

    const data = await apiGet<{ status: string }>('/health/ready', { allowStatuses: [503] });
    expect(data.status).toBe('degraded');
  });

  it('does not override Content-Type when uploading FormData', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ ok: true }), {
        status: 201,
        headers: { 'Content-Type': 'application/json' },
      }),
    );

    const fd = new FormData();
    fd.append('file', new Blob(['hello'], { type: 'text/plain' }), 'note.txt');
    await apiUpload('/knowledge/upload', fd);

    const headers = spy.mock.calls[0][1]?.headers as Record<string, string>;
    expect(headers['Content-Type']).toBeUndefined();
  });

  it('handles request timeouts cleanly', async () => {
    vi.useFakeTimers();
    vi.spyOn(globalThis, 'fetch').mockImplementation((_input, init) => {
      return new Promise((_resolve, reject) => {
        init?.signal?.addEventListener('abort', () => {
          reject(new DOMException('Aborted', 'AbortError'));
        });
      });
    });

    const promise = apiGet('/health', { timeoutMs: 100 });
    vi.advanceTimersByTime(150);
    await expect(promise).rejects.toMatchObject({
      status: 504,
      code: 'request_timeout',
    });
  });
});
