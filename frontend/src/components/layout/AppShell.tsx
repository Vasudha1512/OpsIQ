import { Activity, BookOpen, Bug, History, SearchCheck, Terminal } from 'lucide-react';
import type { ReactNode } from 'react';
import { DisclaimerBanner } from './DisclaimerBanner';

interface NavItem {
  label: string;
  icon: ReactNode;
  phase?: string;
  active?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { label: 'System Status', icon: <Activity className="h-4 w-4" />, active: true },
  { label: 'Investigate', icon: <SearchCheck className="h-4 w-4" />, phase: 'Phase 3/5' },
  { label: 'Error Decoder', icon: <Bug className="h-4 w-4" />, phase: 'Phase 3/5' },
  { label: 'Knowledge Base', icon: <BookOpen className="h-4 w-4" />, phase: 'Phase 2/5' },
  { label: 'Incident History', icon: <History className="h-4 w-4" />, phase: 'Phase 3/5' },
];

interface AppShellProps {
  children: ReactNode;
}

export function AppShell({ children }: AppShellProps) {
  return (
    <div className="flex min-h-screen flex-col bg-slate-50 lg:flex-row">
      <aside className="w-full shrink-0 border-b border-slate-800 bg-slate-950 text-slate-200 lg:w-64 lg:border-r lg:border-b-0">
        <div className="flex items-center gap-3 px-5 py-4 lg:py-5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-500/20 text-indigo-300 ring-1 ring-indigo-400/30">
            <Terminal className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <p className="text-sm font-semibold tracking-tight text-white">OpsIQ</p>
            <p className="text-[11px] text-slate-400">SAP Support Copilot</p>
          </div>
        </div>

        <nav aria-label="Primary navigation" className="flex gap-1 overflow-x-auto px-3 pb-3 lg:flex-col lg:pb-6">
          {NAV_ITEMS.map((item) => (
            <div
              key={item.label}
              aria-current={item.active ? 'page' : undefined}
              className={`flex shrink-0 items-center justify-between gap-2 rounded-lg px-3 py-2 text-xs font-medium transition-colors ${
                item.active
                  ? 'bg-indigo-600/20 text-indigo-200 ring-1 ring-indigo-500/30'
                  : 'text-slate-400'
              }`}
            >
              <span className="flex items-center gap-2.5">
                {item.icon}
                {item.label}
              </span>
              {item.phase ? (
                <span className="hidden rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-normal text-slate-400 lg:inline">
                  {item.phase}
                </span>
              ) : null}
            </div>
          ))}
        </nav>

        <div className="hidden border-t border-slate-800 px-5 py-4 text-[11px] text-slate-400 lg:block">
          <p className="font-medium text-slate-300">Local Analyst Workspace</p>
          <p className="mt-1">No authentication (v1) · Backend-only API keys</p>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <DisclaimerBanner />
        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6 lg:px-8">{children}</main>
      </div>
    </div>
  );
}
