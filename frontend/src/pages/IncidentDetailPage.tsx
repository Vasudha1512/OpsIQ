import {
  ArrowLeft,
  FileText,
  Save,
  SearchCheck,
  Trash2,
} from 'lucide-react';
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
          className="inline-flex items-center gap-1.5 text-xs font-medium text-[#0a6ed1] hover:underline"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          Back to Incidents
        </button>
        <ErrorBanner title="Incident not found" message={error ?? 'This incident does not exist.'} />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 border-b border-slate-200 pb-5 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <button
            type="button"
            onClick={() => navigate('/incidents')}
            className="inline-flex items-center gap-1 text-xs font-medium text-[#0a6ed1] hover:underline"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Incidents
          </button>
          <h1 className="mt-2 text-xl font-semibold tracking-tight text-slate-900">
            {incident.title}
          </h1>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
            <ModuleBadge module={incident.module} />
            <IncidentStatusBadge status={incident.status} />
            <PriorityBadge priority={incident.priority} />
            <span>Environment: {incident.environment_label}</span>
            <span>· Created {formatDateTime(incident.created_at)}</span>
            <span>· Updated {formatDateTime(incident.updated_at)}</span>
          </div>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => navigate(`/investigate/${incident.id}`)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#0a6ed1] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#085caf]"
          >
            <SearchCheck className="h-3.5 w-3.5" aria-hidden="true" />
            Open in AI Investigation
          </button>
          <button
            type="button"
            onClick={() => setDeleteOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 bg-white px-3 py-2 text-xs font-medium text-rose-700 hover:bg-rose-50"
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
            Delete
          </button>
        </div>
      </div>

      {notice ? <SuccessBanner message={notice} onDismiss={() => setNotice(null)} /> : null}
      {error ? <ErrorBanner title="Action failed" message={error} onDismiss={() => setError(null)} /> : null}

      <div className="grid gap-6 lg:grid-cols-3">
        {/* Description + tokens + summary + history */}
        <div className="space-y-5 lg:col-span-2">
          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
            <h2 className="text-sm font-semibold text-slate-900">Problem Description</h2>
            <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-slate-700">
              {incident.description}
            </p>
            <div className="mt-4 flex flex-wrap gap-1.5 border-t border-slate-100 pt-3">
              {incident.error_codes.map((code) => (
                <span
                  key={code}
                  className="rounded bg-rose-50 px-2 py-0.5 font-mono text-[11px] font-medium text-rose-700 ring-1 ring-inset ring-rose-200"
                >
                  Error: {code}
                </span>
              ))}
              {incident.t_codes.map((tc) => (
                <span
                  key={tc}
                  className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-700 ring-1 ring-inset ring-slate-200"
                >
                  T-Code: {tc}
                </span>
              ))}
              {incident.dump_names.map((dump) => (
                <span
                  key={dump}
                  className="rounded bg-amber-50 px-2 py-0.5 font-mono text-[11px] text-amber-800 ring-1 ring-inset ring-amber-200"
                >
                  Dump: {dump}
                </span>
              ))}
              {incident.idoc_statuses.map((st) => (
                <span
                  key={st}
                  className="rounded bg-sky-50 px-2 py-0.5 font-mono text-[11px] text-sky-800 ring-1 ring-inset ring-sky-200"
                >
                  IDoc Status: {st}
                </span>
              ))}
            </div>
          </section>

          {incident.resolution_summary ? (
            <SummaryCard summary={incident.resolution_summary} />
          ) : null}

          <section className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">
                Conversation History ({messages.length})
              </h2>
              <button
                type="button"
                onClick={() => void handleGenerateSummary()}
                disabled={summarizing}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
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
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[#0a6ed1] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#085caf]"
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
                      className="rounded-xl border border-sky-200 bg-sky-50/70 px-4 py-3 text-xs text-slate-800"
                    >
                      <p className="text-[10px] font-semibold uppercase text-[#0a6ed1]">
                        Analyst · {formatDateTime(msg.created_at)}
                      </p>
                      <p className="mt-1 whitespace-pre-wrap">{msg.content}</p>
                    </div>
                  ) : (
                    <InvestigationCard key={msg.id} message={msg} />
                  ),
                )}
              </div>
            )}
          </section>
        </div>

        {/* Metadata Update Form */}
        <aside>
          <form
            onSubmit={(e) => void handleSave(e)}
            className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs"
          >
            <h2 className="text-sm font-semibold text-slate-900">Update Incident</h2>

            <div>
              <label htmlFor="edit-status" className="block text-xs font-medium text-slate-700">
                Status
              </label>
              <select
                id="edit-status"
                value={statusVal}
                onChange={(e) => setStatusVal(e.target.value as IncidentStatus)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 focus:border-[#0a6ed1] focus:outline-none"
              >
                {INCIDENT_STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {formatStatusLabel(s)}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="edit-priority" className="block text-xs font-medium text-slate-700">
                Priority
              </label>
              <select
                id="edit-priority"
                value={priorityVal}
                onChange={(e) => setPriorityVal(e.target.value as IncidentPriority)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 focus:border-[#0a6ed1] focus:outline-none"
              >
                {INCIDENT_PRIORITIES.map((p) => (
                  <option key={p} value={p}>
                    {formatPriorityLabel(p)}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="edit-module" className="block text-xs font-medium text-slate-700">
                SAP Module
              </label>
              <select
                id="edit-module"
                value={moduleVal}
                onChange={(e) => setModuleVal(e.target.value as SAPModule)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 focus:border-[#0a6ed1] focus:outline-none"
              >
                {SAP_MODULES.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="edit-mode" className="block text-xs font-medium text-slate-700">
                Investigation Mode
              </label>
              <select
                id="edit-mode"
                value={modeVal}
                onChange={(e) => setModeVal(e.target.value as AnalystMode)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 focus:border-[#0a6ed1] focus:outline-none"
              >
                <option value="junior_guided">Junior Guided</option>
                <option value="senior_concise">Senior Concise</option>
              </select>
            </div>

            <div>
              <label htmlFor="edit-notes" className="block text-xs font-medium text-slate-700">
                Resolution Notes
              </label>
              <textarea
                id="edit-notes"
                rows={4}
                value={notesVal}
                onChange={(e) => setNotesVal(e.target.value)}
                maxLength={4000}
                placeholder="Document findings confirmed manually in SAP…"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs text-slate-900 focus:border-[#0a6ed1] focus:outline-none"
              />
            </div>

            <button
              type="submit"
              disabled={saving}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-[#0f1f38] px-4 py-2 text-xs font-semibold text-white hover:bg-[#1a3052] disabled:opacity-60"
            >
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
