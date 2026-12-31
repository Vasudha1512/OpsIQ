import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';

function jsonRes(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function mockHealthyDashboardFetch(incidents: unknown[] = []) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const url = String(input);
    if (url.includes('/api/v1/session')) {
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
    if (url.includes('/health/ready')) {
      return jsonRes({
        status: 'ready',
        service: 'OpsIQ',
        version: '0.1.0',
        timestamp: '2026-12-26T16:00:00Z',
        capabilities: {
          live_sap_integration: false,
          transaction_execution: false,
          authentication_enabled: false,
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
            indexed_chunks: 26,
          },
        },
      });
    }
    if (url.includes('/health')) {
      return jsonRes({
        status: 'ok',
        service: 'OpsIQ',
        version: '0.1.0',
        environment: 'development',
        phase: 'phase_1_foundation',
        timestamp: '2026-12-26T16:00:00Z',
        capabilities: {
          live_sap_integration: false,
          transaction_execution: false,
          authentication_enabled: false,
        },
      });
    }
    if (url.includes('/incidents')) {
      return jsonRes({
        items: incidents,
        total: incidents.length,
        limit: 20,
        offset: 0,
      });
    }
    if (url.includes('/knowledge')) {
      return jsonRes({ items: [], total: 5, limit: 20, offset: 0 });
    }
    return jsonRes({});
  });
}

describe('OpsIQ App Shell, Navigation & Dashboard', () => {
  beforeEach(() => {
    window.history.replaceState({}, '', '/dashboard');
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders safety disclaimer, live backend metrics, and honest empty incident state', async () => {
    mockHealthyDashboardFetch([]);
    render(<App />);

    await waitFor(() => {
      expect(screen.getByRole('note', { name: /safety disclaimer/i })).toHaveTextContent(
        /no live SAP integration/i,
      );
      expect(screen.getByText('API Online')).toBeInTheDocument();
      expect(screen.getByText('DB Connected')).toBeInTheDocument();
      expect(screen.getByText('Gemini Configured')).toBeInTheDocument();
      expect(screen.getByText('26')).toBeInTheDocument();
      expect(screen.getByText('5')).toBeInTheDocument();
      expect(screen.getAllByText('Closed').length).toBeGreaterThanOrEqual(2);
      expect(screen.getByText('No incidents recorded yet')).toBeInTheDocument();
    });
  });

  it('navigates across Dashboard, Incidents, AI Investigation, and Knowledge Base', async () => {
    mockHealthyDashboardFetch([
      {
        id: 'inc-1',
        title: 'MIGO M7 021 deficit stock',
        description: 'Goods issue failed with M7 021.',
        module: 'MM',
        environment_label: 'NON-CONNECTED',
        priority: 'high',
        status: 'open',
        analyst_mode: 'junior_guided',
        error_codes: ['M7021'],
        t_codes: ['MIGO'],
        dump_names: [],
        idoc_statuses: [],
        resolution_notes: null,
        resolution_summary: null,
        message_count: 0,
        created_at: '2026-12-26T16:00:00Z',
        updated_at: '2026-12-26T16:00:00Z',
      },
    ]);

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText('MIGO M7 021 deficit stock')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Incidents' }));
    await waitFor(() => {
      expect(window.location.pathname).toBe('/incidents');
      expect(screen.getByRole('heading', { name: 'Incidents' })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'AI Investigation' }));
    await waitFor(() => {
      expect(window.location.pathname).toBe('/investigate');
      expect(
        screen.getByRole('heading', { name: 'AI Investigation Workbench' }),
      ).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Knowledge Base' }));
    await waitFor(() => {
      expect(window.location.pathname).toBe('/knowledge');
      expect(screen.getByRole('heading', { name: 'Knowledge Base' })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Dashboard' }));
    await waitFor(() => {
      expect(window.location.pathname).toBe('/dashboard');
      expect(screen.getByText('Welcome to OpsIQ')).toBeInTheDocument();
    });
  });

  it('displays an explicit error alert when the backend API cannot be reached', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('Failed to fetch'));
    render(<App />);

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Backend API unreachable');
    });
  });
});
