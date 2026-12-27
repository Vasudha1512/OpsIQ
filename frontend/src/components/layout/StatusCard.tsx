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

const TONE_STYLES: Record<StatusTone, { badge: string; dot: string; iconBg: string }> = {
  ok: {
    badge: 'bg-emerald-50 text-[#15803D] ring-emerald-200',
    dot: 'bg-[#16A34A]',
    iconBg: 'bg-emerald-50 text-[#16A34A]',
  },
  warning: {
    badge: 'bg-amber-50 text-amber-800 ring-amber-200',
    dot: 'bg-[#D97706]',
    iconBg: 'bg-amber-50 text-[#D97706]',
  },
  error: {
    badge: 'bg-red-50 text-[#DC2626] ring-red-200',
    dot: 'bg-[#DC2626]',
    iconBg: 'bg-red-50 text-[#DC2626]',
  },
  pending: {
    badge: 'bg-slate-100 text-[#64748B] ring-[#E2E8F0]',
    dot: 'bg-slate-400',
    iconBg: 'bg-slate-100 text-[#64748B]',
  },
};

export function StatusCard({ title, badgeText, tone, description, icon, meta }: StatusCardProps) {
  const styles = TONE_STYLES[tone];

  return (
    <article className="ops-card flex flex-col justify-between p-4 transition-shadow hover:shadow-[0_4px_12px_rgba(23,43,77,0.06)]">
      <div>
        <div className="flex items-start justify-between gap-2">
          <div className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${styles.iconBg}`}>
            {icon}
          </div>
          <span
            className={`inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-medium ring-1 ring-inset ${styles.badge}`}
          >
            <span className={`h-1.5 w-1.5 rounded-full ${styles.dot}`} aria-hidden="true" />
            {badgeText}
          </span>
        </div>
        <h3 className="mt-3.5 text-sm font-semibold text-[#172B4D]">{title}</h3>
        <p className="mt-1 text-xs leading-relaxed text-[#64748B]">{description}</p>
      </div>
      {meta ? (
        <p
          className="mt-3.5 truncate border-t border-[#E2E8F0] pt-2.5 font-mono text-[11px] text-[#64748B]"
          title={meta}
        >
          {meta}
        </p>
      ) : null}
    </article>
  );
}
