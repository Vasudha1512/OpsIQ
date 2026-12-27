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
          <label htmlFor="kb-file" className="block text-xs font-medium text-[#172B4D]">
            Document File <span className="text-[#DC2626]">*</span>
          </label>
          <input
            id="kb-file"
            type="file"
            accept={ALLOWED_UPLOAD_EXTENSIONS.join(',')}
            onChange={(e) => handleFileChange(e.target.files?.[0] ?? null)}
            className="mt-1.5 block w-full rounded-lg border border-dashed border-[#CBD5E1] bg-[#F8FAFC] px-3 py-2.5 text-xs text-[#64748B] transition-colors hover:border-[#2563EB]/60 file:mr-3 file:rounded-md file:border-0 file:bg-[#17365D] file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-white hover:file:bg-[#1E4473]"
          />
          {file && !validationError ? (
            <p className="mt-1.5 text-[11px] text-[#64748B]">
              Selected: <span className="font-medium text-[#172B4D]">{file.name}</span> (
              {formatBytes(file.size)})
            </p>
          ) : null}
          {validationError ? (
            <p className="mt-1.5 text-xs font-medium text-[#DC2626]">{validationError}</p>
          ) : null}
        </div>

        <div>
          <label htmlFor="kb-title" className="block text-xs font-medium text-[#172B4D]">
            Display Title <span className="font-normal text-[#64748B]">(optional — defaults to filename)</span>
          </label>
          <input
            id="kb-title"
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            maxLength={200}
            placeholder="e.g., MM Inventory Valuation Runbook"
            className="ops-input mt-1.5 px-3 py-2 text-xs"
          />
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="kb-module" className="block text-xs font-medium text-[#172B4D]">
              SAP Module <span className="font-normal text-[#64748B]">(optional)</span>
            </label>
            <select
              id="kb-module"
              value={module}
              onChange={(e) => setModule(e.target.value as SAPModule | '')}
              className="ops-input mt-1.5 px-3 py-2 text-xs"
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
            <label htmlFor="kb-doctype" className="block text-xs font-medium text-[#172B4D]">
              Document Type
            </label>
            <select
              id="kb-doctype"
              value={docType}
              onChange={(e) => setDocType(e.target.value as KBDocType)}
              className="ops-input mt-1.5 px-3 py-2 text-xs"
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
          <label htmlFor="kb-tags" className="block text-xs font-medium text-[#172B4D]">
            Tags <span className="font-normal text-[#64748B]">(comma-separated, optional)</span>
          </label>
          <input
            id="kb-tags"
            type="text"
            value={tags}
            onChange={(e) => setTags(e.target.value)}
            placeholder="e.g., billing, month-end, reconciliation"
            className="ops-input mt-1.5 px-3 py-2 text-xs"
          />
        </div>

        <label className="flex items-start gap-2.5 rounded-lg border border-amber-200/80 bg-amber-50/60 px-3 py-2.5 text-xs text-[#172B4D]">
          <input
            type="checkbox"
            checked={isSample}
            onChange={(e) => setIsSample(e.target.checked)}
            className="mt-0.5 h-4 w-4 rounded border-[#CBD5E1] text-[#2563EB] focus:ring-[#2563EB]"
          />
          <span>
            Mark as <span className="font-medium">educational sample material</span> (not official
            SAP documentation)
          </span>
        </label>

        <div className="flex items-center justify-end gap-2.5 border-t border-[#E2E8F0] pt-4">
          <button
            type="button"
            onClick={handleClose}
            disabled={uploading}
            className="ops-btn-secondary px-4 py-2 text-xs"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={uploading}
            className="ops-btn-primary px-4 py-2 text-xs"
          >
            <Upload className="h-3.5 w-3.5" aria-hidden="true" />
            {uploading ? 'Uploading & Indexing…' : 'Upload & Index'}
          </button>
        </div>
      </form>
    </Modal>
  );
}
