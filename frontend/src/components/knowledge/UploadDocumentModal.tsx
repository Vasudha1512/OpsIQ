import { Upload } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { uploadDocument } from '../../api/knowledge';
import { SAP_MODULES, type SAPModule } from '../../types/common';
import {
  ALLOWED_UPLOAD_EXTENSIONS,
  KB_DOC_TYPES,
  MAX_UPLOAD_SIZE_MB,
  type KBDocType,
  type KBDocumentResponse,
} from '../../types/knowledge';
import { formatBytes, formatDocTypeLabel } from '../../utils/format';
import { validateUploadFile } from '../../utils/validation';
import { ErrorBanner } from '../common/FeedbackStates';
import { Modal } from '../common/Modal';

interface UploadDocumentModalProps {
  open: boolean;
  onClose: () => void;
  onUploaded: (doc: KBDocumentResponse) => void;
}

export function UploadDocumentModal({ open, onClose, onUploaded }: UploadDocumentModalProps) {
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState('');
  const [module, setModule] = useState<SAPModule | ''>('');
  const [docType, setDocType] = useState<KBDocType>('runbook');
  const [tags, setTags] = useState('');
  const [isSample, setIsSample] = useState(false);

  const [validationError, setValidationError] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);

  const reset = () => {
    setFile(null);
    setTitle('');
    setModule('');
    setDocType('runbook');
    setTags('');
    setIsSample(false);
    setValidationError(null);
    setUploadError(null);
  };

  const handleClose = () => {
    if (uploading) return;
    reset();
    onClose();
  };

  const handleFileChange = (nextFile: File | null) => {
    setFile(nextFile);
    setUploadError(null);
    if (nextFile) {
      setValidationError(validateUploadFile(nextFile));
    } else {
      setValidationError(null);
    }
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (uploading) return;

    const err = validateUploadFile(file);
    setValidationError(err);
    if (err || !file) return;

    setUploading(true);
    setUploadError(null);
    try {
      const created = await uploadDocument({
        file,
        title,
        module,
        doc_type: docType,
        tags,
        is_sample_material: isSample,
      });
      reset();
      onUploaded(created);
    } catch (e) {
      setUploadError(
        e instanceof Error ? e.message : 'Document upload failed. Please check the file and retry.',
      );
    } finally {
      setUploading(false);
    }
  };

  return (
    <Modal
      open={open}
      title="Upload Knowledge Document"
      subtitle={`Accepted formats: ${ALLOWED_UPLOAD_EXTENSIONS.join(', ')} · Max ${MAX_UPLOAD_SIZE_MB} MB · Duplicates detected via SHA-256.`}
      onClose={handleClose}
      size="lg"
    >
      <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4" noValidate>
        {uploadError ? <ErrorBanner title="Upload failed" message={uploadError} /> : null}

        <div>
          <label htmlFor="kb-file" className="block text-xs font-medium text-slate-700">
            Document File <span className="text-rose-600">*</span>
          </label>
          <input
            id="kb-file"
            type="file"
            accept={ALLOWED_UPLOAD_EXTENSIONS.join(',')}
            onChange={(e) => handleFileChange(e.target.files?.[0] ?? null)}
            className="mt-1 block w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 text-xs text-slate-700 file:mr-3 file:rounded-md file:border-0 file:bg-[#0f1f38] file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-white hover:file:bg-[#1a3052]"
          />
          {file && !validationError ? (
            <p className="mt-1 text-[11px] text-slate-500">
              Selected: <span className="font-medium text-slate-700">{file.name}</span> (
              {formatBytes(file.size)})
            </p>
          ) : null}
          {validationError ? (
            <p className="mt-1 text-xs text-rose-600">{validationError}</p>
          ) : null}
        </div>

        <div>
          <label htmlFor="kb-title" className="block text-xs font-medium text-slate-700">
            Display Title <span className="text-slate-400">(optional — defaults to filename)</span>
          </label>
          <input
            id="kb-title"
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            maxLength={200}
            placeholder="e.g., MM Inventory Valuation Runbook"
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs text-slate-900 focus:border-[#0a6ed1] focus:outline-none"
          />
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="kb-module" className="block text-xs font-medium text-slate-700">
              SAP Module <span className="text-slate-400">(optional)</span>
            </label>
            <select
              id="kb-module"
              value={module}
              onChange={(e) => setModule(e.target.value as SAPModule | '')}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 focus:border-[#0a6ed1] focus:outline-none"
            >
              <option value="">Auto-detect from content</option>
              {SAP_MODULES.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="kb-doctype" className="block text-xs font-medium text-slate-700">
              Document Type
            </label>
            <select
              id="kb-doctype"
              value={docType}
              onChange={(e) => setDocType(e.target.value as KBDocType)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 focus:border-[#0a6ed1] focus:outline-none"
            >
              {KB_DOC_TYPES.map((dt) => (
                <option key={dt} value={dt}>
                  {formatDocTypeLabel(dt)}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div>
          <label htmlFor="kb-tags" className="block text-xs font-medium text-slate-700">
            Tags <span className="text-slate-400">(comma-separated, optional)</span>
          </label>
          <input
            id="kb-tags"
            type="text"
            value={tags}
            onChange={(e) => setTags(e.target.value)}
            placeholder="e.g., billing, month-end, reconciliation"
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs text-slate-900 focus:border-[#0a6ed1] focus:outline-none"
          />
        </div>

        <label className="flex items-center gap-2 text-xs text-slate-700">
          <input
            type="checkbox"
            checked={isSample}
            onChange={(e) => setIsSample(e.target.checked)}
            className="h-4 w-4 rounded border-slate-300 text-[#0a6ed1]"
          />
          Mark as educational sample material (not official SAP documentation)
        </label>

        <div className="flex items-center justify-end gap-2.5 border-t border-slate-100 pt-4">
          <button
            type="button"
            onClick={handleClose}
            disabled={uploading}
            className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={uploading}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#0a6ed1] px-4 py-2 text-xs font-semibold text-white hover:bg-[#085caf] disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Upload className="h-3.5 w-3.5" aria-hidden="true" />
            {uploading ? 'Uploading & Indexing…' : 'Upload & Index'}
          </button>
        </div>
      </form>
    </Modal>
  );
}
