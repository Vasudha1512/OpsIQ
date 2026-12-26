import { Check, Copy, FileText } from 'lucide-react';
import { useState } from 'react';
import type { ResolutionSummaryOutput } from '../../types/incident';

export function SummaryCard({ summary }: { summary: ResolutionSummaryOutput }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    const text = [
      `Executive Summary: ${summary.executive_summary}`,
      `Root Cause Status: ${summary.root_cause_status}`,
      summary.key_findings.length ? `\nKey Findings:\n- ${summary.key_findings.join('\n- ')}` : '',
      summary.actions_taken_or_recommended.length
        ? `\nActions Taken / Recommended:\n- ${summary.actions_taken_or_recommended.join('\n- ')}`
        : '',
      summary.next_steps.length ? `\nNext Steps:\n- ${summary.next_steps.join('\n- ')}` : '',
      summary.source_ids.length ? `\nSources: ${summary.source_ids.map((s) => `[${s}]`).join(', ')}` : '',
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
    <div className="rounded-xl border border-indigo-200 bg-indigo-50/40 p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <FileText className="h-4 w-4 text-indigo-700" aria-hidden="true" />
          <h3 className="text-sm font-semibold text-indigo-950">
            Grounded Resolution / Handoff Summary
          </h3>
        </div>
        <button
          type="button"
          onClick={() => void handleCopy()}
          className="inline-flex items-center gap-1 rounded-md border border-indigo-200 bg-white px-2.5 py-1 text-[11px] font-medium text-indigo-800 hover:bg-indigo-100"
        >
          {copied ? (
            <>
              <Check className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
              Copied
            </>
          ) : (
            <>
              <Copy className="h-3.5 w-3.5" aria-hidden="true" />
              Copy Summary
            </>
          )}
        </button>
      </div>

      <p className="mt-3 text-xs leading-relaxed text-slate-800">{summary.executive_summary}</p>
      <p className="mt-2 rounded-md bg-white px-3 py-2 text-xs text-slate-700 ring-1 ring-inset ring-indigo-100">
        <span className="font-semibold text-slate-900">Root cause status:</span>{' '}
        {summary.root_cause_status}
      </p>

      <div className="mt-3 grid gap-3 sm:grid-cols-3">
        {summary.key_findings.length > 0 ? (
          <div>
            <h4 className="text-[11px] font-semibold uppercase text-slate-600">Key Findings</h4>
            <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-slate-700">
              {summary.key_findings.map((item, i) => (
                <li key={i}>{item}</li>
              ))}
            </ul>
          </div>
        ) : null}
        {summary.actions_taken_or_recommended.length > 0 ? (
          <div>
            <h4 className="text-[11px] font-semibold uppercase text-slate-600">Actions</h4>
            <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-slate-700">
              {summary.actions_taken_or_recommended.map((item, i) => (
                <li key={i}>{item}</li>
              ))}
            </ul>
          </div>
        ) : null}
        {summary.next_steps.length > 0 ? (
          <div>
            <h4 className="text-[11px] font-semibold uppercase text-slate-600">Next Steps</h4>
            <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-slate-700">
              {summary.next_steps.map((item, i) => (
                <li key={i}>{item}</li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>

      {summary.source_ids.length > 0 ? (
        <p className="mt-3 text-[11px] text-indigo-800">
          Cited sources:{' '}
          <span className="font-mono font-semibold">
            {summary.source_ids.map((id) => `[${id}]`).join(' ')}
          </span>
        </p>
      ) : null}
    </div>
  );
}
