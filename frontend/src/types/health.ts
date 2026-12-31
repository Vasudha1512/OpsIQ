export interface SafetyCapabilities {
  live_sap_integration: boolean;
  transaction_execution: boolean;
  authentication_enabled: boolean;
  session_isolation_enabled?: boolean;
  knowledge_public_writes_enabled?: boolean;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
  phase: string;
  timestamp: string;
  capabilities: SafetyCapabilities;
}

export interface ReadinessChecks {
  api: {
    status: string;
  };
  mongodb: {
    status: 'connected' | 'unreachable';
    database: string;
    error: string | null;
  };
  gemini: {
    status: 'configured' | 'not_configured';
    model: string;
    key_exposed: boolean;
  };
  rag: {
    status: string;
    embedding_model: string;
    chroma_collection: string;
    chroma_dir_exists: boolean;
    indexed_chunks?: number | null;
  };
}

export interface ReadinessResponse {
  status: 'ready' | 'degraded';
  service: string;
  version: string;
  timestamp: string;
  capabilities: SafetyCapabilities;
  checks: ReadinessChecks;
}
