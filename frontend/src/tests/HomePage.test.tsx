import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';

function jsonRes(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('OpsIQ Public Homepage (Option A)', () => {
  beforeEach(() => {
    window.history.replaceState({}, '', '/');
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders all 10 Option A sections, real screenshots, GitHub link, and disclaimer without backend calls', () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch');
    render(<App />);

    // Hero
    expect(
      screen.getByRole('heading', {
        name: 'Resolve SAP Complexity With Intelligent Investigation.',
      }),
    ).toBeInTheDocument();
    expect(screen.getByText('AI-Powered SAP Operations Intelligence')).toBeInTheDocument();
    expect(screen.getByText('Evidence-backed investigation')).toBeInTheDocument();
    expect(screen.getByText('Guided SAP troubleshooting')).toBeInTheDocument();
    expect(screen.getByText('Human-validated recommendations')).toBeInTheDocument();

    // Key section headings
    for (const heading of [
      'A Smarter Approach to SAP Support.',
      'Intelligence Across the Investigation Workflow.',
      'From Incident to Evidence-Based Action.',
      'One Workspace. Complete Investigation Visibility.',
      'Built Around Evidence. Designed for Control.',
      'Bring More Intelligence to SAP Investigation.',
    ]) {
      expect(screen.getByRole('heading', { name: heading })).toBeInTheDocument();
    }

    // 4 Feature cards
    for (const feat of [
      'AI Incident Investigation',
      'SAP Knowledge Retrieval',
      'Guided Troubleshooting',
      'Safe Human-Validated Recommendations',
    ]) {
      expect(screen.getByRole('heading', { name: feat })).toBeInTheDocument();
    }

    // 4 Process stages
    for (const stage of [
      'Describe the Incident',
      'Retrieve Relevant Knowledge',
      'Investigate with AI',
      'Review Evidence and Next Steps',
    ]) {
      expect(screen.getByRole('heading', { name: stage })).toBeInTheDocument();
    }

    // 4 Product Showcase views
    for (const title of [
      'AI Investigation Workbench',
      'Dashboard and Analytics',
      'Incident Management',
      'SAP Knowledge Base',
    ]) {
      expect(screen.getByRole('heading', { name: title })).toBeInTheDocument();
    }

    // Trust & safety controls
    for (const item of [
      'Source citations',
      'Evidence-grounded responses',
      'Facts separated from hypotheses',
      'Read-only investigation recommendations',
      'No automatic SAP transaction execution',
      'Human validation',
    ]) {
      expect(screen.getByRole('heading', { name: item })).toBeInTheDocument();
    }

    // Actual technology stack
    for (const tech of [
      'React',
      'TypeScript',
      'Python',
      'FastAPI',
      'Gemini AI',
      'ChromaDB',
      'RAG',
      'MongoDB',
    ]) {
      expect(screen.getByText(tech)).toBeInTheDocument();
    }

    // Real screenshot paths
    const srcs = screen.getAllByRole('img').map((img) => img.getAttribute('src'));
    expect(srcs).toContain('/screenshots/dashboard.png');
    expect(srcs).toContain('/screenshots/investigation.png');
    expect(srcs).toContain('/screenshots/incidents.png');
    expect(srcs).toContain('/screenshots/knowledge-base.png');

    // GitHub link + educational disclaimer
    const ghLinks = screen.getAllByRole('link', { name: /GitHub/i });
    expect(ghLinks.length).toBeGreaterThanOrEqual(1);
    expect(ghLinks[0]).toHaveAttribute('href', 'https://github.com/Vasudha1512/OpsIQ');
    expect(screen.getByText(/no live SAP integration and never executes SAP/i)).toBeInTheDocument();

    // No backend calls on public homepage load
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it('supports mobile menu, screenshot lightbox, launching /dashboard, and returning to /', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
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
          timestamp: '2026-12-31T10:00:00Z',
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
              indexed_chunks: 95,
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
          phase: 'mvp',
          timestamp: '2026-12-31T10:00:00Z',
          capabilities: {
            live_sap_integration: false,
            transaction_execution: false,
            authentication_enabled: false,
          },
        });
      }
      if (url.includes('/incidents')) {
        return jsonRes({ items: [], total: 0, limit: 200, offset: 0 });
      }
      if (url.includes('/knowledge')) {
        return jsonRes({ items: [], total: 5, limit: 200, offset: 0 });
      }
      return jsonRes({});
    });

    render(<App />);

    // Mobile menu open & close
    fireEvent.click(screen.getByRole('button', { name: 'Open navigation menu' }));
    expect(screen.getByRole('navigation', { name: 'Mobile homepage navigation' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Close navigation menu' }));

    // Lightbox open & close
    fireEvent.click(
      screen.getAllByRole('button', { name: /Inspect screenshot: OpsIQ Enterprise Dashboard/i })[0],
    );
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Close preview' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    // Launch Demo Workspace -> /dashboard
    fireEvent.click(screen.getAllByRole('button', { name: /Launch Demo Workspace/i })[0]);
    await waitFor(() => {
      expect(window.location.pathname).toBe('/dashboard');
      expect(screen.getByText('Welcome to OpsIQ')).toBeInTheDocument();
    });

    // Return to public homepage
    fireEvent.click(screen.getByRole('button', { name: 'Public Homepage' }));
    await waitFor(() => {
      expect(window.location.pathname).toBe('/');
      expect(
        screen.getByRole('heading', {
          name: 'Resolve SAP Complexity With Intelligent Investigation.',
        }),
      ).toBeInTheDocument();
    });
  });
});
