import { ArrowLeft, FileText, Save, SearchCheck, Trash2 } from 'lucide-react';
import { useCallback, useEffect, useState, type FormEvent } from 'react';
import {
  deleteIncident,
  generateResolutionSummary,
  getConversationHistory,
  getIncident,
  updateIncident,
} from '../api/incidents';
import { IncidentStatusBadge, ModuleBadge, PriorityBadge } from '../components/common/Badges';
import { ConfirmDialog } from '../components/common/ConfirmDialog';
import {
  EmptyState,
  ErrorBanner,
  LoadingState,
  SuccessBanner,
} from '../components/common/FeedbackStates';
import { InvestigationCard } from '../components/investigation/InvestigationCard';
import { SummaryCard } from '../components/investigation/SummaryCard';
import { useAppRouter } from '../hooks/useRouter';
import { SAP_MODULES, type SAPModule } from '../types/common';
import {
  INCIDENT_PRIORITIES,
  INCIDENT_STATUSES,
  type AnalystMode,
  type ConversationMessageResponse,
  type IncidentPriority,
  type IncidentResponse,
  type IncidentStatus,
} from '../types/incident';
import { formatDateTime, formatPriorityLabel, formatStatusLabel } from '../utils/format';

export function IncidentDetailPage({ incidentId }: { incidentId: string }) {
  const { navigate } = useAppRouter();
  const [incident, setIncident] = useState<IncidentResponse | null>(null);
  const [messages, setMessages] = useState<ConversationMessageResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [statusVal, setStatusVal] = useState<IncidentStatus>('open');
  const [priorityVal, setPriorityVal] = useState<IncidentPriority>('medium');
  const [moduleVal, setModuleVal] = useState<SAPModule>('GENERAL');
  const [modeVal, setModeVal] = useState<AnalystMode>('junior_guided');
  const [notesVal, setNotesVal] = useState('');
  const [saving, setSaving] = useState(false);
  const [summarizing, setSummarizing] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const [incData, msgData] = await Promise.all([
          getIncident(incidentId, signal),
          getConversationHistory(incidentId, { limit: 100 }, signal),
        ]);
        setIncident(incData);
        setMessages(msgData.items);
        setStatusVal(incData.status);
        setPriorityVal(incData.priority);
        setModuleVal(incData.module);
        setModeVal(incData.analyst_mode);
        setNotesVal(incData.resolution_notes ?? '');
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        setError(err instanceof Error ? err.message : 'Unable to load incident details.');
      } finally {
        setLoading(false);
      }
    },
    [incidentId],
  );

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const handleSave = async (event: FormEvent) => {
    event.preventDefault();
    if (!incident || saving) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await updateIncident(incident.id, {
        status: statusVal,
        priority: priorityVal,
        module: moduleVal,
        analyst_mode: modeVal,
        resolution_notes: notesVal,
      });
      setIncident(updated);
      setNotice('Incident updated successfully.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update incident.');
    } finally {
      setSaving(false);
    }
  };

  const handleGenerateSummary = async () => {
    if (!incident || summarizing) return;
    setSummarizing(true);
    setError(null);
    setNotice(null);
    try {
      const res = await generateResolutionSummary(incident.id, {
        analyst_notes: notesVal.trim() || undefined,
      });
      setIncident({ ...incident, resolution_summary: res.summary });
      setNotice('Resolution summary generated and saved.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to generate resolution summary.');
    } finally {
      setSummarizing(false);
    }
  };

  const handleDelete = async () => {
    if (!incident || deleting) return;
    setDeleting(true);
    try {
      await deleteIncident(incident.id);
      navigate('/incidents');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete incident.');
      setDeleting(false);
      setDeleteOpen(false);
    }
  };

  if (loading) {
    return <LoadingState label="Loading incident details…" />;
  }

  if (!incident) {
    return (
      <div className="space-y-4">
        <button
          type="button"
          onClick={() => navigate('/incidents')}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-[#2563EB] hover:underline"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          Back to Incidents
        </button>
        <ErrorBanner title="Incident not found" message={error ?? 'This incident does not exist.'} />
      </div>
    );
  }

  const assistantMessages = messages.filter((m) => m.role === 'assistant');
  const latestAssistantId =
    assistantMessages.length > 0 ? assistantMessages[assistantMessages.length - 1].id : null;

  return (
    <div className="space-y-6">
      <div className="ops-card p-5">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0">
            <button
              type="button"
              onClick={() => navigate('/incidents')}
              className="inline-flex items-center gap-1 text-xs font-medium text-[#2563EB] hover:underline"
            >
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Back to Incidents
            </button>
            <h1 className="mt-2 break-words text-xl font-semibold tracking-tight text-[#172B4D]">
              {incident.title}
            </h1>
            <div className="mt-2.5 flex flex-wrap items-center gap-2 text-[11px] text-[#64748B]">
              <ModuleBadge module={incident.module} />
              <IncidentStatusBadge status={incident.status} />
              <PriorityBadge priority={incident.priority} />
              <span>Env: {incident.environment_label}</span>
              <span>· Created {formatDateTime(incident.created_at)}</span>
              <span>· Updated {formatDateTime(incident.updated_at)}</span>
            </div>
          </div>

          <div className="flex shrink-0 flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => navigate(`/investigate/${incident.id}`)}
              className="ops-btn-primary px-3.5 py-2 text-xs"
            >
              <SearchCheck className="h-3.5 w-3.5" aria-hidden="true" />
              Open in AI Investigation
            </button>
            <button
              type="button"
              onClick={() => setDeleteOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-red-200 bg-white px-3 py-2 text-xs font-medium text-[#DC2626] transition-colors hover:bg-red-50"
            >
              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
              Delete
            </button>
          </div>
        </div>
      </div>

      {notice ? <SuccessBanner message={notice} onDismiss={() => setNotice(null)} /> : null}
      {error ? (
        <ErrorBanner title="Action failed" message={error} onDismiss={() => setError(null)} />
      ) : null}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="min-w-0 space-y-5 lg:col-span-2">
          <section className="ops-card p-5">
            <h2 className="text-sm font-semibold text-[#172B4D]">Problem Description</h2>
            <p className="mt-2 whitespace-pre-wrap break-words text-sm leading-relaxed text-[#334155]">
              {incident.description}
            </p>
            {incident.error_codes.length > 0 ||
            incident.t_codes.length > 0 ||
            incident.dump_names.length > 0 ||
            incident.idoc_statuses.length > 0 ? (
              <div className="mt-4 flex flex-wrap gap-1.5 border-t border-[#E2E8F0] pt-3">
                {incident.error_codes.map((code) => (
                  <span
                    key={code}
                    className="rounded-md bg-red-50 px-2 py-0.5 font-mono text-[11px] font-medium text-[#B91C1C] ring-1 ring-inset ring-red-200"
                  >
                    Error: {code}
                  </span>
                ))}
                {incident.t_codes.map((tc) => (
                  <span
                    key={tc}
                    className="rounded-md bg-[#F1F5F9] px-2 py-0.5 font-mono text-[11px] font-medium text-[#17365D] ring-1 ring-inset ring-[#CBD5E1]"
                  >
                    T-Code: {tc}
                  </span>
                ))}
                {incident.dump_names.map((dump) => (
                  <span
                    key={dump}
                    className="rounded-md bg-amber-50 px-2 py-0.5 font-mono text-[11px] text-[#B45309] ring-1 ring-inset ring-amber-200"
                  >
                    Dump: {dump}
                  </span>
                ))}
                {incident.idoc_statuses.map((st) => (
                  <span
                    key={st}
                    className="rounded-md bg-teal-50 px-2 py-0.5 font-mono text-[11px] text-[#0F766E] ring-1 ring-inset ring-teal-200"
                  >
                    IDoc Status: {st}
                  </span>
                ))}
              </div>
            ) : null}
          </section>

          {incident.resolution_summary ? <SummaryCard summary={incident.resolution_summary} /> : null}

          <section className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-[#172B4D]">
                Conversation History ({messages.length})
              </h2>
              <button
                type="button"
                onClick={() => void handleGenerateSummary()}
                disabled={summarizing || messages.length === 0}
                title={
                  messages.length === 0
                    ? 'Run an AI investigation first to generate a grounded summary'
                    : undefined
                }
                className="ops-btn-secondary px-3 py-1.5 text-xs"
              >
                <FileText className="h-3.5 w-3.5" aria-hidden="true" />
                {summarizing ? 'Generating…' : 'Generate Summary'}
              </button>
            </div>

            {messages.length === 0 ? (
              <EmptyState
                icon={<SearchCheck className="h-5 w-5" aria-hidden="true" />}
                title="No investigation turns yet"
                description="Open this incident in the AI Investigation Workbench to run a grounded analysis."
                action={
                  <button
                    type="button"
                    onClick={() => navigate(`/investigate/${incident.id}`)}
                    className="ops-btn-primary px-3.5 py-2 text-xs"
                  >
                    Start Investigation
                  </button>
                }
              />
            ) : (
              <div className="space-y-3">
                {messages.map((msg) =>
                  msg.role === 'user' ? (
                    <div
                      key={msg.id}
                      className="rounded-xl border border-blue-200 bg-blue-50/70 px-4 py-3 text-xs text-[#172B4D]"
                    >
                      <p className="text-[10px] font-semibold tracking-wider text-[#2563EB] uppercase">
                        Analyst · {formatDateTime(msg.created_at)}
                      </p>
                      <p className="mt-1 whitespace-pre-wrap break-words leading-relaxed">
                        {msg.content}
                      </p>
                    </div>
                  ) : (
                    <InvestigationCard
                      key={msg.id}
                      message={msg}
                      isLatest={msg.id === latestAssistantId}
                    />
                  ),
                )}
              </div>
            )}
          </section>
        </div>

        <aside className="lg:sticky lg:top-20 lg:self-start">
          <form onSubmit={(e) => void handleSave(e)} className="ops-card space-y-4 p-5">
            <h2 className="text-sm font-semibold text-[#172B4D]">Update Incident</h2>

            <div>
              <label htmlFor="edit-status" className="block text-xs font-semibold text-[#172B4D]">
                Status
              </label>
              <select
                id="edit-status"
                value={statusVal}
                onChange={(e) => setStatusVal(e.target.value as IncidentStatus)}
                className="ops-input mt-1 px-3 py-2 text-xs"
              >
                {INCIDENT_STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {formatStatusLabel(s)}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="edit-priority" className="block text-xs font-semibold text-[#172B4D]">
                Priority
              </label>
              <select
                id="edit-priority"
                value={priorityVal}
                onChange={(e) => setPriorityVal(e.target.value as IncidentPriority)}
                className="ops-input mt-1 px-3 py-2 text-xs"
              >
                {INCIDENT_PRIORITIES.map((p) => (
                  <option key={p} value={p}>
                    {formatPriorityLabel(p)}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="edit-module" className="block text-xs font-semibold text-[#172B4D]">
                SAP Module
              </label>
              <select
                id="edit-module"
                value={moduleVal}
                onChange={(e) => setModuleVal(e.target.value as SAPModule)}
                className="ops-input mt-1 px-3 py-2 text-xs"
              >
                {SAP_MODULES.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="edit-mode" className="block text-xs font-semibold text-[#172B4D]">
                Investigation Mode
              </label>
              <select
                id="edit-mode"
                value={modeVal}
                onChange={(e) => setModeVal(e.target.value as AnalystMode)}
                className="ops-input mt-1 px-3 py-2 text-xs"
              >
                <option value="junior_guided">Junior Guided</option>
                <option value="senior_concise">Senior Concise</option>
              </select>
            </div>

            <div>
              <label htmlFor="edit-notes" className="block text-xs font-semibold text-[#172B4D]">
                Resolution Notes
              </label>
              <textarea
                id="edit-notes"
                rows={4}
                value={notesVal}
                onChange={(e) => setNotesVal(e.target.value)}
                maxLength={4000}
                placeholder="Document findings confirmed manually in SAP…"
                className="ops-input mt-1 px-3 py-2 text-xs"
              />
            </div>

            <button type="submit" disabled={saving} className="ops-btn-navy w-full px-4 py-2 text-xs">
              <Save className="h-3.5 w-3.5" aria-hidden="true" />
              {saving ? 'Saving…' : 'Save Changes'}
            </button>
          </form>
        </aside>
      </div>

      <ConfirmDialog
        open={deleteOpen}
        title="Delete incident?"
        description={`This permanently deletes "${incident.title}" and all ${messages.length} conversation message(s) from MongoDB.`}
        confirmLabel="Delete Incident"
        busy={deleting}
        onConfirm={() => void handleDelete()}
        onCancel={() => {
          if (!deleting) setDeleteOpen(false);
        }}
      />
    </div>
  );
}
