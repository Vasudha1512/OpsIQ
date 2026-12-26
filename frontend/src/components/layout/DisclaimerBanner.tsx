import { ShieldAlert } from 'lucide-react';

export function DisclaimerBanner() {
  return (
    <div
      role="note"
      aria-label="Safety disclaimer"
      className="flex items-start gap-2.5 border-b border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-950 sm:items-center sm:px-6"
    >
      <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-600 sm:mt-0" aria-hidden="true" />
      <p className="leading-snug">
        <span className="font-semibold">Read-only guidance only:</span> OpsIQ has no live SAP
        integration and does not execute SAP transactions. Verify all steps manually in your SAP
        environment.
      </p>
    </div>
  );
}
