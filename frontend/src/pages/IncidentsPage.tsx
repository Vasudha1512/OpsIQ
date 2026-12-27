import { AlertCircle, ChevronLeft, ChevronRight, Plus, RefreshCw, Search } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { deleteIncident, listIncidents } from '../api/incidents';
import { ConfirmDialog } from '../components/common/ConfirmDialog';
import {
  EmptyState,
  ErrorBanner,
  LoadingState,
  SuccessBanner,
} from '../components/common/FeedbackStates';
import { IncidentFormModal } from '../components/incidents/IncidentFormModal';
import { IncidentTable } from '../components/incidents/IncidentTable';
import { PageHeader } from '../components/layout/PageHeader';
import { useAppRouter } from '../hooks/useRouter';
import { SAP_MODULES, type SAPModule } from '../types/common';
import {
  INCIDENT_PRIORITIES,
  INCIDENT_STATUSES,
  type IncidentPriority,
  type IncidentResponse,
  type IncidentStatus,
} from '../types/incident';
import { formatPriorityLabel, formatStatusLabel } from '../utils/format';

const PAGE_SIZE = 20;

export function IncidentsPage() {
  const { navigate } = useAppRouter();
  const [items, setItems] = useState<IncidentResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState('');
  const [appliedSearch, setAppliedSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<IncidentStatus | ''>('');
  const [moduleFilter, setModuleFilter] = useState<SAPModule | ''>('');
  const [priorityFilter, setPriorityFilter] = useState<IncidentPriority | ''>('');

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<IncidentResponse | null>(null);
  const [deleting, setDeleting] = useState(false);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const res = await listIncidents(
          {
            status: statusFilter,
            module: moduleFilter,
            priority: priorityFilter,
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
        setError(err instanceof Error ? err.message : 'Unable to load incidents.');
      } finally {
        setLoading(false);
      }
    },
    [statusFilter, moduleFilter, priorityFilter, appliedSearch, offset],
  );

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const handleConfirmDelete = async () => {
    if (!deleteTarget || deleting) return;
    setDeleting(true);
    setError(null);
    try {
      const res = await deleteIncident(deleteTarget.id);
      setNotice(res.message);
      setDeleteTarget(null);
      if (items.length === 1 && offset > 0) {
        setOffset(Math.max(0, offset - PAGE_SIZE));
      } else {
        void load();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete incident.');
    } finally {
      setDeleting(false);
    }
  };

  const resetFilters = () => {
    setSearch('');
    setAppliedSearch('');
    setStatusFilter('');
    setModuleFilter('');
    setPriorityFilter('');
    setOffset(0);
  };

  const pageStart = total === 0 ? 0 : offset + 1;
  const pageEnd = Math.min(offset + PAGE_SIZE, total);
  const hasFilters = Boolean(appliedSearch || statusFilter || moduleFilter || priorityFilter);

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="IT Service Management"
        title="Incidents"
        description="Track SAP incidents, filter by module and priority, inspect extracted codes, and launch grounded AI investigations."
        actions={
          <>
            <button
              type="button"
              onClick={() => void load()}
              className="ops-btn-secondary px-3 py-2 text-xs"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
              Refresh
            </button>
            <button
              type="button"
              onClick={() => setCreateOpen(true)}
              className="ops-btn-primary px-3.5 py-2 text-xs"
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              New Incident
            </button>
          </>
        }
      />

      {/* Filter toolbar */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          setOffset(0);
          setAppliedSearch(search.trim());
        }}
        className="ops-card grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-5"
      >
        <div className="relative lg:col-span-2">
          <Search
            className="pointer-events-none absolute top-2.5 left-3 h-3.5 w-3.5 text-[#64748B]"
            aria-hidden="true"
          />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search title, description, error code, T-code…"
            aria-label="Search incidents"
            className="ops-input py-1.5 pr-3 pl-8 text-xs"
          />
        </div>

        <select
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => {
            setOffset(0);
            setStatusFilter(e.target.value as IncidentStatus | '');
          }}
          className="ops-input px-2.5 py-1.5 text-xs"
        >
          <option value="">All statuses</option>
          {INCIDENT_STATUSES.map((s) => (
            <option key={s} value={s}>
              {formatStatusLabel(s)}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by module"
          value={moduleFilter}
          onChange={(e) => {
            setOffset(0);
            setModuleFilter(e.target.value as SAPModule | '');
          }}
          className="ops-input px-2.5 py-1.5 text-xs"
        >
          <option value="">All modules</option>
          {SAP_MODULES.map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
        </select>

        <div className="flex gap-2">
          <select
            aria-label="Filter by priority"
            value={priorityFilter}
            onChange={(e) => {
              setOffset(0);
              setPriorityFilter(e.target.value as IncidentPriority | '');
            }}
            className="ops-input min-w-0 flex-1 px-2.5 py-1.5 text-xs"
          >
            <option value="">All priorities</option>
            {INCIDENT_PRIORITIES.map((p) => (
              <option key={p} value={p}>
                {formatPriorityLabel(p)}
              </option>
            ))}
          </select>
          <button type="submit" className="ops-btn-navy shrink-0 px-3 py-1.5 text-xs">
            Apply
          </button>
        </div>

        {hasFilters ? (
          <div className="flex items-center justify-end sm:col-span-2 lg:col-span-5">
            <button
              type="button"
              onClick={resetFilters}
              className="text-[11px] font-medium text-[#2563EB] hover:underline"
            >
              Clear all filters
            </button>
          </div>
        ) : null}
      </form>

      {notice ? <SuccessBanner message={notice} onDismiss={() => setNotice(null)} /> : null}
      {error ? (
        <ErrorBanner title="Failed to load incidents" message={error} onRetry={() => void load()} />
      ) : null}

      {loading ? (
        <LoadingState label="Loading incidents…" />
      ) : items.length === 0 ? (
        <EmptyState
          icon={<AlertCircle className="h-5 w-5" aria-hidden="true" />}
          title={hasFilters ? 'No matching incidents found' : 'No incidents yet'}
          description={
            hasFilters
              ? 'Try clearing or broadening your search and filter selections.'
              : 'Create your first SAP support incident to begin grounded troubleshooting.'
          }
          action={
            hasFilters ? (
              <button
                type="button"
                onClick={resetFilters}
                className="ops-btn-secondary px-3.5 py-2 text-xs"
              >
                Clear filters
              </button>
            ) : (
              <button
                type="button"
                onClick={() => setCreateOpen(true)}
                className="ops-btn-primary px-3.5 py-2 text-xs"
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                New Incident
              </button>
            )
          }
        />
      ) : (
        <>
          <IncidentTable
            incidents={items}
            onOpenDetail={(id) => navigate(`/incidents/${id}`)}
            onInvestigate={(id) => navigate(`/investigate/${id}`)}
            onDelete={(inc) => setDeleteTarget(inc)}
          />

          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#64748B]">
            <span className="tabular-nums">
              Showing <span className="font-semibold text-[#172B4D]">{pageStart}–{pageEnd}</span> of{' '}
              <span className="font-semibold text-[#172B4D]">{total}</span> incident(s)
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                className="ops-btn-secondary px-2.5 py-1 text-xs"
              >
                <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                Previous
              </button>
              <button
                type="button"
                disabled={offset + PAGE_SIZE >= total}
                onClick={() => setOffset(offset + PAGE_SIZE)}
                className="ops-btn-secondary px-2.5 py-1 text-xs"
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>
        </>
      )}

      <IncidentFormModal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={(inc) => {
          setCreateOpen(false);
          setNotice(`Created incident "${inc.title}".`);
          setOffset(0);
          void load();
        }}
      />

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="Delete incident?"
        description={
          deleteTarget
            ? `This permanently deletes "${deleteTarget.title}" and all ${deleteTarget.message_count} associated conversation message(s) from MongoDB.`
            : ''
        }
        confirmLabel="Delete Incident"
        busy={deleting}
        onConfirm={() => void handleConfirmDelete()}
        onCancel={() => {
          if (!deleting) setDeleteTarget(null);
        }}
      />
    </div>
  );
}
