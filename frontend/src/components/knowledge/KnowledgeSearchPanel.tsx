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
      <form
        onSubmit={(e) => void handleSearch(e)}
        className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
      >
        <p className="text-xs font-semibold text-slate-900">
          Direct Semantic &amp; SAP Code Search (No LLM)
        </p>
        <p className="mt-0.5 text-[11px] text-slate-500">
          Queries ChromaDB using ONNX all-MiniLM-L6-v2 embeddings with exact-match boosting for
          error codes and T-codes.
        </p>

        <div className="mt-3 flex flex-col gap-2.5 sm:flex-row">
          <div className="relative flex-1">
            <Search
              className="pointer-events-none absolute top-2.5 left-3 h-3.5 w-3.5 text-slate-400"
              aria-hidden="true"
            />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g., MIGO deficit stock error M7 021 or VFX3 billing"
              aria-label="Knowledge base search query"
              className="w-full rounded-lg border border-slate-300 py-1.5 pr-3 pl-8 text-xs text-slate-900 focus:border-[#0a6ed1] focus:outline-none focus:ring-2 focus:ring-[#0a6ed1]/20"
            />
          </div>
          <select
            aria-label="Search module filter"
            value={module}
            onChange={(e) => setModule(e.target.value as SAPModule | '')}
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900 focus:border-[#0a6ed1] focus:outline-none"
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
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900 focus:border-[#0a6ed1] focus:outline-none"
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
            className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-[#0a6ed1] px-4 py-1.5 text-xs font-semibold text-white hover:bg-[#085caf] disabled:opacity-60"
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
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
            <span>
              <span className="font-semibold text-slate-900">{result.total_hits}</span> relevant
              chunk(s) above threshold{' '}
              <span className="font-mono">{formatPercent(result.min_relevance_score)}</span>
            </span>
            <div className="flex flex-wrap gap-1">
              {result.parsed_query.error_codes.map((c) => (
                <span
                  key={c}
                  className="rounded bg-rose-50 px-1.5 py-0.5 font-mono text-[10px] text-rose-700"
                >
                  Parsed error: {c}
                </span>
              ))}
              {result.parsed_query.t_codes.map((tc) => (
                <span
                  key={tc}
                  className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-700"
                >
                  Parsed T-code: {tc}
                </span>
              ))}
            </div>
          </div>

          {result.below_threshold || result.hits.length === 0 ? (
            <div className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-950">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />
              <p>
                No indexed chunks met the relevance threshold for this query. Try broadening the
                search or uploading relevant runbooks.
              </p>
            </div>
          ) : (
            result.hits.map((hit) => (
              <article
                key={hit.chunk_id}
                className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-xs font-semibold text-slate-900">{hit.title}</span>
                    <ModuleBadge module={hit.module} />
                    {hit.is_sample_material ? (
                      <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-800 ring-1 ring-inset ring-amber-200">
                        Educational Sample Material
                      </span>
                    ) : null}
                  </div>
                  <span className="rounded bg-emerald-50 px-2 py-0.5 font-mono text-[11px] font-semibold text-emerald-700 ring-1 ring-inset ring-emerald-200">
                    {formatPercent(hit.final_score)}
                    {hit.exact_match_boost > 0
                      ? ` (+${Math.round(hit.exact_match_boost * 100)}% boost)`
                      : ''}
                  </span>
                </div>
                <p className="mt-1 text-[11px] text-slate-500">
                  Chunk #{hit.chunk_index}
                  {hit.page_number ? ` · Page ${hit.page_number}` : ''}
                  {hit.section_title ? ` · ${hit.section_title}` : ''} · Semantic:{' '}
                  {formatPercent(hit.semantic_score)}
                </p>
                <pre className="mt-2 whitespace-pre-wrap rounded-lg bg-slate-50 p-3 font-sans text-xs leading-relaxed text-slate-700">
                  {hit.text}
                </pre>
              </article>
            ))
          )}
        </div>
      ) : null}
    </div>
  );
}
