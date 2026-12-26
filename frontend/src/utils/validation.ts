import { ALLOWED_UPLOAD_EXTENSIONS, MAX_UPLOAD_SIZE_MB } from '../types/knowledge';

export interface IncidentFormErrors {
  title?: string;
  description?: string;
  environment_label?: string;
}

export function validateIncidentForm(values: {
  title: string;
  description: string;
  environment_label?: string;
}): IncidentFormErrors {
  const errors: IncidentFormErrors = {};
  const title = values.title.trim();
  const description = values.description.trim();

  if (title.length < 3) {
    errors.title = 'Title must be at least 3 characters.';
  } else if (title.length > 200) {
    errors.title = 'Title cannot exceed 200 characters.';
  }

  if (description.length < 10) {
    errors.description = 'Description must be at least 10 characters.';
  } else if (description.length > 8000) {
    errors.description = 'Description cannot exceed 8,000 characters.';
  }

  if (values.environment_label && values.environment_label.trim().length > 40) {
    errors.environment_label = 'Environment label cannot exceed 40 characters.';
  }

  return errors;
}

export function validateUploadFile(file: File | null): string | null {
  if (!file) {
    return 'Please select a document file to upload.';
  }
  const lower = file.name.toLowerCase();
  const hasAllowedExt = ALLOWED_UPLOAD_EXTENSIONS.some((ext) => lower.endsWith(ext));
  if (!hasAllowedExt) {
    return `Unsupported file type. Allowed formats: ${ALLOWED_UPLOAD_EXTENSIONS.join(', ')}.`;
  }
  if (file.size === 0) {
    return 'Selected file is empty.';
  }
  const maxBytes = MAX_UPLOAD_SIZE_MB * 1024 * 1024;
  if (file.size > maxBytes) {
    return `File exceeds the maximum allowed size of ${MAX_UPLOAD_SIZE_MB} MB.`;
  }
  return null;
}
