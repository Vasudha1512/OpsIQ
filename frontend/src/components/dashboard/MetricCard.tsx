import type { ReactNode } from 'react';

interface MetricCardProps {
  label: string;
  value: string | number;
  helper?: string;
  icon: ReactNode;
  accent?: 'blue' | 'emerald' | 'amber' | 'slate';
}

const ACCENT_STYLES: Record<NonNullable<MetricCardProps['accent']>, string> = {
  blue: 'bg-sky-50 text-[#0a6ed1]',
  emerald: 'bg-emerald-50 text-emerald-700',
  amber: 'bg-amber-50 text-amber-700',
  slate: 'bg-slate-100 text-slate-700',
};

export function MetricCard({ label, value, helper, icon, accent = 'slate' }: MetricCardProps) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-medium text-slate-500">{label}</p>
          <p className="mt-2 text-2xl font-semibold tracking-tight text-slate-900">{value}</p>
          {helper ? <p className="mt-1 text-[11px] text-slate-500">{helper}</p> : null}
        </div>
        <div
          className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${ACCENT_STYLES[accent]}`}
        >
          {icon}
        </div>
      </div>
    </div>
  );
}
