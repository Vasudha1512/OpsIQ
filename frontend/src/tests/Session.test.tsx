import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { getCsrfToken, setCsrfToken } from '../api/client';
import {
  analyzeIncident,
  createIncident,
  deleteIncident,
  generateResolutionSummary,
  getConversationHistory,
  getIncident,
  listIncidents,
  sendFollowUpMessage,
  updateIncident,
} from '../api/incidents';
import { getSession, startSession } from '../api/session';
import type { SessionResponse } from '../types/session';

function jsonRes(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function makePublicSession(overrides: Partial<SessionResponse> = {}): SessionResponse {
  return {
    active: true,
    session_id: 'sess-pub-111',
    csrf_token: 'csrf-secret-xyz',
    created_at: '2026-12-31T13:00:00Z',
    last_seen_at: '2026-12-31T13:00:00Z',
    expires_at: '2027-01-01T13:00:00Z',
    seeded: true,
    reused: false,
    isolation_enabled: true,
    ...overrides,
  };
}

function makeHealthPayload() {
  return {
    status: 'ok',
    service: 'OpsIQ',
    version: '0.1.0',
    environment: 'production',
    phase: 'mvp',
    timestamp: '2026-12-31T13:00:00Z',
    capabilities: {
      live_sap_integration: false,
      transaction_execution: false,
      authentication_enabled: false,
      session_isolation_enabled: true,
      knowledge_public_writes_enabled: false,
    },
  };
}

function makeReadyPayload() {
  return {
    status: 'ready',
    service: 'OpsIQ',
    version: '0.1.0',
    timestamp: '2026-12-31T13:00:00Z',
    capabilities: {
      live_sap_integration: false,
      transaction_execution: false,
      authentication_enabled: false,
      session_isolation_enabled: true,
      knowledge_public_writes_enabled: false,
    },
    checks: {
      api: { status: 'ok' },
      mongodb: { status: 'connected', database: 'opsiq', error: null },
      gemini: { status: 'configured', model: 'gemini-3.5-flash-lite', key_exposed: false },
      rag: {
        status: 'ready',
        embedding_model: 'all-MiniLM-L6-v2',
        chroma_collection: 'sap_knowledge_base',
        chroma_dir_exists: true,
        indexed_chunks: 95,
      },
    },
  };
}

describe('Phase 10.6.4 Frontend Anonymous Session Wiring', () => {
  beforeEach(() => {
    setCsrfToken(null);
    window.localStorage.clear();
    window.sessionStorage.clear();
    window.history.replaceState({}, '', '/');
  });

  afterEach(() => {
    setCsrfToken(null);
    vi.restoreAllMocks();
  });

  it('deduplicates concurrent startSession calls and includes credentials without browser storage', async () => {
    let resolvePost!: (res: Response) => void;
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(
      () =>
        new Promise<Response>((resolve) => {
          resolvePost = resolve;
        }),
    );

    const p1 = startSession();
    const p2 = startSession();
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(fetchSpy.mock.calls[0][1]?.credentials).toBe('include');

    resolvePost(jsonRes(makePublicSession(), 201));
    const [r1, r2] = await Promise.all([p1, p2]);
    expect(r1.session_id).toBe('sess-pub-111');
    expect(r2.session_id).toBe('sess-pub-111');
    expect(getCsrfToken()).toBe('csrf-secret-xyz');
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });

  it('sends X-CSRF-Token on all 6 protected mutations and omits it on GET requests', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith('/api/v1/session')) {
        return jsonRes(makePublicSession({ reused: true }));
      }
      return jsonRes({ items: [], total: 0, limit: 20, offset: 0 });
    });

    await getSession();
    expect(getCsrfToken()).toBe('csrf-secret-xyz');

    await listIncidents();
    await getIncident('inc-1');
    await getConversationHistory('inc-1');

    await createIncident({ title: 'T', description: 'D' });
    await updateIncident('inc-1', { status: 'resolved' });
    await deleteIncident('inc-1');
    await analyzeIncident('inc-1');
    await sendFollowUpMessage('inc-1', { message: 'Follow-up' });
    await generateResolutionSummary('inc-1');

    const calls = fetchSpy.mock.calls.map(([url, init]) => ({
      url: String(url),
      method: init?.method ?? 'GET',
      credentials: init?.credentials,
      csrf: (init?.headers as Record<string, string> | undefined)?.['X-CSRF-Token'],
    }));

    // Every single request carries credentials: 'include'
    expect(calls.every((c) => c.credentials === 'include')).toBe(true);

    // GET requests omit X-CSRF-Token
    const gets = calls.filter((c) => c.method === 'GET');
    expect(gets.length).toBe(4);
    expect(gets.every((c) => c.csrf === undefined)).toBe(true);

    // All 6 state-changing incident mutations include the in-memory CSRF token
    const mutations = calls.filter((c) => c.method !== 'GET');
    expect(mutations.length).toBe(6);
    expect(mutations.every((c) => c.csrf === 'csrf-secret-xyz')).toBe(true);
  });

  it('launches a new public session on CTA click, blocks duplicate clicks, and navigates only after success', async () => {
    let finishStart!: (res: Response) => void;
    let startCalls = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith('/api/v1/session') && (init?.method ?? 'GET') === 'GET') {
        return jsonRes(
          { error: { code: 'session_required', message: 'Active demo session is required.' } },
          401,
        );
      }
      if (url.endsWith('/api/v1/session/start')) {
        startCalls += 1;
        return new Promise<Response>((resolve) => {
          finishStart = resolve;
        });
      }
      if (url.includes('/health/ready')) return jsonRes(makeReadyPayload());
      if (url.includes('/health')) return jsonRes(makeHealthPayload());
      if (url.includes('/incidents')) {
        return jsonRes({
          items: [
            {
              id: 'cloned-1',
              title: '[Demo] MIGO M7 021',
              description: 'Cloned demo incident.',
              module: 'MM',
              environment_label: 'DEMO-SAMPLE',
              priority: 'high',
              status: 'open',
              analyst_mode: 'junior_guided',
              error_codes: ['M7021'],
              t_codes: ['MIGO'],
              dump_names: [],
              idoc_statuses: [],
              resolution_notes: null,
              resolution_summary: null,
              message_count: 2,
              created_at: '2026-12-31T13:00:00Z',
              updated_at: '2026-12-31T13:00:00Z',
            },
          ],
          total: 1,
          limit: 200,
          offset: 0,
        });
      }
      if (url.includes('/knowledge')) return jsonRes({ items: [], total: 5, limit: 200, offset: 0 });
      return jsonRes({});
    });

    render(<App />);

    const launchBtn = screen.getAllByRole('button', { name: /Launch Demo Workspace/i })[0];
    fireEvent.click(launchBtn);
    // Immediate second click while in-flight must be ignored
    fireEvent.click(launchBtn);

    await waitFor(() => {
      expect(screen.getAllByText(/Launching demo workspace/i).length).toBeGreaterThanOrEqual(1);
    });
    expect(window.location.pathname).toBe('/');
    expect(startCalls).toBe(1);

    finishStart(jsonRes(makePublicSession(), 201));

    await waitFor(() => {
      expect(window.location.pathname).toBe('/dashboard');
      expect(screen.getByText('[Demo] MIGO M7 021')).toBeInTheDocument();
    });
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });

  it('keeps user on homepage and shows friendly error when session seeding fails', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith('/api/v1/session') && (init?.method ?? 'GET') === 'GET') {
        return jsonRes(
          { error: { code: 'session_required', message: 'Active demo session is required.' } },
          401,
        );
      }
      if (url.endsWith('/api/v1/session/start')) {
        return jsonRes(
          { error: { code: 'demo_templates_missing', message: 'Templates missing.' } },
          503,
        );
      }
      return jsonRes({});
    });

    render(<App />);
    fireEvent.click(screen.getAllByRole('button', { name: /Launch Demo Workspace/i })[0]);

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(
        /demo workspace templates are not currently available/i,
      );
    });
    expect(window.location.pathname).toBe('/');
    expect(getCsrfToken()).toBeNull();
  });

  it('restores existing public session on refresh without calling /session/start and keeps it across routes', async () => {
    window.history.replaceState({}, '', '/dashboard');
    let startCalls = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith('/api/v1/session')) {
        return jsonRes(makePublicSession({ reused: true }));
      }
      if (url.endsWith('/api/v1/session/start')) {
        startCalls += 1;
        return jsonRes(makePublicSession({ reused: true }));
      }
      if (url.includes('/health/ready')) return jsonRes(makeReadyPayload());
      if (url.includes('/health')) return jsonRes(makeHealthPayload());
      if (url.includes('/incidents')) return jsonRes({ items: [], total: 0, limit: 200, offset: 0 });
      if (url.includes('/knowledge')) return jsonRes({ items: [], total: 5, limit: 200, offset: 0 });
      return jsonRes({});
    });

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText('Welcome to OpsIQ')).toBeInTheDocument();
    });
    expect(startCalls).toBe(0);

    fireEvent.click(screen.getByRole('button', { name: 'Incidents' }));
    await waitFor(() => {
      expect(window.location.pathname).toBe('/incidents');
    });
    expect(startCalls).toBe(0);
  });

  it('recovers cleanly when a workspace request returns 401 session expired', async () => {
    window.history.replaceState({}, '', '/dashboard');
    let sessionChecks = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith('/api/v1/session')) {
        sessionChecks += 1;
        if (sessionChecks === 1) {
          return jsonRes(makePublicSession({ reused: true }));
        }
        return jsonRes(
          { error: { code: 'session_expired', message: 'Session expired.' } },
          401,
        );
      }
      if (url.endsWith('/api/v1/session/start')) {
        return jsonRes(makePublicSession({ session_id: 'sess-new-222', csrf_token: 'csrf-new' }), 201);
      }
      if (url.includes('/health/ready')) return jsonRes(makeReadyPayload());
      if (url.includes('/health')) return jsonRes(makeHealthPayload());
      if (url.includes('/incidents')) {
        if (getCsrfToken() === 'csrf-secret-xyz') {
          return jsonRes(
            { error: { code: 'session_expired', message: 'Demo session has expired.' } },
            401,
          );
        }
        return jsonRes({ items: [], total: 0, limit: 200, offset: 0 });
      }
      if (url.includes('/knowledge')) return jsonRes({ items: [], total: 5, limit: 200, offset: 0 });
      return jsonRes({});
    });

    render(<App />);
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/session has expired/i);
    });
    expect(getCsrfToken()).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: /Start New Demo Workspace/i }));
    await waitFor(() => {
      expect(screen.getByText('Welcome to OpsIQ')).toBeInTheDocument();
    });
    expect(getCsrfToken()).toBe('csrf-new');
  });

  it('preserves local development mode without calling POST /session/start', async () => {
    window.history.replaceState({}, '', '/dashboard');
    let startCalls = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith('/api/v1/session')) {
        return jsonRes({
          active: false,
          session_id: null,
          csrf_token: null,
          created_at: null,
          last_seen_at: null,
          expires_at: null,
          seeded: false,
          reused: false,
          isolation_enabled: false,
        });
      }
      if (url.endsWith('/api/v1/session/start')) {
        startCalls += 1;
        return jsonRes(makePublicSession(), 201);
      }
      if (url.includes('/health/ready')) return jsonRes(makeReadyPayload());
      if (url.includes('/health')) return jsonRes(makeHealthPayload());
      if (url.includes('/incidents')) {
        return jsonRes({
          items: [
            {
              id: 'local-1',
              title: 'Local Existing Incident',
              description: 'Existing local record.',
              module: 'MM',
              environment_label: 'DEMO-SAMPLE',
              priority: 'medium',
              status: 'open',
              analyst_mode: 'junior_guided',
              error_codes: ['M7021'],
              t_codes: ['MIGO'],
              dump_names: [],
              idoc_statuses: [],
              resolution_notes: null,
              resolution_summary: null,
              message_count: 0,
              created_at: '2026-12-31T13:00:00Z',
              updated_at: '2026-12-31T13:00:00Z',
            },
          ],
          total: 1,
          limit: 200,
          offset: 0,
        });
      }
      if (url.includes('/knowledge')) return jsonRes({ items: [], total: 5, limit: 200, offset: 0 });
      return jsonRes({});
    });

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText('Local Existing Incident')).toBeInTheDocument();
    });
    expect(startCalls).toBe(0);
    expect(getCsrfToken()).toBeNull();
  });
});
