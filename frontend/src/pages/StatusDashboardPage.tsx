import { AlertCircle, Cpu, Database, KeyRound, Layers, RefreshCw, Server } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { fetchHealth, fetchReadiness } from '../api/health';
import { StatusCard, type StatusTone } from '../components/layout/StatusCard';
import type { HealthResponse, ReadinessResponse } from '../types/health';

const ROADMAP_PHASES = [
  { phase: 'Phase 1', title: 'Foundation & Health Diagnostics', status: 'Active' },
  { phase: 'Phase 2', title: 'RAG Engine, ChromaDB & Starter Runbooks', status: 'Next' },
  { phase: 'Phase 3', title: 'Gemini Copilot, Error Decoder & Incident API', status: 'Planned' },
  { phase: 'Phase 4–6', title: 'Full UI Workspaces, Pytest, Vitest & Playwright E2E', status: 'Planned' },
];

export function StatusDashboardPage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [readiness, setReadiness] = useState<ReadinessResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadStatus = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const [healthData, readyData] = await Promise.all([
        fetchHealth(signal),
        fetchReadiness(signal),
      ]);
      setHealth(healthData);
      setReadiness(readyData);
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        return;
      }
      setHealth(null);
      setReadiness(null);
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to reach the OpsIQ backend API. Confirm FastAPI is running on port 8000.',
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadStatus(controller.signal);
    return () => controller.abort();
  }, [loadStatus]);

  const apiTone: StatusTone = error ? 'error' : health ? 'ok' : 'pending';
  const mongoStatus = readiness?.checks.mongodb.status;
  const mongoTone: StatusTone =
    mongoStatus === 'connected' ? 'ok' : mongoStatus === 'unreachable' ? 'warning' : 'pending';
  const geminiStatus = readiness?.checks.gemini.status;
  const geminiTone: StatusTone =
    geminiStatus === 'configured' ? 'ok' : geminiStatus === 'not_configured' ? 'warning' : 'pending';

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-4 border-b border-slate-200 pb-5 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="inline-flex items-center gap-2 rounded-full bg-indigo-50 px-2.5 py-0.5 text-[11px] font-medium text-indigo-700 ring-1 ring-inset ring-indigo-200">
            Phase 1 · Foundation Ready
          </div>
          <h1 className="mt-2 text-2xl font-semibold tracking-tight text-slate-900">
            System Status &amp; Diagnostics
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Live connectivity report from the FastAPI backend. No simulated AI or mock data is used.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void loadStatus()}
          disabled={loading}
          className="inline-flex items-center justify-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-medium text-slate-700 shadow-xs transition-colors hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
          {loading ? 'Checking…' : 'Refresh Status'}
        </button>
      </header>

      {error ? (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900"
        >
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" aria-hidden="true" />
          <div>
            <p className="font-semibold">Backend API unreachable</p>
            <p className="mt-0.5 text-xs text-rose-800">{error}</p>
            <p className="mt-2 font-mono text-[11px] text-rose-700">
              Start backend: cd backend; .\venv\Scripts\uvicorn.exe app.main:app --reload
            </p>
          </div>
        </div>
      ) : null}

      <section aria-label="Live service checks" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatusCard
          title="FastAPI Backend"
          badgeText={loading && !health ? 'Checking' : health ? 'Online' : 'Offline'}
          tone={apiTone}
          icon={<Server className="h-4 w-4" />}
          description="Serves versioned REST endpoints and enforces validation and error handling."
          meta={health ? `v${health.version} · ${health.environment}` : 'Endpoint: /api/v1/health'}
        />

        <StatusCard
          title="MongoDB 9.0"
          badgeText={
            loading && !readiness
              ? 'Checking'
              : mongoStatus === 'connected'
                ? 'Connected'
                : mongoStatus === 'unreachable'
                  ? 'Unreachable'
                  : 'Unknown'
          }
          tone={mongoTone}
          icon={<Database className="h-4 w-4" />}
          description={
            readiness?.checks.mongodb.error
              ? readiness.checks.mongodb.error
              : 'Stores incidents, investigation messages, KB metadata, and analyst feedback.'
          }
          meta={readiness ? `db: ${readiness.checks.mongodb.database}` : 'mongodb://127.0.0.1:27017'}
        />

        <StatusCard
          title="Gemini API Key"
          badgeText={
            loading && !readiness
              ? 'Checking'
              : geminiStatus === 'configured'
                ? 'Configured'
                : geminiStatus === 'not_configured'
                  ? 'Not Set'
                  : 'Unknown'
          }
          tone={geminiTone}
          icon={<KeyRound className="h-4 w-4" />}
          description="Validated strictly on the backend. Never exposed to the browser or Vite bundle."
          meta={readiness ? `model: ${readiness.checks.gemini.model}` : 'Set in backend/.env'}
        />

        <StatusCard
          title="RAG & Vector Store"
          badgeText="Phase 2"
          tone="pending"
          icon={<Cpu className="h-4 w-4" />}
          description="ONNX Runtime (all-MiniLM-L6-v2) + ChromaDB ingestion and retrieval."
          meta={
            readiness
              ? readiness.checks.rag.embedding_model
              : 'all-MiniLM-L6-v2'
          }
        />
      </section>

      <section className="grid gap-6 lg:grid-cols-3">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs lg:col-span-2">
          <div className="flex items-center gap-2">
            <Layers className="h-4 w-4 text-indigo-600" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-slate-900">MVP Delivery Roadmap</h2>
          </div>
          <div className="mt-4 divide-y divide-slate-100">
            {ROADMAP_PHASES.map((item) => (
              <div key={item.phase} className="flex items-center justify-between gap-4 py-3 text-xs">
                <div>
                  <span className="font-mono font-medium text-indigo-700">{item.phase}</span>
                  <p className="mt-0.5 text-slate-700">{item.title}</p>
                </div>
                <span
                  className={`shrink-0 rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
                    item.status === 'Active'
                      ? 'bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-200'
                      : item.status === 'Next'
                        ? 'bg-indigo-50 text-indigo-700 ring-1 ring-inset ring-indigo-200'
                        : 'bg-slate-100 text-slate-600 ring-1 ring-inset ring-slate-200'
                  }`}
                >
                  {item.status}
                </span>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <h2 className="text-sm font-semibold text-slate-900">Verified Safety Flags</h2>
          <dl className="mt-4 space-y-3 text-xs">
            <div className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2">
              <dt className="text-slate-600">Live SAP integration</dt>
              <dd className="font-mono font-medium text-slate-900">disabled</dd>
            </div>
            <div className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2">
              <dt className="text-slate-600">Transaction execution</dt>
              <dd className="font-mono font-medium text-slate-900">disabled</dd>
            </div>
            <div className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2">
              <dt className="text-slate-600">Key exposure to UI</dt>
              <dd className="font-mono font-medium text-emerald-700">false</dd>
            </div>
            <div className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2">
              <dt className="text-slate-600">Workspace auth (v1)</dt>
              <dd className="font-mono font-medium text-slate-900">local_single</dd>
            </div>
          </dl>
        </div>
      </section>
    </div>
  );
}
