import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';

export type RouteMatch =
  | { page: 'home' }
  | { page: 'dashboard' }
  | { page: 'incidents' }
  | { page: 'incident_detail'; incidentId: string }
  | { page: 'investigate'; incidentId?: string }
  | { page: 'knowledge' };

export function parseRoute(pathname: string): RouteMatch {
  const clean = pathname.replace(/\/+$/, '') || '/';

  if (clean === '/' || clean === '/home') {
    return { page: 'home' };
  }
  if (clean === '/dashboard') {
    return { page: 'dashboard' };
  }
  if (clean === '/incidents') {
    return { page: 'incidents' };
  }
  const incMatch = clean.match(/^\/incidents\/([^/]+)$/);
  if (incMatch) {
    return { page: 'incident_detail', incidentId: decodeURIComponent(incMatch[1]) };
  }
  if (clean === '/investigate') {
    return { page: 'investigate' };
  }
  const invMatch = clean.match(/^\/investigate\/([^/]+)$/);
  if (invMatch) {
    return { page: 'investigate', incidentId: decodeURIComponent(invMatch[1]) };
  }
  if (clean === '/knowledge') {
    return { page: 'knowledge' };
  }
  return { page: 'home' };
}

interface RouterContextValue {
  pathname: string;
  route: RouteMatch;
  navigate: (to: string, options?: { replace?: boolean }) => void;
  lastInvestigatedIncidentId: string | null;
  setLastInvestigatedIncidentId: (id: string | null) => void;
}

const RouterContext = createContext<RouterContextValue | null>(null);

export function RouterProvider({ children }: { children: ReactNode }) {
  const [pathname, setPathname] = useState<string>(() =>
    typeof window !== 'undefined' ? window.location.pathname : '/',
  );
  const [lastInvestigatedIncidentId, setLastInvestigatedIncidentId] = useState<string | null>(() => {
    if (typeof window === 'undefined') return null;
    const parsed = parseRoute(window.location.pathname);
    return parsed.page === 'investigate' && parsed.incidentId ? parsed.incidentId : null;
  });

  useEffect(() => {
    const handlePopState = () => {
      setPathname(window.location.pathname);
    };
    window.addEventListener('popstate', handlePopState);
    return () => window.removeEventListener('popstate', handlePopState);
  }, []);

  const route = useMemo(() => parseRoute(pathname), [pathname]);

  useEffect(() => {
    if (route.page === 'investigate' && route.incidentId) {
      setLastInvestigatedIncidentId(route.incidentId);
    }
  }, [route]);

  const navigate = useCallback((to: string, options: { replace?: boolean } = {}) => {
    if (options.replace) {
      window.history.replaceState({}, '', to);
    } else {
      window.history.pushState({}, '', to);
    }
    const nextPath = window.location.pathname;
    const parsed = parseRoute(nextPath);
    if (parsed.page === 'investigate' && parsed.incidentId) {
      setLastInvestigatedIncidentId(parsed.incidentId);
    }
    setPathname(nextPath);
    window.scrollTo?.({ top: 0 });
  }, []);

  const value = useMemo<RouterContextValue>(
    () => ({
      pathname,
      route,
      navigate,
      lastInvestigatedIncidentId,
      setLastInvestigatedIncidentId,
    }),
    [pathname, route, navigate, lastInvestigatedIncidentId],
  );

  return <RouterContext.Provider value={value}>{children}</RouterContext.Provider>;
}

export function useAppRouter(): RouterContextValue {
  const ctx = useContext(RouterContext);
  if (!ctx) {
    throw new Error('useAppRouter must be used inside RouterProvider.');
  }
  return ctx;
}
