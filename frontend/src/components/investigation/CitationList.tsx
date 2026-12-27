import { BookOpen, ChevronDown, ChevronUp } from 'lucide-react';
import { useState } from 'react';
import type { CitationSource } from '../../types/incident';
import { formatPercent } from '../../utils/format';

interface CitationListProps {
  citations: CitationSource[];
  highlightedSourceId?: string | null;
  defaultExpandFirst?: boolean;
}

export function CitationList({
  citations,
  highlightedSourceId,
  defaultExpandFirst = false,
}: CitationListProps) {
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  if (citations.length === 0) {
    return (
      <p className="rounded-lg border border-dashed border-[#CBD5E1] bg-[#F8FAFC] px-3.5 py-5 text-center text-xs text-[#64748B]">
        No knowledge-base sources were cited for this response.
      </p>
    );
  }

  return (
    <div className="space-y-2.5">
      {citations.map((src, idx) => {
        const isHighlighted = highlightedSourceId === src.source_id;
        const isOpen =
          expanded[src.source_id] ?? (isHighlighted || (defaultExpandFirst && idx === 0));
        const pct = Math.round(Math.max(0, Math.min(1, src.final_score)) * 100);

        return (
          <div
            key={src.chunk_id}
            data-source-id={src.source_id}
            className={`overflow-hidden rounded-xl border transition-all ${
              isHighlighted
                ? 'border-[#0D9488] bg-teal-50/30 ring-2 ring-[#0D9488]/20'
                : 'border-[#E2E8F0] bg-white hover:border-[#CBD5E1]'
            }`}
          >
            <button
              type="button"
              onClick={() =>
                setExpanded((prev) => ({ ...prev, [src.source_id]: !isOpen }))
              }
              className="flex w-full items-start justify-between gap-2 px-2.5 py-2 text-left"
              aria-expanded={isOpen}
            >
              <div className="min-w-0 flex-1">
                <div className="flex items-start justify-between gap-1.5">
                  <div className="flex min-w-0 items-start gap-1.5">
                    <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded bg-blue-50 text-[#2563EB]">
                      <BookOpen className="h-3 w-3" aria-hidden="true" />
                    </span>
                    <div className="min-w-0">
                      <span className="block break-words text-[11px] leading-snug font-semibold text-[#172B4D]">
                        {src.title}
                      </span>
                      <span className="block text-[10px] text-[#64748B]">
                        {src.module} · Chunk #{src.chunk_index}
                        {src.page_number ? ` · p.${src.page_number}` : ''}
                        {src.is_sample_material ? ' · Sample' : ''}
                      </span>
                    </div>
                  </div>
                  <span
                    className={`shrink-0 rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold transition-colors ${
                      isHighlighted
                        ? 'bg-[#0D9488] text-white'
                        : 'bg-[#EEF2F7] text-[#17365D]'
                    }`}
                  >
                    {src.source_id}
                  </span>
                </div>

                {src.is_sample_material ? (
                  <span className="mt-1 inline-block rounded bg-amber-50 px-1.5 py-0.5 text-[9px] font-medium text-[#B45309] ring-1 ring-inset ring-amber-200">
                    Educational Sample Material
                  </span>
                ) : null}

                <div className="mt-1.5 flex items-center gap-2">
                  <div className="h-1 flex-1 overflow-hidden rounded-full bg-[#E2E8F0]">
                    <div
                      className="h-full rounded-full bg-[#0D9488] transition-all"
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                  <span className="tabular-nums shrink-0 font-mono text-[10px] font-semibold text-[#172B4D]">
                    {formatPercent(src.final_score)}
                  </span>
                </div>
                {src.exact_match_boost > 0 ? (
                  <p className="mt-0.5 tabular-nums font-mono text-[9px] text-[#0F766E]">
                    Semantic {formatPercent(src.semantic_score)} + {Math.round(src.exact_match_boost * 100)}% boost
                  </p>
                ) : null}
              </div>

              {isOpen ? (
                <ChevronUp className="mt-1 h-3.5 w-3.5 shrink-0 text-[#64748B]" aria-hidden="true" />
              ) : (
                <ChevronDown
                  className="mt-1 h-3.5 w-3.5 shrink-0 text-[#64748B]"
                  aria-hidden="true"
                />
              )}
            </button>

            {isOpen ? (
              <div className="border-t border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-3">
                {src.section_title ? (
                  <p className="mb-1.5 text-[10px] font-semibold tracking-wide text-[#0D9488] uppercase">
                    {src.section_title}
                  </p>
                ) : null}
                <pre className="whitespace-pre-wrap break-words font-sans text-xs leading-relaxed text-[#334155]">
                  {src.excerpt}
                </pre>
                {src.error_codes.length > 0 || src.t_codes.length > 0 ? (
                  <div className="mt-2.5 flex flex-wrap gap-1 border-t border-[#E2E8F0] pt-2">
                    {src.error_codes.map((code) => (
                      <span
                        key={code}
                        className="rounded bg-red-50 px-1.5 py-0.5 font-mono text-[10px] font-medium text-[#B91C1C]"
                      >
                        {code}
                      </span>
                    ))}
                    {src.t_codes.map((tc) => (
                      <span
                        key={tc}
                        className="rounded bg-white px-1.5 py-0.5 font-mono text-[10px] text-[#17365D] ring-1 ring-inset ring-[#CBD5E1]"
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
