import {
  FileText,
  Loader2,
  Plus,
  SearchCheck,
  Send,
  Sparkles,
} from 'lucide-react';
import { useCallback, useEffect, useState, type FormEvent } from 'react';
import {
  analyzeIncident,
  generateResolutionSummary,
  getConversationHistory,
  getIncident,
  listIncidents,
  sendFollowUpMessage,
} from '../api/incidents';
import { IncidentStatusBadge, ModuleBadge, PriorityBadge } from '../components/common/Badges';
import {
  EmptyState,
  ErrorBanner,
  LoadingState,
  SuccessBanner,
} from '../components/common/FeedbackStates';
import { IncidentFormModal } from '../components/incidents/IncidentFormModal';
import { InvestigationCard } from '../components/investigation/InvestigationCard';
import { SummaryCard } from '../components/investigation/SummaryCard';
import { useAppRouter } from '../hooks/useRouter';
import { SAP_MODULES, type SAPModule } from '../types/common';
import type {
  AnalystMode,
  ConversationMessageResponse,
  IncidentResponse,
} from '../types/incident';
import { formatDateTime } from '../utils/format';

export function InvestigationPage({ initialIncidentId }: { initialIncidentId?: string }) {
  const { navigate } = useAppRouter();
  const [incidents, setIncidents] = useState<IncidentResponse[]>([]);
  const [selectedId, setSelectedId] = useState<string>(initialIncidentId ?? '');
  const [activeIncident, setActiveIncident] = useState<IncidentResponse | null>(null);
  const [messages, setMessages] = useState<ConversationMessageResponse[]>([]);

  const [mode, setMode] = useState<AnalystMode>('junior_guided');
  const [moduleOverride, setModuleOverride] = useState<SAPModule | ''>('');
  const [topK, setTopK] = useState<number>(6);
  const [followUp, setFollowUp] = useState('');

  const [loadingList, setLoadingList] = useState(true);
  const [loadingIncident, setLoadingIncident] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [sendingFollowUp, setSendingFollowUp] = useState(false);
  const [summarizing, setSummarizing] = useState(false);

  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);

  useEffect(() => {
    setSelectedId(initialIncidentId ?? '');
  }, [initialIncidentId]);

  const loadIncidentList = useCallback(async (signal?: AbortSignal) => {
    setLoadingList(true);
    try {
      const res = await listIncidents({ limit: 50, offset: 0 }, signal);
      setIncidents(res.items);
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      setError(err instanceof Error ? err.message : 'Unable to load incidents list.');
    } finally {
      setLoadingList(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadIncidentList(controller.signal);
    return () => controller.abort();
  }, [loadIncidentList]);

  const loadActiveIncident = useCallback(async (incidentId: string, signal?: AbortSignal) => {
    if (!incidentId) {
      setActiveIncident(null);
      setMessages([]);
      return;
    }
    setLoadingIncident(true);
    setError(null);
    try {
      const [inc, history] = await Promise.all([
        getIncident(incidentId, signal),
        getConversationHistory(incidentId, { limit: 100 }, signal),
      ]);
      setActiveIncident(inc);
      setMessages(history.items);
      setMode(inc.analyst_mode);
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      setActiveIncident(null);
      setMessages([]);
      setError(err instanceof Error ? err.message : 'Unable to load selected incident.');
    } finally {
      setLoadingIncident(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadActiveIncident(selectedId, controller.signal);
    return () => controller.abort();
  }, [selectedId, loadActiveIncident]);

  const handleSelectIncident = (id: string) => {
    setSelectedId(id);
    setNotice(null);
    setError(null);
    navigate(id ? `/investigate/${id}` : '/investigate', { replace: true });
  };

  const handleAnalyze = async () => {
    if (!activeIncident || analyzing || sendingFollowUp) return;
    setAnalyzing(true);
    setError(null);
    setNotice(null);
    try {
      const res = await analyzeIncident(activeIncident.id, {
        analyst_mode: mode,
        module_override: moduleOverride || null,
        top_k: topK,
      });
      setActiveIncident(res.incident);
      setMessages((prev) => [...prev, res.user_message, res.assistant_message]);
      setIncidents((prev) =>
        prev.map((item) => (item.id === res.incident.id ? res.incident : item)),
      );
      setNotice('Grounded analysis completed and saved.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Analysis failed. Please try again.');
    } finally {
      setAnalyzing(false);
    }
  };

  const handleSendFollowUp = async (event: FormEvent) => {
    event.preventDefault();
    const trimmed = followUp.trim();
    if (!activeIncident || !trimmed || sendingFollowUp || analyzing) return;
    if (trimmed.length < 2) {
      setError('Follow-up question must be at least 2 characters.');
      return;
    }

    setSendingFollowUp(true);
    setError(null);
    setNotice(null);
    try {
      const res = await sendFollowUpMessage(activeIncident.id, {
        message: trimmed,
        analyst_mode: mode,
        module_override: moduleOverride || null,
        top_k: topK,
      });
      setFollowUp('');
      setActiveIncident(res.incident);
      setMessages((prev) => [...prev, res.user_message, res.assistant_message]);
      setIncidents((prev) =>
        prev.map((item) => (item.id === res.incident.id ? res.incident : item)),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Follow-up request failed.');
    } finally {
      setSendingFollowUp(false);
    }
  };

  const handleGenerateSummary = async () => {
    if (!activeIncident || summarizing) return;
    setSummarizing(true);
    setError(null);
    setNotice(null);
    try {
      const res = await generateResolutionSummary(activeIncident.id, {
        analyst_notes: activeIncident.resolution_notes ?? undefined,
      });
      setActiveIncident({ ...activeIncident, resolution_summary: res.summary });
      setNotice('Resolution summary generated and saved to incident.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not generate resolution summary.');
    } finally {
      setSummarizing(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-slate-900">
            AI Investigation Workbench
          </h1>
          <p className="mt-0.5 text-xs text-slate-600">
            Evidence-grounded SAP analysis backed strictly by ChromaDB retrieval and Gemini
            citation guardrails.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setCreateOpen(true)}
          className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-[#0a6ed1] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#085caf]"
        >
          <Plus className="h-3.5 w-3.5" aria-hidden="true" />
          New Incident
        </button>
      </div>

      {notice ? <SuccessBanner message={notice} onDismiss={() => setNotice(null)} /> : null}
      {error ? (
        <ErrorBanner title="Investigation error" message={error} onDismiss={() => setError(null)} />
      ) : null}

      <div className="grid gap-5 lg:grid-cols-12">
        {/* Left control column */}
        <aside className="space-y-4 lg:col-span-4">
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
            <label htmlFor="select-incident" className="block text-xs font-semibold text-slate-700">
              Active Incident
            </label>
            <select
              id="select-incident"
              value={selectedId}
              onChange={(e) => handleSelectIncident(e.target.value)}
              disabled={loadingList}
              className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 focus:border-[#0a6ed1] focus:outline-none focus:ring-2 focus:ring-[#0a6ed1]/20"
            >
              <option value="">
                {loadingList ? 'Loading incidents…' : '— Select an incident —'}
              </option>
              {incidents.map((inc) => (
                <option key={inc.id} value={inc.id}>
                  [{inc.module}] {inc.title}
                </option>
              ))}
            </select>

            {activeIncident ? (
              <div className="mt-4 space-y-2.5 border-t border-slate-100 pt-3">
                <div className="flex flex-wrap items-center gap-1.5">
                  <ModuleBadge module={activeIncident.module} />
                  <IncidentStatusBadge status={activeIncident.status} />
                  <PriorityBadge priority={activeIncident.priority} />
                </div>
                <p className="text-xs font-semibold text-slate-900">{activeIncident.title}</p>
                <p className="max-h-28 overflow-y-auto text-[11px] leading-relaxed text-slate-600">
                  {activeIncident.description}
                </p>
                {activeIncident.error_codes.length > 0 || activeIncident.t_codes.length > 0 ? (
                  <div className="flex flex-wrap gap-1">
                    {activeIncident.error_codes.map((code) => (
                      <span
                        key={code}
                        className="rounded bg-rose-50 px-1.5 py-0.5 font-mono text-[10px] font-medium text-rose-700"
                      >
                        {code}
                      </span>
                    ))}
                    {activeIncident.t_codes.map((tc) => (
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

          <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
            <h2 className="text-xs font-semibold text-slate-900">Investigation Controls</h2>

            <fieldset>
              <legend className="text-[11px] font-medium text-slate-600">Analyst Mode</legend>
              <div className="mt-1.5 grid grid-cols-2 gap-2">
                {(
                  [
                    { value: 'junior_guided', label: 'Junior Guided', sub: 'Educational context' },
                    { value: 'senior_concise', label: 'Senior Concise', sub: 'High-signal' },
                  ] as const
                ).map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    onClick={() => setMode(opt.value)}
                    aria-pressed={mode === opt.value}
                    className={`rounded-lg border p-2.5 text-left transition-colors ${
                      mode === opt.value
                        ? 'border-[#0a6ed1] bg-sky-50 text-[#0a6ed1]'
                        : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
                    }`}
                  >
                    <p className="text-[11px] font-semibold">{opt.label}</p>
                    <p className="text-[10px] opacity-80">{opt.sub}</p>
                  </button>
                ))}
              </div>
            </fieldset>

            <div>
              <label htmlFor="inv-mod-override" className="block text-[11px] font-medium text-slate-600">
                Module Filter Override <span className="text-slate-400">(optional)</span>
              </label>
              <select
                id="inv-mod-override"
                value={moduleOverride}
                onChange={(e) => setModuleOverride(e.target.value as SAPModule | '')}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900 focus:border-[#0a6ed1] focus:outline-none"
              >
                <option value="">Use incident module</option>
                {SAP_MODULES.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="inv-topk" className="block text-[11px] font-medium text-slate-600">
                Retrieved Chunks (top-k): <span className="font-mono font-semibold">{topK}</span>
              </label>
              <input
                id="inv-topk"
                type="range"
                min={3}
                max={10}
                value={topK}
                onChange={(e) => setTopK(Number(e.target.value))}
                className="mt-1 w-full accent-[#0a6ed1]"
              />
            </div>

            <button
              type="button"
              onClick={() => void handleAnalyze()}
              disabled={!activeIncident || analyzing || sendingFollowUp}
              className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-[#0a6ed1] px-4 py-2.5 text-xs font-semibold text-white shadow-xs transition-colors hover:bg-[#085caf] disabled:cursor-not-allowed disabled:opacity-60"
            >
              {analyzing ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                  Running Grounded Analysis…
                </>
              ) : (
                <>
                  <Sparkles className="h-4 w-4" aria-hidden="true" />
                  Run Grounded Analysis
                </>
              )}
            </button>

            <button
              type="button"
              onClick={() => void handleGenerateSummary()}
              disabled={!activeIncident || summarizing || messages.length === 0}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <FileText className="h-3.5 w-3.5" aria-hidden="true" />
              {summarizing ? 'Generating Summary…' : 'Generate Resolution Summary'}
            </button>
          </div>
        </aside>

        {/* Main investigation results panel */}
        <section className="space-y-4 lg:col-span-8">
          {loadingIncident ? (
            <LoadingState label="Loading incident conversation…" />
          ) : !activeIncident ? (
            <EmptyState
              icon={<SearchCheck className="h-6 w-6" aria-hidden="true" />}
              title="Select or create an incident to investigate"
              description="OpsIQ retrieves real chunks from your ChromaDB knowledge base, evaluates relevance, calls Gemini via the backend, and validates every citation before displaying results."
              action={
                <button
                  type="button"
                  onClick={() => setCreateOpen(true)}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-[#0a6ed1] px-4 py-2 text-xs font-semibold text-white hover:bg-[#085caf]"
                >
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  Create New Incident
                </button>
              }
            />
          ) : (
            <>
              {activeIncident.resolution_summary ? (
                <SummaryCard summary={activeIncident.resolution_summary} />
              ) : null}

              {messages.length === 0 && !analyzing ? (
                <EmptyState
                  icon={<Sparkles className="h-5 w-5" aria-hidden="true" />}
                  title="Ready to analyze this incident"
                  description={`Click "Run Grounded Analysis" to retrieve relevant ${activeIncident.module} sources and generate a structured, citation-checked troubleshooting plan.`}
                />
              ) : (
                <div className="space-y-4">
                  {messages.map((msg) =>
                    msg.role === 'user' ? (
                      <div
                        key={msg.id}
                        className="rounded-xl border border-sky-200 bg-sky-50/70 px-4 py-3 text-xs text-slate-800"
                      >
                        <p className="text-[10px] font-semibold tracking-wide text-[#0a6ed1] uppercase">
                          Analyst · {formatDateTime(msg.created_at)}
                        </p>
                        <p className="mt-1 whitespace-pre-wrap leading-relaxed">{msg.content}</p>
                      </div>
                    ) : (
                      <InvestigationCard key={msg.id} message={msg} />
                    ),
                  )}
                </div>
              )}

              {/* Follow-up prompt composer */}
              <form
                onSubmit={(e) => void handleSendFollowUp(e)}
                className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-xs"
              >
                <label htmlFor="followup-input" className="block text-xs font-semibold text-slate-700">
                  Follow-up Question
                </label>
                <div className="mt-1.5 flex flex-col gap-2 sm:flex-row">
                  <textarea
                    id="followup-input"
                    rows={2}
                    value={followUp}
                    onChange={(e) => setFollowUp(e.target.value)}
                    placeholder="e.g., I checked MMBE and unrestricted stock is zero. What should I verify next?"
                    maxLength={4000}
                    disabled={sendingFollowUp || analyzing}
                    className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-xs text-slate-900 placeholder:text-slate-400 focus:border-[#0a6ed1] focus:outline-none focus:ring-2 focus:ring-[#0a6ed1]/20 disabled:bg-slate-50"
                  />
                  <button
                    type="submit"
                    disabled={sendingFollowUp || analyzing || !followUp.trim()}
                    className="inline-flex shrink-0 items-center justify-center gap-1.5 rounded-lg bg-[#0f1f38] px-4 py-2 text-xs font-semibold text-white hover:bg-[#1a3052] disabled:cursor-not-allowed disabled:opacity-50 sm:self-end"
                  >
                    {sendingFollowUp ? (
                      <>
                        <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                        Sending…
                      </>
                    ) : (
                      <>
                        <Send className="h-3.5 w-3.5" aria-hidden="true" />
                        Send
                      </>
                    )}
                  </button>
                </div>
              </form>
            </>
          )}
        </section>
      </div>

      <IncidentFormModal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={(inc) => {
          setCreateOpen(false);
          setIncidents((prev) => [inc, ...prev]);
          handleSelectIncident(inc.id);
          setNotice(`Created incident "${inc.title}". Click Run Grounded Analysis to start.`);
        }}
      />
    </div>
  );
}
