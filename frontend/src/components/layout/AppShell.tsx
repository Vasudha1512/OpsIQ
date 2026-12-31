import {
  AlertCircle,
  BookOpen,
  Home,
  LayoutDashboard,
  Menu,
  SearchCheck,
  ShieldCheck,
  X,
} from 'lucide-react';
import { useState, type ReactNode } from 'react';
import type { HealthState } from '../../hooks/useHealthStatus';
import { useAppRouter, type RouteMatch } from '../../hooks/useRouter';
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
    path: '/dashboard',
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

function getHeaderMeta(route: RouteMatch): { title: string; section: string } {
  switch (route.page) {
    case 'incidents':
      return { section: 'Service Operations', title: 'Incident Console' };
    case 'incident_detail':
      return { section: 'Incident Console', title: 'Incident Details' };
    case 'investigate':
      return { section: 'AI Copilot', title: 'AI Investigation' };
    case 'knowledge':
      return { section: 'Knowledge Center', title: 'Knowledge Base' };
    default:
      return { section: 'Operations Intelligence', title: 'Enterprise Dashboard' };
  }
}

function OpsIQLogoMark() {
  return (
    <svg
      viewBox="0 0 32 32"
      className="h-9 w-9 shrink-0"
      aria-hidden="true"
    >
      <rect width="32" height="32" rx="8" fill="#FFFFFF" fillOpacity="0.12" />
      <rect
        x="6.5"
        y="8.5"
        width="19"
        height="15"
        rx="3"
        fill="none"
        stroke="#FFFFFF"
        strokeWidth="1.9"
      />
      <circle cx="12.2" cy="16" r="2.6" fill="#0D9488" />
      <path
        d="M17.2 13.4H22M17.2 18.6H22"
        stroke="#E2E8F0"
        strokeWidth="1.9"
        strokeLinecap="round"
      />
    </svg>
  );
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
  const headerMeta = getHeaderMeta(route);

  const handleNavClick = (path: string) => {
    navigate(path);
    setMobileOpen(false);
  };

  return (
    <div className="flex min-h-screen bg-[#F5F7FA] text-[#172B4D]">
      {/* Mobile navigation backdrop */}
      {mobileOpen ? (
        <div
          className="fixed inset-0 z-30 bg-[#102845]/50 backdrop-blur-[1px] lg:hidden"
          onClick={() => setMobileOpen(false)}
          aria-hidden="true"
        />
      ) : null}

      {/* Enterprise Navy Sidebar */}
      <aside
        aria-label="Workspace sidebar"
        className={`fixed inset-y-0 left-0 z-40 flex w-64 flex-col bg-[#17365D] text-slate-100 shadow-lg transition-transform duration-200 lg:static lg:translate-x-0 lg:shadow-none ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        {/* Brand lockup */}
        <div className="flex items-center justify-between border-b border-white/10 px-5 py-4">
          <button
            type="button"
            onClick={() => handleNavClick('/')}
            title="Return to OpsIQ public homepage"
            className="flex items-center gap-3 text-left focus-visible:outline-white"
          >
            <OpsIQLogoMark />
            <div className="min-w-0">
              <p className="text-[15px] font-semibold tracking-tight text-white">OpsIQ</p>
              <p className="truncate text-[11px] font-medium text-slate-300">
                Operations Intelligence
              </p>
            </div>
          </button>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            aria-label="Close navigation menu"
            className="rounded-lg p-1.5 text-slate-300 transition-colors hover:bg-white/10 hover:text-white lg:hidden"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        {/* Navigation links */}
        <div className="flex-1 overflow-y-auto px-3 py-5">
          <p className="mb-2 px-3 text-[10px] font-semibold tracking-wider text-slate-300/75 uppercase">
            Workspace
          </p>
          <nav aria-label="Primary navigation" className="space-y-1">
            {NAV_ITEMS.map((item) => {
              const active = item.match(route);
              return (
                <button
                  key={item.path}
                  type="button"
                  onClick={() => handleNavClick(item.path)}
                  aria-current={active ? 'page' : undefined}
                  className={`relative flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left text-[13px] font-medium transition-colors focus-visible:outline-white ${
                    active
                      ? 'bg-white/14 text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.08)]'
                      : 'text-slate-200/85 hover:bg-white/8 hover:text-white'
                  }`}
                >
                  {active ? (
                    <span
                      className="absolute inset-y-2 left-0 w-1 rounded-r-full bg-[#0D9488]"
                      aria-hidden="true"
                    />
                  ) : null}
                  <span className={active ? 'text-[#5EEAD4]' : 'text-slate-300/80'}>
                    {item.icon}
                  </span>
                  <span className="truncate">{item.label}</span>
                </button>
              );
            })}
          </nav>
        </div>

        {/* Footer workspace posture */}
        <div className="border-t border-white/10 bg-[#102845]/55 px-5 py-4 text-[11px] text-slate-300">
          <button
            type="button"
            onClick={() => handleNavClick('/')}
            className="mb-3 inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-[11px] font-medium text-slate-200 transition-colors hover:bg-white/10 hover:text-white focus-visible:outline-white"
          >
            <Home className="h-3.5 w-3.5 text-[#5EEAD4]" aria-hidden="true" />
            Public Homepage
          </button>
          <div className="flex items-center gap-2 font-medium text-white">
            <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-[#5EEAD4]" aria-hidden="true" />
            <span>SAP Support Copilot</span>
          </div>
          <p className="mt-1.5 leading-relaxed text-slate-300/85">
            Local analyst workspace · Read-only guidance · Backend-protected API keys.
          </p>
        </div>
      </aside>

      {/* Main light-only frame */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-14 min-w-0 items-center justify-between gap-2 border-b border-[#E2E8F0] bg-white px-3.5 sm:h-15 sm:gap-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="shrink-0 rounded-lg p-1.5 text-[#172B4D] transition-colors hover:bg-[#F1F5F9] lg:hidden"
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </button>
            <div className="min-w-0">
              <p className="hidden text-[10px] font-medium tracking-wider text-[#64748B] uppercase sm:block">
                {headerMeta.section}
              </p>
              <span className="block truncate text-sm font-semibold text-[#172B4D]">
                {headerMeta.title}
              </span>
            </div>
          </div>

          <div
            aria-label="Live service indicators"
            className="flex shrink-0 items-center gap-1.5 text-[11px] sm:gap-2"
          >
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 font-medium ring-1 ring-inset sm:px-2.5 sm:py-1 ${
                apiOnline
                  ? 'bg-emerald-50 text-[#15803D] ring-emerald-200'
                  : 'bg-red-50 text-[#DC2626] ring-red-200'
              }`}
            >
              <span
                className={`h-1.5 w-1.5 shrink-0 rounded-full ${apiOnline ? 'bg-[#16A34A]' : 'bg-[#DC2626]'}`}
                aria-hidden="true"
              />
              <span>API {apiOnline ? 'Online' : 'Offline'}</span>
            </span>
            <span
              className={`hidden items-center gap-1.5 rounded-full px-2.5 py-1 font-medium ring-1 ring-inset sm:inline-flex ${
                mongoOk
                  ? 'bg-emerald-50 text-[#15803D] ring-emerald-200'
                  : 'bg-amber-50 text-[#B45309] ring-amber-200'
              }`}
            >
              <span
                className={`h-1.5 w-1.5 shrink-0 rounded-full ${mongoOk ? 'bg-[#16A34A]' : 'bg-[#D97706]'}`}
                aria-hidden="true"
              />
              <span>DB {mongoOk ? 'Connected' : 'Unreachable'}</span>
            </span>
            <span
              className={`hidden items-center gap-1.5 rounded-full px-2.5 py-1 font-medium ring-1 ring-inset md:inline-flex ${
                geminiOk
                  ? 'bg-emerald-50 text-[#15803D] ring-emerald-200'
                  : 'bg-amber-50 text-[#B45309] ring-amber-200'
              }`}
            >
              <span
                className={`h-1.5 w-1.5 shrink-0 rounded-full ${geminiOk ? 'bg-[#16A34A]' : 'bg-[#D97706]'}`}
                aria-hidden="true"
              />
              <span>Gemini {geminiOk ? 'Configured' : 'Not Set'}</span>
            </span>
          </div>
        </header>

        <DisclaimerBanner />

        <main
          className={`mx-auto w-full min-w-0 flex-1 ${
            route.page === 'investigate'
              ? 'max-w-[1640px] px-3 py-3 sm:px-4 sm:py-4 lg:px-5'
              : 'max-w-[1360px] px-3.5 py-5 sm:px-6 sm:py-6 lg:px-8'
          }`}
        >
          {children}
        </main>
      </div>
    </div>
  );
}
