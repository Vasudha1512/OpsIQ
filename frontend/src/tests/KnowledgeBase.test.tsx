import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { KnowledgeBasePage } from '../pages/KnowledgeBasePage';

function jsonRes(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

const SAMPLE_DOC = {
  id: 'doc-1',
  title: 'MM Goods Receipt Runbook',
  filename: 'mm_goods_receipt_troubleshooting.md',
  file_type: 'markdown',
  mime_type: 'text/markdown',
  size_bytes: 2048,
  content_hash: 'abc123def456',
  module: 'MM',
  doc_type: 'runbook',
  tags: ['mm'],
  error_codes: ['M7021', 'ME083'],
  t_codes: ['MIGO', 'MMBE'],
  page_count: null,
  chunk_count: 5,
  status: 'indexed',
  error_message: null,
  source_type: 'sample_runbook',
  is_sample_material: true,
  embedding_model: 'all-MiniLM-L6-v2',
  created_at: '2026-12-26T15:00:00Z',
  updated_at: '2026-12-26T15:00:00Z',
};

describe('Knowledge Base management UI', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('lists documents, validates uploads, uploads valid file, previews chunks, and searches KB', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? 'GET';
      if (url.includes('/knowledge/upload') && method === 'POST') {
        return jsonRes({ ...SAMPLE_DOC, id: 'doc-2', title: 'FI Guide', module: 'FI' }, 201);
      }
      if (url.includes('/knowledge/search') && method === 'POST') {
        return jsonRes({
          query: 'M7 021',
          parsed_query: {
            error_codes: ['M7021'],
            message_ids: ['M7 021'],
            t_codes: [],
            dump_names: [],
            idoc_statuses: [],
            inferred_module: 'MM',
          },
          module_filter: null,
          total_hits: 1,
          min_relevance_score: 0.35,
          below_threshold: false,
          hits: [
            {
              chunk_id: 'doc-1::chunk_0',
              doc_id: 'doc-1',
              title: 'MM Goods Receipt Runbook',
              module: 'MM',
              doc_type: 'runbook',
              source_type: 'sample_runbook',
              is_sample_material: true,
              chunk_index: 0,
              page_number: null,
              section_title: 'Scenario A',
              text: 'M7 021 deficit stock check in MMBE.',
              semantic_score: 0.65,
              exact_match_boost: 0.25,
              final_score: 0.9,
              matched_error_codes: ['M7021'],
              matched_t_codes: [],
              matched_dump_names: [],
              matched_idoc_statuses: [],
              error_codes: ['M7021'],
              t_codes: ['MMBE'],
            },
          ],
        });
      }
      if (url.includes('/knowledge/doc-1/chunks')) {
        return jsonRes({
          doc_id: 'doc-1',
          title: 'MM Goods Receipt Runbook',
          total: 1,
          limit: 10,
          offset: 0,
          items: [
            {
              chunk_id: 'doc-1::chunk_0',
              doc_id: 'doc-1',
              chunk_index: 0,
              text: 'Check unrestricted stock in MMBE for M7 021.',
              char_count: 44,
              page_number: null,
              section_title: 'Scenario A',
              module: 'MM',
              error_codes: ['M7021'],
              t_codes: ['MMBE'],
              metadata: {},
            },
          ],
        });
      }
      if (url.includes('/knowledge/doc-1')) {
        return jsonRes(SAMPLE_DOC);
      }
      return jsonRes({ items: [SAMPLE_DOC], total: 1, limit: 20, offset: 0 });
    });

    render(<KnowledgeBasePage />);

    await waitFor(() => {
      expect(screen.getByText('MM Goods Receipt Runbook')).toBeInTheDocument();
      expect(screen.getByText('Sample')).toBeInTheDocument();
    });

    // Chunk preview modal
    fireEvent.click(screen.getByRole('button', { name: 'Preview chunks for MM Goods Receipt Runbook' }));
    await waitFor(() => {
      expect(screen.getByText('Check unrestricted stock in MMBE for M7 021.')).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }));

    // Upload validation rejects .exe
    fireEvent.click(screen.getByRole('button', { name: 'Upload Document' }));
    const fileInput = screen.getByLabelText(/Document File/i);
    fireEvent.change(fileInput, {
      target: { files: [new File(['bad'], 'script.exe', { type: 'application/octet-stream' })] },
    });
    expect(screen.getByText(/Unsupported file type/i)).toBeInTheDocument();

    // Valid markdown upload succeeds
    fireEvent.change(fileInput, {
      target: { files: [new File(['# FI guide\nOB52'], 'fi_guide.md', { type: 'text/markdown' })] },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Upload & Index' }));
    await waitFor(() => {
      expect(screen.getByText(/Indexed "FI Guide"/i)).toBeInTheDocument();
    });

    // Search tab
    fireEvent.click(screen.getByRole('tab', { name: 'Search Knowledge Base' }));
    fireEvent.change(screen.getByLabelText('Knowledge base search query'), {
      target: { value: 'M7 021' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Search' }));

    await waitFor(() => {
      expect(screen.getByText('M7 021 deficit stock check in MMBE.')).toBeInTheDocument();
      expect(screen.getByText(/Parsed error: M7021/i)).toBeInTheDocument();
    });
  });
});
