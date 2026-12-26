import { BookOpen, ChevronDown, ChevronUp } from 'lucide-react';
import { useState } from 'react';
import type { CitationSource } from '../../types/incident';
import { formatPercent } from '../../utils/format';
import { ModuleBadge } from '../common/Badges';

interface CitationListProps {
  citations: CitationSource[];
  highlightedSourceId?: string | null;
}

export function CitationList({ citations, highlightedSourceId }: CitationListProps) {
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  if (citations.length === 0) {
    return (
      <p className="text-xs italic text-slate-500">
        No knowledge-base sources were cited for this response.
      </p>
    );
  }

  return (
    <div className="space-y-2.5">
      {citations.map((src) => {
        const isHighlighted = highlightedSourceId === src.source_id;
        const isOpen = expanded[src.source_id] ?? isHighlighted;

        return (
          <div
            key={src.chunk_id}
            data-source-id={src.source_id}
            className={`rounded-lg border transition-colors ${
              isHighlighted
                ? 'border-[#0a6ed1] bg-sky-50/40 ring-1 ring-[#0a6ed1]/30'
                : 'border-slate-200 bg-slate-50/60'
            }`}
          >
            <button
              type="button"
              onClick={() =>
                setExpanded((prev) => ({ ...prev, [src.source_id]: !isOpen }))
              }
              className="flex w-full items-start justify-between gap-3 px-3.5 py-2.5 text-left"
              aria-expanded={isOpen}
            >
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="inline-flex items-center rounded bg-[#0f1f38] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-white">
                    {src.source_id}
                  </span>
                  <BookOpen className="h-3.5 w-3.5 shrink-0 text-slate-500" aria-hidden="true" />
                  <span className="truncate text-xs font-semibold text-slate-900">
                    {src.title}
                  </span>
                  <ModuleBadge module={src.module} />
                  {src.is_sample_material ? (
                    <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-800 ring-1 ring-inset ring-amber-200">
                      Educational Sample Material
                    </span>
                  ) : null}
                </div>
                <p className="mt-1 text-[11px] text-slate-500">
                  {src.doc_type} · chunk #{src.chunk_index}
                  {src.page_number ? ` · page ${src.page_number}` : ''}
                  {src.section_title ? ` · ${src.section_title}` : ''} · relevance{' '}
                  <span className="font-mono font-medium text-slate-700">
                    {formatPercent(src.final_score)}
                  </span>
                  {src.exact_match_boost > 0 ? (
                    <span className="ml-1 font-mono text-emerald-700">
                      (semantic {formatPercent(src.semantic_score)} + boost{' '}
                      {Math.round(src.exact_match_boost * 100)}%)
                    </span>
                  ) : null}
                </p>
              </div>
              {isOpen ? (
                <ChevronUp className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />
              ) : (
                <ChevronDown
                  className="mt-0.5 h-4 w-4 shrink-0 text-slate-400"
                  aria-hidden="true"
                />
              )}
            </button>

            {isOpen ? (
              <div className="border-t border-slate-200/80 bg-white px-3.5 py-3">
                <pre className="whitespace-pre-wrap font-sans text-xs leading-relaxed text-slate-700">
                  {src.excerpt}
                </pre>
                {src.error_codes.length > 0 || src.t_codes.length > 0 ? (
                  <div className="mt-2.5 flex flex-wrap gap-1 border-t border-slate-100 pt-2">
                    {src.error_codes.map((code) => (
                      <span
                        key={code}
                        className="rounded bg-rose-50 px-1.5 py-0.5 font-mono text-[10px] font-medium text-rose-700"
                      >
                        {code}
                      </span>
                    ))}
                    {src.t_codes.map((tc) => (
                      <span
                        key={tc}
                        className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-700"
                      >
                        {tc}
                      </span>
                    ))}
                  </div>
                ) : null}
              </div>
            ) : null}
          </div>
        );
      })}
    </div>
  );
}
