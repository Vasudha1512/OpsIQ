import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import {
  ApiClientError,
  setCsrfToken,
  setUnauthorizedHandler,
} from '../api/client';
import { getSession, startSession } from '../api/session';
import type { SessionResponse } from '../types/session';

export type SessionPhase =
  | 'idle'
  | 'checking'
  | 'starting'
  | 'ready_local'
  | 'ready_public'
  | 'needs_launch'
  | 'expired'
  | 'error';

interface SessionContextValue {
  phase: SessionPhase;
  session: SessionResponse | null;
  workspaceKey: string;
  isolationEnabled: boolean;
  error: string | null;
  isBusy: boolean;
  isReady: boolean;
  restoreSession: () => Promise<boolean>;
  launchDemoWorkspace: () => Promise<boolean>;
  clearError: () => void;
}

const SessionContext = createContext<SessionContextValue | null>(null);

function formatSessionError(err: unknown, fallback: string): string {
  if (err instanceof ApiClientError) {
    if (err.status === 0) {
      return `Backend API unreachable. ${err.message}`;
    }
    if (err.code === 'demo_templates_missing' || err.code === 'demo_templates_inconsistent') {
      return 'The demo workspace templates are not currently available. Please retry shortly.';
    }
    if (err.code === 'demo_seeding_in_progress') {
      return 'Your demo workspace is still initializing. Please wait a moment and retry.';
    }
    if (err.status === 403) {
      return 'Your session request was rejected for security reasons. Please refresh and try again.';
    }
    return err.message || fallback;
  }
  if (err instanceof Error && err.message.trim()) {
    return err.message;
  }
  return fallback;
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [phase, setPhase] = useState<SessionPhase>('idle');
  const [session, setSession] = useState<SessionResponse | null>(null);
  const [isolationEnabled, setIsolationEnabled] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const hadActivePublicSessionRef = useRef(false);
  const restoreInFlightRef = useRef<Promise<boolean> | null>(null);
  const launchInFlightRef = useRef<Promise<boolean> | null>(null);

  const applyResolvedSession = useCallback((res: SessionResponse): boolean => {
    setIsolationEnabled(Boolean(res.isolation_enabled));

    if (!res.isolation_enabled) {
      if (res.active) {
        setCsrfToken(res.csrf_token);
        setSession(res);
        setPhase('ready_public');
      } else {
        setCsrfToken(null);
        setSession(res);
        setPhase('ready_local');
      }
      setError(null);
      return true;
    }

    if (res.active && res.seeded) {
      hadActivePublicSessionRef.current = true;
      setCsrfToken(res.csrf_token);
      setSession(res);
      setPhase('ready_public');
      setError(null);
      return true;
    }

    return false;
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setCsrfToken(null);
      setSession(null);
      setIsolationEnabled(true);
      setPhase('expired');
      setError('Your demo workspace session has expired. Restart to continue with a fresh workspace.');
    });
    return () => {
      setUnauthorizedHandler(null);
    };
  }, []);

  const restoreSession = useCallback((): Promise<boolean> => {
    if (restoreInFlightRef.current) {
      return restoreInFlightRef.current;
    }

    const run = (async () => {
      setPhase('checking');
      setError(null);
      try {
        const res = await getSession();
        if (applyResolvedSession(res)) {
          return true;
        }

        // Active public session exists, but seeding was incomplete — finish idempotently.
        if (res.isolation_enabled && res.active && !res.seeded) {
          setPhase('starting');
          const seeded = await startSession();
          if (applyResolvedSession(seeded)) {
            return true;
          }
          setCsrfToken(null);
          setSession(null);
          setPhase('error');
          setError('Demo workspace initialization did not complete. Please retry.');
          return false;
        }

        setCsrfToken(null);
        setSession(null);
        setIsolationEnabled(true);
        setPhase(hadActivePublicSessionRef.current ? 'expired' : 'needs_launch');
        return false;
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          return false;
        }
        if (err instanceof ApiClientError && err.status === 401) {
          setCsrfToken(null);
          setSession(null);
          setIsolationEnabled(true);
          const isExpired =
            hadActivePublicSessionRef.current || err.code === 'session_expired';
          setPhase(isExpired ? 'expired' : 'needs_launch');
          setError(
            isExpired
              ? 'Your previous demo session expired. Launch a new demo workspace to continue.'
              : null,
          );
          return false;
        }
        setCsrfToken(null);
        setSession(null);
        setPhase('error');
        setError(formatSessionError(err, 'Unable to verify your workspace session.'));
        return false;
      } finally {
        restoreInFlightRef.current = null;
      }
    })();

    restoreInFlightRef.current = run;
    return run;
  }, [applyResolvedSession]);

  const launchDemoWorkspace = useCallback((): Promise<boolean> => {
    if (launchInFlightRef.current) {
      return launchInFlightRef.current;
    }

    const run = (async () => {
      setError(null);
      setPhase('starting');

      try {
        // Check existing session first so local dev (isolation_enabled=false)
        // never forces unnecessary anonymous public session creation, and
        // returning public visitors reuse their existing valid session cleanly.
        let existing: SessionResponse | null = null;
        try {
          existing = await getSession();
        } catch (err) {
          if (err instanceof ApiClientError && err.status === 401) {
            existing = null;
          } else {
            throw err;
          }
        }

        if (existing && applyResolvedSession(existing)) {
          return true;
        }

        const started = await startSession();
        if (applyResolvedSession(started)) {
          return true;
        }

        setCsrfToken(null);
        setSession(null);
        setPhase('error');
        setError('Demo workspace could not be initialized. Please retry.');
        return false;
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          return false;
        }
        setCsrfToken(null);
        setSession(null);
        setPhase('error');
        setError(formatSessionError(err, 'Failed to launch demo workspace. Please try again.'));
        return false;
      } finally {
        launchInFlightRef.current = null;
      }
    })();

    launchInFlightRef.current = run;
    return run;
  }, [applyResolvedSession]);

  const clearError = useCallback(() => {
    setError(null);
  }, []);

  const isBusy = phase === 'checking' || phase === 'starting';
  const isReady = phase === 'ready_local' || phase === 'ready_public';

  // Unique React key scoped to the active session identity so switching sessions
  // cleanly clears all stale incident/message state while normal navigation keeps it.
  const workspaceKey = session?.active && session.session_id
    ? `session:${session.session_id}`
    : phase === 'ready_local'
      ? 'workspace:local'
      : 'workspace:none';

  const value = useMemo<SessionContextValue>(
    () => ({
      phase,
      session,
      workspaceKey,
      isolationEnabled,
      error,
      isBusy,
      isReady,
      restoreSession,
      launchDemoWorkspace,
      clearError,
    }),
    [
      phase,
      session,
      workspaceKey,
      isolationEnabled,
      error,
      isBusy,
      isReady,
      restoreSession,
      launchDemoWorkspace,
      clearError,
    ],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionContextValue {
  const ctx = useContext(SessionContext);
  if (!ctx) {
    throw new Error('useSession must be used inside SessionProvider.');
  }
  return ctx;
}
