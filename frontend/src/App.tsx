import { AppShell } from './components/layout/AppShell';
import { useHealthStatus } from './hooks/useHealthStatus';
import { RouterProvider, useAppRouter } from './hooks/useRouter';
import { DashboardPage } from './pages/DashboardPage';
import { IncidentDetailPage } from './pages/IncidentDetailPage';
import { IncidentsPage } from './pages/IncidentsPage';
import { InvestigationPage } from './pages/InvestigationPage';
import { KnowledgeBasePage } from './pages/KnowledgeBasePage';

function AppRoutes() {
  const { route } = useAppRouter();
  const healthState = useHealthStatus();

  let page = <DashboardPage healthState={healthState} />;
  if (route.page === 'incidents') {
    page = <IncidentsPage />;
  } else if (route.page === 'incident_detail') {
    page = <IncidentDetailPage incidentId={route.incidentId} />;
  } else if (route.page === 'investigate') {
    page = <InvestigationPage initialIncidentId={route.incidentId} />;
  } else if (route.page === 'knowledge') {
    page = <KnowledgeBasePage healthState={healthState} />;
  }

  return <AppShell healthState={healthState}>{page}</AppShell>;
}

export function App() {
  return (
    <RouterProvider>
      <AppRoutes />
    </RouterProvider>
  );
}

export default App;
