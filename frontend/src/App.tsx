import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Navigate, Outlet, Route, Routes } from 'react-router-dom';
import { Brand } from './components/chrome';
import { EmptyState } from './components/states';
import { canUseConsole, homeFor, useMe, useSessionExpiry } from './lib/auth';
import { LiveProvider } from './lib/live';
import { NowProvider } from './lib/now';
import { AlertsPage } from './pages/console/Alerts';
import { CamerasPage } from './pages/console/Cameras';
import { ForecastPage } from './pages/console/Forecast';
import { HealthPage } from './pages/console/Health';
import { AccuracyPage } from './pages/console/Accuracy';
import { OverlayPage } from './pages/console/Overlay';
import { ReplayPage } from './pages/console/Replay';
import { ResourcesPage } from './pages/console/Resources';
import { OverviewPage } from './pages/console/Overview';
import { SensorDetailPage } from './pages/console/SensorDetail';
import { SensorsPage } from './pages/console/Sensors';
import { GatewaysSettings, LaterSettings, NodesSettings, RulesSettings, SettingsPage, UsersSettings } from './pages/console/Settings';
import { ConsoleShell } from './pages/console/Shell';
import { LoginPage } from './pages/Login';
import { WallPage } from './pages/Wall';

function FullScreen({ children }: { children: ReactNode }) {
  return (
    <div className="grid min-h-full place-items-center p-8">
      <div className="w-full max-w-[460px]">
        <Brand />
        <div className="mt-6">{children}</div>
      </div>
    </div>
  );
}

/** Signed-in area. One live connection serves the wall and the console. */
function RequireAuth() {
  const { t } = useTranslation();
  const me = useMe();
  useSessionExpiry();
  if (me.isPending) {
    return (
      <FullScreen>
        <p className="font-dense text-muted">{t('common.loading')}</p>
      </FullScreen>
    );
  }
  if (me.error) {
    if (me.error.status === 401) return <Navigate to="/login" replace />;
    return (
      <FullScreen>
        <EmptyState icon="warn" title={me.error.message} action={<button type="button" className="ff-btn" onClick={() => void me.refetch()}>{t('common.retry')}</button>}>
          {t('common.serverHint')}
        </EmptyState>
      </FullScreen>
    );
  }
  return (
    <NowProvider>
      <LiveProvider>
        <Outlet />
      </LiveProvider>
    </NowProvider>
  );
}

function RequireConsole() {
  const me = useMe();
  if (!canUseConsole(me.data?.user.role)) return <Navigate to="/wall" replace />;
  return <Outlet />;
}

function Home() {
  const me = useMe();
  if (me.isPending) return null;
  if (!me.data) return <Navigate to="/login" replace />;
  return <Navigate to={homeFor(me.data.user.role)} replace />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<RequireAuth />}>
        <Route path="/wall" element={<WallPage />} />
        <Route element={<RequireConsole />}>
          <Route path="/console" element={<ConsoleShell />}>
            <Route index element={<OverviewPage />} />
            <Route path="forecast" element={<ForecastPage />} />
            <Route path="alerts" element={<AlertsPage />} />
            <Route path="sensors" element={<SensorsPage />} />
            <Route path="sensors/:nodeId" element={<SensorDetailPage />} />
            <Route path="cameras" element={<CamerasPage />} />
            <Route path="overlay" element={<OverlayPage />} />
            <Route path="resources" element={<ResourcesPage />} />
            <Route path="backtest" element={<AccuracyPage />} />
            <Route path="replay" element={<ReplayPage />} />
            <Route path="health" element={<HealthPage />} />
            <Route path="settings" element={<SettingsPage />}>
              <Route index element={<Navigate to="nodes" replace />} />
              <Route path="nodes" element={<NodesSettings />} />
              <Route path="gateways" element={<GatewaysSettings />} />
              <Route path="rules" element={<RulesSettings />} />
              <Route path="users" element={<UsersSettings />} />
              <Route path=":later" element={<LaterSettings />} />
            </Route>
            <Route path="*" element={<Navigate to="/console" replace />} />
          </Route>
        </Route>
      </Route>
      <Route path="*" element={<Home />} />
    </Routes>
  );
}
