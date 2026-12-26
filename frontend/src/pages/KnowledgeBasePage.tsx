import {
  BookOpen,
  ChevronLeft,
  ChevronRight,
  Eye,
  RefreshCw,
  Search,
  Trash2,
  Upload,
} from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { deleteDocument, listDocuments, reindexDocument } from '../api/knowledge';
import { KBStatusBadge, ModuleBadge } from '../components/common/Badges';
import { ConfirmDialog } from '../components/common/ConfirmDialog';
import {
  EmptyState,
  ErrorBanner,
  LoadingState,
  SuccessBanner,
} from '../components/common/FeedbackStates';
import { ChunkPreviewModal } from '../components/knowledge/ChunkPreviewModal';
import { KnowledgeSearchPanel } from '../components/knowledge/KnowledgeSearchPanel';
import { UploadDocumentModal } from '../components/knowledge/UploadDocumentModal';
import { SAP_MODULES, type SAPModule } from '../types/common';
import {
  KB_DOC_STATUSES,
  KB_DOC_TYPES,
  type KBDocStatus,
  type KBDocType,
  type KBDocumentResponse,
} from '../types/knowledge';
import { formatDateTime, formatDocTypeLabel, formatStatusLabel } from '../utils/format';

const PAGE_SIZE = 20;

