import type { ReactNode } from 'react';

interface MetricCardProps {
  label: string;
  value: ReactNode;
  helper?: string;
  icon: ReactNode;
  accent?: 'navy' | 'blue' | 'teal' | 'emerald' | 'amber' | 'slate';
  layout?: 'default' | 'command';
}

const ACCENT_STYLES: Record<
  NonNullable<MetricCardProps['accent']>,
  { icon: string; bar: string; tint: string }
> = {
  navy: {
    icon: 'bg-[#17365D]/10 text-[#17365D]',
    bar: 'bg-[#17365D]',
    tint: 'from-[#17365D]/[0.05] via-white to-white',
  },
  blue: {
    icon: 'bg-blue-100/80 text-[#2563EB]',
    bar: 'bg-[#2563EB]',
    tint: 'from-blue-50/70 via-white to-white',
  },
  teal: {
    icon: 'bg-teal-100/75 text-[#0D9488]',
    bar: 'bg-[#0D9488]',
    tint: 'from-teal-50/70 via-white to-white',
  },
  emerald: {
    icon: 'bg-emerald-100/80 text-[#16A34A]',
    bar: 'bg-[#16A34A]',
    tint: 'from-emerald-50/70 via-white to-white',
  },
  amber: {
    icon: 'bg-amber-100/80 text-[#D97706]',
    bar: 'bg-[#D97706]',
    tint: 'from-amber-50/70 via-white to-white',
  },
  slate: {
    icon: 'bg-slate-200/75 text-[#475569]',
    bar: 'bg-slate-400',
    tint: 'from-slate-100/70 via-white to-white',
  },
};

export function MetricCard({
  label,
  value,
  helper,
  icon,
  accent = 'slate',
  layout = 'default',
}: MetricCardProps) {
  const style = ACCENT_STYLES[accent];
  const isScalar = typeof value === 'string' || typeof value === 'number';

  if (layout === 'command') {
    return (
      <div
        className={`ops-card relative overflow-hidden bg-gradient-to-br ${style.tint} p-3 transition-all hover:border-[#CBD5E1] hover:shadow-[0_4px_14px_rgba(23,43,77,0.07)] sm:p-3.5`}
      >
        <div className="flex items-center gap-2.5 sm:gap-3">
          <div
            className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full sm:h-9 sm:w-9 ${style.icon}`}
          >
            {icon}
          </div>
          <div className="min-w-0">
            {isScalar ? (
              <p className="tabular-nums text-[22px] leading-none font-bold tracking-tight text-[#172B4D]">
                {value}
              </p>
            ) : (
              <div className="text-[#172B4D]">{value}</div>
            )}
            <p className="mt-1 text-[10.5px] leading-tight font-medium text-[#64748B] sm:text-[11px]">
              {label}
            </p>
          </div>
        </div>
        {helper ? (
          <p className="mt-2 truncate border-t border-[#E2E8F0]/70 pt-1.5 text-[10px] text-[#64748B]" title={helper}>
            {helper}
          </p>
        ) : null}
      </div>
    );
  }

  return (
    <div className="ops-card relative overflow-hidden p-4 transition-shadow hover:shadow-[0_4px_12px_rgba(23,43,77,0.06)]">
      <div className={`absolute inset-x-0 top-0 h-[3px] ${style.bar}`} aria-hidden="true" />
      <div className="flex items-start justify-between gap-2 pt-0.5">
        <div className="min-w-0">
          <p className="truncate text-[11px] font-medium text-[#64748B]">{label}</p>
          {isScalar ? (
            <p className="tabular-nums mt-1.5 text-2xl font-semibold tracking-tight text-[#172B4D]">
              {value}
            </p>
          ) : (
            <div className="mt-2.5 text-[#172B4D]">{value}</div>
          )}
          {helper ? (
            <p className="mt-1 truncate text-[11px] text-[#64748B]" title={helper}>
              {helper}
            </p>
          ) : null}
        </div>
        <div
          className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${style.icon}`}
        >
          {icon}
        </div>
      </div>
    </div>
  );
}
