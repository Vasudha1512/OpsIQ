import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ClipboardCheck,
  Copy,
  Lightbulb,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import { useState } from 'react';
import type { ConversationMessageResponse } from '../../types/incident';
import { formatDateTime, formatModeLabel } from '../../utils/format';
import { EvidenceBadge } from '../common/Badges';
import { CitationList } from './CitationList';

const LIKELIHOOD_STYLES: Record<'low' | 'medium' | 'high', string> = {
  high: 'bg-rose-50 text-rose-700 ring-rose-200',
  medium: 'bg-amber-50 text-amber-800 ring-amber-200',
  low: 'bg-slate-100 text-slate-700 ring-slate-200',
};

function CitationChips({
  sourceIds,
  onSelect,
}: {
  sourceIds: string[];
  onSelect: (id: string) => void;
}) {
  if (sourceIds.length === 0) return null;
  return (
    <span className="inline-flex flex-wrap gap-1 align-middle">
      {sourceIds.map((id) => (
        <button
          key={id}
          type="button"
          onClick={() => onSelect(id)}
          className="rounded bg-[#0f1f38]/10 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#0f1f38] hover:bg-[#0a6ed1] hover:text-white"
          title={`View retrieved source ${id}`}
        >
          [{id}]
        </button>
      ))}
    </span>
  );
}

