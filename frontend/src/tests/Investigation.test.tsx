import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { RouterProvider } from '../hooks/useRouter';
import { InvestigationPage } from '../pages/InvestigationPage';

function jsonRes(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

const INCIDENT = {
  id: 'inc-mm-1',
  title: 'MIGO M7 021 stock deficit',
  description: 'Goods issue in MIGO failed with M7 021.',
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
};

const SUFFICIENT_RESULT = {
  incident: { ...INCIDENT, status: 'investigating', message_count: 2 },
  user_message: {
    id: 'm1',
    incident_id: 'inc-mm-1',
    role: 'user',
    content: 'Analyze incident (junior_guided): MIGO M7 021 stock deficit',
    analyst_mode: 'junior_guided',
    structured_response: null,
    citations: [],
    validation_report: null,
    evidence_status: null,
    parsed_tokens: null,
    model_info: {},
    created_at: '2026-12-26T16:01:00Z',
  },
  assistant_message: {
    id: 'm2',
    incident_id: 'inc-mm-1',
    role: 'assistant',
    content: 'M7 021 indicates deficit of stock during goods issue.',
    analyst_mode: 'junior_guided',
    evidence_status: 'sufficient',
    structured_response: {
      summary: 'M7 021 indicates deficit of stock during goods issue.',
      insufficient_evidence: false,
      documented_facts: [
        { statement: 'M7 021 occurs in MIGO when stock is insufficient.', source_ids: ['S1'] },
      ],
      likely_causes: [
        {
          hypothesis: 'Unrestricted stock is zero at the plant/storage location.',
          likelihood: 'high',
          rationale: 'Matches documented M7 021 behavior.',
          source_ids: ['S1'],
        },
      ],
      investigation_steps: [
        {
          step_number: 1,
          action: 'Check stock levels in MMBE.',
          why_it_matters: 'Confirms available unrestricted stock.',
          t_code: 'MMBE',
          is_read_only: true,
          requires_human_validation: true,
          source_ids: ['S1'],
        },
      ],
      supported_error_codes: ['M7021'],
      supported_t_codes: ['MIGO', 'MMBE'],
      knowledge_gaps: [],
      escalation_notes: 'Attach MMBE screenshot before escalating.',
    },
    citations: [
      {
        source_id: 'S1',
        chunk_id: 'doc::chunk_0',
        doc_id: 'doc1',
        title: 'mm goods receipt troubleshooting',
        module: 'MM',
        doc_type: 'runbook',
        source_type: 'sample_runbook',
        is_sample_material: true,
        chunk_index: 0,
        page_number: null,
        section_title: 'Scenario A',
        excerpt: 'Check stock in MMBE for M7 021.',
        semantic_score: 0.72,
        exact_match_boost: 0.25,
        final_score: 0.97,
        error_codes: ['M7021'],
        t_codes: ['MIGO', 'MMBE'],
      },
    ],
    validation_report: {
      valid_source_ids: ['S1'],
      removed_invalid_citations: ['S99'],
      removed_unverified_t_codes: [],
      removed_unverified_error_codes: [],
      flagged_sap_note_mentions: [],
    },
    parsed_tokens: null,
    model_info: { model: 'gemini-3.5-flash-lite', latency_ms: 4100, retrieved_chunks: 4 },
    created_at: '2026-12-26T16:01:04Z',
  },
  disclaimer: 'Read-only guidance only.',
};

describe('AI Investigation Workbench', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('runs grounded analysis, displays facts/hypotheses/steps/citations, and supports follow-up', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? 'GET';
      if (url.endsWith('/analyze') && method === 'POST') {
        return jsonRes(SUFFICIENT_RESULT);
      }
      if (url.endsWith('/messages') && method === 'POST') {
        return jsonRes({
          ...SUFFICIENT_RESULT,
          user_message: { ...SUFFICIENT_RESULT.user_message, id: 'm3', content: 'Checked MMBE.' },
          assistant_message: {
            ...SUFFICIENT_RESULT.assistant_message,
            id: 'm4',
            analyst_mode: 'senior_concise',
          },
        });
      }
      if (url.includes('/messages')) {
        return jsonRes({ incident_id: 'inc-mm-1', items: [], total: 0, limit: 100, offset: 0 });
      }
      if (url.includes('/incidents/inc-mm-1')) {
        return jsonRes(INCIDENT);
      }
      return jsonRes({ items: [INCIDENT], total: 1, limit: 50, offset: 0 });
    });

    render(
      <RouterProvider>
        <InvestigationPage initialIncidentId="inc-mm-1" />
      </RouterProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText('Ready to analyze this incident')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /Run Grounded Analysis/i }));

    await waitFor(() => {
      expect(screen.getByText('Sufficient Evidence')).toBeInTheDocument();
      expect(screen.getByRole('heading', { name: /Confirmed Facts/i })).toBeInTheDocument();
      expect(screen.getByRole('heading', { name: /Possible Hypotheses/i })).toBeInTheDocument();
      expect(screen.getByText(/Not confirmed facts/i)).toBeInTheDocument();
      expect(screen.getByText('Check stock levels in MMBE.')).toBeInTheDocument();
      expect(screen.getByText('Educational Sample Material')).toBeInTheDocument();
      expect(screen.getByText(/Guardrail Audit/i)).toBeInTheDocument();
    });

    // Click citation chip to expand excerpt
    fireEvent.click(screen.getAllByRole('button', { name: '[S1]' })[0]);
    expect(screen.getByText('Check stock in MMBE for M7 021.')).toBeInTheDocument();

    // Switch mode and send follow-up
    fireEvent.click(screen.getByRole('button', { name: /Senior Concise/i }));
    fireEvent.change(screen.getByLabelText('Follow-up Question'), {
      target: { value: 'Checked MMBE.' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/incidents/inc-mm-1/messages'),
        expect.objectContaining({
          method: 'POST',
          body: expect.stringContaining('"senior_concise"'),
        }),
      );
    });
  });

  it('renders insufficient-evidence alert clearly without fabricated steps', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith('/analyze') && init?.method === 'POST') {
        return jsonRes({
          ...SUFFICIENT_RESULT,
          assistant_message: {
            ...SUFFICIENT_RESULT.assistant_message,
            evidence_status: 'insufficient',
            citations: [],
            structured_response: {
              summary: 'The current OpsIQ knowledge base does not contain sufficient evidence.',
              insufficient_evidence: true,
              documented_facts: [],
              likely_causes: [],
              investigation_steps: [],
              supported_error_codes: [],
              supported_t_codes: [],
              knowledge_gaps: ['No chunks exceeded threshold 0.35.'],
              escalation_notes: 'Collect SAP error logs manually.',
            },
          },
        });
      }
      if (url.includes('/messages')) {
        return jsonRes({ incident_id: 'inc-mm-1', items: [], total: 0, limit: 100, offset: 0 });
      }
      if (url.includes('/incidents/inc-mm-1')) {
        return jsonRes(INCIDENT);
      }
      return jsonRes({ items: [INCIDENT], total: 1, limit: 50, offset: 0 });
    });

    render(
      <RouterProvider>
        <InvestigationPage initialIncidentId="inc-mm-1" />
      </RouterProvider>,
    );

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Run Grounded Analysis/i })).toBeEnabled();
    });

    fireEvent.click(screen.getByRole('button', { name: /Run Grounded Analysis/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Insufficient knowledge-base evidence');
      expect(screen.queryByText(/Possible Hypotheses/i)).not.toBeInTheDocument();
      expect(screen.queryByText(/Recommended Investigation Steps/i)).not.toBeInTheDocument();
    });
  });

  it('preserves displayed messages when refresh or follow-up fails and never replaces them with loading state', async () => {
    let failRefresh = false;
    const delayedRefresh: { resolve?: (res: Response) => void } = {};
    const initialHistory = {
      incident_id: 'inc-mm-1',
      items: [
        { ...SUFFICIENT_RESULT.user_message, id: 'u1', content: 'Initial persisted question.' },
        { ...SUFFICIENT_RESULT.assistant_message, id: 'a1' },
      ],
      total: 2,
      limit: 100,
      offset: 0,
    };

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? 'GET';
      if (url.endsWith('/messages') && method === 'POST') {
        return jsonRes(
          {
            error: {
              code: 'gemini_unavailable',
              message: 'Gemini temporarily unavailable. Please retry.',
              details: {},
            },
          },
          503,
        );
      }
      if (url.includes('/messages')) {
        if (failRefresh) {
          return new Promise<Response>((resolve) => {
            delayedRefresh.resolve = resolve;
          });
        }
        return jsonRes(initialHistory);
      }
      if (url.includes('/incidents/inc-mm-1')) {
        if (failRefresh) {
          return jsonRes(
            { error: { code: 'database_unavailable', message: 'MongoDB hiccup', details: {} } },
            503,
          );
        }
        return jsonRes({ ...INCIDENT, message_count: 2 });
      }
      return jsonRes({ items: [{ ...INCIDENT, message_count: 2 }], total: 1, limit: 50, offset: 0 });
    });

    render(
      <RouterProvider>
        <InvestigationPage initialIncidentId="inc-mm-1" />
      </RouterProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText('Initial persisted question.')).toBeInTheDocument();
      expect(screen.getByText('Check stock levels in MMBE.')).toBeInTheDocument();
    });

    // Follow-up failure must NOT erase previously loaded messages
    fireEvent.change(screen.getByLabelText('Follow-up Question'), {
      target: { value: 'Try another check' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Gemini temporarily unavailable');
    });
    expect(screen.getByText('Initial persisted question.')).toBeInTheDocument();
    expect(screen.getByText('Check stock levels in MMBE.')).toBeInTheDocument();

    // Same-incident refresh loading must keep existing messages visible (not replace with spinner)
    failRefresh = true;
    fireEvent.click(screen.getByRole('button', { name: 'Refresh conversation' }));

    await waitFor(() => {
      expect(screen.getByText(/Syncing conversation history/i)).toBeInTheDocument();
    });
    expect(screen.getByText('Initial persisted question.')).toBeInTheDocument();
    expect(screen.getByText('Check stock levels in MMBE.')).toBeInTheDocument();

    // Refresh failure must keep existing messages intact
    delayedRefresh.resolve?.(
      jsonRes(
        { error: { code: 'database_unavailable', message: 'MongoDB hiccup', details: {} } },
        503,
      ),
    );
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('MongoDB hiccup');
    });
    expect(screen.getByText('Initial persisted question.')).toBeInTheDocument();
    expect(screen.getByText('Check stock levels in MMBE.')).toBeInTheDocument();
  });

  it('prevents cross-incident message mixing when an in-flight analysis resolves after switching incidents', async () => {
    const INCIDENT_B = {
      ...INCIDENT,
      id: 'inc-sd-2',
      title: 'SD billing VF 003 error',
      description: 'Account determination failed.',
      module: 'SD',
      error_codes: ['VF003'],
      t_codes: ['VF01'],
      message_count: 2,
    };

    const slowAnalyzeA: { resolve?: (res: Response) => void } = {};

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? 'GET';
      if (url.includes('/incidents/inc-mm-1/analyze') && method === 'POST') {
        return new Promise<Response>((resolve) => {
          slowAnalyzeA.resolve = resolve;
        });
      }
      if (url.includes('/incidents/inc-sd-2/messages')) {
        return jsonRes({
          incident_id: 'inc-sd-2',
          items: [
            {
              ...SUFFICIENT_RESULT.user_message,
              id: 'b-u1',
              incident_id: 'inc-sd-2',
              content: 'SD incident B message.',
            },
          ],
          total: 1,
          limit: 100,
          offset: 0,
        });
      }
      if (url.includes('/incidents/inc-mm-1/messages')) {
        return jsonRes({ incident_id: 'inc-mm-1', items: [], total: 0, limit: 100, offset: 0 });
      }
      if (url.includes('/incidents/inc-sd-2')) {
        return jsonRes(INCIDENT_B);
      }
      if (url.includes('/incidents/inc-mm-1')) {
        return jsonRes(INCIDENT);
      }
      return jsonRes({ items: [INCIDENT, INCIDENT_B], total: 2, limit: 50, offset: 0 });
    });

    render(
      <RouterProvider>
        <InvestigationPage initialIncidentId="inc-mm-1" />
      </RouterProvider>,
    );

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Run Grounded Analysis/i })).toBeEnabled();
    });

    // Start slow analysis on Incident A
    fireEvent.click(screen.getByRole('button', { name: /Run Grounded Analysis/i }));
    await waitFor(() => {
      expect(screen.getByText(/Retrieving ChromaDB sources/i)).toBeInTheDocument();
    });

    // Switch to Incident B while Incident A's analysis is still pending
    fireEvent.change(screen.getByLabelText('Active Incident'), {
      target: { value: 'inc-sd-2' },
    });

    await waitFor(() => {
      expect(screen.getByText('SD incident B message.')).toBeInTheDocument();
    });
    // Incident A's analyzing banner must not leak onto Incident B
    expect(screen.queryByText(/Retrieving ChromaDB sources/i)).not.toBeInTheDocument();

    // Now resolve stale analysis for Incident A — must NOT overwrite or append onto Incident B
    slowAnalyzeA.resolve?.(jsonRes(SUFFICIENT_RESULT));
    await waitFor(() => {
      expect(screen.getByText('SD incident B message.')).toBeInTheDocument();
    });
    expect(screen.queryByText('Check stock levels in MMBE.')).not.toBeInTheDocument();
    expect(screen.getAllByText(/MIGO M7 021 stock deficit/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText(/Analyze incident \(junior_guided\)/i)).not.toBeInTheDocument();
  });

  it('orders tied timestamps deterministically (user before assistant), deduplicates IDs, and loads paginated history', async () => {
    const tiedTime = '2026-12-27T07:32:04.739Z';
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/messages') && url.includes('offset=2')) {
        return jsonRes({
          incident_id: 'inc-mm-1',
          items: [
            {
              ...SUFFICIENT_RESULT.user_message,
              id: 'u-page2',
              content: 'Page 2 follow-up turn.',
              created_at: '2026-12-27T07:40:00Z',
            },
          ],
          total: 3,
          limit: 100,
          offset: 2,
        });
      }
      if (url.includes('/messages')) {
        // Deliberately return assistant BEFORE user with identical timestamp, plus a duplicate
        return jsonRes({
          incident_id: 'inc-mm-1',
          items: [
            { ...SUFFICIENT_RESULT.assistant_message, id: 'a-tied', created_at: tiedTime },
            {
              ...SUFFICIENT_RESULT.user_message,
              id: 'u-tied',
              content: 'User question tied timestamp.',
              created_at: tiedTime,
            },
            {
              ...SUFFICIENT_RESULT.user_message,
              id: 'u-tied',
              content: 'User question tied timestamp.',
              created_at: tiedTime,
            },
          ],
          total: 3,
          limit: 100,
          offset: 0,
        });
      }
      if (url.includes('/incidents/inc-mm-1')) {
        return jsonRes({ ...INCIDENT, message_count: 3 });
      }
      return jsonRes({ items: [{ ...INCIDENT, message_count: 3 }], total: 1, limit: 50, offset: 0 });
    });

    render(
      <RouterProvider>
        <InvestigationPage initialIncidentId="inc-mm-1" />
      </RouterProvider>,
    );

    await waitFor(() => {
      expect(screen.getAllByText('User question tied timestamp.')).toHaveLength(1);
      expect(screen.getByText('Check stock levels in MMBE.')).toBeInTheDocument();
    });

    // User message must appear BEFORE assistant card despite reversed backend order on tied timestamp
    const userEl = screen.getByText('User question tied timestamp.');
    const assistantEl = screen.getByText('Check stock levels in MMBE.');
    expect(
      Boolean(userEl.compareDocumentPosition(assistantEl) & Node.DOCUMENT_POSITION_FOLLOWING),
    ).toBe(true);

    // Load remaining paginated message
    fireEvent.click(screen.getByRole('button', { name: /Load more \(1\)/i }));
    await waitFor(() => {
      expect(screen.getByText('Page 2 follow-up turn.')).toBeInTheDocument();
    });
  });

  it('collapses long response sections and summary card by default while keeping Problem Understanding and Steps visible', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/messages')) {
        return jsonRes({
          incident_id: 'inc-mm-1',
          items: [
            {
              ...SUFFICIENT_RESULT.assistant_message,
              id: 'a-collapse',
              structured_response: {
                ...SUFFICIENT_RESULT.assistant_message.structured_response,
                knowledge_gaps: ['Missing warehouse storage bin screenshot.'],
              },
            },
          ],
          total: 1,
          limit: 100,
          offset: 0,
        });
      }
      if (url.includes('/incidents/inc-mm-1')) {
        return jsonRes({
          ...INCIDENT,
          message_count: 1,
          resolution_summary: {
            executive_summary: 'Brief summary text.',
            root_cause_status: 'Pending MMBE check.',
            key_findings: ['Finding A'],
            actions_taken_or_recommended: ['Action A'],
            next_steps: ['Next A'],
            source_ids: ['S1'],
          },
        });
      }
      return jsonRes({ items: [INCIDENT], total: 1, limit: 50, offset: 0 });
    });

    render(
      <RouterProvider>
        <InvestigationPage initialIncidentId="inc-mm-1" />
      </RouterProvider>,
    );

    await waitFor(() => {
      expect(
        screen.getByText('M7 021 indicates deficit of stock during goods issue.'),
      ).toBeInTheDocument();
      // Latest turn keeps Recommended Investigation Steps open by default
      expect(screen.getByText('Check stock levels in MMBE.')).toBeInTheDocument();
      // Long secondary sections start collapsed
      expect(
        screen.queryByText('M7 021 occurs in MIGO when stock is insufficient.'),
      ).not.toBeInTheDocument();
      expect(screen.queryByText('Missing warehouse storage bin screenshot.')).not.toBeInTheDocument();
      expect(screen.queryByText('Finding A')).not.toBeInTheDocument();
    });

    // Expand Confirmed Facts directly
    fireEvent.click(screen.getByRole('button', { name: /^Confirmed Facts/i }));
    expect(
      screen.getByText('M7 021 occurs in MIGO when stock is insufficient.'),
    ).toBeInTheDocument();

    // Expand all opens Knowledge Gaps, Escalation Notes, Guardrail Audit
    fireEvent.click(screen.getByRole('button', { name: 'Expand all' }));
    expect(screen.getByText('Missing warehouse storage bin screenshot.')).toBeInTheDocument();
    expect(screen.getByText('Attach MMBE screenshot before escalating.')).toBeInTheDocument();

    // Expand compact Resolution Summary card
    fireEvent.click(screen.getByRole('button', { name: /Grounded Resolution \/ Handoff Summary/i }));
    expect(screen.getByText('Finding A')).toBeInTheDocument();
  });

  it('restores MongoDB conversation, follow-up, and summary after navigating away and back to /investigate', async () => {
    window.history.replaceState({}, '', '/investigate/inc-mm-1');
    const summaryObj = {
      executive_summary: 'Persisted executive handoff summary.',
      root_cause_status: 'Hypothesis pending MMBE confirmation.',
      key_findings: ['Stock deficit in plant 1000.'],
      actions_taken_or_recommended: ['Inspect MMBE.'],
      next_steps: ['Confirm physical count.'],
      source_ids: ['S1'],
    };
    const incWithHistory = {
      ...INCIDENT,
      status: 'investigating',
      message_count: 3,
      resolution_summary: summaryObj,
    };
    const historyPayload = {
      incident_id: 'inc-mm-1',
      items: [
        { ...SUFFICIENT_RESULT.user_message, id: 'p-u1', content: 'Original persisted query.' },
        { ...SUFFICIENT_RESULT.assistant_message, id: 'p-a1' },
        {
          ...SUFFICIENT_RESULT.user_message,
          id: 'p-u2',
          content: 'Persisted follow-up question.',
          created_at: '2026-12-26T16:05:00Z',
        },
      ],
      total: 3,
      limit: 100,
      offset: 0,
    };

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith('/health/ready')) {
        return jsonRes({
          status: 'ready',
          checks: {
            mongodb: { status: 'connected', database: 'opsiq' },
            rag: { status: 'ready', indexed_chunks: 95, chroma_collection: 'sap_knowledge_base', embedding_model: 'all-MiniLM-L6-v2' },
            gemini: { status: 'configured', model: 'gemini-3.5-flash-lite' },
          },
        });
      }
      if (url.endsWith('/health')) {
        return jsonRes({ status: 'ok', version: '0.1.0', environment: 'test' });
      }
      if (url.includes('/knowledge')) {
        return jsonRes({ items: [], total: 0, limit: 200, offset: 0 });
      }
      if (url.includes('/incidents/inc-mm-1/messages')) {
        return jsonRes(historyPayload);
      }
      if (url.includes('/incidents/inc-mm-1')) {
        return jsonRes(incWithHistory);
      }
      return jsonRes({ items: [incWithHistory], total: 1, limit: 50, offset: 0 });
    });

    render(<App />);

    // Direct /investigate/:id loads full history + follow-up + summary
    await waitFor(() => {
      expect(screen.getByText('Original persisted query.')).toBeInTheDocument();
      expect(screen.getByText('Persisted follow-up question.')).toBeInTheDocument();
      expect(screen.getByText('Persisted executive handoff summary.')).toBeInTheDocument();
    });

    // Navigate away to Dashboard (unmounts InvestigationPage)
    fireEvent.click(screen.getByRole('button', { name: /^Dashboard$/ }));
    await waitFor(() => {
      expect(screen.getByText('Welcome to OpsIQ')).toBeInTheDocument();
    });

    // Return via sidebar "AI Investigation" (routes to bare /investigate)
    fireEvent.click(screen.getByRole('button', { name: /^AI Investigation$/ }));

    // Previously investigated incident & full MongoDB history are restored automatically
    await waitFor(() => {
      expect(window.location.pathname).toBe('/investigate/inc-mm-1');
      expect(screen.getByText('Original persisted query.')).toBeInTheDocument();
      expect(screen.getByText('Persisted follow-up question.')).toBeInTheDocument();
      expect(screen.getByText('Persisted executive handoff summary.')).toBeInTheDocument();
    });
  });

  it('auto-restores latest incident with MongoDB history on fresh bare /investigate load (refresh)', async () => {
    window.history.replaceState({}, '', '/investigate');
    const emptyInc = { ...INCIDENT, id: 'inc-empty', title: 'Empty open incident', message_count: 0 };
    const histInc = { ...INCIDENT, id: 'inc-hist', title: 'Saved investigation', message_count: 2 };

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/incidents/inc-hist/messages')) {
        return jsonRes({
          incident_id: 'inc-hist',
          items: [
            { ...SUFFICIENT_RESULT.user_message, id: 'h-u1', incident_id: 'inc-hist', content: 'Reloaded turn from MongoDB.' },
            { ...SUFFICIENT_RESULT.assistant_message, id: 'h-a1', incident_id: 'inc-hist' },
          ],
          total: 2,
          limit: 100,
          offset: 0,
        });
      }
      if (url.includes('/incidents/inc-hist')) {
        return jsonRes(histInc);
      }
      return jsonRes({ items: [emptyInc, histInc], total: 2, limit: 50, offset: 0 });
    });

    render(
      <RouterProvider>
        <InvestigationPage />
      </RouterProvider>,
    );

    await waitFor(() => {
      expect(window.location.pathname).toBe('/investigate/inc-hist');
      expect(screen.getByText('Reloaded turn from MongoDB.')).toBeInTheDocument();
    });
  });
});
