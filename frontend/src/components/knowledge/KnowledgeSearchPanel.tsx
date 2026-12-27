import { AlertTriangle, Loader2, Search } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { searchKnowledge } from '../../api/knowledge';
import { SAP_MODULES, type SAPModule } from '../../types/common';
import type { KBSearchResponse } from '../../types/knowledge';
import { formatPercent } from '../../utils/format';
import { ModuleBadge } from '../common/Badges';
import { ErrorBanner } from '../common/FeedbackStates';

export function KnowledgeSearchPanel() {
  const [query, setQuery] = useState('');
  const [module, setModule] = useState<SAPModule | ''>('');
  const [topK, setTopK] = useState(5);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<KBSearchResponse | null>(null);

  const handleSearch = async (event: FormEvent) => {
    event.preventDefault();
    const trimmed = query.trim();
    if (trimmed.length < 2) {
      setError('Enter at least 2 characters to search the knowledge base.');
      return;
    }
    if (loading) return;

    setLoading(true);
    setError(null);
    try {
      const res = await searchKnowledge({
        query: trimmed,
        module: module || null,
        top_k: topK,
        include_below_threshold: false,
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Knowledge search failed.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-4">
      <form onSubmit={(e) => void handleSearch(e)} className="ops-card p-4 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="text-[13px] font-semibold text-[#172B4D]">
              Direct Semantic &amp; SAP Code Search (No LLM)
            </p>
            <p className="mt-0.5 text-[11px] text-[#64748B]">
              Queries ChromaDB using ONNX all-MiniLM-L6-v2 embeddings with exact-match boosting for
              error codes and T-codes.
            </p>
          </div>
          <span className="rounded-full bg-teal-50 px-2.5 py-0.5 text-[10px] font-semibold text-[#0D9488] ring-1 ring-inset ring-teal-200/80">
            SAP-Aware Retrieval
          </span>
        </div>

        <div className="mt-3.5 flex flex-col gap-2.5 sm:flex-row">
          <div className="relative flex-1">
            <Search
              className="pointer-events-none absolute top-2.5 left-3 h-3.5 w-3.5 text-[#64748B]"
              aria-hidden="true"
            />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g., MIGO deficit stock error M7 021 or VFX3 billing"
              aria-label="Knowledge base search query"
              className="ops-input py-2 pr-3 pl-8 text-xs"
            />
          </div>
          <select
            aria-label="Search module filter"
            value={module}
            onChange={(e) => setModule(e.target.value as SAPModule | '')}
            className="ops-input px-2.5 py-2 text-xs sm:w-36"
          >
            <option value="">All modules</option>
            {SAP_MODULES.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
          <select
            aria-label="Search result count"
            value={topK}
            onChange={(e) => setTopK(Number(e.target.value))}
            className="ops-input px-2.5 py-2 text-xs sm:w-28"
          >
            {[3, 5, 8, 10].map((k) => (
              <option key={k} value={k}>
                Top {k}
              </option>
            ))}
          </select>
          <button
            type="submit"
            disabled={loading}
            className="ops-btn-primary shrink-0 px-4 py-2 text-xs"
          >
            {loading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Search className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            Search
          </button>
        </div>
      </form>

      {error ? <ErrorBanner title="Search failed" message={error} /> : null}

      {result ? (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2 text-xs text-[#64748B]">
            <span>
              <span className="tabular-nums font-semibold text-[#172B4D]">{result.total_hits}</span>{' '}
              relevant chunk(s) above threshold{' '}
              <span className="tabular-nums font-mono font-medium text-[#172B4D]">
                {formatPercent(result.min_relevance_score)}
              </span>
            </span>
            <div className="flex flex-wrap gap-1.5">
              {result.parsed_query.error_codes.map((c) => (
                <span
                  key={c}
                  className="rounded bg-red-50 px-1.5 py-0.5 font-mono text-[10px] font-medium text-[#DC2626] ring-1 ring-inset ring-red-200/70"
                >
                  Parsed error: {c}
                </span>
              ))}
              {result.parsed_query.t_codes.map((tc) => (
                <span
                  key={tc}
                  className="rounded bg-[#17365D]/8 px-1.5 py-0.5 font-mono text-[10px] font-medium text-[#17365D]"
                >
                  Parsed T-code: {tc}
                </span>
              ))}
            </div>
          </div>

          {result.below_threshold || result.hits.length === 0 ? (
            <div className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-950">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#D97706]" aria-hidden="true" />
              <p>
                No indexed chunks met the relevance threshold for this query. Try broadening the
                search or uploading relevant runbooks.
              </p>
            </div>
          ) : (
            result.hits.map((hit) => {
              const scorePct = Math.min(100, Math.max(0, Math.round(hit.final_score * 100)));
              return (
                <article
                  key={hit.chunk_id}
                  className="ops-card overflow-hidden p-4 transition-shadow hover:shadow-[0_4px_12px_rgba(23,43,77,0.06)]"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-[13px] font-semibold text-[#17365D]">
                          {hit.title}
                        </span>
                        <ModuleBadge module={hit.module} />
                        {hit.is_sample_material ? (
                          <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-medium text-amber-800 ring-1 ring-inset ring-amber-200/80">
                            Educational Sample Material
                          </span>
                        ) : null}
                      </div>
                      <p className="mt-1 text-[11px] text-[#64748B]">
                        Chunk #{hit.chunk_index}
                        {hit.page_number ? ` · Page ${hit.page_number}` : ''}
                        {hit.section_title ? ` · ${hit.section_title}` : ''} · Semantic:{' '}
                        <span className="tabular-nums font-mono">
                          {formatPercent(hit.semantic_score)}
                        </span>
                      </p>
                    </div>
                    <div className="shrink-0 text-right">
                      <span className="tabular-nums inline-block rounded-full bg-teal-50 px-2.5 py-0.5 font-mono text-[11px] font-semibold text-[#0D9488] ring-1 ring-inset ring-teal-200/80">
                        {formatPercent(hit.final_score)}
                        {hit.exact_match_boost > 0
                          ? ` (+${Math.round(hit.exact_match_boost * 100)}% boost)`
                          : ''}
                      </span>
                      <div
                        className="mt-1.5 ml-auto h-1.5 w-24 overflow-hidden rounded-full bg-[#E2E8F0]"
                        aria-hidden="true"
                      >
                        <div
                          className="h-full rounded-full bg-[#0D9488]"
                          style={{ width: `${scorePct}%` }}
                        />
                      </div>
                    </div>
                  </div>
                  <pre className="mt-3 whitespace-pre-wrap rounded-lg border border-[#E2E8F0]/70 bg-[#F8FAFC] p-3 font-sans text-xs leading-relaxed text-[#172B4D]">
                    {hit.text}
                  </pre>
                  {hit.error_codes.length > 0 || hit.t_codes.length > 0 ? (
                    <div className="mt-2.5 flex flex-wrap gap-1">
                      {hit.error_codes.map((code) => (
                        <span
                          key={code}
                          className="rounded bg-red-50 px-1.5 py-0.5 font-mono text-[10px] font-medium text-[#DC2626] ring-1 ring-inset ring-red-200/70"
                        >
                          {code}
                        </span>
                      ))}
                      {hit.t_codes.map((tc) => (
                        <span
                          key={tc}
                          className="rounded bg-[#17365D]/6 px-1.5 py-0.5 font-mono text-[10px] font-medium text-[#17365D]"
                        >
                          {tc}
                        </span>
                      ))}
                    </div>
                  ) : null}
                </article>
              );
            })
          )}
        </div>
      ) : null}
    </div>
  );
}
