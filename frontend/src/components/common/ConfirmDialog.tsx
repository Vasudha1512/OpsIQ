import { AlertTriangle } from 'lucide-react';
import { Modal } from './Modal';

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  description: string;
  confirmLabel?: string;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = 'Confirm Delete',
  busy = false,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  return (
    <Modal open={open} title={title} onClose={onCancel} size="md">
      <div className="flex items-start gap-3">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-red-50 text-[#DC2626] ring-1 ring-inset ring-red-100">
          <AlertTriangle className="h-5 w-5" aria-hidden="true" />
        </div>
        <p className="break-words text-sm leading-relaxed text-[#475569]">{description}</p>
      </div>
      <div className="mt-6 flex flex-wrap items-center justify-end gap-2.5 border-t border-[#E2E8F0] pt-4">
        <button
          type="button"
          onClick={onCancel}
          disabled={busy}
          className="ops-btn-secondary px-3.5 py-2 text-xs"
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={onConfirm}
          disabled={busy}
          className="ops-btn-danger px-3.5 py-2 text-xs"
        >
          {busy ? 'Processing…' : confirmLabel}
        </button>
      </div>
    </Modal>
  );
}
