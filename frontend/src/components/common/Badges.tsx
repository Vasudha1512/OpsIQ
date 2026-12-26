import type { EvidenceStatus, IncidentPriority, IncidentStatus } from '../../types/incident';
import type { KBDocStatus } from '../../types/knowledge';
import { formatPriorityLabel, formatStatusLabel } from '../../utils/format';

const INCIDENT_STATUS_STYLES: Record<IncidentStatus, string> = {
  open: 'bg-sky-50 text-sky-800 ring-sky-200',
  investigating: 'bg-indigo-50 text-indigo-800 ring-indigo-200',
  resolved: 'bg-emerald-50 text-emerald-800 ring-emerald-200',
  escalated: 'bg-amber-50 text-amber-800 ring-amber-200',
  closed: 'bg-slate-100 text-slate-600 ring-slate-200',
};

const KB_STATUS_STYLES: Record<KBDocStatus, string> = {
  indexed: 'bg-emerald-50 text-emerald-800 ring-emerald-200',
  pending: 'bg-amber-50 text-amber-800 ring-amber-200',
  failed: 'bg-rose-50 text-rose-800 ring-rose-200',
};

const PRIORITY_STYLES: Record<IncidentPriority, string> = {
  low: 'bg-slate-100 text-slate-700 ring-slate-200',
  medium: 'bg-sky-50 text-sky-800 ring-sky-200',
  high: 'bg-amber-50 text-amber-800 ring-amber-200',
  critical: 'bg-rose-50 text-rose-800 ring-rose-200',
};

const EVIDENCE_STYLES: Record<EvidenceStatus, { cls: string; label: string }> = {
  sufficient: {
    cls: 'bg-emerald-50 text-emerald-800 ring-emerald-200',
    label: 'Sufficient Evidence',
  },
  limited: {
    cls: 'bg-amber-50 text-amber-800 ring-amber-200',
    label: 'Limited Evidence',
  },
  insufficient: {
    cls: 'bg-rose-50 text-rose-800 ring-rose-200',
    label: 'Insufficient Evidence',
  },
};

export function IncidentStatusBadge({ status }: { status: IncidentStatus }) {
  return (
    <span
      className={`inline-flex items-center rounded-md px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset ${INCIDENT_STATUS_STYLES[status]}`}
    >
      {formatStatusLabel(status)}
    </span>
  );
}

export function KBStatusBadge({ status }: { status: KBDocStatus }) {
  return (
    <span
      className={`inline-flex items-center rounded-md px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset ${KB_STATUS_STYLES[status]}`}
    >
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
    <span className="inline-flex items-center rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-semibold text-slate-700 ring-1 ring-inset ring-slate-200">
      {module}
    </span>
  );
}

export function EvidenceBadge({ status }: { status: EvidenceStatus }) {
  const cfg = EVIDENCE_STYLES[status];
  return (
    <span
      className={`inline-flex items-center rounded-md px-2.5 py-0.5 text-[11px] font-semibold ring-1 ring-inset ${cfg.cls}`}
    >
      {cfg.label}
    </span>
  );
}
