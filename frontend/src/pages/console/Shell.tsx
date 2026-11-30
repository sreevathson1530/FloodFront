import type { ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Link, NavLink, Outlet } from 'react-router-dom';
import { Brand, Clock, ConnectionBar, ConnectionPills, Disclaimer, ReplayBanner, SimulationBanner, Timers } from '../../components/chrome';
import { Icon, type IconName } from '../../components/Icon';
import { ErrorBoundary } from '../../components/states';
import { api } from '../../lib/api';
import { useLogout, useOpenAccess, useUser } from '../../lib/auth';
import { useLive } from '../../lib/live';
import { useMuted, useTheme } from '../../lib/prefs';
import type { AlertsResponse } from '../../lib/types';

// Left navigation in the §5.2 order.
const NAV: { to: string; key: string; icon: IconName; end?: boolean }[] = [
  { to: '/console', key: 'overview', icon: 'overview', end: true },
  { to: '/console/forecast', key: 'forecast', icon: 'forecast' },
  { to: '/console/alerts', key: 'alerts', icon: 'alerts' },
  { to: '/console/sensors', key: 'sensors', icon: 'gauge' },
  { to: '/console/cameras', key: 'cameras', icon: 'camera' },
  { to: '/console/overlay', key: 'overlay', icon: 'layers' },
  { to: '/console/resources', key: 'resources', icon: 'team' },
  { to: '/console/backtest', key: 'backtest', icon: 'backtest' },
  { to: '/console/replay', key: 'replay', icon: 'replay' },
  { to: '/console/health', key: 'health', icon: 'health' },
  { to: '/console/settings', key: 'settings', icon: 'settings' },
];

function ModeSwitch() {
  const { t } = useTranslation();
  const live = useLive();
  return (
    <div className="inline-flex rounded-[4px] border border-line-strong p-0.5 font-dense text-[12px] font-semibold" role="group" aria-label={t('mode.label')}>
      <span
        className={`inline-flex items-center gap-1 rounded-[3px] px-2 py-0.5 ${live.mode === 'live' ? 'bg-raised text-ok' : 'text-muted'}`}
        aria-current={live.mode === 'live' ? 'true' : undefined}
      >
        <Icon name="dot" size={9} />
        {t('badge.live')}
      </span>
      <button
        type="button"
        disabled
        title={t('mode.replayLater')}
        className={`inline-flex items-center gap-1 rounded-[3px] px-2 py-0.5 ${live.mode === 'replay' ? 'bg-replay text-on-solid' : 'text-muted'} disabled:cursor-not-allowed`}
      >
        {t('badge.replay')}
      </button>
    </div>
  );
}

function ActiveAlertCount() {
  const alerts = useQuery({ queryKey: ['alerts', 'active'], queryFn: () => api<AlertsResponse>('/alerts?scope=active') });
  const n = alerts.data?.alerts.length ?? 0;
  if (!n) return null;
  const critical = alerts.data?.alerts.some((a) => a.severity === 'critical');
  return (
    <span
      className={`ml-auto inline-flex min-w-[20px] justify-center rounded-full px-1.5 font-dense text-[11px] font-semibold ${critical ? 'bg-sev-critical text-on-solid' : 'bg-raised text-strong'}`}
      aria-label={String(n)}
    >
      {n}
    </span>
  );
}

