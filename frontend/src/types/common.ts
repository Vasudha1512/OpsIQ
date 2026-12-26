export type SAPModule =
  | 'MM'
  | 'SD'
  | 'FI'
  | 'CO'
  | 'PP'
  | 'BASIS'
  | 'ABAP'
  | 'INTEGRATION'
  | 'GENERAL';

export const SAP_MODULES: SAPModule[] = [
  'MM',
  'SD',
  'FI',
  'CO',
  'PP',
  'BASIS',
  'ABAP',
  'INTEGRATION',
  'GENERAL',
];

export interface ParsedSAPTokens {
  error_codes: string[];
  message_ids: string[];
  t_codes: string[];
  dump_names: string[];
  idoc_statuses: string[];
  inferred_module: SAPModule | null;
}

export interface ApiErrorEnvelope {
  error?: {
    code?: string;
    message?: string;
    details?: Record<string, unknown>;
  };
}
