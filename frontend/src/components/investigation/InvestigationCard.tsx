import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ClipboardCheck,
  Copy,
  Lightbulb,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { useState, type ReactNode } from 'react';
import type { ConversationMessageResponse } from '../../types/incident';
import { formatDateTime, formatModeLabel } from '../../utils/format';
import { EvidenceBadge } from '../common/Badges';
import { CitationList } from './CitationList';

const LIKELIHOOD_STYLES: Record<'low' | 'medium' | 'high', string> = {
  high: 'bg-red-50 text-[#B91C1C] ring-red-200',
  medium: 'bg-amber-50 text-[#B45309] ring-amber-200',
  low: 'bg-slate-100 text-[#475569] ring-[#CBD5E1]',
};

type SectionKey = 'facts' | 'hypotheses' | 'steps' | 'gaps' | 'escalation' | 'audit';

function CollapsibleSection({
  title,
  icon,
  count,
  badge,
  expanded,
  onToggle,
  headerActions,
  tone = 'default',
  ariaLabel,
  children,
}: {
  title: string;
  icon?: ReactNode;
  count?: number;
  badge?: ReactNode;
  expanded: boolean;
  onToggle: () => void;
  headerActions?: ReactNode;
  tone?: 'default' | 'amber';
  ariaLabel?: string;
  children: ReactNode;
}) {
  const containerClass =
    tone === 'amber'
      ? 'rounded-lg border border-amber-200 bg-[#FFFBEB]/80'
      : 'rounded-lg border border-[#E2E8F0] bg-[#F8FAFC]/60';
  const titleClass = tone === 'amber' ? 'text-amber-900' : 'text-[#172B4D]';

  return (
    <section aria-label={ariaLabel ?? title} className={`overflow-hidden ${containerClass}`}>
      <div className="flex items-center justify-between gap-2 px-3 py-2">
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={expanded}
          className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5 text-left"
        >
          {icon}
          <h3 className={`text-[11px] font-semibold tracking-wide uppercase ${titleClass}`}>
            {title}
          </h3>
          {count !== undefined ? (
            <span className="tabular-nums rounded-full bg-white px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#475569] ring-1 ring-inset ring-[#E2E8F0]">
              {count}
            </span>
          ) : null}
          {badge}
          <span className="ml-auto shrink-0 text-[#64748B]">
            {expanded ? (
              <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
            )}
          </span>
        </button>
        {headerActions}
      </div>

      {expanded ? (
        <div className={`border-t px-3 py-2.5 ${tone === 'amber' ? 'border-amber-200/80' : 'border-[#E2E8F0] bg-white'}`}>
          {children}
        </div>
      ) : null}
    </section>
  );
}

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
          className="rounded bg-[#17365D]/10 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#17365D] transition-colors hover:bg-[#0D9488] hover:text-white"
          title={`View retrieved source ${id}`}
        >
          [{id}]
        </button>
      ))}
    </span>
  );
}

interface InvestigationCardProps {
  message: ConversationMessageResponse;
  onSelectCitation?: (messageId: string, sourceId: string) => void;
  showInlineCitations?: boolean;
  isActiveEvidenceSource?: boolean;
  onFocusEvidence?: (messageId: string) => void;
  isLatest?: boolean;
  defaultExpanded?: boolean;
}

