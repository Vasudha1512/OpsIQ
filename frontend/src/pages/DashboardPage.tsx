import {
  Activity,
  AlertCircle,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  Clock3,
  Cpu,
  Database,
  FolderClosed,
  KeyRound,
  Plus,
  RefreshCw,
  SearchCheck,
  Server,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { listIncidents } from '../api/incidents';
import { listDocuments } from '../api/knowledge';
import { IncidentStatusBadge, ModuleBadge, PriorityBadge } from '../components/common/Badges';
import { EmptyState, ErrorBanner, LoadingState } from '../components/common/FeedbackStates';
import { MetricCard } from '../components/dashboard/MetricCard';
import { IncidentFormModal } from '../components/incidents/IncidentFormModal';
import type { StatusTone } from '../components/layout/StatusCard';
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

const STATUS_DONUT_SEGMENTS = [
  {
    key: 'investigatingIncidents',
    label: 'Investigating',
    hex: '#0D9488',
    dot: 'bg-[#0D9488]',
  },
  { key: 'openIncidents', label: 'Open', hex: '#2563EB', dot: 'bg-[#2563EB]' },
  { key: 'escalatedIncidents', label: 'Escalated', hex: '#D97706', dot: 'bg-[#D97706]' },
  { key: 'resolvedIncidents', label: 'Resolved', hex: '#16A34A', dot: 'bg-[#16A34A]' },
  { key: 'closedIncidents', label: 'Closed', hex: '#94A3B8', dot: 'bg-slate-400' },
] as const;

function StatusDonutChart({
  summary,
  total,
}: {
  summary: DashboardSummary;
  total: number;
}) {
  const size = 132;
  const stroke = 17;
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;

  let offset = 0;
  const arcs =
    total > 0
      ? STATUS_DONUT_SEGMENTS.map((seg) => {
          const count = summary[seg.key];
          if (count === 0) return null;
          const length = (count / total) * circumference;
          const arc = {
            key: seg.key,
            label: seg.label,
            count,
            hex: seg.hex,
            dasharray: `${length} ${circumference}`,
            dashoffset: -offset,
          };
          offset += length;
          return arc;
        }).filter((a): a is NonNullable<typeof a> => a !== null)
      : [];

  return (
    <div className="relative flex h-[132px] w-[132px] shrink-0 items-center justify-center">
      <svg
        width={size}
        height={size}
        viewBox={`0 0 ${size} ${size}`}
        className="-rotate-90"
        role="img"
        aria-label={`Incident status distribution chart: ${total} total incidents`}
      >
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="#E2E8F0"
          strokeWidth={stroke}
        />
        {arcs.map((arc) => (
          <circle
            key={arc.key}
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke={arc.hex}
            strokeWidth={stroke}
            strokeDasharray={arc.dasharray}
            strokeDashoffset={arc.dashoffset}
            strokeLinecap="butt"
          >
            <title>
              {arc.label}: {arc.count}
            </title>
          </circle>
        ))}
      </svg>
      <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
        <span className="tabular-nums text-2xl leading-none font-bold text-[#172B4D]">{total}</span>
        <span className="mt-1 text-[10px] font-medium tracking-wide text-[#64748B] uppercase">
          Total
        </span>
      </div>
    </div>
  );
}

const HEALTH_TONE_STYLE: Record<StatusTone, { icon: string; badge: string; tile: string }> = {
  ok: {
    icon: 'bg-emerald-50 text-[#16A34A] ring-emerald-200/70',
    badge: 'text-[#15803D]',
    tile: 'border-[#E2E8F0] bg-[#F8FAFC]/80 hover:border-emerald-200',
  },
  warning: {
    icon: 'bg-amber-50 text-[#D97706] ring-amber-200/70',
    badge: 'text-[#B45309]',
    tile: 'border-amber-200/80 bg-amber-50/40',
  },
  error: {
    icon: 'bg-red-50 text-[#DC2626] ring-red-200/70',
    badge: 'text-[#DC2626]',
    tile: 'border-red-200/80 bg-red-50/40',
  },
  pending: {
    icon: 'bg-slate-100 text-[#64748B] ring-[#E2E8F0]',
    badge: 'text-[#64748B]',
    tile: 'border-[#E2E8F0] bg-[#F8FAFC]/80',
  },
};

function ServiceHealthTile({
  title,
  statusLabel,
  meta,
  tone,
  icon,
}: {
  title: string;
  statusLabel: string;
  meta: string;
  tone: StatusTone;
  icon: ReactNode;
}) {
  const s = HEALTH_TONE_STYLE[tone];
  return (
    <div
      className={`flex items-center gap-3 rounded-xl border px-3.5 py-3 transition-colors ${s.tile}`}
    >
      <div
        className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ring-1 ring-inset ${s.icon}`}
      >
        {icon}
      </div>
      <div className="min-w-0 flex-1">
        <p className="truncate text-[11px] font-medium text-[#64748B]">{title}</p>
        <p className={`truncate text-xs font-semibold ${s.badge}`}>{statusLabel}</p>
        <p className="truncate font-mono text-[10px] text-[#64748B]" title={meta}>
          {meta}
        </p>
      </div>
    </div>
  );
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

  const statusTotal = summary?.totalIncidents ?? 0;
  const indexedChunks = readiness?.checks.rag.indexed_chunks;

  return (
    <div className="space-y-5">
      {/* Enterprise Command Center Welcome Banner */}
      <section className="ops-card relative overflow-hidden border-[#DBEAFE] bg-gradient-to-r from-[#EFF6FF] via-[#F8FBFF] to-white px-5 py-4 sm:px-6 sm:py-5">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex items-start gap-3.5 sm:items-center">
            <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-[#0D9488] text-white shadow-[0_4px_12px_rgba(13,148,136,0.28)]">
              <ShieldCheck className="h-6 w-6" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <p className="text-[10px] font-semibold tracking-wider text-[#0D9488] uppercase">
                Operations Command Center
              </p>
              <h1 className="mt-0.5 text-xl font-bold tracking-tight text-[#172B4D] sm:text-2xl">
                Welcome to OpsIQ
              </h1>
              <p className="mt-0.5 max-w-2xl text-xs leading-relaxed text-[#64748B]">
                Live SAP incident overview, indexed knowledge coverage, and backend readiness from
                your local FastAPI, MongoDB, and ChromaDB services.
              </p>
            </div>
          </div>

          <div className="flex shrink-0 flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={handleRefreshAll}
              className="ops-btn-secondary px-3 py-2 text-xs"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${loading || healthState.loading ? 'animate-spin' : ''}`}
                aria-hidden="true"
              />
              Refresh
            </button>
            <button
              type="button"
              onClick={() => navigate('/investigate')}
              className="ops-btn-navy px-3.5 py-2 text-xs"
            >
              <SearchCheck className="h-3.5 w-3.5" aria-hidden="true" />
              Open Investigation
            </button>
            <button
              type="button"
              onClick={() => setCreateOpen(true)}
              className="ops-btn-primary px-3.5 py-2 text-xs"
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              New Incident
            </button>
          </div>
        </div>
      </section>

      {healthState.error ? (
        <ErrorBanner
          title="Backend API unreachable"
          message={healthState.error}
          onRetry={handleRefreshAll}
        />
      ) : null}

      {error && !healthState.error ? (
        <ErrorBanner
          title="Could not load workspace metrics"
          message={error}
          onRetry={handleRefreshAll}
        />
      ) : null}

      {/* 6 Real Incident KPI Cards */}
      <section
        aria-label="Incident KPI metrics"
        className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6"
      >
        <MetricCard
          layout="command"
          label="Total Incidents"
          value={summary ? summary.totalIncidents : loading ? '…' : '—'}
          accent="navy"
          icon={<Activity className="h-4 w-4" aria-hidden="true" />}
        />
        <MetricCard
          layout="command"
          label="Open"
          value={summary ? summary.openIncidents : loading ? '…' : '—'}
          accent="blue"
          icon={<Clock3 className="h-4 w-4" aria-hidden="true" />}
        />
        <MetricCard
          layout="command"
          label="Investigating"
          value={summary ? summary.investigatingIncidents : loading ? '…' : '—'}
          accent="teal"
          icon={<SearchCheck className="h-4 w-4" aria-hidden="true" />}
        />
        <MetricCard
          layout="command"
          label="Escalated"
          value={summary ? summary.escalatedIncidents : loading ? '…' : '—'}
          accent="amber"
          icon={<ShieldAlert className="h-4 w-4" aria-hidden="true" />}
        />
        <MetricCard
          layout="command"
          label="Resolved"
          value={summary ? summary.resolvedIncidents : loading ? '…' : '—'}
          accent="emerald"
          icon={<CheckCircle2 className="h-4 w-4" aria-hidden="true" />}
        />
        <MetricCard
          layout="command"
          label="Closed"
          value={summary ? summary.closedIncidents : loading ? '…' : '—'}
          accent="slate"
          icon={<FolderClosed className="h-4 w-4" aria-hidden="true" />}
        />
      </section>

      {/* Main 3-Column Operations Grid: Donut Breakdown + Recent Incidents + Quick Actions */}
      <section className="grid gap-4 lg:grid-cols-12">
        {/* Col 1: Incident Status Breakdown (SVG Donut + Live Legend) */}
        <div
          role="region"
          aria-labelledby="status-breakdown-heading"
          className="ops-card flex flex-col p-5 lg:col-span-4 xl:col-span-3"
        >
          <div className="flex items-start justify-between gap-2">
            <div>
              <h2 id="status-breakdown-heading" className="text-sm font-semibold text-[#172B4D]">
                Incident Status Breakdown
              </h2>
              <p className="mt-0.5 text-[11px] text-[#64748B]">
                Live distribution from MongoDB
              </p>
            </div>
            <span className="tabular-nums shrink-0 rounded-full bg-[#F1F5F9] px-2 py-0.5 text-[10px] font-semibold text-[#17365D]">
              {summary ? `${summary.totalIncidents} total` : '—'}
            </span>
          </div>

          {summary ? (
            <>
              <div className="my-auto flex flex-col items-center gap-4 pt-4 sm:flex-row lg:flex-col">
                <StatusDonutChart summary={summary} total={statusTotal} />
                <dl className="w-full flex-1 space-y-1.5">
                  {STATUS_DONUT_SEGMENTS.map((seg) => {
                    const count = summary[seg.key];
                    const pct = statusTotal > 0 ? Math.round((count / statusTotal) * 100) : 0;
                    return (
                      <div
                        key={seg.key}
                        className="flex items-center justify-between gap-2 text-xs"
                      >
                        <dt className="flex min-w-0 items-center gap-2 text-[#475569]">
                          <span
                            className={`h-2.5 w-2.5 shrink-0 rounded-full ${seg.dot}`}
                            aria-hidden="true"
                          />
                          <span className="truncate font-medium">{seg.label}</span>
                        </dt>
                        <dd className="tabular-nums flex shrink-0 items-baseline gap-1.5">
                          <span className="font-semibold text-[#172B4D]">{count}</span>
                          <span className="w-7 text-right text-[10px] text-[#64748B]">{pct}%</span>
                        </dd>
                      </div>
                    );
                  })}
                </dl>
              </div>
              <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[#E2E8F0] pt-3 text-[11px] text-[#64748B]">
                <span>
                  Active:{' '}
                  <span className="tabular-nums font-semibold text-[#172B4D]">
                    {summary.openIncidents +
                      summary.investigatingIncidents +
                      summary.escalatedIncidents}
                  </span>
                </span>
                <span>
                  Completed:{' '}
                  <span className="tabular-nums font-semibold text-[#172B4D]">
                    {summary.resolvedIncidents + summary.closedIncidents}
                  </span>
                </span>
              </div>
            </>
          ) : loading ? (
            <p className="my-auto py-8 text-center text-xs text-[#64748B]">
              Fetching live status distribution…
            </p>
          ) : (
            <p className="my-auto py-8 text-center text-xs text-[#64748B]">
              Status distribution unavailable.
            </p>
          )}
        </div>

        {/* Col 2: Recent Incidents */}
        <div className="ops-card flex min-w-0 flex-col overflow-hidden lg:col-span-5 xl:col-span-6">
          <div className="flex items-center justify-between gap-2 border-b border-[#E2E8F0] px-5 py-3.5">
            <div>
              <h2 className="text-sm font-semibold text-[#172B4D]">Recent Incidents</h2>
              <p className="text-[11px] text-[#64748B]">Latest SAP support cases</p>
            </div>
            <button
              type="button"
              onClick={() => navigate('/incidents')}
              className="inline-flex shrink-0 items-center gap-1 text-xs font-medium text-[#2563EB] hover:text-[#1D4ED8] hover:underline"
            >
              View all
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>

          {loading ? (
            <div className="p-4">
              <LoadingState label="Loading recent incidents…" />
            </div>
          ) : summary && summary.recentIncidents.length > 0 ? (
            <div className="flex-1 overflow-x-auto">
              <table className="min-w-full divide-y divide-[#E2E8F0] text-left text-xs">
                <thead className="bg-[#F8FAFC] text-[10px] font-semibold tracking-wider text-[#64748B] uppercase">
                  <tr>
                    <th className="px-4 py-2.5">Incident</th>
                    <th className="px-3 py-2.5">Module</th>
                    <th className="px-3 py-2.5">Status</th>
                    <th className="px-3 py-2.5">Priority</th>
                    <th className="px-4 py-2.5 text-right">Updated</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#F1F5F9]">
                  {summary.recentIncidents.map((inc) => (
                    <tr key={inc.id} className="transition-colors hover:bg-[#F8FAFC]">
                      <td className="max-w-[180px] px-4 py-3">
                        <button
                          type="button"
                          onClick={() => navigate(`/incidents/${inc.id}`)}
                          className="block max-w-full truncate text-left font-semibold text-[#17365D] hover:text-[#2563EB] hover:underline"
                          title={inc.title}
                        >
                          {inc.title}
                        </button>
                      </td>
                      <td className="whitespace-nowrap px-3 py-3">
                        <ModuleBadge module={inc.module} />
                      </td>
                      <td className="whitespace-nowrap px-3 py-3">
                        <IncidentStatusBadge status={inc.status} />
                      </td>
                      <td className="whitespace-nowrap px-3 py-3">
                        <PriorityBadge priority={inc.priority} />
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right text-[10px] text-[#64748B]">
                        {formatDateTime(inc.updated_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="my-auto p-4">
              <EmptyState
                icon={<AlertCircle className="h-5 w-5" aria-hidden="true" />}
                title="No incidents recorded yet"
                description="Create a real SAP support incident to run grounded RAG investigations."
                action={
                  <button
                    type="button"
                    onClick={() => setCreateOpen(true)}
                    className="ops-btn-primary px-3.5 py-2 text-xs"
                  >
                    <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                    Create First Incident
                  </button>
                }
              />
            </div>
          )}
        </div>

        {/* Col 3: Quick Actions */}
        <div className="ops-card flex flex-col p-5 lg:col-span-3 xl:col-span-3">
          <div>
            <h2 className="text-sm font-semibold text-[#172B4D]">Quick Actions</h2>
            <p className="mt-0.5 text-[11px] text-[#64748B]">Jump into analyst workflows</p>
          </div>
          <div className="mt-4 flex flex-1 flex-col gap-2.5">
            <button
              type="button"
              onClick={() => setCreateOpen(true)}
              className="group flex w-full items-center gap-3 rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-3 text-left transition-all hover:border-[#2563EB]/40 hover:bg-blue-50/70"
            >
              <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-blue-100/80 text-[#2563EB]">
                <Plus className="h-4 w-4" aria-hidden="true" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-xs leading-snug font-semibold text-[#172B4D] group-hover:text-[#1D4ED8]">
                  Create Incident
                </span>
                <span className="block text-[10px] text-[#64748B]">
                  Log SAP error details
                </span>
              </span>
              <ArrowRight className="h-3.5 w-3.5 shrink-0 text-[#94A3B8] group-hover:text-[#2563EB]" aria-hidden="true" />
            </button>

            <button
              type="button"
              onClick={() => navigate('/investigate')}
              className="group flex w-full items-center gap-3 rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-3 text-left transition-all hover:border-[#0D9488]/40 hover:bg-teal-50/70"
            >
              <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-teal-100/80 text-[#0D9488]">
                <SearchCheck className="h-4 w-4" aria-hidden="true" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-xs leading-snug font-semibold text-[#172B4D] group-hover:text-[#0F766E]">
                  AI Investigation
                </span>
                <span className="block text-[10px] text-[#64748B]">
                  Grounded copilot workspace
                </span>
              </span>
              <ArrowRight className="h-3.5 w-3.5 shrink-0 text-[#94A3B8] group-hover:text-[#0D9488]" aria-hidden="true" />
            </button>

            <button
              type="button"
              onClick={() => navigate('/knowledge')}
              className="group flex w-full items-center gap-3 rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-3 text-left transition-all hover:border-[#17365D]/35 hover:bg-slate-100/80"
            >
              <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#17365D]/10 text-[#17365D]">
                <BookOpen className="h-4 w-4" aria-hidden="true" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-xs leading-snug font-semibold text-[#172B4D]">
                  Search / Upload KB
                </span>
                <span className="block text-[10px] text-[#64748B]">
                  Manage ChromaDB sources
                </span>
              </span>
              <ArrowRight className="h-3.5 w-3.5 shrink-0 text-[#94A3B8] group-hover:text-[#17365D]" aria-hidden="true" />
            </button>
          </div>
        </div>
      </section>

      {/* Bottom Row: Unified Backend Service Health + Compact Knowledge Base Overview */}
      <section aria-label="Backend connectivity status" className="ops-card p-5">
        <div className="mb-3.5 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-[#172B4D]">Backend Service Health</h2>
            <p className="text-[11px] text-[#64748B]">
              Real-time readiness from <span className="font-mono">/api/v1/health/ready</span>
            </p>
          </div>
          {readiness ? (
            <span
              className={`rounded-full px-2.5 py-0.5 text-[10px] font-semibold uppercase ring-1 ring-inset ${
                readiness.status === 'ready'
                  ? 'bg-emerald-50 text-[#15803D] ring-emerald-200'
                  : 'bg-amber-50 text-[#B45309] ring-amber-200'
              }`}
            >
              System {readiness.status}
            </span>
          ) : null}
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <ServiceHealthTile
            title="FastAPI Backend"
            statusLabel={healthState.loading && !health ? 'Checking…' : health ? 'Online' : 'Offline'}
            meta={health ? `v${health.version} · ${health.environment}` : '/api/v1/health'}
            tone={apiTone}
            icon={<Server className="h-4 w-4" aria-hidden="true" />}
          />
          <ServiceHealthTile
            title="MongoDB"
            statusLabel={
              mongoStatus === 'connected'
                ? 'Connected'
                : mongoStatus === 'unreachable'
                  ? 'Unreachable'
                  : 'Checking…'
            }
            meta={readiness ? `db: ${readiness.checks.mongodb.database}` : 'Local MongoDB'}
            tone={mongoTone}
            icon={<Database className="h-4 w-4" aria-hidden="true" />}
          />
          <ServiceHealthTile
            title="RAG Pipeline"
            statusLabel={
              ragStatus === 'ready' ? 'Ready' : ragStatus === 'degraded' ? 'Degraded' : 'Checking…'
            }
            meta={
              readiness
                ? `${readiness.checks.rag.chroma_collection} · ${readiness.checks.rag.indexed_chunks ?? 0} chunks`
                : 'all-MiniLM-L6-v2'
            }
            tone={ragTone}
            icon={<Cpu className="h-4 w-4" aria-hidden="true" />}
          />
          <ServiceHealthTile
            title="Gemini API"
            statusLabel={
              geminiStatus === 'configured'
                ? 'Configured'
                : geminiStatus === 'not_configured'
                  ? 'Not Set'
                  : 'Checking…'
            }
            meta={readiness ? readiness.checks.gemini.model : 'backend/.env'}
            tone={geminiTone}
            icon={<KeyRound className="h-4 w-4" aria-hidden="true" />}
          />
        </div>
      </section>

      {/* Knowledge Base Overview Strip (preserves section cleanly) */}
      <section className="ops-card flex flex-col gap-4 px-5 py-4 md:flex-row md:items-center md:justify-between">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-teal-50 text-[#0D9488] ring-1 ring-inset ring-teal-200/70">
            <BookOpen className="h-5 w-5" aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <h2 className="text-sm font-semibold text-[#172B4D]">Knowledge Base Overview</h2>
            <p className="truncate font-mono text-[11px] text-[#64748B]">
              Embedding model: {readiness?.checks.rag.embedding_model ?? 'all-MiniLM-L6-v2'} ·
              Persistent ChromaDB index
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-4 sm:gap-6">
          <div className="flex items-center gap-2.5">
            <span className="text-[11px] font-medium text-[#64748B]">KB Documents</span>
            <span className="tabular-nums rounded-lg bg-[#F1F5F9] px-2.5 py-1 text-base font-bold text-[#172B4D]">
              {summary ? summary.kbDocCount : loading ? '…' : '—'}
            </span>
          </div>
          <div className="flex items-center gap-2.5">
            <span className="text-[11px] font-medium text-[#64748B]">Indexed Chunks</span>
            <span className="tabular-nums rounded-lg bg-teal-50 px-2.5 py-1 text-base font-bold text-[#0F766E]">
              {indexedChunks !== undefined && indexedChunks !== null
                ? indexedChunks
                : healthState.loading
                  ? '…'
                  : '—'}
            </span>
          </div>
          <button
            type="button"
            onClick={() => navigate('/knowledge')}
            className="ops-btn-secondary shrink-0 px-3.5 py-2 text-xs"
          >
            Manage Knowledge Base
            <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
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
