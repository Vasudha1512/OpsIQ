import { useCallback, useEffect, useState } from 'react';
import { fetchHealth, fetchReadiness } from '../api/health';
import type { HealthResponse, ReadinessResponse } from '../types/health';

export interface HealthState {
  health: HealthResponse | null;
  readiness: ReadinessResponse | null;
  loading: boolean;
  error: string | null;
  refresh: () => void;
}

export function useHealthStatus(): HealthState {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [readiness, setReadiness] = useState<ReadinessResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const [h, r] = await Promise.all([fetchHealth(signal), fetchReadiness(signal)]);
      setHealth(h);
      setReadiness(r);
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        return;
      }
      setHealth(null);
      setReadiness(null);
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to reach the OpsIQ backend API. Confirm FastAPI is running on port 8000.',
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load, tick]);

  const refresh = useCallback(() => setTick((t) => t + 1), []);

  return { health, readiness, loading, error, refresh };
}
