import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';

describe('OpsIQ Phase 1 App Shell', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders safety disclaimer and live backend status', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith('/health/ready')) {
        return new Response(
          JSON.stringify({
            status: 'degraded',
            service: 'OpsIQ',
            version: '0.1.0',
            timestamp: '2026-12-26T14:30:00Z',
            capabilities: {
              live_sap_integration: false,
              transaction_execution: false,
              authentication_enabled: false,
            },
            checks: {
              api: { status: 'ok' },
              mongodb: { status: 'unreachable', database: 'opsiq', error: 'Connection refused' },
              gemini: { status: 'not_configured', model: 'gemini-2.5-flash', key_exposed: false },
              rag: {
                status: 'ready',
                embedding_model: 'all-MiniLM-L6-v2',
                chroma_collection: 'sap_knowledge_base',
                chroma_dir_exists: true,
              },
            },
          }),
          { status: 503, headers: { 'Content-Type': 'application/json' } },
        );
      }

      return new Response(
        JSON.stringify({
          status: 'ok',
          service: 'OpsIQ',
          version: '0.1.0',
          environment: 'development',
          phase: 'phase_1_foundation',
          timestamp: '2026-12-26T14:30:00Z',
          capabilities: {
            live_sap_integration: false,
            transaction_execution: false,
            authentication_enabled: false,
          },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    });

    render(<App />);

    expect(screen.getByRole('note', { name: /safety disclaimer/i })).toHaveTextContent(
      /no live SAP integration/i,
    );

    await waitFor(() => {
      expect(screen.getByText('Online')).toBeInTheDocument();
      expect(screen.getByText('Unreachable')).toBeInTheDocument();
      expect(screen.getByText('Not Set')).toBeInTheDocument();
    });

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(screen.getByText('all-MiniLM-L6-v2')).toBeInTheDocument();
  });

  it('displays an explicit error alert when the backend API cannot be reached', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('Failed to fetch'));

    render(<App />);

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Backend API unreachable');
    });
  });
});
