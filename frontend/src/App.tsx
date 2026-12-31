import { AlertTriangle, ArrowLeft, Loader2, RefreshCw, ShieldCheck } from 'lucide-react';
import { useEffect } from 'react';
import { AppShell } from './components/layout/AppShell';
import { useHealthStatus } from './hooks/useHealthStatus';
import { RouterProvider, useAppRouter } from './hooks/useRouter';
import { SessionProvider, useSession } from './hooks/useSession';
import { DashboardPage } from './pages/DashboardPage';
import { HomePage } from './pages/HomePage';
import { IncidentDetailPage } from './pages/IncidentDetailPage';
import { IncidentsPage } from './pages/IncidentsPage';
import { InvestigationPage } from './pages/InvestigationPage';
import { KnowledgeBasePage } from './pages/KnowledgeBasePage';

function WorkspaceContent({ workspaceKey }: { workspaceKey: string }) {
  const { route } = useAppRouter();
  const healthState = useHealthStatus();

  let page = <DashboardPage healthState={healthState} />;
  if (route.page === 'incidents') {
    page = <IncidentsPage />;
  } else if (route.page === 'incident_detail') {
    page = <IncidentDetailPage incidentId={route.incidentId} />;
  } else if (route.page === 'investigate') {
    page = <InvestigationPage initialIncidentId={route.incidentId} />;
  } else if (route.page === 'knowledge') {
    page = <KnowledgeBasePage healthState={healthState} />;
  }

  return (
    <AppShell healthState={healthState}>
      <div key={workspaceKey}>{page}</div>
    </AppShell>
  );
}

function WorkspaceGate() {
  const { navigate } = useAppRouter();
  const {
    phase,
    workspaceKey,
    error,
    isReady,
    isBusy,
    restoreSession,
    launchDemoWorkspace,
  } = useSession();

  useEffect(() => {
    if (phase === 'idle') {
      void restoreSession();
    }
  }, [phase, restoreSession]);

  if (isReady) {
    return <WorkspaceContent workspaceKey={workspaceKey} />;
  }

  const isLoading = phase === 'idle' || phase === 'checking' || phase === 'starting';
  const loadingLabel =
    phase === 'starting' ? 'Launching demo workspace...' : 'Restoring demo workspace...';
  const isExpired = phase === 'expired';
  const isNeedsLaunch = phase === 'needs_launch';

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#F5F7FA] px-4 py-12 text-[#172B4D]">
      <div className="w-full max-w-md rounded-2xl border border-[#E2E8F0] bg-white p-8 shadow-[0_8px_30px_-12px_rgba(23,43,77,0.08)]">
        {isLoading ? (
          <div className="flex flex-col items-center text-center" role="status" aria-live="polite">
            <div className="flex h-12 w-12 items-center justify-center rounded-xl border border-blue-100 bg-blue-50 text-[#2563EB]">
              <Loader2 className="h-6 w-6 animate-spin" aria-hidden="true" />
            </div>
            <h1 className="mt-5 text-lg font-semibold text-[#17365D]">{loadingLabel}</h1>
            <p className="mt-2 text-sm leading-relaxed text-[#64748B]">
              Verifying your isolated OpsIQ workspace before loading incidents and knowledge.
            </p>
          </div>
        ) : (
          <div role="alert" className="text-center">
            <div
              className={`mx-auto flex h-12 w-12 items-center justify-center rounded-xl border ${
                isNeedsLaunch
                  ? 'border-blue-100 bg-blue-50 text-[#2563EB]'
                  : 'border-amber-200 bg-amber-50 text-[#D97706]'
              }`}
            >
              {isNeedsLaunch ? (
                <ShieldCheck className="h-6 w-6" aria-hidden="true" />
              ) : (
                <AlertTriangle className="h-6 w-6" aria-hidden="true" />
              )}
            </div>
            <h1 className="mt-5 text-lg font-semibold text-[#17365D]">
              {isExpired
                ? 'Demo workspace session expired'
                : isNeedsLaunch
                  ? 'Start your private demo workspace'
                  : 'Session unavailable'}
            </h1>
            <p className="mt-2 text-sm leading-relaxed text-[#64748B]">
              {error ||
                (isNeedsLaunch
                  ? 'Launch an isolated demo workspace to explore sample SAP incidents and grounded AI investigations.'
                  : 'Unable to initialize your OpsIQ workspace right now. Please try again.')}
            </p>
            <div className="mt-6 flex flex-col gap-2.5 sm:flex-row sm:justify-center">
              <button
                type="button"
                disabled={isBusy}
                onClick={() => {
                  if (isNeedsLaunch || isExpired) {
                    void launchDemoWorkspace();
                  } else {
                    void restoreSession();
                  }
                }}
                className="ops-btn-primary px-4 py-2.5 text-sm disabled:opacity-60"
              >
                <RefreshCw className="h-4 w-4" aria-hidden="true" />
                {isNeedsLaunch
                  ? 'Launch Demo Workspace'
                  : isExpired
                    ? 'Start New Demo Workspace'
                    : 'Retry'}
              </button>
              <button
                type="button"
                onClick={() => navigate('/')}
                className="ops-btn-secondary px-4 py-2.5 text-sm"
              >
                <ArrowLeft className="h-4 w-4" aria-hidden="true" />
                Return Home
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function AppRoutes() {
  const { route } = useAppRouter();

  if (route.page === 'home') {
    return <HomePage />;
  }
  return <WorkspaceGate />;
}

export function App() {
  return (
    <RouterProvider>
      <SessionProvider>
        <AppRoutes />
      </SessionProvider>
    </RouterProvider>
  );
}

export default App;
