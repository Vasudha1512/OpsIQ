import type { AnalystMode, IncidentPriority, IncidentStatus } from '../types/incident';
import type { KBDocStatus, KBDocType } from '../types/knowledge';

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatPercent(score: number): string {
  return `${Math.round(Math.max(0, Math.min(1, score)) * 100)}%`;
}

export function formatStatusLabel(status: IncidentStatus | KBDocStatus): string {
  return status.charAt(0).toUpperCase() + status.slice(1);
}

export function formatPriorityLabel(priority: IncidentPriority): string {
  return priority.charAt(0).toUpperCase() + priority.slice(1);
}

export function formatModeLabel(mode: AnalystMode): string {
  return mode === 'junior_guided' ? 'Junior Guided' : 'Senior Concise';
}

export function formatDocTypeLabel(docType: KBDocType): string {
  switch (docType) {
    case 'error_guide':
      return 'Error Guide';
    case 'sop':
      return 'SOP';
    case 'rca':
      return 'RCA';
    case 'faq':
      return 'FAQ';
    case 'reference':
      return 'Reference';
    default:
      return 'Runbook';
  }
}
