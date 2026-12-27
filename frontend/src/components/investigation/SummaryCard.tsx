import { Check, ChevronDown, ChevronUp, Copy, FileText } from 'lucide-react';
import { useState } from 'react';
import type { ResolutionSummaryOutput } from '../../types/incident';

export function SummaryCard({
  summary,
  defaultExpanded = false,
}: {
  summary: ResolutionSummaryOutput;
  defaultExpanded?: boolean;
}) {
  const [copied, setCopied] = useState(false);
  const [expanded, setExpanded] = useState(defaultExpanded);

  const handleCopy = async () => {
    const text = [
      `Executive Summary: ${summary.executive_summary}`,
      `Root Cause Status: ${summary.root_cause_status}`,
      summary.key_findings.length ? `\nKey Findings:\n- ${summary.key_findings.join('\n- ')}` : '',
      summary.actions_taken_or_recommended.length
        ? `\nActions Taken / Recommended:\n- ${summary.actions_taken_or_recommended.join('\n- ')}`
        : '',
      summary.next_steps.length ? `\nNext Steps:\n- ${summary.next_steps.join('\n- ')}` : '',
      summary.source_ids.length
        ? `\nSources: ${summary.source_ids.map((s) => `[${s}]`).join(', ')}`
        : '',
    ]
      .filter(Boolean)
      .join('\n');
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      // Clipboard may be blocked.
    }
  };

  return (
    <div className="ops-card border-l-[3px] border-l-[#2563EB] bg-blue-50/25 px-3.5 py-2.5 sm:px-4 sm:py-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          aria-expanded={expanded}
          className="flex min-w-0 flex-1 items-center gap-2 text-left"
        >
          <FileText className="h-4 w-4 shrink-0 text-[#2563EB]" aria-hidden="true" />
          <h3 className="truncate text-xs font-semibold text-[#17365D] sm:text-[13px]">
            Grounded Resolution / Handoff Summary
          </h3>
          {summary.source_ids.length > 0 ? (
            <span className="hidden rounded bg-white px-1.5 py-0.5 font-mono text-[10px] font-medium text-[#17365D] ring-1 ring-inset ring-[#E2E8F0] sm:inline">
              {summary.source_ids.map((id) => `[${id}]`).join(' ')}
            </span>
          ) : null}
          <span className="ml-auto inline-flex shrink-0 items-center gap-1 text-[11px] font-medium text-[#2563EB]">
            {expanded ? 'Collapse' : 'Expand'}
            {expanded ? (
              <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
            )}
          </span>
        </button>

        <button
          type="button"
          onClick={() => void handleCopy()}
          className="ops-btn-secondary shrink-0 px-2 py-1 text-[11px]"
        >
          {copied ? (
            <>
              <Check className="h-3 w-3 text-[#16A34A]" aria-hidden="true" />
              Copied
            </>
          ) : (
            <>
              <Copy className="h-3 w-3" aria-hidden="true" />
              Copy Summary
            </>
          )}
        </button>
      </div>

      <p
        className={`mt-1.5 text-xs leading-relaxed text-[#172B4D] ${
          expanded ? '' : 'line-clamp-2'
        }`}
      >
        {summary.executive_summary}
      </p>

      {expanded ? (
        <div className="mt-2.5 space-y-2.5 border-t border-[#DBEAFE] pt-2.5">
          <p className="rounded-lg border border-[#E2E8F0] bg-white px-3 py-2 text-xs text-[#334155]">
            <span className="font-semibold text-[#172B4D]">Root cause status:</span>{' '}
            {summary.root_cause_status}
          </p>

          <div className="grid gap-3 sm:grid-cols-3">
            {summary.key_findings.length > 0 ? (
              <div>
                <h4 className="text-[10px] font-semibold tracking-wider text-[#64748B] uppercase">
                  Key Findings
                </h4>
                <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-[#334155]">
                  {summary.key_findings.map((item, i) => (
                    <li key={i}>{item}</li>
                  ))}
                </ul>
              </div>
            ) : null}
            {summary.actions_taken_or_recommended.length > 0 ? (
              <div>
                <h4 className="text-[10px] font-semibold tracking-wider text-[#64748B] uppercase">
                  Actions
                </h4>
                <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-[#334155]">
                  {summary.actions_taken_or_recommended.map((item, i) => (
                    <li key={i}>{item}</li>
                  ))}
                </ul>
              </div>
            ) : null}
            {summary.next_steps.length > 0 ? (
              <div>
                <h4 className="text-[10px] font-semibold tracking-wider text-[#64748B] uppercase">
                  Next Steps
                </h4>
                <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-[#334155]">
                  {summary.next_steps.map((item, i) => (
                    <li key={i}>{item}</li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>

          {summary.source_ids.length > 0 ? (
            <p className="text-[11px] text-[#475569] sm:hidden">
              Cited sources:{' '}
              <span className="font-mono font-semibold text-[#17365D]">
                {summary.source_ids.map((id) => `[${id}]`).join(' ')}
              </span>
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
