import {
  AlertCircle,
  ArrowRight,
  BookOpen,
  Cpu,
  Database,
  KeyRound,
  Plus,
  RefreshCw,
  SearchCheck,
  Server,
} from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { listIncidents } from '../api/incidents';
import { listDocuments } from '../api/knowledge';
import { IncidentStatusBadge, ModuleBadge, PriorityBadge } from '../components/common/Badges';
import { EmptyState, ErrorBanner, LoadingState } from '../components/common/FeedbackStates';
import { MetricCard } from '../components/dashboard/MetricCard';
import { IncidentFormModal } from '../components/incidents/IncidentFormModal';
import { StatusCard, type StatusTone } from '../components/layout/StatusCard';
import type { HealthState } from '../hooks/useHealthStatus';
import { useAppRouter } from '../hooks/useRouter';
import type { IncidentResponse } from '../types/incident';
import { formatDateTime } from '../utils/format';

interface DashboardSummary {
  totalIncidents: number;
  openIncidents: number;
  investigatingIncidents: number;
  resolvedIncidents: number;
  escalatedIncidents: number;
  closedIncidents: number;
  recentIncidents: IncidentResponse[];
  kbDocCount: number;
}

export function DashboardPage({ healthState }: { healthState: HealthState }) {
  const { navigate } = useAppRouter();
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);

  const loadDashboard = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const [recentRes, openRes, invRes, resRes, escRes, closedRes, kbRes] = await Promise.all([
        listIncidents({ limit: 5, offset: 0 }, signal),
        listIncidents({ status: 'open', limit: 1 }, signal),
        listIncidents({ status: 'investigating', limit: 1 }, signal),
        listIncidents({ status: 'resolved', limit: 1 }, signal),
        listIncidents({ status: 'escalated', limit: 1 }, signal),
        listIncidents({ status: 'closed', limit: 1 }, signal),
        listDocuments({ limit: 1 }, signal),
      ]);

      setSummary({
        totalIncidents: recentRes.total,
        openIncidents: openRes.total,
        investigatingIncidents: invRes.total,
        resolvedIncidents: resRes.total,
        escalatedIncidents: escRes.total,
        closedIncidents: closedRes.total,
        recentIncidents: recentRes.items,
        kbDocCount: kbRes.total,
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        return;
      }
      setSummary(null);
      setError(
        err instanceof Error ? err.message : 'Unable to load dashboard metrics from the backend.',
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadDashboard(controller.signal);
    return () => controller.abort();
  }, [loadDashboard]);

  const handleRefreshAll = () => {
    healthState.refresh();
    void loadDashboard();
  };

  const { health, readiness } = healthState;
  const apiTone: StatusTone = healthState.error ? 'error' : health ? 'ok' : 'pending';
  const mongoStatus = readiness?.checks.mongodb.status;
  const mongoTone: StatusTone =
    mongoStatus === 'connected' ? 'ok' : mongoStatus === 'unreachable' ? 'warning' : 'pending';
  const geminiStatus = readiness?.checks.gemini.status;
  const geminiTone: StatusTone =
    geminiStatus === 'configured' ? 'ok' : geminiStatus === 'not_configured' ? 'warning' : 'pending';
  const ragStatus = readiness?.checks.rag.status;
  const ragTone: StatusTone =
    ragStatus === 'ready' ? 'ok' : ragStatus === 'degraded' ? 'warning' : 'pending';

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-slate-900">
            SAP Support Overview
          </h1>
          <p className="mt-0.5 text-xs text-slate-600">
            Live incident counts, indexed knowledge base status, and backend service health.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleRefreshAll}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${loading || healthState.loading ? 'animate-spin' : ''}`}
              aria-hidden="true"
            />
            Refresh
          </button>
          <button
            type="button"
            onClick={() => navigate('/knowledge')}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <BookOpen className="h-3.5 w-3.5" aria-hidden="true" />
            Manage KB
          </button>
          <button
            type="button"
            onClick={() => setCreateOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#0a6ed1] px-3.5 py-2 text-xs font-semibold text-white shadow-xs hover:bg-[#085caf]"
          >
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            New Incident
          </button>
        </div>
      </div>

      {healthState.error ? (
        <ErrorBanner
          title="Backend API unreachable"
          message={healthState.error}
          onRetry={handleRefreshAll}
        />
      ) : null}

      {error && !healthState.error ? (
        <ErrorBanner title="Could not load workspace metrics" message={error} onRetry={handleRefreshAll} />
      ) : null}

      {/* Real backend metrics */}
      <section aria-label="Workspace metrics" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Total Incidents"
          value={summary ? summary.totalIncidents : loading ? '…' : '—'}
          helper={
            summary
              ? `${summary.openIncidents} open · ${summary.investigatingIncidents} investigating`
              : 'Fetched from MongoDB'
          }
          accent="blue"
          icon={<AlertCircle className="h-4 w-4" aria-hidden="true" />}
        />
        <MetricCard
          label="Resolved / Escalated"
          value={
            summary ? `${summary.resolvedIncidents} / ${summary.escalatedIncidents}` : loading ? '…' : '—'
          }
          helper="Current incident workflow states"
          accent="emerald"
          icon={<SearchCheck className="h-4 w-4" aria-hidden="true" />}
        />
        <MetricCard
          label="KB Documents"
          value={summary ? summary.kbDocCount : loading ? '…' : '—'}
          helper="Registered in kb_documents"
          accent="slate"
          icon={<BookOpen className="h-4 w-4" aria-hidden="true" />}
        />
        <MetricCard
          label="Indexed Chunks"
          value={
            readiness?.checks.rag.indexed_chunks !== undefined &&
            readiness?.checks.rag.indexed_chunks !== null
              ? readiness.checks.rag.indexed_chunks
              : healthState.loading
                ? '…'
                : '—'
          }
          helper={readiness?.checks.rag.embedding_model ?? 'all-MiniLM-L6-v2'}
          accent="amber"
          icon={<Cpu className="h-4 w-4" aria-hidden="true" />}
        />
      </section>

      {/* Recent Incidents + Quick Actions */}
      <section className="grid gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900">Recent Incidents</h2>
            <button
              type="button"
              onClick={() => navigate('/incidents')}
              className="inline-flex items-center gap-1 text-xs font-medium text-[#0a6ed1] hover:underline"
            >
              View all
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>

          {loading ? (
            <LoadingState label="Loading recent incidents…" />
          ) : summary && summary.recentIncidents.length > 0 ? (
            <div className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white shadow-xs">
              {summary.recentIncidents.map((inc) => (
                <div
                  key={inc.id}
                  className="flex flex-col gap-2 px-4 py-3.5 transition-colors hover:bg-slate-50/70 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0">
                    <button
                      type="button"
                      onClick={() => navigate(`/incidents/${inc.id}`)}
                      className="truncate text-left text-xs font-semibold text-[#0a6ed1] hover:underline"
                    >
                      {inc.title}
                    </button>
                    <div className="mt-1 flex flex-wrap items-center gap-1.5">
                      <ModuleBadge module={inc.module} />
                      <IncidentStatusBadge status={inc.status} />
                      <PriorityBadge priority={inc.priority} />
                      <span className="text-[11px] text-slate-400">
                        Updated {formatDateTime(inc.updated_at)}
                      </span>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => navigate(`/investigate/${inc.id}`)}
                    className="inline-flex shrink-0 items-center justify-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] font-medium text-slate-700 hover:border-[#0a6ed1]/40 hover:bg-sky-50 hover:text-[#0a6ed1]"
                  >
                    <SearchCheck className="h-3.5 w-3.5" aria-hidden="true" />
                    Investigate
                  </button>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState
              icon={<AlertCircle className="h-5 w-5" aria-hidden="true" />}
              title="No incidents recorded yet"
              description="Create a real SAP support incident to run grounded RAG investigations backed by your knowledge base."
              action={
                <button
                  type="button"
                  onClick={() => setCreateOpen(true)}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-[#0a6ed1] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#085caf]"
                >
                  <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                  Create First Incident
                </button>
              }
            />
          )}
        </div>

        <div className="space-y-4">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
            <h2 className="text-sm font-semibold text-slate-900">Quick Actions</h2>
            <div className="mt-3 space-y-2">
              <button
                type="button"
                onClick={() => setCreateOpen(true)}
                className="flex w-full items-center justify-between rounded-lg border border-slate-200 px-3 py-2.5 text-left text-xs font-medium text-slate-700 hover:border-[#0a6ed1]/40 hover:bg-sky-50 hover:text-[#0a6ed1]"
              >
                <span className="flex items-center gap-2">
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  New Support Incident
                </span>
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={() => navigate('/investigate')}
                className="flex w-full items-center justify-between rounded-lg border border-slate-200 px-3 py-2.5 text-left text-xs font-medium text-slate-700 hover:border-[#0a6ed1]/40 hover:bg-sky-50 hover:text-[#0a6ed1]"
              >
                <span className="flex items-center gap-2">
                  <SearchCheck className="h-4 w-4" aria-hidden="true" />
                  Open AI Investigation
                </span>
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={() => navigate('/knowledge')}
                className="flex w-full items-center justify-between rounded-lg border border-slate-200 px-3 py-2.5 text-left text-xs font-medium text-slate-700 hover:border-[#0a6ed1]/40 hover:bg-sky-50 hover:text-[#0a6ed1]"
              >
                <span className="flex items-center gap-2">
                  <BookOpen className="h-4 w-4" aria-hidden="true" />
                  Upload / Search Runbooks
                </span>
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>

          {summary ? (
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
              <h2 className="text-sm font-semibold text-slate-900">Incident Status Breakdown</h2>
              <dl className="mt-3 space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <dt className="text-slate-600">Open</dt>
                  <dd className="font-mono font-semibold text-slate-900">{summary.openIncidents}</dd>
                </div>
                <div className="flex items-center justify-between">
                  <dt className="text-slate-600">Investigating</dt>
                  <dd className="font-mono font-semibold text-slate-900">
                    {summary.investigatingIncidents}
                  </dd>
                </div>
                <div className="flex items-center justify-between">
                  <dt className="text-slate-600">Escalated</dt>
                  <dd className="font-mono font-semibold text-slate-900">
                    {summary.escalatedIncidents}
                  </dd>
                </div>
                <div className="flex items-center justify-between">
                  <dt className="text-slate-600">Resolved</dt>
                  <dd className="font-mono font-semibold text-slate-900">
                    {summary.resolvedIncidents}
                  </dd>
                </div>
                <div className="flex items-center justify-between">
                  <dt className="text-slate-600">Closed</dt>
                  <dd className="font-mono font-semibold text-slate-900">
                    {summary.closedIncidents}
                  </dd>
                </div>
              </dl>
            </div>
          ) : null}
        </div>
      </section>

      {/* Live backend health cards */}
      <section aria-label="Backend connectivity status">
        <h2 className="mb-3 text-sm font-semibold text-slate-900">Backend Service Health</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <StatusCard
            title="FastAPI Backend"
            badgeText={healthState.loading && !health ? 'Checking' : health ? 'Online' : 'Offline'}
            tone={apiTone}
            icon={<Server className="h-4 w-4" />}
            description="Versioned REST API serving incident, KB, and investigation workflows."
            meta={health ? `v${health.version} · ${health.environment}` : '/api/v1/health'}
          />
          <StatusCard
            title="MongoDB"
            badgeText={
              mongoStatus === 'connected'
                ? 'Connected'
                : mongoStatus === 'unreachable'
                  ? 'Unreachable'
                  : 'Checking'
            }
            tone={mongoTone}
            icon={<Database className="h-4 w-4" />}
            description={
              readiness?.checks.mongodb.error ?? 'Persists incidents, messages, and KB metadata.'
            }
            meta={readiness ? `db: ${readiness.checks.mongodb.database}` : 'Local MongoDB'}
          />
          <StatusCard
            title="Gemini API"
            badgeText={
              geminiStatus === 'configured'
                ? 'Configured'
                : geminiStatus === 'not_configured'
                  ? 'Not Set'
                  : 'Checking'
            }
            tone={geminiTone}
            icon={<KeyRound className="h-4 w-4" />}
            description="Backend-only key handling. Never exposed to browser code."
            meta={readiness ? `model: ${readiness.checks.gemini.model}` : 'backend/.env'}
          />
          <StatusCard
            title="ChromaDB & ONNX"
            badgeText={ragStatus === 'ready' ? 'Ready' : ragStatus === 'degraded' ? 'Degraded' : 'Checking'}
            tone={ragTone}
            icon={<Cpu className="h-4 w-4" />}
            description="Local cosine vector retrieval with exact SAP code boosting."
            meta={
              readiness
                ? `${readiness.checks.rag.chroma_collection} · ${readiness.checks.rag.indexed_chunks ?? 0} chunks`
                : 'all-MiniLM-L6-v2'
            }
          />
        </div>
      </section>

      <IncidentFormModal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={(inc) => {
          setCreateOpen(false);
          navigate(`/investigate/${inc.id}`);
        }}
      />
    </div>
  );
}
