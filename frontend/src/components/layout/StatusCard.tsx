import type { ReactNode } from 'react';

export type StatusTone = 'ok' | 'warning' | 'error' | 'pending';

interface StatusCardProps {
  title: string;
  badgeText: string;
  tone: StatusTone;
  description: string;
  icon: ReactNode;
  meta?: string;
}

const TONE_STYLES: Record<StatusTone, { badge: string; dot: string }> = {
  ok: {
    badge: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
    dot: 'bg-emerald-500',
  },
  warning: {
    badge: 'bg-amber-50 text-amber-800 ring-amber-200',
    dot: 'bg-amber-500',
  },
  error: {
    badge: 'bg-rose-50 text-rose-700 ring-rose-200',
    dot: 'bg-rose-500',
  },
  pending: {
    badge: 'bg-slate-100 text-slate-600 ring-slate-200',
    dot: 'bg-slate-400',
  },
};

export function StatusCard({ title, badgeText, tone, description, icon, meta }: StatusCardProps) {
  const styles = TONE_STYLES[tone];

  return (
    <article className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-5 shadow-xs transition-colors hover:border-slate-300">
      <div>
        <div className="flex items-start justify-between gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-slate-100 text-slate-700">
            {icon}
          </div>
          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ring-1 ring-inset ${styles.badge}`}
          >
            <span className={`h-1.5 w-1.5 rounded-full ${styles.dot}`} aria-hidden="true" />
            {badgeText}
          </span>
        </div>
        <h2 className="mt-4 text-sm font-semibold text-slate-900">{title}</h2>
        <p className="mt-1 text-xs leading-relaxed text-slate-600">{description}</p>
      </div>
      {meta ? (
        <p className="mt-4 truncate border-t border-slate-100 pt-3 font-mono text-[11px] text-slate-500" title={meta}>
          {meta}
        </p>
      ) : null}
    </article>
  );
}
