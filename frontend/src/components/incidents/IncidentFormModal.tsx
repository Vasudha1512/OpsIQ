import { useState, type FormEvent } from 'react';
import { createIncident } from '../../api/incidents';
import { SAP_MODULES, type SAPModule } from '../../types/common';
import {
  INCIDENT_PRIORITIES,
  type AnalystMode,
  type IncidentPriority,
  type IncidentResponse,
} from '../../types/incident';
import { formatPriorityLabel } from '../../utils/format';
import { validateIncidentForm, type IncidentFormErrors } from '../../utils/validation';
import { ErrorBanner } from '../common/FeedbackStates';
import { Modal } from '../common/Modal';

interface IncidentFormModalProps {
  open: boolean;
  onClose: () => void;
  onCreated: (incident: IncidentResponse) => void;
}

export function IncidentFormModal({ open, onClose, onCreated }: IncidentFormModalProps) {
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [module, setModule] = useState<SAPModule | ''>('');
  const [priority, setPriority] = useState<IncidentPriority>('medium');
  const [analystMode, setAnalystMode] = useState<AnalystMode>('junior_guided');
  const [envLabel, setEnvLabel] = useState('NON-CONNECTED');
  const [fieldErrors, setFieldErrors] = useState<IncidentFormErrors>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const resetForm = () => {
    setTitle('');
    setDescription('');
    setModule('');
    setPriority('medium');
    setAnalystMode('junior_guided');
    setEnvLabel('NON-CONNECTED');
    setFieldErrors({});
    setSubmitError(null);
  };

  const handleClose = () => {
    if (submitting) return;
    resetForm();
    onClose();
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (submitting) return;

    const errors = validateIncidentForm({ title, description, environment_label: envLabel });
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) {
      return;
    }

    setSubmitting(true);
    setSubmitError(null);
    try {
      const created = await createIncident({
        title: title.trim(),
        description: description.trim(),
        module: module || null,
        priority,
        analyst_mode: analystMode,
        environment_label: envLabel.trim() || 'NON-CONNECTED',
      });
      resetForm();
      onCreated(created);
    } catch (err) {
      setSubmitError(
        err instanceof Error ? err.message : 'Unable to create incident. Please try again.',
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      open={open}
      title="Create SAP Support Incident"
      subtitle="OpsIQ automatically parses SAP error codes, T-codes, IDoc statuses, and module hints."
      onClose={handleClose}
      size="lg"
    >
      <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4" noValidate>
        {submitError ? <ErrorBanner title="Could not create incident" message={submitError} /> : null}

        <div>
          <label htmlFor="inc-title" className="block text-xs font-medium text-slate-700">
            Incident Title <span className="text-rose-600">*</span>
          </label>
          <input
            id="inc-title"
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g., MIGO goods issue fails with M7 021"
            maxLength={200}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#0a6ed1] focus:outline-none focus:ring-2 focus:ring-[#0a6ed1]/20"
            aria-invalid={Boolean(fieldErrors.title)}
          />
          {fieldErrors.title ? (
            <p className="mt-1 text-xs text-rose-600">{fieldErrors.title}</p>
          ) : null}
        </div>

        <div>
          <label htmlFor="inc-desc" className="block text-xs font-medium text-slate-700">
            Error Message &amp; Description <span className="text-rose-600">*</span>
          </label>
          <textarea
            id="inc-desc"
            rows={4}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Paste the SAP error message, transaction context, plant/company code, and observed symptoms..."
            maxLength={8000}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#0a6ed1] focus:outline-none focus:ring-2 focus:ring-[#0a6ed1]/20"
            aria-invalid={Boolean(fieldErrors.description)}
          />
          {fieldErrors.description ? (
            <p className="mt-1 text-xs text-rose-600">{fieldErrors.description}</p>
          ) : null}
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="inc-module" className="block text-xs font-medium text-slate-700">
              SAP Module <span className="text-slate-400">(optional — auto-inferred)</span>
            </label>
            <select
              id="inc-module"
              value={module}
              onChange={(e) => setModule(e.target.value as SAPModule | '')}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#0a6ed1] focus:outline-none focus:ring-2 focus:ring-[#0a6ed1]/20"
            >
              <option value="">Auto-detect from text</option>
              {SAP_MODULES.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="inc-priority" className="block text-xs font-medium text-slate-700">
              Priority
            </label>
            <select
              id="inc-priority"
              value={priority}
              onChange={(e) => setPriority(e.target.value as IncidentPriority)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#0a6ed1] focus:outline-none focus:ring-2 focus:ring-[#0a6ed1]/20"
            >
              {INCIDENT_PRIORITIES.map((p) => (
                <option key={p} value={p}>
                  {formatPriorityLabel(p)}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="inc-mode" className="block text-xs font-medium text-slate-700">
              Default Investigation Mode
            </label>
            <select
              id="inc-mode"
              value={analystMode}
              onChange={(e) => setAnalystMode(e.target.value as AnalystMode)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#0a6ed1] focus:outline-none focus:ring-2 focus:ring-[#0a6ed1]/20"
            >
              <option value="junior_guided">Junior Guided (educational context)</option>
              <option value="senior_concise">Senior Concise (high-signal)</option>
            </select>
          </div>

          <div>
            <label htmlFor="inc-env" className="block text-xs font-medium text-slate-700">
              Environment Label <span className="text-slate-400">(metadata only)</span>
            </label>
            <input
              id="inc-env"
              type="text"
              value={envLabel}
              onChange={(e) => setEnvLabel(e.target.value)}
              maxLength={40}
              placeholder="DEV / QAS / PRD (non-connected)"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-[#0a6ed1] focus:outline-none focus:ring-2 focus:ring-[#0a6ed1]/20"
            />
            {fieldErrors.environment_label ? (
              <p className="mt-1 text-xs text-rose-600">{fieldErrors.environment_label}</p>
            ) : null}
          </div>
        </div>

        <div className="flex items-center justify-end gap-2.5 border-t border-slate-100 pt-4">
          <button
            type="button"
            onClick={handleClose}
            disabled={submitting}
            className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={submitting}
            className="rounded-lg bg-[#0a6ed1] px-4 py-2 text-xs font-semibold text-white shadow-xs transition-colors hover:bg-[#085caf] disabled:cursor-not-allowed disabled:opacity-60"
          >
            {submitting ? 'Creating…' : 'Create Incident'}
          </button>
        </div>
      </form>
    </Modal>
  );
}