export function InvestigationCard({ message }: { message: ConversationMessageResponse }) {
  const [checkedSteps, setCheckedSteps] = useState<Record<number, boolean>>({});
  const [highlightedSource, setHighlightedSource] = useState<string | null>(null);
  const [copiedEscalation, setCopiedEscalation] = useState(false);

  const data = message.structured_response;
  if (!data) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-4 text-xs text-slate-700 shadow-xs">
        {message.content}
      </div>
    );
  }

  const isInsufficient = data.insufficient_evidence || message.evidence_status === 'insufficient';
  const validation = message.validation_report;
  const hasAuditWarnings = Boolean(
    validation &&
      (validation.removed_invalid_citations.length > 0 ||
        validation.removed_unverified_t_codes.length > 0 ||
        validation.removed_unverified_error_codes.length > 0 ||
        validation.flagged_sap_note_mentions.length > 0),
  );

  const modelName =
    typeof message.model_info.model === 'string' ? message.model_info.model : undefined;
  const latencyMs =
    typeof message.model_info.latency_ms === 'number' ? message.model_info.latency_ms : undefined;
  const retrievedCount =
    typeof message.model_info.retrieved_chunks === 'number'
      ? message.model_info.retrieved_chunks
      : undefined;

  const handleCopyEscalation = async () => {
    if (!data.escalation_notes) return;
    try {
      await navigator.clipboard.writeText(data.escalation_notes);
      setCopiedEscalation(true);
      window.setTimeout(() => setCopiedEscalation(false), 2000);
    } catch {
      // Clipboard API may be unavailable in restricted environments.
    }
  };

  return (
    <article className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
      {/* Header strip */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-5 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-semibold text-slate-900">OpsIQ Grounded Analysis</span>
          {message.evidence_status ? <EvidenceBadge status={message.evidence_status} /> : null}
          <span className="rounded bg-white px-2 py-0.5 text-[11px] font-medium text-slate-600 ring-1 ring-inset ring-slate-200">
            {formatModeLabel(message.analyst_mode)}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
          {modelName ? <span className="font-mono">{modelName}</span> : null}
          {latencyMs !== undefined ? <span>· {(latencyMs / 1000).toFixed(1)}s</span> : null}
          {retrievedCount !== undefined ? <span>· {retrievedCount} chunk(s) checked</span> : null}
          <span>· {formatDateTime(message.created_at)}</span>
        </div>
      </div>

      <div className="space-y-5 p-5">
        {/* Insufficient evidence alert */}
        {isInsufficient ? (
          <div
            role="alert"
            className="flex items-start gap-3 rounded-lg border border-rose-200 bg-rose-50 p-4 text-xs text-rose-900"
          >
            <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" aria-hidden="true" />
            <div>
              <p className="font-semibold">Insufficient knowledge-base evidence</p>
              <p className="mt-1 leading-relaxed text-rose-800">{data.summary}</p>
              <p className="mt-1.5 text-[11px] text-rose-700">
                OpsIQ did not fabricate root causes or troubleshooting steps. Upload relevant
                runbooks in the Knowledge Base or gather SAP logs manually before escalating.
              </p>
            </div>
          </div>
        ) : (
          /* Problem understanding */
          <section aria-label="Problem understanding">
            <h3 className="text-xs font-semibold tracking-wide text-slate-500 uppercase">
              Problem Understanding
            </h3>
            <p className="mt-1.5 text-sm leading-relaxed text-slate-800">{data.summary}</p>
          </section>
        )}

        {/* Confirmed / Documented Facts */}
        {data.documented_facts.length > 0 ? (
          <section aria-label="Documented facts">
            <div className="flex items-center gap-1.5">
              <CheckCircle2 className="h-4 w-4 text-emerald-600" aria-hidden="true" />
              <h3 className="text-xs font-semibold tracking-wide text-slate-700 uppercase">
                Confirmed Facts (from retrieved sources)
              </h3>
            </div>
            <ul className="mt-2.5 space-y-2">
              {data.documented_facts.map((fact, idx) => (
                <li
                  key={idx}
                  className="flex items-start gap-2 rounded-lg border border-emerald-100 bg-emerald-50/40 px-3.5 py-2.5 text-xs leading-relaxed text-slate-800"
                >
                  <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-500" />
                  <div className="space-x-1.5">
                    <span>{fact.statement}</span>
                    <CitationChips
                      sourceIds={fact.source_ids}
                      onSelect={(id) => setHighlightedSource(id)}
                    />
                  </div>
                </li>
              ))}
            </ul>
          </section>
        ) : null}

        {/* Possible Hypotheses */}
        {data.likely_causes.length > 0 ? (
          <section aria-label="Possible hypotheses">
            <div className="flex flex-wrap items-center gap-2">
              <Lightbulb className="h-4 w-4 text-amber-600" aria-hidden="true" />
              <h3 className="text-xs font-semibold tracking-wide text-slate-700 uppercase">
                Possible Hypotheses
              </h3>
              <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-800 ring-1 ring-inset ring-amber-200">
                Not confirmed facts — verify manually
              </span>
            </div>
            <div className="mt-2.5 grid gap-2.5 sm:grid-cols-2">
              {data.likely_causes.map((cause, idx) => (
                <div
                  key={idx}
                  className="rounded-lg border border-slate-200 bg-slate-50/50 p-3.5"
                >
                  <div className="flex items-start justify-between gap-2">
                    <p className="text-xs font-semibold text-slate-900">{cause.hypothesis}</p>
                    <span
                      className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ring-1 ring-inset ${LIKELIHOOD_STYLES[cause.likelihood]}`}
                    >
                      {cause.likelihood}
                    </span>
                  </div>
                  <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
                    {cause.rationale}{' '}
                    <CitationChips
                      sourceIds={cause.source_ids}
                      onSelect={(id) => setHighlightedSource(id)}
                    />
                  </p>
                </div>
              ))}
            </div>
          </section>
        ) : null}

        {/* Recommended Read-Only Investigation Steps */}
        {data.investigation_steps.length > 0 ? (
          <section aria-label="Recommended investigation steps">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1.5">
                <ClipboardCheck className="h-4 w-4 text-[#0a6ed1]" aria-hidden="true" />
                <h3 className="text-xs font-semibold tracking-wide text-slate-700 uppercase">
                  Recommended Investigation Steps
                </h3>
              </div>
              <span className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-500">
                <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
                Read-only · Human validation required
              </span>
            </div>
            <ol className="mt-2.5 space-y-2.5">
              {data.investigation_steps.map((step) => {
                const done = Boolean(checkedSteps[step.step_number]);
                return (
                  <li
                    key={step.step_number}
                    className={`rounded-lg border p-3.5 transition-colors ${
                      done
                        ? 'border-emerald-200 bg-emerald-50/40'
                        : 'border-slate-200 bg-white'
                    }`}
                  >
                    <div className="flex items-start gap-3">
                      <input
                        type="checkbox"
                        checked={done}
                        onChange={() =>
                          setCheckedSteps((prev) => ({
                            ...prev,
                            [step.step_number]: !done,
                          }))
                        }
                        aria-label={`Mark step ${step.step_number} completed`}
                        className="mt-0.5 h-4 w-4 rounded border-slate-300 text-[#0a6ed1] focus:ring-[#0a6ed1]"
                      />
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-[11px] font-semibold text-slate-500">
                            Step {step.step_number}
                          </span>
                          {step.t_code ? (
                            <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-800 ring-1 ring-inset ring-slate-200">
                              {step.t_code}
                            </span>
                          ) : null}
                          <span className="rounded bg-sky-50 px-1.5 py-0.5 text-[10px] font-medium text-[#0a6ed1]">
                            Read-only
                          </span>
                          <CitationChips
                            sourceIds={step.source_ids}
                            onSelect={(id) => setHighlightedSource(id)}
                          />
                        </div>
                        <p
                          className={`mt-1 text-xs font-medium ${done ? 'text-slate-500 line-through' : 'text-slate-900'}`}
                        >
                          {step.action}
                        </p>
                        <p className="mt-1 text-[11px] leading-relaxed text-slate-600">
                          <span className="font-semibold text-slate-700">Why it matters:</span>{' '}
                          {step.why_it_matters}
                        </p>
                      </div>
                    </div>
                  </li>
                );
              })}
            </ol>
          </section>
        ) : null}

        {/* Verified SAP Codes */}
        {data.supported_error_codes.length > 0 || data.supported_t_codes.length > 0 ? (
          <section className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-4 text-xs">
            <span className="font-semibold text-slate-600">Evidence-backed SAP codes:</span>
            {data.supported_error_codes.map((code) => (
              <span
                key={code}
                className="rounded bg-rose-50 px-2 py-0.5 font-mono text-[11px] font-semibold text-rose-700 ring-1 ring-inset ring-rose-200"
              >
                {code}
              </span>
            ))}
            {data.supported_t_codes.map((tc) => (
              <span
                key={tc}
                className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-medium text-slate-700 ring-1 ring-inset ring-slate-200"
              >
                {tc}
              </span>
            ))}
          </section>
        ) : null}

        {/* Knowledge Gaps */}
        {data.knowledge_gaps.length > 0 ? (
          <section className="rounded-lg border border-amber-200 bg-amber-50/70 p-3.5 text-xs text-amber-950">
            <h3 className="font-semibold">Knowledge Gaps / Missing Information</h3>
            <ul className="mt-1.5 list-disc space-y-1 pl-4 text-amber-900">
              {data.knowledge_gaps.map((gap, idx) => (
                <li key={idx}>{gap}</li>
              ))}
            </ul>
          </section>
        ) : null}

        {/* Escalation Notes */}
        {data.escalation_notes ? (
          <section className="rounded-lg border border-slate-200 bg-slate-50 p-3.5">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-xs font-semibold text-slate-700">Escalation / Handoff Notes</h3>
              <button
                type="button"
                onClick={() => void handleCopyEscalation()}
                className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
              >
                {copiedEscalation ? (
                  <>
                    <Check className="h-3 w-3 text-emerald-600" aria-hidden="true" />
                    Copied
                  </>
                ) : (
                  <>
                    <Copy className="h-3 w-3" aria-hidden="true" />
                    Copy
                  </>
                )}
              </button>
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-slate-700">{data.escalation_notes}</p>
          </section>
        ) : null}

        {/* Evidence & Citations */}
        <section aria-label="Evidence and citations" className="border-t border-slate-200 pt-4">
          <div className="mb-2.5 flex items-center justify-between">
            <h3 className="text-xs font-semibold tracking-wide text-slate-700 uppercase">
              Evidence &amp; Citations ({message.citations.length})
            </h3>
            {highlightedSource ? (
              <button
                type="button"
                onClick={() => setHighlightedSource(null)}
                className="text-[11px] font-medium text-[#0a6ed1] hover:underline"
              >
                Clear highlight
              </button>
            ) : null}
          </div>
          <CitationList citations={message.citations} highlightedSourceId={highlightedSource} />
        </section>

        {/* Citation validation audit (shown when guardrails stripped/flagged anything) */}
        {hasAuditWarnings && validation ? (
          <details className="rounded-lg border border-amber-200 bg-amber-50/40 px-3.5 py-2.5 text-xs">
            <summary className="cursor-pointer font-semibold text-amber-900">
              Guardrail Audit: unverified references were automatically removed or flagged
            </summary>
            <div className="mt-2 space-y-1 text-[11px] text-amber-900">
              {validation.removed_invalid_citations.length > 0 ? (
                <p>Removed invalid citations: {validation.removed_invalid_citations.join(', ')}</p>
              ) : null}
              {validation.removed_unverified_t_codes.length > 0 ? (
                <p>Removed unverified T-codes: {validation.removed_unverified_t_codes.join(', ')}</p>
              ) : null}
              {validation.removed_unverified_error_codes.length > 0 ? (
                <p>
                  Removed unverified error codes:{' '}
                  {validation.removed_unverified_error_codes.join(', ')}
                </p>
              ) : null}
              {validation.flagged_sap_note_mentions.length > 0 ? (
                <p>
                  Flagged unverified SAP Note mentions:{' '}
                  {validation.flagged_sap_note_mentions.join(', ')}
                </p>
              ) : null}
            </div>
          </details>
        ) : null}

        {/* Human validation & read-only disclaimer */}
        <footer className="flex items-start gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-[11px] text-slate-600">
          <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" aria-hidden="true" />
          <p>
            <span className="font-semibold text-slate-700">Human validation required:</span> These
            findings are AI-assisted, read-only suggestions grounded in retrieved sources. OpsIQ
            never executes SAP transactions. Verify manually in your SAP environment.
          </p>
        </footer>
      </div>
    </article>
  );
}
