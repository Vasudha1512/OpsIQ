import { MessageSquare, SearchCheck, Trash2 } from 'lucide-react';
import type { IncidentResponse } from '../../types/incident';
import { formatDateTime } from '../../utils/format';
import { IncidentStatusBadge, ModuleBadge, PriorityBadge } from '../common/Badges';

interface IncidentTableProps {
  incidents: IncidentResponse[];
  onOpenDetail: (incidentId: string) => void;
  onInvestigate: (incidentId: string) => void;
  onDelete: (incident: IncidentResponse) => void;
}

export function IncidentTable({
  incidents,
  onOpenDetail,
  onInvestigate,
  onDelete,
}: IncidentTableProps) {
  return (
    <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
      <div className="overflow-x-auto">
        <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
          <thead className="bg-slate-50 text-[11px] font-semibold tracking-wide text-slate-500 uppercase">
            <tr>
              <th className="px-4 py-3">Incident</th>
              <th className="px-4 py-3">Module</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Priority</th>
              <th className="px-4 py-3">SAP Codes</th>
              <th className="px-4 py-3">Turns</th>
              <th className="px-4 py-3">Updated</th>
              <th className="px-4 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {incidents.map((inc) => (
              <tr key={inc.id} className="transition-colors hover:bg-slate-50/70">
                <td className="max-w-xs px-4 py-3">
                  <button
                    type="button"
                    onClick={() => onOpenDetail(inc.id)}
                    className="block truncate text-left text-xs font-semibold text-[#0a6ed1] hover:underline"
                    title={inc.title}
                  >
                    {inc.title}
                  </button>
                  <p className="mt-0.5 truncate text-[11px] text-slate-500" title={inc.description}>
                    {inc.description}
                  </p>
                </td>
                <td className="whitespace-nowrap px-4 py-3">
                  <ModuleBadge module={inc.module} />
                </td>
                <td className="whitespace-nowrap px-4 py-3">
                  <IncidentStatusBadge status={inc.status} />
                </td>
                <td className="whitespace-nowrap px-4 py-3">
                  <PriorityBadge priority={inc.priority} />
                </td>
                <td className="px-4 py-3">
                  <div className="flex max-w-[180px] flex-wrap gap-1">
                    {inc.error_codes.slice(0, 3).map((code) => (
                      <span
                        key={code}
                        className="rounded bg-rose-50 px-1.5 py-0.5 font-mono text-[10px] font-medium text-rose-700"
                      >
                        {code}
                      </span>
                    ))}
                    {inc.t_codes.slice(0, 2).map((tc) => (
                      <span
                        key={tc}
                        className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-700"
                      >
                        {tc}
                      </span>
                    ))}
                    {inc.error_codes.length === 0 && inc.t_codes.length === 0 ? (
                      <span className="text-slate-400">—</span>
                    ) : null}
                  </div>
                </td>
                <td className="whitespace-nowrap px-4 py-3 text-slate-600">
                  <span className="inline-flex items-center gap-1">
                    <MessageSquare className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                    {inc.message_count}
                  </span>
                </td>
                <td className="whitespace-nowrap px-4 py-3 text-[11px] text-slate-500">
                  {formatDateTime(inc.updated_at)}
                </td>
                <td className="whitespace-nowrap px-4 py-3 text-right">
                  <div className="inline-flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => onInvestigate(inc.id)}
                      className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-[#0a6ed1] hover:border-[#0a6ed1]/40 hover:bg-sky-50"
                    >
                      <SearchCheck className="h-3.5 w-3.5" aria-hidden="true" />
                      Investigate
                    </button>
                    <button
                      type="button"
                      onClick={() => onDelete(inc)}
                      aria-label={`Delete incident ${inc.title}`}
                      className="rounded-md border border-transparent p-1.5 text-slate-400 hover:border-rose-200 hover:bg-rose-50 hover:text-rose-600"
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
