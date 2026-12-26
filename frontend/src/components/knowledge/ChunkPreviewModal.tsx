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
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <ModuleBadge module={doc.module} />
              <KBStatusBadge status={doc.status} />
              <span className="rounded bg-white px-2 py-0.5 text-[11px] font-medium text-slate-600 ring-1 ring-inset ring-slate-200">
                {formatDocTypeLabel(doc.doc_type)}
              </span>
              {doc.is_sample_material ? (
                <span className="rounded bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800 ring-1 ring-inset ring-amber-200">
                  Educational Sample Material
                </span>
              ) : null}
            </div>

            <dl className="mt-3 grid gap-2 text-[11px] sm:grid-cols-3">
              <div>
                <dt className="text-slate-500">Chunks / Pages</dt>
                <dd className="font-mono text-slate-800">
                  {doc.chunk_count} chunks {doc.page_count ? `/ ${doc.page_count} pages` : ''}
                </dd>
              </div>
              <div>
                <dt className="text-slate-500">MIME / Type</dt>
                <dd className="font-mono text-slate-800">
                  {doc.mime_type} ({doc.file_type})
                </dd>
              </div>
              <div>
                <dt className="text-slate-500">Updated</dt>
                <dd className="text-slate-800">{formatDateTime(doc.updated_at)}</dd>
              </div>
              <div className="sm:col-span-3">
                <dt className="text-slate-500">SHA-256 Hash</dt>
                <dd className="truncate font-mono text-[10px] text-slate-700" title={doc.content_hash}>
                  {doc.content_hash}
                </dd>
              </div>
            </dl>

            {doc.error_message ? (
              <p className="mt-2 rounded border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-[11px] text-rose-800">
                Indexing error: {doc.error_message}
              </p>
            ) : null}
          </div>

          <div className="space-y-2.5">
            <h3 className="text-xs font-semibold text-slate-700">
              Indexed ChromaDB Chunks ({totalChunks})
            </h3>
            {chunks.length === 0 ? (
              <p className="text-xs italic text-slate-500">No indexed chunks stored for this document.</p>
            ) : (
              chunks.map((chunk) => (
                <div key={chunk.chunk_id} className="rounded-lg border border-slate-200 bg-white p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
                    <span className="font-mono font-semibold text-slate-800">
                      Chunk #{chunk.chunk_index}
                      {chunk.page_number ? ` · Page ${chunk.page_number}` : ''}
                    </span>
                    <span>{chunk.char_count} chars</span>
                  </div>
                  {chunk.section_title ? (
                    <p className="mt-1 text-[11px] font-medium text-[#0a6ed1]">
                      {chunk.section_title}
                    </p>
                  ) : null}
                  <pre className="mt-1.5 whitespace-pre-wrap font-sans text-xs leading-relaxed text-slate-700">
                    {chunk.text}
                  </pre>
                  {chunk.error_codes.length > 0 || chunk.t_codes.length > 0 ? (
                    <div className="mt-2 flex flex-wrap gap-1">
                      {chunk.error_codes.map((ec) => (
                        <span
                          key={ec}
                          className="rounded bg-rose-50 px-1.5 py-0.5 font-mono text-[10px] text-rose-700"
                        >
                          {ec}
                        </span>
                      ))}
                      {chunk.t_codes.map((tc) => (
                        <span
                          key={tc}
                          className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-700"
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
            <div className="flex items-center justify-between border-t border-slate-100 pt-3 text-xs text-slate-600">
              <span>
                Showing {offset + 1}–{Math.min(offset + CHUNK_PAGE_SIZE, totalChunks)} of{' '}
                {totalChunks}
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={offset === 0}
                  onClick={() => setOffset(Math.max(0, offset - CHUNK_PAGE_SIZE))}
                  className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2.5 py-1 text-xs disabled:opacity-50"
                >
                  <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                  Prev
                </button>
                <button
                  type="button"
                  disabled={offset + CHUNK_PAGE_SIZE >= totalChunks}
                  onClick={() => setOffset(offset + CHUNK_PAGE_SIZE)}
                  className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2.5 py-1 text-xs disabled:opacity-50"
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
