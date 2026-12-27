import { ChevronLeft, ChevronRight } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { getDocument, previewDocumentChunks } from '../../api/knowledge';
import type { KBChunkResponse, KBDocumentResponse } from '../../types/knowledge';
import { formatBytes, formatDateTime, formatDocTypeLabel } from '../../utils/format';
import { KBStatusBadge, ModuleBadge } from '../common/Badges';
import { ErrorBanner, LoadingState } from '../common/FeedbackStates';
import { Modal } from '../common/Modal';

const CHUNK_PAGE_SIZE = 10;

interface ChunkPreviewModalProps {
  docId: string | null;
  onClose: () => void;
}

export function ChunkPreviewModal({ docId, onClose }: ChunkPreviewModalProps) {
  const [doc, setDoc] = useState<KBDocumentResponse | null>(null);
  const [chunks, setChunks] = useState<KBChunkResponse[]>([]);
  const [totalChunks, setTotalChunks] = useState(0);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setOffset(0);
  }, [docId]);

  const load = useCallback(
    async (id: string, signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const [docData, chunkData] = await Promise.all([
          getDocument(id, signal),
          previewDocumentChunks(id, { limit: CHUNK_PAGE_SIZE, offset }, signal),
        ]);
        setDoc(docData);
        setChunks(chunkData.items);
        setTotalChunks(chunkData.total);
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        setError(err instanceof Error ? err.message : 'Unable to load document chunks.');
      } finally {
        setLoading(false);
      }
    },
    [offset],
  );

  useEffect(() => {
    if (!docId) return;
    const controller = new AbortController();
    void load(docId, controller.signal);
    return () => controller.abort();
  }, [docId, load]);

  return (
    <Modal
      open={Boolean(docId)}
      title={doc?.title ?? 'Document Details & Chunks'}
      subtitle={doc ? `${doc.filename} · ${formatBytes(doc.size_bytes)} · ${doc.embedding_model}` : undefined}
      onClose={onClose}
      size="xl"
    >
      {loading ? (
        <LoadingState label="Loading document metadata and ChromaDB chunks…" />
      ) : error ? (
        <ErrorBanner title="Failed to load document" message={error} />
      ) : doc ? (
        <div className="space-y-4">
          <div className="rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-4 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <ModuleBadge module={doc.module} />
              <KBStatusBadge status={doc.status} />
              <span className="rounded-full bg-white px-2.5 py-0.5 text-[11px] font-medium text-[#172B4D] ring-1 ring-inset ring-[#E2E8F0]">
                {formatDocTypeLabel(doc.doc_type)}
              </span>
              {doc.is_sample_material ? (
                <span className="rounded-full bg-amber-50 px-2.5 py-0.5 text-[11px] font-medium text-amber-800 ring-1 ring-inset ring-amber-200/80">
                  Educational Sample Material
                </span>
              ) : null}
            </div>

            <dl className="mt-3.5 grid gap-3 border-t border-[#E2E8F0] pt-3 text-[11px] sm:grid-cols-3">
              <div>
                <dt className="text-[#64748B]">Chunks / Pages</dt>
                <dd className="tabular-nums mt-0.5 font-mono font-medium text-[#172B4D]">
                  {doc.chunk_count} chunks {doc.page_count ? `/ ${doc.page_count} pages` : ''}
                </dd>
              </div>
              <div>
                <dt className="text-[#64748B]">MIME / Type</dt>
                <dd className="mt-0.5 font-mono font-medium text-[#172B4D]">
                  {doc.mime_type} ({doc.file_type})
                </dd>
              </div>
              <div>
                <dt className="text-[#64748B]">Updated</dt>
                <dd className="mt-0.5 font-medium text-[#172B4D]">
                  {formatDateTime(doc.updated_at)}
                </dd>
              </div>
              <div className="sm:col-span-3">
                <dt className="text-[#64748B]">SHA-256 Hash</dt>
                <dd
                  className="mt-0.5 truncate rounded bg-white px-2 py-1 font-mono text-[10px] text-[#172B4D] ring-1 ring-inset ring-[#E2E8F0]"
                  title={doc.content_hash}
                >
                  {doc.content_hash}
                </dd>
              </div>
            </dl>

            {doc.error_message ? (
              <p className="mt-3 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-[11px] text-[#DC2626]">
                Indexing error: {doc.error_message}
              </p>
            ) : null}
          </div>

          <div className="space-y-3">
            <h3 className="text-xs font-semibold text-[#172B4D]">
              Indexed ChromaDB Chunks ({totalChunks})
            </h3>
            {chunks.length === 0 ? (
              <p className="rounded-lg border border-dashed border-[#CBD5E1] bg-[#F8FAFC] p-4 text-center text-xs italic text-[#64748B]">
                No indexed chunks stored for this document.
              </p>
            ) : (
              chunks.map((chunk) => (
                <div
                  key={chunk.chunk_id}
                  className="rounded-xl border border-[#E2E8F0] bg-white p-3.5 shadow-[0_1px_2px_rgba(23,43,77,0.03)]"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#64748B]">
                    <span className="inline-flex items-center gap-1.5 font-mono font-semibold text-[#17365D]">
                      <span className="rounded bg-[#17365D]/10 px-1.5 py-0.5 text-[10px]">
                        #{chunk.chunk_index}
                      </span>
                      {chunk.page_number ? `Page ${chunk.page_number}` : `Chunk ${chunk.chunk_index}`}
                    </span>
                    <span className="tabular-nums font-mono text-[10px]">
                      {chunk.char_count} chars
                    </span>
                  </div>
                  {chunk.section_title ? (
                    <p className="mt-1.5 text-[11px] font-semibold text-[#0D9488]">
                      {chunk.section_title}
                    </p>
                  ) : null}
                  <pre className="mt-2 whitespace-pre-wrap rounded-lg border border-[#E2E8F0]/70 bg-[#F8FAFC] p-3 font-sans text-xs leading-relaxed text-[#172B4D]">
                    {chunk.text}
                  </pre>
                  {chunk.error_codes.length > 0 || chunk.t_codes.length > 0 ? (
                    <div className="mt-2.5 flex flex-wrap gap-1">
                      {chunk.error_codes.map((ec) => (
                        <span
                          key={ec}
                          className="rounded bg-red-50 px-1.5 py-0.5 font-mono text-[10px] font-medium text-[#DC2626] ring-1 ring-inset ring-red-200/70"
                        >
                          {ec}
                        </span>
                      ))}
                      {chunk.t_codes.map((tc) => (
                        <span
                          key={tc}
                          className="rounded bg-[#17365D]/6 px-1.5 py-0.5 font-mono text-[10px] font-medium text-[#17365D]"
                        >
                          {tc}
                        </span>
                      ))}
                    </div>
                  ) : null}
                </div>
              ))
            )}
          </div>

          {totalChunks > CHUNK_PAGE_SIZE ? (
            <div className="flex items-center justify-between border-t border-[#E2E8F0] pt-3 text-xs text-[#64748B]">
              <span>
                Showing{' '}
                <span className="tabular-nums font-semibold text-[#172B4D]">
                  {offset + 1}–{Math.min(offset + CHUNK_PAGE_SIZE, totalChunks)}
                </span>{' '}
                of <span className="tabular-nums font-semibold text-[#172B4D]">{totalChunks}</span>
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={offset === 0}
                  onClick={() => setOffset(Math.max(0, offset - CHUNK_PAGE_SIZE))}
                  className="ops-btn-secondary px-2.5 py-1 text-xs"
                >
                  <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                  Prev
                </button>
                <button
                  type="button"
                  disabled={offset + CHUNK_PAGE_SIZE >= totalChunks}
                  onClick={() => setOffset(offset + CHUNK_PAGE_SIZE)}
                  className="ops-btn-secondary px-2.5 py-1 text-xs"
                >
                  Next
                  <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              </div>
            </div>
          ) : null}
        </div>
      ) : null}
    </Modal>
  );
}
