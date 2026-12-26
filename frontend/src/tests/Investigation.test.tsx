import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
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
});
