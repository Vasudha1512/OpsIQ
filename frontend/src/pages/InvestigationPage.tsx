import {
  ArrowRight,
  BookOpen,
  ChevronDown,
  ChevronUp,
  FileText,
  Loader2,
  MessageSquare,
  Plus,
  RefreshCw,
  SearchCheck,
  Send,
  SlidersHorizontal,
  Sparkles,
  User,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { ApiClientError } from '../api/client';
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
  ErrorBanner,
  LoadingState,
  SuccessBanner,
} from '../components/common/FeedbackStates';
import { IncidentFormModal } from '../components/incidents/IncidentFormModal';
import { CitationList } from '../components/investigation/CitationList';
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

const HISTORY_PAGE_SIZE = 100;

function mergeConversationMessages(
  existing: ConversationMessageResponse[],
  incoming: ConversationMessageResponse[],
  incidentId: string,
): ConversationMessageResponse[] {
  const byId = new Map<string, ConversationMessageResponse>();
  for (const msg of existing) {
    if (msg.incident_id === incidentId) {
      byId.set(msg.id, msg);
    }
  }
  for (const msg of incoming) {
    if (msg.incident_id === incidentId) {
      byId.set(msg.id, msg);
    }
  }
  return Array.from(byId.values()).sort((a, b) => {
    const timeDiff = Date.parse(a.created_at) - Date.parse(b.created_at);
    if (Number.isFinite(timeDiff) && timeDiff !== 0) {
      return timeDiff;
    }
    if (a.role !== b.role) {
      // Tie-breaker when backend saves user and assistant turns in the same millisecond.
      return a.role === 'user' ? -1 : 1;
    }
    return a.id.localeCompare(b.id);
  });
}