export function InvestigationCard({
  message,
  onSelectCitation,
  showInlineCitations = true,
  isActiveEvidenceSource = false,
  onFocusEvidence,
  isLatest = true,
  defaultExpanded,
}: InvestigationCardProps) {
  const [checkedSteps, setCheckedSteps] = useState<Record<number, boolean>>({});
  const [inlineHighlight, setInlineHighlight] = useState<string | null>(null);
  const [copiedEscalation, setCopiedEscalation] = useState(false);

  const initialOpenState = (): Record<SectionKey, boolean> => {
    if (defaultExpanded !== undefined) {
      return {
        facts: defaultExpanded,
        hypotheses: defaultExpanded,
        steps: defaultExpanded,
        gaps: false,
        escalation: false,
        audit: false,
      };
    }
    // Latest turn keeps Recommended Investigation Steps visible by default for immediate action,
    // while keeping other long sections compactly collapsible to cut excessive scrolling.
    return {
      facts: false,
      hypotheses: false,
      steps: isLatest,
      gaps: false,
      escalation: false,
      audit: false,
    };
  };

  const [openSections, setOpenSections] = useState<Record<SectionKey, boolean>>(initialOpenState);

  const toggleSection = (key: SectionKey) => {
    setOpenSections((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const data = message.structured_response;
  if (!data) {
    return (
      <div className="ops-card px-3.5 py-2.5 text-xs text-[#334155]">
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

  const availableKeys: SectionKey[] = [];
  if (data.documented_facts.length > 0) availableKeys.push('facts');
  if (data.likely_causes.length > 0) availableKeys.push('hypotheses');
  if (data.investigation_steps.length > 0) availableKeys.push('steps');
  if (data.knowledge_gaps.length > 0) availableKeys.push('gaps');
  if (data.escalation_notes) availableKeys.push('escalation');
  if (hasAuditWarnings && validation) availableKeys.push('audit');

  const allExpanded = availableKeys.length > 0 && availableKeys.every((k) => openSections[k]);
  const handleToggleAll = () => {
    const next = !allExpanded;
    setOpenSections({
      facts: next,
      hypotheses: next,
      steps: next,
      gaps: next,
      escalation: next,
      audit: next,
    });
  };

  const modelName =
    typeof message.model_info.model === 'string' ? message.model_info.model : undefined;
  const latencyMs =
    typeof message.model_info.latency_ms === 'number' ? message.model_info.latency_ms : undefined;
  const retrievedCount =
    typeof message.model_info.retrieved_chunks === 'number'
      ? message.model_info.retrieved_chunks
      : undefined;

  const handleChipClick = (sourceId: string) => {
    if (onSelectCitation) {
      onSelectCitation(message.id, sourceId);
    } else {
      setInlineHighlight(sourceId);
    }
  };

  const handleCopyEscalation = async () => {
    if (!data.escalation_notes) return;
    try {
      await navigator.clipboard.writeText(data.escalation_notes);
      setCopiedEscalation(true);
      window.setTimeout(() => setCopiedEscalation(false), 2000);
    } catch {
      // Clipboard API may be unavailable.
    }
  };

  return (
    <div className="flex items-start gap-2 sm:gap-2.5">
      <div
        aria-hidden="true"
        className="mt-0.5 hidden h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[#17365D] text-white shadow-xs sm:flex"
      >
        <Sparkles className="h-3.5 w-3.5" />
      </div>

      <article
        className={`ops-card min-w-0 flex-1 overflow-hidden rounded-2xl rounded-tl-md transition-shadow ${
          isActiveEvidenceSource ? 'ring-1 ring-[#0D9488]/35' : ''
        }`}
      >
        {/* Compact response header */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-xs font-semibold text-[#172B4D]">OpsIQ Analysis</span>
            {message.evidence_status ? <EvidenceBadge status={message.evidence_status} /> : null}
            <span className="rounded-md bg-white px-1.5 py-0.5 text-[10px] font-medium text-[#475569] ring-1 ring-inset ring-[#E2E8F0]">
              {formatModeLabel(message.analyst_mode)}
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-[10px] text-[#64748B]">
            <span className="hidden sm:inline">
              {modelName ? <span className="font-mono">{modelName}</span> : null}
              {latencyMs !== undefined ? (
                <span className="tabular-nums"> · {(latencyMs / 1000).toFixed(1)}s</span>
              ) : null}
              {retrievedCount !== undefined ? (
                <span className="tabular-nums"> · {retrievedCount} chunk(s)</span>
              ) : null}
              <span> · </span>
            </span>
            <span>{formatDateTime(message.created_at)}</span>
            {availableKeys.length > 1 ? (
              <button
                type="button"
                onClick={handleToggleAll}
                className="rounded px-1.5 py-0.5 font-semibold text-[#2563EB] hover:bg-blue-50"
              >
                {allExpanded ? 'Collapse all' : 'Expand all'}
              </button>
            ) : null}
          </div>
        </div>

        <div className="space-y-2.5 p-3 sm:p-3.5">
          {/* 1. Insufficient evidence OR Problem Understanding (ALWAYS visible) */}
          {isInsufficient ? (
            <div
              role="alert"
              className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-950"
            >
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#DC2626]" aria-hidden="true" />
              <div>
                <p className="font-semibold text-red-900">Insufficient knowledge-base evidence</p>
                <p className="mt-0.5 leading-relaxed text-red-800">{data.summary}</p>
                <p className="mt-1 text-[11px] text-red-700">
                  OpsIQ did not fabricate root causes or troubleshooting steps. Upload relevant
                  runbooks in the Knowledge Base or gather SAP logs manually before escalating.
                </p>
              </div>
            </div>
          ) : (
            <section aria-label="Problem understanding">
              <h3 className="text-[10px] font-semibold tracking-wider text-[#64748B] uppercase">
                Problem Understanding
              </h3>
              <p className="mt-1 text-xs leading-relaxed text-[#172B4D] sm:text-[13px]">
                {data.summary}
              </p>
            </section>
          )}

          {/* 2. Confirmed Facts (collapsible) */}
          {data.documented_facts.length > 0 ? (
            <CollapsibleSection
              title="Confirmed Facts"
              ariaLabel="Documented facts"
              icon={<CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-[#16A34A]" aria-hidden="true" />}
              count={data.documented_facts.length}
              badge={
                <span className="text-[10px] font-normal text-[#64748B]">from retrieved sources</span>
              }
              expanded={openSections.facts}
              onToggle={() => toggleSection('facts')}
            >
              <ul className="space-y-1.5">
                {data.documented_facts.map((fact, idx) => (
                  <li
                    key={idx}
                    className="rounded-lg border border-emerald-200/80 border-l-[3px] border-l-[#16A34A] bg-emerald-50/35 px-3 py-2 text-xs leading-relaxed text-[#172B4D]"
                  >
                    <span className="mr-1.5">{fact.statement}</span>
                    <CitationChips sourceIds={fact.source_ids} onSelect={handleChipClick} />
                  </li>
                ))}
              </ul>
            </CollapsibleSection>
          ) : null}

          {/* 3. Possible Hypotheses (collapsible; unconfirmed badge always visible) */}
          {data.likely_causes.length > 0 ? (
            <CollapsibleSection
              title="Possible Hypotheses"
              ariaLabel="Possible hypotheses"
              icon={<Lightbulb className="h-3.5 w-3.5 shrink-0 text-[#D97706]" aria-hidden="true" />}
              count={data.likely_causes.length}
              badge={
                <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-medium normal-case text-[#B45309] ring-1 ring-inset ring-amber-200">
                  Not confirmed facts — verify manually
                </span>
              }
              expanded={openSections.hypotheses}
              onToggle={() => toggleSection('hypotheses')}
            >
              <div className="grid gap-2 sm:grid-cols-2">
                {data.likely_causes.map((cause, idx) => (
                  <div
                    key={idx}
                    className="rounded-lg border border-[#E2E8F0] border-l-[3px] border-l-[#D97706] bg-[#FFFDF7] p-2.5"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <p className="text-xs font-semibold text-[#172B4D]">{cause.hypothesis}</p>
                      <span
                        className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ring-1 ring-inset ${LIKELIHOOD_STYLES[cause.likelihood]}`}
                      >
                        {cause.likelihood}
                      </span>
                    </div>
                    <p className="mt-1 text-xs leading-relaxed text-[#475569]">
                      <span className="mr-1.5">{cause.rationale}</span>
                      <CitationChips sourceIds={cause.source_ids} onSelect={handleChipClick} />
                    </p>
                  </div>
                ))}
              </div>
            </CollapsibleSection>
          ) : null}

          {/* 4. Recommended Investigation Steps (collapsible; open on latest turn) */}
          {data.investigation_steps.length > 0 ? (
            <CollapsibleSection
              title="Recommended Investigation Steps"
              ariaLabel="Recommended investigation steps"
              icon={<ClipboardCheck className="h-3.5 w-3.5 shrink-0 text-[#0D9488]" aria-hidden="true" />}
              count={data.investigation_steps.length}
              badge={
                <span className="inline-flex items-center gap-1 rounded-full bg-teal-50 px-2 py-0.5 text-[10px] font-medium normal-case text-[#0F766E] ring-1 ring-inset ring-teal-200/80">
                  <ShieldCheck className="h-3 w-3" aria-hidden="true" />
                  Read-only
                </span>
              }
              expanded={openSections.steps}
              onToggle={() => toggleSection('steps')}
            >
              <ol className="space-y-2">
                {data.investigation_steps.map((step) => {
                  const done = Boolean(checkedSteps[step.step_number]);
                  return (
                    <li
                      key={step.step_number}
                      className={`rounded-lg border p-2.5 transition-colors ${
                        done
                          ? 'border-emerald-200 bg-emerald-50/40'
                          : 'border-[#E2E8F0] bg-white hover:border-[#CBD5E1]'
                      }`}
                    >
                      <div className="flex items-start gap-2.5">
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
                          className="mt-0.5 h-3.5 w-3.5 shrink-0 rounded border-[#CBD5E1] text-[#0D9488] focus:ring-[#0D9488]"
                        />
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="tabular-nums text-[10px] font-semibold text-[#64748B]">
                              Step {step.step_number}
                            </span>
                            {step.t_code ? (
                              <span className="rounded bg-[#F1F5F9] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#17365D] ring-1 ring-inset ring-[#CBD5E1]">
                                {step.t_code}
                              </span>
                            ) : null}
                            <CitationChips sourceIds={step.source_ids} onSelect={handleChipClick} />
                          </div>
                          <p
                            className={`mt-1 text-xs font-medium leading-snug ${
                              done ? 'text-[#64748B] line-through' : 'text-[#172B4D]'
                            }`}
                          >
                            {step.action}
                          </p>
                          <p className="mt-0.5 text-[11px] leading-relaxed text-[#64748B]">
                            <span className="font-semibold text-[#475569]">Why it matters:</span>{' '}
                            {step.why_it_matters}
                          </p>
                        </div>
                      </div>
                    </li>
                  );
                })}
              </ol>
            </CollapsibleSection>
          ) : null}

          {/* Verified SAP Codes (compact single line) */}
          {data.supported_error_codes.length > 0 || data.supported_t_codes.length > 0 ? (
            <div className="flex flex-wrap items-center gap-1.5 pt-0.5 text-[11px]">
              <span className="font-semibold text-[#64748B]">SAP codes:</span>
              {data.supported_error_codes.map((code) => (
                <span
                  key={code}
                  className="rounded bg-red-50 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#B91C1C] ring-1 ring-inset ring-red-200"
                >
                  {code}
                </span>
              ))}
              {data.supported_t_codes.map((tc) => (
                <span
                  key={tc}
                  className="rounded bg-[#F1F5F9] px-1.5 py-0.5 font-mono text-[10px] font-medium text-[#17365D] ring-1 ring-inset ring-[#CBD5E1]"
                >
                  {tc}
                </span>
              ))}
            </div>
          ) : null}

          {/* 6. Knowledge Gaps (collapsible) */}
          {data.knowledge_gaps.length > 0 ? (
            <CollapsibleSection
              title="Knowledge Gaps"
              ariaLabel="Knowledge gaps"
              count={data.knowledge_gaps.length}
              tone="amber"
              expanded={openSections.gaps}
              onToggle={() => toggleSection('gaps')}
            >
              <ul className="list-disc space-y-1 pl-4 text-xs text-amber-900">
                {data.knowledge_gaps.map((gap, idx) => (
                  <li key={idx}>{gap}</li>
                ))}
              </ul>
            </CollapsibleSection>
          ) : null}

          {/* 7. Escalation Notes (collapsible with inline Copy) */}
          {data.escalation_notes ? (
            <CollapsibleSection
              title="Escalation Notes"
              ariaLabel="Escalation notes"
              expanded={openSections.escalation}
              onToggle={() => toggleSection('escalation')}
              headerActions={
                <button
                  type="button"
                  onClick={() => void handleCopyEscalation()}
                  className="ops-btn-secondary shrink-0 px-2 py-0.5 text-[10px]"
                >
                  {copiedEscalation ? (
                    <>
                      <Check className="h-3 w-3 text-[#16A34A]" aria-hidden="true" />
                      Copied
                    </>
                  ) : (
                    <>
                      <Copy className="h-3 w-3" aria-hidden="true" />
                      Copy
                    </>
                  )}
                </button>
              }
            >
              <p className="text-xs leading-relaxed text-[#334155]">{data.escalation_notes}</p>
            </CollapsibleSection>
          ) : null}

          {/* 8. Guardrail Audit (collapsible) */}
          {hasAuditWarnings && validation ? (
            <CollapsibleSection
              title="Guardrail Audit"
              ariaLabel="Guardrail audit"
              tone="amber"
              badge={
                <span className="text-[10px] font-normal normal-case text-amber-800">
                  unverified references filtered
                </span>
              }
              expanded={openSections.audit}
              onToggle={() => toggleSection('audit')}
            >
              <div className="space-y-1 text-[11px] text-amber-900">
                {validation.removed_invalid_citations.length > 0 ? (
                  <p>Removed invalid citations: {validation.removed_invalid_citations.join(', ')}</p>
                ) : null}
                {validation.removed_unverified_t_codes.length > 0 ? (
                  <p>
                    Removed unverified T-codes: {validation.removed_unverified_t_codes.join(', ')}
                  </p>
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
            </CollapsibleSection>
          ) : null}

          {/* 5. Evidence & Citations (inline for Incident Detail, or button to open side panel) */}
          {showInlineCitations ? (
            <section aria-label="Evidence and citations" className="border-t border-[#E2E8F0] pt-3">
              <div className="mb-2 flex items-center justify-between gap-2">
                <h3 className="text-xs font-semibold tracking-wide text-[#172B4D] uppercase">
                  Evidence &amp; Citations ({message.citations.length})
                </h3>
                {inlineHighlight ? (
                  <button
                    type="button"
                    onClick={() => setInlineHighlight(null)}
                    className="text-[11px] font-medium text-[#2563EB] hover:underline"
                  >
                    Clear highlight
                  </button>
                ) : null}
              </div>
              <CitationList
                citations={message.citations}
                highlightedSourceId={inlineHighlight}
              />
            </section>
          ) : onFocusEvidence ? (
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#E2E8F0] pt-2">
              <span className="text-[11px] text-[#64748B]">
                {message.citations.length} cited source(s)
              </span>
              <button
                type="button"
                onClick={() => onFocusEvidence(message.id)}
                className={`rounded-md px-2.5 py-0.5 text-[11px] font-semibold transition-colors ${
                  isActiveEvidenceSource
                    ? 'bg-teal-50 text-[#0D9488] ring-1 ring-inset ring-teal-200/80'
                    : 'bg-[#F1F5F9] text-[#17365D] hover:bg-[#E2E8F0]'
                }`}
              >
                {isActiveEvidenceSource ? 'Viewing Sources' : 'View Sources'}
              </button>
            </div>
          ) : null}

          {/* Compact Human validation & read-only footer */}
          <footer className="flex items-start gap-2 rounded-lg bg-[#F8FAFC] px-2.5 py-1.5 text-[10px] leading-snug text-[#475569]">
            <ShieldAlert className="mt-0.5 h-3 w-3 shrink-0 text-[#D97706]" aria-hidden="true" />
            <p>
              <span className="font-semibold text-[#172B4D]">Human validation required:</span>{' '}
              AI-assisted, read-only suggestions grounded in retrieved sources. OpsIQ never executes
              SAP transactions.
            </p>
          </footer>
        </div>
      </article>
    </div>
  );
}
