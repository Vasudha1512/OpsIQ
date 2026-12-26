import { AppShell } from './components/layout/AppShell';
import { StatusDashboardPage } from './pages/StatusDashboardPage';

export function App() {
  return (
    <AppShell>
      <StatusDashboardPage />
    </AppShell>
  );
}

export default App;