export function InvestigationPage({ initialIncidentId }: { initialIncidentId?: string }) {
  const { navigate, lastInvestigatedIncidentId, setLastInvestigatedIncidentId } = useAppRouter();
  const [incidents, setIncidents] = useState<IncidentResponse[]>([]);
  const [selectedId, setSelectedId] = useState<string>(
    initialIncidentId ?? lastInvestigatedIncidentId ?? '',
  );
  const [activeIncident, setActiveIncident] = useState<IncidentResponse | null>(null);
  const [messages, setMessages] = useState<ConversationMessageResponse[]>([]);
  const [totalMessages, setTotalMessages] = useState<number>(0);

  const [mode, setMode] = useState<AnalystMode>('junior_guided');
  const [moduleOverride, setModuleOverride] = useState<SAPModule | ''>('');
  const [topK, setTopK] = useState<number>(6);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [followUp, setFollowUp] = useState('');

  // Dedicated Evidence Panel & responsive drawer state
  const [evidenceMessageId, setEvidenceMessageId] = useState<string | null>(null);
  const [highlightedSourceId, setHighlightedSourceId] = useState<string | null>(null);
  const [mobileEvidenceOpen, setMobileEvidenceOpen] = useState(false);
  const [mobileListOpen, setMobileListOpen] = useState(false);

  const [loadingList, setLoadingList] = useState(true);
  const [loadingIncident, setLoadingIncident] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [analyzingIncidentId, setAnalyzingIncidentId] = useState<string | null>(null);
  const [sendingIncidentId, setSendingIncidentId] = useState<string | null>(null);
  const [summarizingIncidentId, setSummarizingIncidentId] = useState<string | null>(null);

  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);

  const streamEndRef = useRef<HTMLDivElement | null>(null);
  const selectedIdRef = useRef<string>(initialIncidentId ?? lastInvestigatedIncidentId ?? '');
  const loadedIncidentIdRef = useRef<string | null>(null);
  const loadSeqRef = useRef<number>(0);
  const [lastLoadFailed, setLastLoadFailed] = useState<boolean>(false);
  const userClearedSelectionRef = useRef<boolean>(false);
  const attemptedAutoRestoreRef = useRef<boolean>(false);

  const analyzing = analyzingIncidentId !== null && analyzingIncidentId === selectedId;
  const sendingFollowUp = sendingIncidentId !== null && sendingIncidentId === selectedId;
  const summarizing = summarizingIncidentId !== null && summarizingIncidentId === selectedId;

  useEffect(() => {
    selectedIdRef.current = selectedId;
  }, [selectedId]);

  useEffect(() => {
    if (initialIncidentId) {
      userClearedSelectionRef.current = false;
      setSelectedId(initialIncidentId);
      setLastInvestigatedIncidentId(initialIncidentId);
      return;
    }
    if (userClearedSelectionRef.current) {
      setSelectedId('');
      return;
    }
    // Restore the previously investigated incident from router memory when returning
    // to bare /investigate (e.g. clicking sidebar "AI Investigation" after Dashboard).
    if (lastInvestigatedIncidentId) {
      setSelectedId(lastInvestigatedIncidentId);
      navigate(`/investigate/${lastInvestigatedIncidentId}`, { replace: true });
      return;
    }
    setSelectedId('');
    // Intentionally depend only on initialIncidentId so manual dropdown switches never
    // snap back when a component is mounted with a fixed initialIncidentId prop.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialIncidentId]);

  const assistantMessages = useMemo(
    () => messages.filter((m) => m.role === 'assistant'),
    [messages],
  );

  // Always default Evidence Panel to the newest assistant turn unless user picks one.
  const activeEvidenceMessage = useMemo(() => {
    if (evidenceMessageId) {
      const found = assistantMessages.find((m) => m.id === evidenceMessageId);
      if (found) return found;
    }
    return assistantMessages.length > 0 ? assistantMessages[assistantMessages.length - 1] : null;
  }, [assistantMessages, evidenceMessageId]);

  const loadIncidentList = useCallback(
    async (signal?: AbortSignal) => {
      setLoadingList(true);
      try {
        const res = await listIncidents({ limit: 50, offset: 0 }, signal);
        setIncidents(res.items);
        // On a fresh visit or hard browser refresh of bare /investigate (no URL :id and
        // no in-memory selection), automatically restore the most recently updated incident
        // that has persisted conversation history in MongoDB.
        if (
          !initialIncidentId &&
          !lastInvestigatedIncidentId &&
          !userClearedSelectionRef.current &&
          !attemptedAutoRestoreRef.current
        ) {
          attemptedAutoRestoreRef.current = true;
          const latestWithHistory = res.items.find((item) => item.message_count > 0);
          if (latestWithHistory) {
            selectedIdRef.current = latestWithHistory.id;
            setSelectedId(latestWithHistory.id);
            setLastInvestigatedIncidentId(latestWithHistory.id);
            navigate(`/investigate/${latestWithHistory.id}`, { replace: true });
          }
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        setError(err instanceof Error ? err.message : 'Unable to load incidents list.');
      } finally {
        setLoadingList(false);
      }
    },
    [initialIncidentId, lastInvestigatedIncidentId, setLastInvestigatedIncidentId, navigate],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadIncidentList(controller.signal);
    return () => controller.abort();
  }, [loadIncidentList]);

  const loadActiveIncident = useCallback(async (incidentId: string, signal?: AbortSignal) => {
    const seq = ++loadSeqRef.current;

    if (!incidentId) {
      loadedIncidentIdRef.current = null;
      setLastLoadFailed(false);
      setActiveIncident(null);
      setMessages([]);
      setTotalMessages(0);
      setEvidenceMessageId(null);
      setHighlightedSourceId(null);
      setLoadingIncident(false);
      return;
    }

    const isSwitchingIncident = loadedIncidentIdRef.current !== incidentId;
    if (isSwitchingIncident) {
      // Never leave a previous incident's conversation visible under the newly selected incident.
      loadedIncidentIdRef.current = null;
      setActiveIncident(null);
      setMessages([]);
      setTotalMessages(0);
      setEvidenceMessageId(null);
      setHighlightedSourceId(null);
    }

    setLoadingIncident(true);
    setError(null);
    setLastLoadFailed(false);

    try {
      const [inc, history] = await Promise.all([
        getIncident(incidentId, signal),
        getConversationHistory(incidentId, { limit: HISTORY_PAGE_SIZE, offset: 0 }, signal),
      ]);
      // Discard stale responses if another incident load started or user navigated away.
      if (seq !== loadSeqRef.current || selectedIdRef.current !== incidentId) {
        return;
      }
      loadedIncidentIdRef.current = incidentId;
      setActiveIncident(inc);
      setMessages(mergeConversationMessages([], history.items, incidentId));
      setTotalMessages(history.total);
      if (isSwitchingIncident) {
        setMode(inc.analyst_mode);
        setEvidenceMessageId(null);
        setHighlightedSourceId(null);
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (seq !== loadSeqRef.current || selectedIdRef.current !== incidentId) {
        return;
      }
      setLastLoadFailed(true);
      if (err instanceof ApiClientError && err.status === 404) {
        setLastInvestigatedIncidentId(null);
      }
      // Only clear conversation when loading a different incident failed; preserve existing
      // messages if a same-incident refresh encountered a transient error.
      if (isSwitchingIncident) {
        setActiveIncident(null);
        setMessages([]);
        setTotalMessages(0);
      }
      setError(err instanceof Error ? err.message : 'Unable to load selected incident.');
    } finally {
      if (seq === loadSeqRef.current) {
        setLoadingIncident(false);
      }
    }
  }, [setLastInvestigatedIncidentId]);

  useEffect(() => {
    const controller = new AbortController();
    void loadActiveIncident(selectedId, controller.signal);
    return () => controller.abort();
  }, [selectedId, loadActiveIncident]);

  const handleSelectIncident = (id: string) => {
    userClearedSelectionRef.current = !id;
    setLastInvestigatedIncidentId(id || null);
    if (id !== selectedId) {
      selectedIdRef.current = id;
      setSelectedId(id);
    }
    setNotice(null);
    setError(null);
    setMobileListOpen(false);
    navigate(id ? `/investigate/${id}` : '/investigate', { replace: true });
  };

  const handleRefreshConversation = () => {
    if (!selectedId || loadingIncident) return;
    setNotice(null);
    void loadActiveIncident(selectedId);
  };

  const handleLoadMoreMessages = async () => {
    if (!activeIncident || loadingMore || messages.length >= totalMessages) return;
    const targetIncidentId = activeIncident.id;
    setLoadingMore(true);
    setError(null);
    try {
      const more = await getConversationHistory(targetIncidentId, {
        limit: HISTORY_PAGE_SIZE,
        offset: messages.length,
      });
      if (selectedIdRef.current !== targetIncidentId) return;
      setMessages((prev) => mergeConversationMessages(prev, more.items, targetIncidentId));
      setTotalMessages(more.total);
    } catch (err) {
      if (selectedIdRef.current !== targetIncidentId) return;
      setError(err instanceof Error ? err.message : 'Unable to load additional messages.');
    } finally {
      setLoadingMore(false);
    }
  };

  const handleSelectCitation = (messageId: string, sourceId: string) => {
    setEvidenceMessageId(messageId);
    setHighlightedSourceId(sourceId);
    setMobileEvidenceOpen(true);
  };

  const scrollStreamToBottom = () => {
    if (typeof streamEndRef.current?.scrollIntoView === 'function') {
      streamEndRef.current.scrollIntoView({ behavior: 'smooth', block: 'end' });
    }
  };

  const handleAnalyze = async () => {
    if (!activeIncident || analyzing || sendingFollowUp) return;
    const targetIncidentId = activeIncident.id;
    setAnalyzingIncidentId(targetIncidentId);
    setError(null);
    setNotice(null);
    try {
      const res = await analyzeIncident(targetIncidentId, {
        analyst_mode: mode,
        module_override: moduleOverride || null,
        top_k: topK,
      });
      setIncidents((prev) =>
        prev.map((item) => (item.id === res.incident.id ? res.incident : item)),
      );
      if (selectedIdRef.current !== targetIncidentId) return;
      loadedIncidentIdRef.current = targetIncidentId;
      setActiveIncident(res.incident);
      setMessages((prev) =>
        mergeConversationMessages(prev, [res.user_message, res.assistant_message], targetIncidentId),
      );
      setTotalMessages((prev) => Math.max(prev, res.incident.message_count));
      setEvidenceMessageId(res.assistant_message.id);
      setHighlightedSourceId(null);
      setNotice('Grounded analysis completed and saved.');
      window.setTimeout(scrollStreamToBottom, 60);
    } catch (err) {
      if (selectedIdRef.current !== targetIncidentId) return;
      setError(err instanceof Error ? err.message : 'Analysis failed. Please try again.');
    } finally {
      setAnalyzingIncidentId((prev) => (prev === targetIncidentId ? null : prev));
    }
  };

  const submitFollowUp = async () => {
    const trimmed = followUp.trim();
    if (!activeIncident || !trimmed || sendingFollowUp || analyzing) return;
    if (trimmed.length < 2) {
      setError('Follow-up question must be at least 2 characters.');
      return;
    }

    const targetIncidentId = activeIncident.id;
    setSendingIncidentId(targetIncidentId);
    setError(null);
    setNotice(null);
    try {
      const res = await sendFollowUpMessage(targetIncidentId, {
        message: trimmed,
        analyst_mode: mode,
        module_override: moduleOverride || null,
        top_k: topK,
      });
      setIncidents((prev) =>
        prev.map((item) => (item.id === res.incident.id ? res.incident : item)),
      );
      if (selectedIdRef.current !== targetIncidentId) return;
      setFollowUp('');
      loadedIncidentIdRef.current = targetIncidentId;
      setActiveIncident(res.incident);
      setMessages((prev) =>
        mergeConversationMessages(prev, [res.user_message, res.assistant_message], targetIncidentId),
      );
      setTotalMessages((prev) => Math.max(prev, res.incident.message_count));
      setEvidenceMessageId(res.assistant_message.id);
      setHighlightedSourceId(null);
      setNotice('Follow-up response added.');
      window.setTimeout(scrollStreamToBottom, 60);
    } catch (err) {
      if (selectedIdRef.current !== targetIncidentId) return;
      setError(err instanceof Error ? err.message : 'Follow-up request failed.');
    } finally {
      setSendingIncidentId((prev) => (prev === targetIncidentId ? null : prev));
    }
  };

  const handleSendFollowUp = async (event: FormEvent) => {
    event.preventDefault();
    await submitFollowUp();
  };

  const handleComposerKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      void submitFollowUp();
    }
  };

  const handleGenerateSummary = async () => {
    if (!activeIncident || summarizing) return;
    const targetIncidentId = activeIncident.id;
    setSummarizingIncidentId(targetIncidentId);
    setError(null);
    setNotice(null);
    try {
      const res = await generateResolutionSummary(targetIncidentId, {
        analyst_notes: activeIncident.resolution_notes ?? undefined,
      });
      if (selectedIdRef.current !== targetIncidentId) return;
      setActiveIncident((prev) =>
        prev && prev.id === targetIncidentId ? { ...prev, resolution_summary: res.summary } : prev,
      );
      setNotice('Resolution summary generated and saved to incident.');
    } catch (err) {
      if (selectedIdRef.current !== targetIncidentId) return;
      setError(err instanceof Error ? err.message : 'Could not generate resolution summary.');
    } finally {
      setSummarizingIncidentId((prev) => (prev === targetIncidentId ? null : prev));
    }
  };

  const evidenceCount = activeEvidenceMessage?.citations.length ?? 0;
  const hasMoreMessages = messages.length < totalMessages;

  const latestAssistantId =
    assistantMessages.length > 0 ? assistantMessages[assistantMessages.length - 1].id : null;

  return (
    <div className="space-y-2.5">
      {/* Compact single-line Page Header */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 items-baseline gap-2.5">
          <h1 className="truncate text-base font-bold tracking-tight text-[#172B4D] sm:text-lg">
            AI Investigation Workbench
          </h1>
          <p className="hidden truncate text-[11px] text-[#64748B] md:block">
            Grounded in verified ChromaDB sources
          </p>
        </div>
        <button
          type="button"
          onClick={() => setCreateOpen(true)}
          className="ops-btn-primary px-3 py-1.5 text-xs"
        >
          <Plus className="h-3.5 w-3.5" aria-hidden="true" />
          New Incident
        </button>
      </div>

      {notice ? <SuccessBanner message={notice} onDismiss={() => setNotice(null)} /> : null}
      {error ? (
        <ErrorBanner
          title="Investigation error"
          message={error}
          onRetry={lastLoadFailed && selectedId ? handleRefreshConversation : undefined}
          onDismiss={() => setError(null)}
        />
      ) : null}

      {/* Viewport-aware Three-Column Nectir-Inspired AI Workspace */}
      <div className="ops-card flex flex-col overflow-hidden lg:h-[calc(100vh-10.25rem)] lg:min-h-[480px] lg:flex-row">
        {/* Column 1: Investigation Workspace (Recent Investigations rail) */}
        <aside
          aria-label="Investigation workspace"
          className="flex shrink-0 flex-col border-b border-[#E2E8F0] bg-white lg:w-[236px] lg:border-r lg:border-b-0 xl:w-[256px]"
        >
          <button
            type="button"
            onClick={() => setMobileListOpen((v) => !v)}
            aria-expanded={mobileListOpen}
            className="flex w-full items-center justify-between gap-2 border-b border-[#E2E8F0] bg-[#F8FAFC] px-4 py-3 text-left lg:pointer-events-none"
          >
            <div>
              <h2 className="text-xs font-semibold text-[#172B4D]">Investigation Workspace</h2>
              <p className="text-[10px] text-[#64748B]">
                Recent Investigations ({incidents.length})
              </p>
            </div>
            <span className="lg:hidden">
              {mobileListOpen ? (
                <ChevronUp className="h-4 w-4 text-[#64748B]" aria-hidden="true" />
              ) : (
                <ChevronDown className="h-4 w-4 text-[#64748B]" aria-hidden="true" />
              )}
            </span>
          </button>

          <div
            className={`flex-1 flex-col overflow-hidden ${
              mobileListOpen ? 'flex max-h-64 lg:max-h-none' : 'hidden lg:flex'
            }`}
          >
            <div className="flex-1 space-y-1 overflow-y-auto p-2.5">
              {loadingList ? (
                <p className="px-2 py-4 text-center text-[11px] text-[#64748B]">
                  Loading incidents…
                </p>
              ) : incidents.length === 0 ? (
                <p className="rounded-lg border border-dashed border-[#CBD5E1] bg-[#F8FAFC] px-3 py-5 text-center text-[11px] text-[#64748B]">
                  No incidents yet. Start a new investigation below.
                </p>
              ) : (
                incidents.map((inc) => {
                  const active = inc.id === selectedId;
                  return (
                    <button
                      key={inc.id}
                      type="button"
                      onClick={() => handleSelectIncident(inc.id)}
                      className={`group relative flex w-full items-start gap-2.5 rounded-lg px-2.5 py-2.5 text-left transition-colors ${
                        active
                          ? 'bg-[#EFF6FF] text-[#17365D] ring-1 ring-inset ring-blue-200/80'
                          : 'text-[#172B4D] hover:bg-[#F8FAFC]'
                      }`}
                    >
                      {active ? (
                        <span
                          aria-hidden="true"
                          className="absolute inset-y-2 left-0 w-0.5 rounded-r bg-[#2563EB]"
                        />
                      ) : null}
                      <span
                        className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md ${
                          active
                            ? 'bg-[#2563EB] text-white'
                            : 'bg-[#F1F5F9] text-[#64748B] group-hover:text-[#17365D]'
                        }`}
                      >
                        <MessageSquare className="h-3.5 w-3.5" aria-hidden="true" />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-xs font-semibold">{inc.title}</span>
                        <span className="mt-0.5 flex items-center gap-1.5 text-[10px] text-[#64748B]">
                          <span className="font-mono font-medium text-[#475569]">{inc.module}</span>
                          <span>·</span>
                          <span className="truncate">{formatDateTime(inc.updated_at)}</span>
                        </span>
                      </span>
                    </button>
                  );
                })
              )}
            </div>

            <div className="border-t border-[#E2E8F0] bg-[#F8FAFC]/70 p-2.5">
              <button
                type="button"
                onClick={() => setCreateOpen(true)}
                className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-blue-200 bg-white px-3 py-2 text-xs font-semibold text-[#2563EB] transition-colors hover:bg-blue-50"
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                New Investigation
              </button>
            </div>
          </div>
        </aside>

        {/* Column 2: Central Conversational Workspace */}
        <section
          aria-label="AI conversation"
          className="flex min-w-0 flex-1 flex-col bg-[#F5F7FA]/60"
        >
          {/* Compact Investigation Controls Bar */}
          <div className="shrink-0 space-y-2 border-b border-[#E2E8F0] bg-white px-3.5 py-2.5">
            {/* Row 1: Incident switcher + primary actions */}
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-[160px] flex-1">
                <label htmlFor="select-incident" className="sr-only">
                  Active Incident
                </label>
                <select
                  id="select-incident"
                  value={selectedId}
                  onChange={(e) => handleSelectIncident(e.target.value)}
                  disabled={loadingList}
                  className="ops-input w-full max-w-[320px] px-2.5 py-1.5 text-xs font-semibold"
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
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                {activeIncident ? (
                  <button
                    type="button"
                    onClick={handleRefreshConversation}
                    disabled={loadingIncident}
                    aria-label="Refresh conversation"
                    title="Reload conversation history from MongoDB"
                    className="ops-btn-secondary px-2 py-1.5 text-[11px]"
                  >
                    <RefreshCw
                      className={`h-3.5 w-3.5 ${loadingIncident ? 'animate-spin' : ''}`}
                      aria-hidden="true"
                    />
                    <span className="hidden 2xl:inline">Refresh</span>
                  </button>
                ) : null}

                <button
                  type="button"
                  onClick={() => setShowAdvanced((v) => !v)}
                  aria-expanded={showAdvanced}
                  className="ops-btn-secondary px-2.5 py-1.5 text-[11px]"
                >
                  <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
                  Options
                </button>

                <button
                  type="button"
                  onClick={() => void handleAnalyze()}
                  disabled={!activeIncident || analyzing || sendingFollowUp}
                  className="ops-btn-primary px-3 py-1.5 text-xs"
                >
                  {analyzing ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                      Analyzing…
                    </>
                  ) : (
                    <>
                      <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                      Run Grounded Analysis
                    </>
                  )}
                </button>
              </div>
            </div>

            {/* Row 2: Mode toggle + active incident context + Summary action */}
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#E2E8F0]/75 pt-2.5">
              <div className="flex min-w-0 flex-wrap items-center gap-2">
                <fieldset className="shrink-0">
                  <legend className="sr-only">Analyst Mode</legend>
                  <div className="flex rounded-lg bg-[#F1F5F9] p-0.5">
                    {(
                      [
                        { value: 'junior_guided', label: 'Junior Guided' },
                        { value: 'senior_concise', label: 'Senior Concise' },
                      ] as const
                    ).map((opt) => (
                      <button
                        key={opt.value}
                        type="button"
                        onClick={() => setMode(opt.value)}
                        aria-pressed={mode === opt.value}
                        className={`rounded-md px-2.5 py-1 text-[11px] font-semibold transition-all ${
                          mode === opt.value
                            ? 'bg-white text-[#17365D] shadow-xs ring-1 ring-inset ring-[#E2E8F0]'
                            : 'text-[#64748B] hover:text-[#172B4D]'
                        }`}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                </fieldset>

                {activeIncident ? (
                  <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                    <ModuleBadge module={activeIncident.module} />
                    <IncidentStatusBadge status={activeIncident.status} />
                    <PriorityBadge priority={activeIncident.priority} />
                    {activeIncident.error_codes.map((code) => (
                      <span
                        key={code}
                        className="rounded bg-red-50 px-1.5 py-0.5 font-mono text-[10px] font-medium text-[#B91C1C]"
                      >
                        {code}
                      </span>
                    ))}
                    {activeIncident.t_codes.map((tc) => (
                      <span
                        key={tc}
                        className="rounded bg-[#F1F5F9] px-1.5 py-0.5 font-mono text-[10px] text-[#17365D]"
                      >
                        {tc}
                      </span>
                    ))}
                  </div>
                ) : null}
              </div>

              {activeIncident ? (
                <button
                  type="button"
                  onClick={() => void handleGenerateSummary()}
                  disabled={summarizing || messages.length === 0}
                  className="ops-btn-secondary shrink-0 px-2.5 py-1 text-[11px]"
                >
                  <FileText className="h-3.5 w-3.5" aria-hidden="true" />
                  {summarizing ? 'Generating…' : 'Generate Resolution Summary'}
                </button>
              ) : null}
            </div>

            {/* Collapsible Retrieval Options */}
            {showAdvanced ? (
              <div className="mt-3 grid gap-3 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3 sm:grid-cols-2">
                <div>
                  <label
                    htmlFor="inv-mod-override"
                    className="block text-[11px] font-semibold text-[#172B4D]"
                  >
                    Module Filter Override{' '}
                    <span className="font-normal text-[#64748B]">(optional)</span>
                  </label>
                  <select
                    id="inv-mod-override"
                    value={moduleOverride}
                    onChange={(e) => setModuleOverride(e.target.value as SAPModule | '')}
                    className="ops-input mt-1 px-2.5 py-1.5 text-xs"
                  >
                    <option value="">All modules (cross-module)</option>
                    {SAP_MODULES.map((m) => (
                      <option key={m} value={m}>
                        {m}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label
                    htmlFor="inv-topk"
                    className="block text-[11px] font-semibold text-[#172B4D]"
                  >
                    Retrieved Chunks (top-k):{' '}
                    <span className="tabular-nums font-mono">{topK}</span>
                  </label>
                  <input
                    id="inv-topk"
                    type="range"
                    min={3}
                    max={10}
                    value={topK}
                    onChange={(e) => setTopK(Number(e.target.value))}
                    className="mt-2.5 w-full accent-[#0D9488]"
                  />
                </div>
              </div>
            ) : null}
          </div>

          {/* Scrollable Conversation Stream */}
          <div className="min-h-[240px] flex-1 space-y-3 overflow-y-auto px-3 py-3 sm:px-4">
            {loadingIncident && !activeIncident ? (
              <LoadingState label="Loading incident conversation…" />
            ) : !activeIncident ? (
              <div className="mx-auto my-8 max-w-md rounded-2xl border border-dashed border-[#CBD5E1] bg-white px-6 py-8 text-center">
                <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-xl bg-blue-50 text-[#2563EB]">
                  <SearchCheck className="h-5 w-5" aria-hidden="true" />
                </div>
                <h2 className="mt-3 text-sm font-semibold text-[#172B4D]">
                  {lastLoadFailed
                    ? 'Unable to load this incident'
                    : 'Select or create an incident to investigate'}
                </h2>
                <p className="mt-1.5 text-xs leading-relaxed text-[#64748B]">
                  {lastLoadFailed
                    ? 'Retry loading the conversation history from MongoDB or pick another incident.'
                    : 'Choose an incident from the Investigation Workspace or start a new one. Every response cites retrieved ChromaDB chunks with strict verification.'}
                </p>
                <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
                  {lastLoadFailed && selectedId ? (
                    <button
                      type="button"
                      onClick={handleRefreshConversation}
                      className="ops-btn-secondary px-4 py-2 text-xs"
                    >
                      <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                      Retry Load
                    </button>
                  ) : null}
                  <button
                    type="button"
                    onClick={() => setCreateOpen(true)}
                    className="ops-btn-primary px-4 py-2 text-xs"
                  >
                    <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                    Create New Incident
                  </button>
                </div>
              </div>
            ) : (
              <>
                {loadingIncident ? (
                  <div
                    role="status"
                    className="flex items-center gap-2 rounded-lg border border-blue-200 bg-blue-50/70 px-3 py-2 text-[11px] font-medium text-[#1D4ED8]"
                  >
                    <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                    Syncing conversation history from MongoDB…
                  </div>
                ) : null}

                {messages.length > 0 ? (
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#64748B]">
                    <span>
                      Conversation history:{' '}
                      <span className="tabular-nums font-semibold text-[#172B4D]">
                        {messages.length}
                      </span>{' '}
                      of{' '}
                      <span className="tabular-nums font-semibold text-[#172B4D]">
                        {Math.max(totalMessages, messages.length)}
                      </span>{' '}
                      message(s) persisted in MongoDB
                    </span>
                    {hasMoreMessages ? (
                      <button
                        type="button"
                        onClick={() => void handleLoadMoreMessages()}
                        disabled={loadingMore}
                        className="ops-btn-secondary px-2.5 py-1 text-[11px]"
                      >
                        {loadingMore ? 'Loading…' : `Load more (${totalMessages - messages.length})`}
                      </button>
                    ) : null}
                  </div>
                ) : null}

                {messages.length === 0 && !analyzing ? (
                  <div className="mx-auto my-6 max-w-lg rounded-2xl border border-[#E2E8F0] bg-white px-5 py-5 text-center shadow-[0_1px_2px_rgba(23,43,77,0.03)]">
                    <div className="mx-auto flex h-9 w-9 items-center justify-center rounded-xl bg-teal-50 text-[#0D9488]">
                      <Sparkles className="h-4 w-4" aria-hidden="true" />
                    </div>
                    <h2 className="mt-2.5 text-sm font-semibold text-[#172B4D]">
                      Ready to analyze this incident
                    </h2>
                    <p className="mt-1 text-xs leading-relaxed text-[#64748B]">
                      Click <span className="font-semibold text-[#172B4D]">Run Grounded Analysis</span>{' '}
                      to retrieve relevant knowledge-base sources (cross-module unless filtered) and
                      generate a structured, citation-verified troubleshooting plan.
                    </p>
                  </div>
                ) : (
                  messages.map((msg) =>
                    msg.role === 'user' ? (
                      <div key={msg.id} className="flex items-start justify-end gap-2.5">
                        <div className="max-w-[85%] rounded-2xl rounded-tr-md border border-blue-200/90 bg-[#EFF6FF] px-4 py-2.5 text-xs text-[#172B4D] shadow-[0_1px_2px_rgba(37,99,235,0.06)] sm:max-w-[78%]">
                          <p className="whitespace-pre-wrap break-words leading-relaxed">
                            {msg.content}
                          </p>
                          <p className="mt-1 text-right text-[10px] text-[#64748B]">
                            Analyst · {formatDateTime(msg.created_at)}
                          </p>
                        </div>
                        <div
                          aria-hidden="true"
                          className="mt-0.5 hidden h-8 w-8 shrink-0 items-center justify-center rounded-full bg-blue-100 text-[#2563EB] sm:flex"
                        >
                          <User className="h-4 w-4" />
                        </div>
                      </div>
                    ) : (
                      <InvestigationCard
                        key={msg.id}
                        message={msg}
                        isLatest={msg.id === latestAssistantId}
                        showInlineCitations={false}
                        isActiveEvidenceSource={activeEvidenceMessage?.id === msg.id}
                        onSelectCitation={handleSelectCitation}
                        onFocusEvidence={(msgId) => {
                          setEvidenceMessageId(msgId);
                          setHighlightedSourceId(null);
                          setMobileEvidenceOpen(true);
                        }}
                      />
                    ),
                  )
                )}

                {activeIncident.resolution_summary ? (
                  <SummaryCard summary={activeIncident.resolution_summary} />
                ) : null}
              </>
            )}

            {analyzing || sendingFollowUp ? (
              <div className="flex items-center gap-2.5 rounded-xl border border-[#E2E8F0] bg-white px-4 py-3 text-xs text-[#475569]">
                <Loader2 className="h-4 w-4 animate-spin text-[#2563EB]" aria-hidden="true" />
                <span>
                  {analyzing
                    ? 'Retrieving ChromaDB sources and running grounded analysis…'
                    : 'Retrieving context and preparing follow-up response…'}
                </span>
              </div>
            ) : null}

            <div ref={streamEndRef} />
          </div>

          {/* Bottom-Pinned Message Composer */}
          <form
            onSubmit={(e) => void handleSendFollowUp(e)}
            className="shrink-0 border-t border-[#E2E8F0] bg-white px-3 py-2.5 sm:px-4"
          >
            <label htmlFor="followup-input" className="sr-only">
              Follow-up Question
            </label>
            <div className="flex items-end gap-2 rounded-xl border border-[#CBD5E1] bg-[#F8FAFC] px-3 py-2 transition-colors focus-within:border-[#2563EB] focus-within:bg-white focus-within:ring-2 focus-within:ring-[#2563EB]/15">
              <textarea
                id="followup-input"
                rows={1}
                value={followUp}
                onChange={(e) => setFollowUp(e.target.value)}
                onKeyDown={handleComposerKeyDown}
                placeholder={
                  activeIncident
                    ? 'Ask a follow-up question… (Enter to send, Shift+Enter for newline)'
                    : 'Select an incident above to ask follow-up questions…'
                }
                maxLength={4000}
                disabled={!activeIncident || sendingFollowUp || analyzing}
                className="max-h-28 min-h-[32px] flex-1 resize-y bg-transparent py-1 text-xs text-[#172B4D] placeholder:text-[#94A3B8] focus:outline-none disabled:cursor-not-allowed"
              />
              <button
                type="submit"
                aria-label="Send"
                disabled={!activeIncident || sendingFollowUp || analyzing || !followUp.trim()}
                className="inline-flex h-8 shrink-0 items-center justify-center gap-1.5 rounded-lg bg-[#2563EB] px-3 text-xs font-semibold text-white shadow-xs transition-colors hover:bg-[#1D4ED8] disabled:cursor-not-allowed disabled:opacity-50"
              >
                {sendingFollowUp ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                ) : (
                  <Send className="h-3.5 w-3.5" aria-hidden="true" />
                )}
                <span className="hidden sm:inline">{sendingFollowUp ? 'Sending…' : 'Send'}</span>
              </button>
            </div>
          </form>
        </section>

        {/* Column 3: Dedicated Right-Side Evidence & Citations Panel */}
        <aside
          aria-label="Evidence panel"
          className="flex shrink-0 flex-col border-t border-[#E2E8F0] bg-white xl:w-[296px] xl:border-t-0 xl:border-l 2xl:w-[320px]"
        >
          <button
            type="button"
            onClick={() => setMobileEvidenceOpen((v) => !v)}
            aria-expanded={mobileEvidenceOpen}
            className="flex w-full items-center justify-between gap-2 border-b border-[#E2E8F0] bg-[#F8FAFC] px-4 py-3 text-left xl:pointer-events-none"
          >
            <div className="flex items-center gap-2">
              <div className="flex h-7 w-7 items-center justify-center rounded-md bg-teal-50 text-[#0D9488]">
                <BookOpen className="h-3.5 w-3.5" aria-hidden="true" />
              </div>
              <div>
                <h2 className="text-xs font-semibold text-[#172B4D]">
                  Evidence &amp; Citations ({evidenceCount})
                </h2>
                <p className="text-[10px] text-[#64748B]">
                  Retrieved sources for this investigation
                </p>
              </div>
            </div>
            <span className="xl:hidden">
              {mobileEvidenceOpen ? (
                <ChevronUp className="h-4 w-4 text-[#64748B]" aria-hidden="true" />
              ) : (
                <ChevronDown className="h-4 w-4 text-[#64748B]" aria-hidden="true" />
              )}
            </span>
          </button>

          <div
            className={`flex-1 flex-col overflow-hidden ${
              mobileEvidenceOpen ? 'flex max-h-[65vh] xl:max-h-none' : 'hidden xl:flex'
            }`}
          >
            <div className="flex-1 overflow-y-auto p-3.5">
              {assistantMessages.length > 1 ? (
                <div className="mb-3">
                  <label
                    htmlFor="evidence-turn-select"
                    className="block text-[10px] font-semibold uppercase text-[#64748B]"
                  >
                    Response Turn
                  </label>
                  <select
                    id="evidence-turn-select"
                    value={activeEvidenceMessage?.id ?? ''}
                    onChange={(e) => {
                      setEvidenceMessageId(e.target.value);
                      setHighlightedSourceId(null);
                    }}
                    className="ops-input mt-1 px-2.5 py-1.5 text-[11px]"
                  >
                    {assistantMessages.map((m, idx) => (
                      <option key={m.id} value={m.id}>
                        Turn {idx + 1} · {m.citations.length} source(s) ·{' '}
                        {formatDateTime(m.created_at)}
                      </option>
                    ))}
                  </select>
                </div>
              ) : null}

              {highlightedSourceId ? (
                <div className="mb-2.5 flex items-center justify-between text-[11px]">
                  <span className="text-[#0F766E]">
                    Highlighted:{' '}
                    <span className="font-mono font-semibold">[{highlightedSourceId}]</span>
                  </span>
                  <button
                    type="button"
                    onClick={() => setHighlightedSourceId(null)}
                    className="font-medium text-[#2563EB] hover:underline"
                  >
                    Clear
                  </button>
                </div>
              ) : null}

              {activeEvidenceMessage ? (
                <CitationList
                  citations={activeEvidenceMessage.citations}
                  highlightedSourceId={highlightedSourceId}
                  defaultExpandFirst={false}
                />
              ) : (
                <div className="rounded-xl border border-dashed border-[#CBD5E1] bg-[#F8FAFC] px-4 py-8 text-center">
                  <BookOpen className="mx-auto h-5 w-5 text-[#94A3B8]" aria-hidden="true" />
                  <p className="mt-2 text-xs font-medium text-[#475569]">No sources retrieved yet</p>
                  <p className="mt-1 text-[11px] leading-relaxed text-[#64748B]">
                    Run an investigation to inspect verified [S1], [S2] knowledge-base citations
                    here.
                  </p>
                </div>
              )}
            </div>

            <div className="border-t border-[#E2E8F0] bg-[#F8FAFC]/70 p-3">
              <button
                type="button"
                onClick={() => navigate('/knowledge')}
                className="ops-btn-secondary w-full px-3 py-2 text-xs text-[#2563EB]"
              >
                View All Sources
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>
        </aside>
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