export function KnowledgeBasePage() {
  const [tab, setTab] = useState<'documents' | 'search'>('documents');
  const [items, setItems] = useState<KBDocumentResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState('');
  const [appliedSearch, setAppliedSearch] = useState('');
  const [moduleFilter, setModuleFilter] = useState<SAPModule | ''>('');
  const [typeFilter, setTypeFilter] = useState<KBDocType | ''>('');
  const [statusFilter, setStatusFilter] = useState<KBDocStatus | ''>('');

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [previewDocId, setPreviewDocId] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<KBDocumentResponse | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [reindexingId, setReindexingId] = useState<string | null>(null);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const res = await listDocuments(
          {
            module: moduleFilter,
            doc_type: typeFilter,
            status: statusFilter,
            search: appliedSearch,
            limit: PAGE_SIZE,
            offset,
          },
          signal,
        );
        setItems(res.items);
        setTotal(res.total);
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        setError(err instanceof Error ? err.message : 'Unable to load knowledge base documents.');
      } finally {
        setLoading(false);
      }
    },
    [moduleFilter, typeFilter, statusFilter, appliedSearch, offset],
  );

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const handleReindex = async (doc: KBDocumentResponse) => {
    if (reindexingId) return;
    setReindexingId(doc.id);
    setError(null);
    setNotice(null);
    try {
      const updated = await reindexDocument(doc.id);
      setItems((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
      setNotice(`Reindexed "${updated.title}" (${updated.chunk_count} chunks).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Reindex failed.');
    } finally {
      setReindexingId(null);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget || deleting) return;
    setDeleting(true);
    setError(null);
    try {
      const res = await deleteDocument(deleteTarget.id);
      setNotice(res.message);
      setDeleteTarget(null);
      if (items.length === 1 && offset > 0) {
        setOffset(Math.max(0, offset - PAGE_SIZE));
      } else {
        void load();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete document.');
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-slate-900">Knowledge Base</h1>
          <p className="mt-0.5 text-xs text-slate-600">
            Manage SAP troubleshooting runbooks indexed in ChromaDB (ONNX all-MiniLM-L6-v2) and
            registered in MongoDB.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void load()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
            Refresh
          </button>
          <button
            type="button"
            onClick={() => setUploadOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#0a6ed1] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#085caf]"
          >
            <Upload className="h-3.5 w-3.5" aria-hidden="true" />
            Upload Document
          </button>
        </div>
      </div>

      {/* Tabs */}
      <div role="tablist" aria-label="Knowledge Base sections" className="flex gap-2 border-b border-slate-200">
        {(
          [
            { id: 'documents', label: `Documents (${total})` },
            { id: 'search', label: 'Search Knowledge Base' },
          ] as const
        ).map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
            className={`border-b-2 px-3 py-2 text-xs font-semibold transition-colors ${
              tab === t.id
                ? 'border-[#0a6ed1] text-[#0a6ed1]'
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {notice ? <SuccessBanner message={notice} onDismiss={() => setNotice(null)} /> : null}
      {error ? (
        <ErrorBanner title="Knowledge base error" message={error} onDismiss={() => setError(null)} />
      ) : null}

      {tab === 'search' ? (
        <KnowledgeSearchPanel />
      ) : (
        <>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setOffset(0);
              setAppliedSearch(search.trim());
            }}
            className="grid gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:grid-cols-2 lg:grid-cols-5"
          >
            <div className="relative lg:col-span-2">
              <Search
                className="pointer-events-none absolute top-2.5 left-3 h-3.5 w-3.5 text-slate-400"
                aria-hidden="true"
              />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search title, filename, error code, tags…"
                aria-label="Search knowledge documents"
                className="w-full rounded-lg border border-slate-300 py-1.5 pr-3 pl-8 text-xs text-slate-900 focus:border-[#0a6ed1] focus:outline-none"
              />
            </div>

            <select
              aria-label="Filter documents by module"
              value={moduleFilter}
              onChange={(e) => {
                setOffset(0);
                setModuleFilter(e.target.value as SAPModule | '');
              }}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
            >
              <option value="">All modules</option>
              {SAP_MODULES.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter documents by type"
              value={typeFilter}
              onChange={(e) => {
                setOffset(0);
                setTypeFilter(e.target.value as KBDocType | '');
              }}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
            >
              <option value="">All types</option>
              {KB_DOC_TYPES.map((dt) => (
                <option key={dt} value={dt}>
                  {formatDocTypeLabel(dt)}
                </option>
              ))}
            </select>

            <div className="flex gap-2">
              <select
                aria-label="Filter documents by status"
                value={statusFilter}
                onChange={(e) => {
                  setOffset(0);
                  setStatusFilter(e.target.value as KBDocStatus | '');
                }}
                className="min-w-0 flex-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
              >
                <option value="">All statuses</option>
                {KB_DOC_STATUSES.map((st) => (
                  <option key={st} value={st}>
                    {formatStatusLabel(st)}
                  </option>
                ))}
              </select>
              <button
                type="submit"
                className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
              >
                Apply
              </button>
            </div>
          </form>

          {loading ? (
            <LoadingState label="Loading knowledge base documents…" />
          ) : items.length === 0 ? (
            <EmptyState
              icon={<BookOpen className="h-5 w-5" aria-hidden="true" />}
              title="No knowledge documents found"
              description="Upload PDF, Markdown, TXT, CSV, or JSON SAP runbooks to power grounded troubleshooting."
              action={
                <button
                  type="button"
                  onClick={() => setUploadOpen(true)}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-[#0a6ed1] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#085caf]"
                >
                  <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                  Upload Document
                </button>
              }
            />
          ) : (
            <>
              <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
                <div className="overflow-x-auto">
                  <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                    <thead className="bg-slate-50 text-[11px] font-semibold tracking-wide text-slate-500 uppercase">
                      <tr>
                        <th className="px-4 py-3">Document</th>
                        <th className="px-4 py-3">Module</th>
                        <th className="px-4 py-3">Type</th>
                        <th className="px-4 py-3">Status</th>
                        <th className="px-4 py-3">Chunks</th>
                        <th className="px-4 py-3">Codes</th>
                        <th className="px-4 py-3">Updated</th>
                        <th className="px-4 py-3 text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {items.map((doc) => (
                        <tr key={doc.id} className="hover:bg-slate-50/70">
                          <td className="max-w-xs px-4 py-3">
                            <button
                              type="button"
                              onClick={() => setPreviewDocId(doc.id)}
                              className="block truncate text-left font-semibold text-[#0a6ed1] hover:underline"
                              title={doc.title}
                            >
                              {doc.title}
                            </button>
                            <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                              <span className="truncate">{doc.filename}</span>
                              {doc.is_sample_material ? (
                                <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-800 ring-1 ring-inset ring-amber-200">
                                  Sample
                                </span>
                              ) : null}
                            </div>
                          </td>
                          <td className="whitespace-nowrap px-4 py-3">
                            <ModuleBadge module={doc.module} />
                          </td>
                          <td className="whitespace-nowrap px-4 py-3 text-slate-600">
                            {formatDocTypeLabel(doc.doc_type)}
                          </td>
                          <td className="whitespace-nowrap px-4 py-3">
                            <KBStatusBadge status={doc.status} />
                          </td>
                          <td className="whitespace-nowrap px-4 py-3 font-mono text-slate-700">
                            {doc.chunk_count}
                          </td>
                          <td className="px-4 py-3">
                            <div className="flex max-w-[160px] flex-wrap gap-1">
                              {doc.error_codes.slice(0, 3).map((code) => (
                                <span
                                  key={code}
                                  className="rounded bg-rose-50 px-1.5 py-0.5 font-mono text-[10px] text-rose-700"
                                >
                                  {code}
                                </span>
                              ))}
                              {doc.error_codes.length > 3 ? (
                                <span className="text-[10px] text-slate-400">
                                  +{doc.error_codes.length - 3}
                                </span>
                              ) : null}
                            </div>
                          </td>
                          <td className="whitespace-nowrap px-4 py-3 text-[11px] text-slate-500">
                            {formatDateTime(doc.updated_at)}
                          </td>
                          <td className="whitespace-nowrap px-4 py-3 text-right">
                            <div className="inline-flex items-center gap-1">
                              <button
                                type="button"
                                onClick={() => setPreviewDocId(doc.id)}
                                aria-label={`Preview chunks for ${doc.title}`}
                                className="rounded-md border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                              >
                                <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                              </button>
                              <button
                                type="button"
                                onClick={() => void handleReindex(doc)}
                                disabled={reindexingId === doc.id}
                                aria-label={`Reindex ${doc.title}`}
                                title="Reindex document"
                                className="rounded-md border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                              >
                                <RefreshCw
                                  className={`h-3.5 w-3.5 ${reindexingId === doc.id ? 'animate-spin' : ''}`}
                                  aria-hidden="true"
                                />
                              </button>
                              <button
                                type="button"
                                onClick={() => setDeleteTarget(doc)}
                                aria-label={`Delete ${doc.title}`}
                                className="rounded-md border border-transparent p-1.5 text-slate-400 hover:border-rose-200 hover:bg-rose-50 hover:text-rose-600"
                              >
                                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="flex items-center justify-between text-xs text-slate-600">
                <span>
                  Showing{' '}
                  <span className="font-medium text-slate-900">
                    {total === 0 ? 0 : offset + 1}–{Math.min(offset + PAGE_SIZE, total)}
                  </span>{' '}
                  of <span className="font-medium text-slate-900">{total}</span> document(s)
                </span>
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={offset === 0}
                    onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                    className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs disabled:opacity-50"
                  >
                    <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                    Previous
                  </button>
                  <button
                    type="button"
                    disabled={offset + PAGE_SIZE >= total}
                    onClick={() => setOffset(offset + PAGE_SIZE)}
                    className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs disabled:opacity-50"
                  >
                    Next
                    <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                </div>
              </div>
            </>
          )}
        </>
      )}

      <UploadDocumentModal
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        onUploaded={(doc) => {
          setUploadOpen(false);
          setNotice(`Indexed "${doc.title}" (${doc.chunk_count} chunk(s)).`);
          setOffset(0);
          void load();
        }}
      />

      <ChunkPreviewModal docId={previewDocId} onClose={() => setPreviewDocId(null)} />

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="Delete knowledge document?"
        description={
          deleteTarget
            ? `This permanently deletes "${deleteTarget.title}" and all ${deleteTarget.chunk_count} indexed chunk(s) from ChromaDB, disk storage, and MongoDB.`
            : ''
        }
        confirmLabel="Delete Document"
        busy={deleting}
        onConfirm={() => void handleConfirmDelete()}
        onCancel={() => {
          if (!deleting) setDeleteTarget(null);
        }}
      />
    </div>
  );
}
