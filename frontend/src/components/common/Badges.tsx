import type { EvidenceStatus, IncidentPriority, IncidentStatus } from '../../types/incident';
import type { KBDocStatus } from '../../types/knowledge';
import { formatPriorityLabel, formatStatusLabel } from '../../utils/format';

const INCIDENT_STATUS_STYLES: Record<IncidentStatus, { cls: string; dot: string }> = {
  open: { cls: 'bg-blue-50 text-[#1D4ED8] ring-blue-200', dot: 'bg-[#2563EB]' },
  investigating: { cls: 'bg-teal-50 text-[#0F766E] ring-teal-200', dot: 'bg-[#0D9488]' },
  resolved: { cls: 'bg-emerald-50 text-[#15803D] ring-emerald-200', dot: 'bg-[#16A34A]' },
  escalated: { cls: 'bg-amber-50 text-[#B45309] ring-amber-200', dot: 'bg-[#D97706]' },
  closed: { cls: 'bg-slate-100 text-[#475569] ring-[#CBD5E1]', dot: 'bg-slate-400' },
};

const KB_STATUS_STYLES: Record<KBDocStatus, { cls: string; dot: string }> = {
  indexed: { cls: 'bg-emerald-50 text-[#15803D] ring-emerald-200', dot: 'bg-[#16A34A]' },
  pending: { cls: 'bg-amber-50 text-[#B45309] ring-amber-200', dot: 'bg-[#D97706]' },
  failed: { cls: 'bg-red-50 text-[#B91C1C] ring-red-200', dot: 'bg-[#DC2626]' },
};

const PRIORITY_STYLES: Record<IncidentPriority, string> = {
  low: 'bg-slate-100 text-[#475569] ring-[#CBD5E1]',
  medium: 'bg-blue-50 text-[#1D4ED8] ring-blue-200',
  high: 'bg-amber-50 text-[#B45309] ring-amber-200',
  critical: 'bg-red-50 text-[#B91C1C] ring-red-200',
};

const EVIDENCE_STYLES: Record<EvidenceStatus, { cls: string; dot: string; label: string }> = {
  sufficient: {
    cls: 'bg-emerald-50 text-[#15803D] ring-emerald-200',
    dot: 'bg-[#16A34A]',
    label: 'Sufficient Evidence',
  },
  limited: {
    cls: 'bg-amber-50 text-[#B45309] ring-amber-200',
    dot: 'bg-[#D97706]',
    label: 'Limited Evidence',
  },
  insufficient: {
    cls: 'bg-red-50 text-[#B91C1C] ring-red-200',
    dot: 'bg-[#DC2626]',
    label: 'Insufficient Evidence',
  },
};

export function IncidentStatusBadge({ status }: { status: IncidentStatus }) {
  const cfg = INCIDENT_STATUS_STYLES[status];
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-medium ring-1 ring-inset ${cfg.cls}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${cfg.dot}`} aria-hidden="true" />
      {formatStatusLabel(status)}
    </span>
  );
}

export function KBStatusBadge({ status }: { status: KBDocStatus }) {
  const cfg = KB_STATUS_STYLES[status];
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-medium ring-1 ring-inset ${cfg.cls}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${cfg.dot}`} aria-hidden="true" />
      {formatStatusLabel(status)}
    </span>
  );
}

export function PriorityBadge({ priority }: { priority: IncidentPriority }) {
  return (
    <span
      className={`inline-flex items-center rounded-md px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset ${PRIORITY_STYLES[priority]}`}
    >
      {formatPriorityLabel(priority)}
    </span>
  );
}

export function ModuleBadge({ module }: { module: string }) {
  return (
    <span className="inline-flex items-center rounded-md bg-[#F1F5F9] px-2 py-0.5 font-mono text-[11px] font-semibold text-[#17365D] ring-1 ring-inset ring-[#CBD5E1]">
      {module}
    </span>
  );
}

export function EvidenceBadge({ status }: { status: EvidenceStatus }) {
  const cfg = EVIDENCE_STYLES[status];
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ring-1 ring-inset ${cfg.cls}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${cfg.dot}`} aria-hidden="true" />
      {cfg.label}
    </span>
  );
}
