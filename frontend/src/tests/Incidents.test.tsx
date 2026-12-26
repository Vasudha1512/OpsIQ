import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { RouterProvider } from '../hooks/useRouter';
import { IncidentDetailPage } from '../pages/IncidentDetailPage';
import { IncidentsPage } from '../pages/IncidentsPage';

function jsonRes(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

const SAMPLE_INCIDENT = {
  id: 'inc-101',
  title: 'SD billing blocked in VFX3',
  description: 'Billing document VF03 not released to accounting and stuck in VFX3.',
  module: 'SD',
  environment_label: 'NON-CONNECTED',
  priority: 'high',
  status: 'open',
  analyst_mode: 'junior_guided',
  error_codes: ['VF050'],
  t_codes: ['VF03', 'VFX3'],
  dump_names: [],
  idoc_statuses: [],
  resolution_notes: null,
  resolution_summary: null,
  message_count: 2,
  created_at: '2026-12-26T16:00:00Z',
  updated_at: '2026-12-26T16:00:00Z',
};

describe('Incidents management flows', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('lists incidents, validates create form, creates incident, and confirms delete', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? 'GET';
      if (method === 'GET' && url.includes('/incidents')) {
        return jsonRes({ items: [SAMPLE_INCIDENT], total: 1, limit: 20, offset: 0 });
      }
      if (method === 'POST' && url.endsWith('/incidents')) {
        return jsonRes({ ...SAMPLE_INCIDENT, id: 'inc-102', title: 'New MM Incident' }, 201);
      }
      if (method === 'DELETE' && url.includes('/incidents/inc-101')) {
        return jsonRes({
          deleted: true,
          incident_id: 'inc-101',
          deleted_messages: 2,
          message: 'Deleted incident.',
        });
      }
      return jsonRes({});
    });

    render(
      <RouterProvider>
        <IncidentsPage />
      </RouterProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText('SD billing blocked in VFX3')).toBeInTheDocument();
      expect(screen.getByText('VF050')).toBeInTheDocument();
    });

    // Open create modal and submit blank to verify client-side validation
    fireEvent.click(screen.getByRole('button', { name: 'New Incident' }));
    fireEvent.click(screen.getByRole('button', { name: 'Create Incident' }));
    expect(screen.getByText('Title must be at least 3 characters.')).toBeInTheDocument();
    expect(screen.getByText('Description must be at least 10 characters.')).toBeInTheDocument();

    // Fill valid values and submit
    fireEvent.change(screen.getByLabelText(/Incident Title/i), {
      target: { value: 'New MM Incident' },
    });
    fireEvent.change(screen.getByLabelText(/Error Message & Description/i), {
      target: { value: 'MIGO goods issue failed with deficit stock M7 021.' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Create Incident' }));

    await waitFor(() => {
      expect(screen.getByText(/Created incident "New MM Incident"/i)).toBeInTheDocument();
    });

    // Delete with confirmation dialog
    fireEvent.click(screen.getByRole('button', { name: 'Delete incident SD billing blocked in VFX3' }));
    expect(screen.getByRole('dialog', { name: 'Delete incident?' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Delete Incident' }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/incidents/inc-101'),
        expect.objectContaining({ method: 'DELETE' }),
      );
    });
  });

  it('loads incident detail view and updates status', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? 'GET';
      if (url.includes('/messages')) {
        return jsonRes({ incident_id: 'inc-101', items: [], total: 0, limit: 100, offset: 0 });
      }
      if (method === 'PATCH') {
        return jsonRes({ ...SAMPLE_INCIDENT, status: 'resolved' });
      }
      return jsonRes(SAMPLE_INCIDENT);
    });

    render(
      <RouterProvider>
        <IncidentDetailPage incidentId="inc-101" />
      </RouterProvider>,
    );

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'SD billing blocked in VFX3' })).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText('Status'), { target: { value: 'resolved' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save Changes' }));

    await waitFor(() => {
      expect(screen.getByText('Incident updated successfully.')).toBeInTheDocument();
    });
  });
});