export function ConsoleShell() {
  const { t } = useTranslation();
  const user = useUser();
  const [theme, toggleTheme] = useTheme();
  const [muted, toggleMuted] = useMuted();
  const logout = useLogout();
  const openAccess = useOpenAccess();

  return (
    <div className="flex h-screen min-h-0 flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:bg-surface focus:p-2">
        {t('shell.skip')}
      </a>
      <ReplayBanner />
      <SimulationBanner />
      <ConnectionBar />
      <header className="border-b border-line bg-surface">
        <div className="flex min-h-[46px] flex-wrap items-center gap-x-2 gap-y-1 px-3 py-1 sm:flex-nowrap sm:gap-4 sm:px-4 sm:py-0">
          <Link to="/console" aria-label={t('nav.overview')}>
            <Brand />
          </Link>
          <ModeSwitch />
          <div className="ml-auto flex items-center gap-2">
            <Clock />
            <button
              type="button"
              className="ff-btn ff-btn-quiet px-2"
              onClick={toggleMuted}
              aria-pressed={muted}
              title={muted ? t('shell.unmute') : t('shell.mute')}
            >
              <Icon name={muted ? 'bellOff' : 'bell'} size={17} />
              <span className="sr-only">{muted ? t('shell.unmute') : t('shell.mute')}</span>
            </button>
            <button
              type="button"
              className="ff-btn ff-btn-quiet px-2"
              onClick={toggleTheme}
              title={theme === 'dark' ? t('shell.lightTheme') : t('shell.darkTheme')}
            >
              <Icon name={theme === 'dark' ? 'sun' : 'moon'} size={17} />
              <span className="sr-only">{theme === 'dark' ? t('shell.lightTheme') : t('shell.darkTheme')}</span>
            </button>
            {user ? (
              <span className="flex items-center gap-2 border-l border-line pl-3">
                <span className="hidden flex-col items-end leading-tight sm:flex">
                  <span className="max-w-[160px] truncate font-dense text-[13px] font-semibold text-strong">{user.display_name}</span>
                  <span className="font-dense text-[11px] text-muted">{t(`role.${user.role}`)}</span>
                </span>
                {openAccess ? null : (
                  <button type="button" className="ff-btn ff-btn-quiet px-2" onClick={() => logout.mutate()} title={t('shell.signOut')}>
                    <Icon name="logout" size={17} />
                    <span className="sr-only">{t('shell.signOut')}</span>
                  </button>
                )}
              </span>
            ) : null}
          </div>
        </div>
        <div className="flex min-h-[32px] flex-wrap items-center justify-between gap-x-6 gap-y-1 border-t border-line px-4 py-1">
          <ConnectionPills />
          <Timers />
        </div>
      </header>

      <div className="flex min-h-0 flex-1 flex-col md:flex-row">
        {/* Phones: the menu becomes one scrolling row above the page. */}
        <nav className="flex shrink-0 flex-col overflow-x-auto border-b border-line bg-surface py-1.5 md:w-[188px] md:overflow-y-auto md:border-b-0 md:border-r md:py-2" aria-label={t('shell.nav')}>
          <ul className="flex md:flex-col">
            {NAV.map((item) => (
              <li key={item.key}>
                <NavLink
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    `mx-1 flex items-center gap-2.5 whitespace-nowrap rounded-[4px] px-2.5 py-[6px] font-dense text-[14px] md:mx-2 ${
                      isActive ? 'bg-raised font-semibold text-strong shadow-[inset_3px_0_0_var(--ff-strong)]' : 'text-fg hover:bg-raised'
                    }`
                  }
                >
                  <Icon name={item.icon} size={16} />
                  <span className="truncate">{t(`nav.${item.key}`)}</span>
                  {item.key === 'alerts' ? <ActiveAlertCount /> : null}
                </NavLink>
              </li>
            ))}
          </ul>
          <div className="mt-auto hidden border-t border-line px-4 pt-3 md:block">
            <Link to="/wall" className="ff-link inline-flex items-center gap-1.5 font-dense text-[13px]">
              <Icon name="external" size={14} />
              {t('shell.openWall')}
            </Link>
          </div>
        </nav>
        <main id="main" className="min-h-0 min-w-0 flex-1 overflow-y-auto px-3 py-4 sm:px-5">
          <ErrorBoundary>
            <Outlet />
          </ErrorBoundary>
        </main>
      </div>

      <footer className="flex items-center justify-between gap-4 border-t border-line bg-surface px-4 py-1.5">
        <Disclaimer />
      </footer>
    </div>
  );
}

/** Page heading with an optional line of context under it. */
export function PageHeader({ title, children, actions }: { title: string; children?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-[22px]">{title}</h1>
        {children ? <div className="mt-1 max-w-[80ch] font-dense text-[13px] text-muted">{children}</div> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  );
}
