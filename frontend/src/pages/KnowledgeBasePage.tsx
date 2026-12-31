import {
  BookOpen,
  ChevronLeft,
  ChevronRight,
  Cpu,
  Database,
  Eye,
  FileText,
  RefreshCw,
  Search,
  Trash2,
  Upload,
  X,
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
import { MetricCard } from '../components/dashboard/MetricCard';
import { ChunkPreviewModal } from '../components/knowledge/ChunkPreviewModal';
import { KnowledgeSearchPanel } from '../components/knowledge/KnowledgeSearchPanel';
import { UploadDocumentModal } from '../components/knowledge/UploadDocumentModal';
import { PageHeader } from '../components/layout/PageHeader';
import type { HealthState } from '../hooks/useHealthStatus';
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

interface KnowledgeBasePageProps {
  healthState?: HealthState;
}

export function KnowledgeBasePage({ healthState }: KnowledgeBasePageProps) {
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

  const hasFilters = Boolean(appliedSearch || moduleFilter || typeFilter || statusFilter);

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

  const handleRefresh = () => {
    healthState?.refresh();
    void load();
  };

  const handleClearFilters = () => {
    setSearch('');
    setAppliedSearch('');
    setModuleFilter('');
    setTypeFilter('');
    setStatusFilter('');
    setOffset(0);
  };

  const handleReindex = async (doc: KBDocumentResponse) => {
    if (reindexingId) return;
    setReindexingId(doc.id);
    setError(null);
    setNotice(null);
    try {
      const updated = await reindexDocument(doc.id);
      setItems((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
      setNotice(`Reindexed "${updated.title}" (${updated.chunk_count} chunks).`);
      healthState?.refresh();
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
      healthState?.refresh();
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

  const capabilities = healthState?.health?.capabilities;
  const writesDisabled =
    capabilities?.session_isolation_enabled === true &&
    capabilities?.knowledge_public_writes_enabled === false;

  const ragCheck = healthState?.readiness?.checks.rag;
  const indexedChunksValue =
    ragCheck?.indexed_chunks !== undefined && ragCheck?.indexed_chunks !== null
      ? ragCheck.indexed_chunks
      : '—';
  const embeddingModelValue = ragCheck?.embedding_model ?? 'all-MiniLM-L6-v2';

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Knowledge Intelligence Center"
        title="Knowledge Base"
        description="Manage SAP troubleshooting runbooks registered in MongoDB and semantically indexed in ChromaDB for grounded investigations."
        actions={
          <>
            <button
              type="button"
              onClick={handleRefresh}
              className="ops-btn-secondary px-3 py-2 text-xs"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`}
                aria-hidden="true"
              />
              Refresh
            </button>
            <button
              type="button"
              onClick={() => setUploadOpen(true)}
              disabled={writesDisabled}
              title={
                writesDisabled
                  ? 'Knowledge base uploads are disabled in public demo mode'
                  : 'Upload a SAP knowledge document'
              }
              className="ops-btn-primary px-3.5 py-2 text-xs disabled:cursor-not-allowed disabled:opacity-55"
            >
              <Upload className="h-3.5 w-3.5" aria-hidden="true" />
              Upload Document
            </button>
          </>
        }
      />

      {/* Knowledge Statistics Strip (real backend metrics only) */}
      <div className="grid gap-3 sm:grid-cols-3">
        <MetricCard
          label={hasFilters ? 'Matching Documents' : 'Total Documents'}
          value={loading && items.length === 0 ? '—' : total}
          helper={hasFilters ? 'Filtered MongoDB registry count' : 'Registered in MongoDB'}
          icon={<FileText className="h-4 w-4" aria-hidden="true" />}
          accent="navy"
        />
        <MetricCard
          label="Indexed Chunks"
          value={indexedChunksValue}
          helper={
            ragCheck?.chroma_collection
              ? `ChromaDB: ${ragCheck.chroma_collection}`
              : 'Persistent ChromaDB vector store'
          }
          icon={<Database className="h-4 w-4" aria-hidden="true" />}
          accent="teal"
        />
        <MetricCard
          label="Embedding Model"
          value={
            <span className="block truncate font-mono text-[15px] font-semibold tracking-tight">
              {embeddingModelValue}
            </span>
          }
          helper={ragCheck?.status ? `RAG runtime: ${ragCheck.status}` : 'Local ONNX embeddings'}
          icon={<Cpu className="h-4 w-4" aria-hidden="true" />}
          accent="blue"
        />
      </div>

      {/* Tabs */}
      <div
        role="tablist"
        aria-label="Knowledge Base sections"
        className="flex gap-1 border-b border-[#E2E8F0]"
      >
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
            className={`-mb-px border-b-2 px-3.5 py-2.5 text-xs font-semibold transition-colors ${
              tab === t.id
                ? 'border-[#2563EB] text-[#2563EB]'
                : 'border-transparent text-[#64748B] hover:border-slate-300 hover:text-[#172B4D]'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {writesDisabled ? (
        <div
          role="note"
          className="rounded-xl border border-blue-200/80 bg-blue-50/70 px-4 py-2.5 text-xs text-[#17365D]"
        >
          Public demo mode: the SAP Knowledge Base is <span className="font-semibold">read-only</span>.
          Search, document details, and chunk previews are enabled; uploads, reindexing, and
          deletions are disabled.
        </div>
      ) : null}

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
            className="ops-card space-y-3 p-4"
          >
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              <div className="relative lg:col-span-2">
                <Search
                  className="pointer-events-none absolute top-2.5 left-3 h-3.5 w-3.5 text-[#64748B]"
                  aria-hidden="true"
                />
                <input
                  type="search"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search title, filename, error code, tags…"
                  aria-label="Search knowledge documents"
                  className="ops-input py-2 pr-3 pl-8 text-xs"
                />
              </div>

              <select
                aria-label="Filter documents by module"
                value={moduleFilter}
                onChange={(e) => {
                  setOffset(0);
                  setModuleFilter(e.target.value as SAPModule | '');
                }}
                className="ops-input px-2.5 py-2 text-xs"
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
                className="ops-input px-2.5 py-2 text-xs"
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
                  className="ops-input min-w-0 flex-1 px-2.5 py-2 text-xs"
                >
                  <option value="">All statuses</option>
                  {KB_DOC_STATUSES.map((st) => (
                    <option key={st} value={st}>
                      {formatStatusLabel(st)}
                    </option>
                  ))}
                </select>
                <button type="submit" className="ops-btn-navy shrink-0 px-3.5 py-2 text-xs">
                  Apply
                </button>
              </div>
            </div>

            {hasFilters ? (
              <div className="flex items-center justify-between border-t border-[#E2E8F0] pt-2.5 text-[11px] text-[#64748B]">
                <span>Filters active</span>
                <button
                  type="button"
                  onClick={handleClearFilters}
                  className="inline-flex items-center gap-1 font-medium text-[#2563EB] hover:underline"
                >
                  <X className="h-3 w-3" aria-hidden="true" />
                  Clear all filters
                </button>
              </div>
            ) : null}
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
                  className="ops-btn-primary px-3.5 py-2 text-xs"
                >
                  <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                  Upload Document
                </button>
              }
            />
          ) : (
            <>
              <div className="ops-card overflow-hidden">
                <div className="overflow-x-auto">
                  <table className="min-w-full divide-y divide-[#E2E8F0] text-left text-xs">
                    <thead className="bg-[#F8FAFC] text-[11px] font-semibold tracking-wider text-[#64748B] uppercase">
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
                    <tbody className="divide-y divide-[#E2E8F0]/70 bg-white">
                      {items.map((doc) => (
                        <tr key={doc.id} className="transition-colors hover:bg-[#F8FAFC]">
                          <td className="max-w-xs px-4 py-3.5">
                            <button
                              type="button"
                              onClick={() => setPreviewDocId(doc.id)}
                              className="block max-w-full truncate text-left font-semibold text-[#17365D] hover:text-[#2563EB] hover:underline"
                              title={doc.title}
                            >
                              {doc.title}
                            </button>
                            <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-[#64748B]">
                              <span className="truncate font-mono text-[10px]">
                                {doc.filename}
                              </span>
                              {doc.is_sample_material ? (
                                <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-medium text-amber-800 ring-1 ring-inset ring-amber-200/80">
                                  Sample
                                </span>
                              ) : null}
                            </div>
                          </td>
                          <td className="whitespace-nowrap px-4 py-3.5">
                            <ModuleBadge module={doc.module} />
                          </td>
                          <td className="whitespace-nowrap px-4 py-3.5 text-[#64748B]">
                            {formatDocTypeLabel(doc.doc_type)}
                          </td>
                          <td className="whitespace-nowrap px-4 py-3.5">
                            <KBStatusBadge status={doc.status} />
                          </td>
                          <td className="tabular-nums whitespace-nowrap px-4 py-3.5 font-mono font-medium text-[#172B4D]">
                            {doc.chunk_count}
                          </td>
                          <td className="px-4 py-3.5">
                            <div className="flex max-w-[168px] flex-wrap gap-1">
                              {doc.error_codes.slice(0, 3).map((code) => (
                                <span
                                  key={code}
                                  className="rounded bg-red-50 px-1.5 py-0.5 font-mono text-[10px] font-medium text-[#DC2626] ring-1 ring-inset ring-red-200/70"
                                >
                                  {code}
                                </span>
                              ))}
                              {doc.error_codes.length > 3 ? (
                                <span className="text-[10px] text-[#64748B]">
                                  +{doc.error_codes.length - 3}
                                </span>
                              ) : null}
                            </div>
                          </td>
                          <td className="whitespace-nowrap px-4 py-3.5 text-[11px] text-[#64748B]">
                            {formatDateTime(doc.updated_at)}
                          </td>
                          <td className="whitespace-nowrap px-4 py-3.5 text-right">
                            <div className="inline-flex items-center gap-1">
                              <button
                                type="button"
                                onClick={() => setPreviewDocId(doc.id)}
                                aria-label={`Preview chunks for ${doc.title}`}
                                title="View details & chunks"
                                className="ops-btn-secondary px-2 py-1.5 text-[11px]"
                              >
                                <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                              </button>
                              <button
                                type="button"
                                onClick={() => void handleReindex(doc)}
                                disabled={writesDisabled || reindexingId === doc.id}
                                aria-label={`Reindex ${doc.title}`}
                                title={
                                  writesDisabled
                                    ? 'Disabled in public demo mode'
                                    : 'Reindex document'
                                }
                                className="ops-btn-secondary px-2 py-1.5 text-[11px] disabled:cursor-not-allowed disabled:opacity-50"
                              >
                                <RefreshCw
                                  className={`h-3.5 w-3.5 ${reindexingId === doc.id ? 'animate-spin' : ''}`}
                                  aria-hidden="true"
                                />
                              </button>
                              <button
                                type="button"
                                onClick={() => setDeleteTarget(doc)}
                                disabled={writesDisabled}
                                aria-label={`Delete ${doc.title}`}
                                title={
                                  writesDisabled
                                    ? 'Disabled in public demo mode'
                                    : 'Delete document'
                                }
                                className="rounded-lg border border-transparent p-1.5 text-[#64748B] transition-colors hover:border-red-200 hover:bg-red-50 hover:text-[#DC2626] disabled:cursor-not-allowed disabled:opacity-45 disabled:hover:border-transparent disabled:hover:bg-transparent disabled:hover:text-[#64748B]"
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

              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#64748B]">
                <span>
                  Showing{' '}
                  <span className="tabular-nums font-semibold text-[#172B4D]">
                    {total === 0 ? 0 : offset + 1}–{Math.min(offset + PAGE_SIZE, total)}
                  </span>{' '}
                  of <span className="tabular-nums font-semibold text-[#172B4D]">{total}</span>{' '}
                  document(s)
                </span>
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={offset === 0}
                    onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                    className="ops-btn-secondary px-2.5 py-1.5 text-xs"
                  >
                    <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                    Previous
                  </button>
                  <button
                    type="button"
                    disabled={offset + PAGE_SIZE >= total}
                    onClick={() => setOffset(offset + PAGE_SIZE)}
                    className="ops-btn-secondary px-2.5 py-1.5 text-xs"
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
          healthState?.refresh();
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
