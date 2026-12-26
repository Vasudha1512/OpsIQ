import {
  AlertCircle,
  BookOpen,
  LayoutDashboard,
  Menu,
  SearchCheck,
  Terminal,
  X,
} from 'lucide-react';
import { useState, type ReactNode } from 'react';
import { useAppRouter, type RouteMatch } from '../../hooks/useRouter';
import type { HealthState } from '../../hooks/useHealthStatus';
import { DisclaimerBanner } from './DisclaimerBanner';

interface NavItem {
  label: string;
  path: string;
  match: (route: RouteMatch) => boolean;
  icon: ReactNode;
}

const NAV_ITEMS: NavItem[] = [
  {
    label: 'Dashboard',
    path: '/',
    match: (r) => r.page === 'dashboard',
    icon: <LayoutDashboard className="h-4 w-4" aria-hidden="true" />,
  },
  {
    label: 'Incidents',
    path: '/incidents',
    match: (r) => r.page === 'incidents' || r.page === 'incident_detail',
    icon: <AlertCircle className="h-4 w-4" aria-hidden="true" />,
  },
  {
    label: 'AI Investigation',
    path: '/investigate',
    match: (r) => r.page === 'investigate',
    icon: <SearchCheck className="h-4 w-4" aria-hidden="true" />,
  },
  {
    label: 'Knowledge Base',
    path: '/knowledge',
    match: (r) => r.page === 'knowledge',
    icon: <BookOpen className="h-4 w-4" aria-hidden="true" />,
  },
];

function getHeaderTitle(route: RouteMatch): string {
  switch (route.page) {
    case 'incidents':
      return 'Incidents';
    case 'incident_detail':
      return 'Incident Details';
    case 'investigate':
      return 'AI Investigation Workbench';
    case 'knowledge':
      return 'Knowledge Base';
    default:
      return 'Analyst Dashboard';
  }
}

interface AppShellProps {
  healthState: HealthState;
  children: ReactNode;
}

export function AppShell({ healthState, children }: AppShellProps) {
  const { route, navigate } = useAppRouter();
  const [mobileOpen, setMobileOpen] = useState(false);

  const apiOnline = Boolean(healthState.health) && !healthState.error;
  const mongoOk = healthState.readiness?.checks.mongodb.status === 'connected';
  const geminiOk = healthState.readiness?.checks.gemini.status === 'configured';

  const handleNavClick = (path: string) => {
    navigate(path);
    setMobileOpen(false);
  };

  return (
    <div className="flex min-h-screen bg-[#f5f7fa] text-slate-900">
      {/* Mobile backdrop */}
      {mobileOpen ? (
        <div
          className="fixed inset-0 z-30 bg-slate-950/50 lg:hidden"
          onClick={() => setMobileOpen(false)}
          aria-hidden="true"
        />
      ) : null}

      {/* Persistent SAP-inspired navy sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-64 flex-col border-r border-slate-800 bg-[#0f1f38] text-slate-200 transition-transform lg:static lg:translate-x-0 ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex items-center justify-between border-b border-slate-800/80 px-5 py-4">
          <button
            type="button"
            onClick={() => handleNavClick('/')}
            className="flex items-center gap-3 text-left"
          >
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#0a6ed1] text-white shadow-xs">
              <Terminal className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <p className="text-sm font-semibold tracking-tight text-white">OpsIQ</p>
              <p className="text-[11px] text-slate-400">SAP Support Copilot</p>
            </div>
          </button>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            aria-label="Close navigation menu"
            className="rounded-md p-1 text-slate-400 hover:bg-slate-800 hover:text-white lg:hidden"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <nav aria-label="Primary navigation" className="flex-1 space-y-1 px-3 py-4">
          {NAV_ITEMS.map((item) => {
            const active = item.match(route);
            return (
              <button
                key={item.path}
                type="button"
                onClick={() => handleNavClick(item.path)}
                aria-current={active ? 'page' : undefined}
                className={`relative flex w-full items-center gap-2.5 rounded-lg px-3 py-2.5 text-left text-xs font-medium transition-colors ${
                  active
                    ? 'bg-[#0a6ed1]/20 text-white'
                    : 'text-slate-300 hover:bg-slate-800/70 hover:text-white'
                }`}
              >
                {active ? (
                  <span
                    className="absolute inset-y-1.5 left-0 w-1 rounded-r bg-[#3898ff]"
                    aria-hidden="true"
                  />
                ) : null}
                <span className={active ? 'text-[#6bb3ff]' : 'text-slate-400'}>{item.icon}</span>
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="border-t border-slate-800/80 px-5 py-4 text-[11px] text-slate-400">
          <p className="font-medium text-slate-200">Local Analyst Workspace</p>
          <p className="mt-1">Read-only · No live SAP connection</p>
          <p className="mt-0.5">Keys protected on backend</p>
        </div>
      </aside>

      {/* Main content frame */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-4 border-b border-slate-200 bg-white px-4 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="rounded-md p-1.5 text-slate-600 hover:bg-slate-100 lg:hidden"
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </button>
            <span className="text-sm font-semibold text-slate-900">{getHeaderTitle(route)}</span>
          </div>

          <div className="flex items-center gap-2 text-[11px]">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 font-medium ring-1 ring-inset ${
                apiOnline
                  ? 'bg-emerald-50 text-emerald-700 ring-emerald-200'
                  : 'bg-rose-50 text-rose-700 ring-rose-200'
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${apiOnline ? 'bg-emerald-500' : 'bg-rose-500'}`}
                aria-hidden="true"
              />
              API {apiOnline ? 'Online' : 'Offline'}
            </span>
            <span
              className={`hidden items-center gap-1.5 rounded-full px-2.5 py-1 font-medium ring-1 ring-inset sm:inline-flex ${
                mongoOk
                  ? 'bg-emerald-50 text-emerald-700 ring-emerald-200'
                  : 'bg-amber-50 text-amber-800 ring-amber-200'
              }`}
            >
              DB {mongoOk ? 'Connected' : 'Unreachable'}
            </span>
            <span
              className={`hidden items-center gap-1.5 rounded-full px-2.5 py-1 font-medium ring-1 ring-inset md:inline-flex ${
                geminiOk
                  ? 'bg-emerald-50 text-emerald-700 ring-emerald-200'
                  : 'bg-amber-50 text-amber-800 ring-amber-200'
              }`}
            >
              Gemini {geminiOk ? 'Configured' : 'Not Set'}
            </span>
          </div>
        </header>

        <DisclaimerBanner />

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8">
          {children}
        </main>
      </div>
    </div>
  );
}
