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
    <div className="ops-card overflow-hidden">
      <div className="overflow-x-auto">
        <table className="min-w-full divide-y divide-[#E2E8F0] text-left text-xs">
          <thead className="bg-[#F8FAFC] text-[11px] font-semibold tracking-wide text-[#64748B] uppercase">
            <tr>
              <th className="px-4 py-3.5">Incident</th>
              <th className="px-4 py-3.5">Module</th>
              <th className="px-4 py-3.5">Status</th>
              <th className="px-4 py-3.5">Priority</th>
              <th className="px-4 py-3.5">SAP Codes</th>
              <th className="px-4 py-3.5">Turns</th>
              <th className="px-4 py-3.5">Updated</th>
              <th className="px-4 py-3.5 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#F1F5F9]">
            {incidents.map((inc) => (
              <tr key={inc.id} className="transition-colors hover:bg-[#F8FAFC]">
                <td className="max-w-xs px-4 py-3.5">
                  <button
                    type="button"
                    onClick={() => onOpenDetail(inc.id)}
                    className="block max-w-full truncate text-left text-xs font-semibold text-[#17365D] hover:text-[#2563EB] hover:underline"
                    title={inc.title}
                  >
                    {inc.title}
                  </button>
                  <p className="mt-0.5 truncate text-[11px] text-[#64748B]" title={inc.description}>
                    {inc.description}
                  </p>
                </td>
                <td className="whitespace-nowrap px-4 py-3.5">
                  <ModuleBadge module={inc.module} />
                </td>
                <td className="whitespace-nowrap px-4 py-3.5">
                  <IncidentStatusBadge status={inc.status} />
                </td>
                <td className="whitespace-nowrap px-4 py-3.5">
                  <PriorityBadge priority={inc.priority} />
                </td>
                <td className="px-4 py-3.5">
                  <div className="flex max-w-[180px] flex-wrap gap-1">
                    {inc.error_codes.slice(0, 3).map((code) => (
                      <span
                        key={code}
                        className="rounded bg-red-50 px-1.5 py-0.5 font-mono text-[10px] font-medium text-[#B91C1C] ring-1 ring-inset ring-red-100"
                      >
                        {code}
                      </span>
                    ))}
                    {inc.t_codes.slice(0, 2).map((tc) => (
                      <span
                        key={tc}
                        className="rounded bg-[#F1F5F9] px-1.5 py-0.5 font-mono text-[10px] text-[#17365D] ring-1 ring-inset ring-[#E2E8F0]"
                      >
                        {tc}
                      </span>
                    ))}
                    {inc.error_codes.length === 0 && inc.t_codes.length === 0 ? (
                      <span className="text-slate-400">—</span>
                    ) : null}
                  </div>
                </td>
                <td className="tabular-nums whitespace-nowrap px-4 py-3.5 text-[#64748B]">
                  <span className="inline-flex items-center gap-1">
                    <MessageSquare className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                    {inc.message_count}
                  </span>
                </td>
                <td className="whitespace-nowrap px-4 py-3.5 text-[11px] text-[#64748B]">
                  {formatDateTime(inc.updated_at)}
                </td>
                <td className="whitespace-nowrap px-4 py-3.5 text-right">
                  <div className="inline-flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => onInvestigate(inc.id)}
                      className="inline-flex items-center gap-1 rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1 text-[11px] font-medium text-[#2563EB] transition-colors hover:border-[#2563EB]/40 hover:bg-blue-50"
                    >
                      <SearchCheck className="h-3.5 w-3.5" aria-hidden="true" />
                      Investigate
                    </button>
                    <button
                      type="button"
                      onClick={() => onDelete(inc)}
                      aria-label={`Delete incident ${inc.title}`}
                      className="rounded-md border border-transparent p-1.5 text-slate-400 transition-colors hover:border-red-200 hover:bg-red-50 hover:text-[#DC2626]"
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
