export interface SessionResponse {
  active: boolean;
  session_id: string | null;
  csrf_token: string | null;
  created_at: string | null;
  last_seen_at: string | null;
  expires_at: string | null;
  seeded: boolean;
  reused: boolean;
  isolation_enabled: boolean;
}
