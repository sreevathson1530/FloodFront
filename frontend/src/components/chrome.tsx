import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { api } from '../lib/api';
import { formatClock, formatDuration } from '../lib/format';
import { LOST_AFTER_MS, useLive } from '../lib/live';
import { useNow } from '../lib/now';
import type { HealthSnapshot, IntegrationState, MeResponse, ModeResponse } from '../lib/types';
import { StatusChip, useAgeText, type StatusKind } from './chips';
import { Icon } from './Icon';

/** Product name and the "designed for HYDRAA" label. No HYDRAA logo or official branding (§0 rule 8). */
export function Brand({ size = 'md' }: { size?: 'md' | 'wall' }) {
  const { t } = useTranslation();
  const me = useQuery<MeResponse>({ queryKey: ['me'], queryFn: () => api<MeResponse>('/auth/me'), enabled: false });
  const org = me.data?.org_label ?? t('app.org');
  const wall = size === 'wall';
  return (
    <div className={`flex items-center ${wall ? 'gap-4' : 'gap-2.5'}`}>
      <svg width={wall ? 46 : 26} height={wall ? 46 : 26} viewBox="0 0 32 32" aria-hidden="true">
        <rect width="32" height="32" rx="6" fill="var(--ff-brand)" />
        <g fill="#fff">
          <rect x="9" y="6" width="3" height="20" />
          <rect x="12" y="6" width="8" height="3" />
          <rect x="12" y="14.5" width="6" height="3" />
          <path d="M6 24c2.5-2 5-2 7.5 0s5 2 7.5 0 3.5-1.6 5-1v3c-1.5-.6-2.5 0-5 1.5s-5 1.5-7.5 0-5-1.5-7.5 0z" />
        </g>
      </svg>
      <div className="flex items-baseline gap-2 leading-none">
        <span className={`font-semibold tracking-tight text-strong ${wall ? 'text-[38px]' : 'text-[18px]'}`}>{t('app.name')}</span>
        <span className={`font-dense text-muted ${wall ? 'text-[24px]' : 'hidden text-[12px] sm:inline'}`}>{org}</span>
      </div>
    </div>
  );
}

/** IST, 24-hour, on the server's clock. */
export function Clock({ size = 'md' }: { size?: 'md' | 'wall' }) {
  const now = useNow();
  const { t } = useTranslation();
  return (
    <span className={`ff-num inline-flex items-baseline gap-1.5 font-semibold text-strong ${size === 'wall' ? 'text-[44px]' : 'text-[16px]'}`}>
      <time dateTime={new Date(now).toISOString()}>{formatClock(now)}</time>
      <span className={`font-dense font-medium text-muted ${size === 'wall' ? 'text-[24px]' : 'text-[12px]'}`}>{t('app.ist')}</span>
    </span>
  );
}

/** N1/N2: after 10 s without any message from the server, say so across the whole screen. */
export function ConnectionBar({ size = 'md' }: { size?: 'md' | 'wall' }) {
  const live = useLive();
  const now = useNow();
  const ageText = useAgeText();
  const { t } = useTranslation();
  if (!live.lost) return null;
  const since = live.lastMessageAt ? ageText((Date.now() - live.lastMessageAt) / 1000) : null;
  return (
    <div
      role="alert"
      data-now={now}
      className={`flex w-full items-center justify-center gap-3 bg-down font-semibold text-on-solid ${size === 'wall' ? 'py-4 text-[30px]' : 'py-1.5 text-[14px]'}`}
    >
      <Icon name="slash" size={size === 'wall' ? 30 : 16} />
      <span>{t('connection.lost')}</span>
      <span className="font-dense font-medium">
        {since ? t('connection.lastMessage', { age: since }) : t('connection.noMessage', { s: LOST_AFTER_MS / 1000 })}
      </span>
    </div>
  );
}

/** N5: in REPLAY mode, every page says so, all the time. */
export function ReplayBanner({ size = 'md' }: { size?: 'md' | 'wall' }) {
  const live = useLive();
  const { t } = useTranslation();
  if (live.mode !== 'replay') return null;
  return (
    <div
      role="status"
      className={`flex w-full items-center justify-center gap-3 bg-replay font-semibold text-on-solid ${size === 'wall' ? 'py-4 text-[30px]' : 'py-1.5 text-[14px]'}`}
    >
      <Icon name="replay" size={size === 'wall' ? 30 : 16} />
      {live.dataset ? t('replay.bannerDataset', { dataset: live.dataset }) : t('replay.banner')}
    </div>
  );
}

/** Demo mode: while the simulated storm runs, every page says so, all the time. */
export function SimulationBanner({ size = 'md' }: { size?: 'md' | 'wall' }) {
  const { t } = useTranslation();
  const mode = useQuery({ queryKey: ['mode'], queryFn: () => api<ModeResponse>('/mode'), staleTime: 60_000 });
  if (!mode.data?.simulation) return null;
  return (
    <div
      role="status"
      className={`flex w-full items-center justify-center gap-3 bg-replay font-semibold text-on-solid ${size === 'wall' ? 'py-4 text-[30px]' : 'py-1.5 text-[14px]'}`}
    >
      <Icon name="replay" size={size === 'wall' ? 30 : 16} />
      {t('replay.simulated')}
    </div>
  );
}

export function Disclaimer({ size = 'md' }: { size?: 'md' | 'wall' }) {
  const { t } = useTranslation();
  return <p className={`font-dense text-muted ${size === 'wall' ? 'text-[24px]' : 'text-[12px]'}`}>{t('app.disclaimer')}</p>;
}

type PillState = IntegrationState | 'unknown';

/** One pill state for "sensors": the bridge/gateway heartbeat first, then ingest traffic. */
export function sensorsState(hb: HealthSnapshot): PillState {
  const states = hb.gateways.map((g) => g.state);
  if (states.includes('connected') || hb.sensors.state === 'connected') return 'connected';
  if (states.includes('error') || hb.sensors.state === 'error') return 'error';
  if (states.includes('stale') || hb.sensors.state === 'stale') return 'stale';
  return 'never_connected';
}

export function ConnectionPills() {
  const live = useLive();
  const { t } = useTranslation();
  const hb = live.heartbeat;
  const pills: { key: string; state: PillState; title?: string }[] = hb && !live.lost
    ? [
        { key: 'sensors', state: sensorsState(hb) },
        { key: 'cameras', state: hb.cameras.state, title: hb.cameras.reason },
        { key: 'model', state: hb.model.state, title: hb.model.reason },
        { key: 'db', state: hb.db.state },
      ]
    : (['sensors', 'cameras', 'model', 'db'] as const).map((key) => ({ key, state: 'unknown' as const }));
  return (
    <ul className="flex flex-wrap items-center gap-x-4 gap-y-1" aria-label={t('pills.label')}>
      {pills.map((p) => (
        <li key={p.key} className="inline-flex items-center gap-1.5 font-dense text-[13px]" title={p.title ? t(`reason.${p.title}`) : undefined}>
          <span className="text-fg">{t(`pills.${p.key}`)}</span>
          <StatusChip status={p.state as StatusKind} size="sm" />
        </li>
      ))}
    </ul>
  );
}

/** §11: "Sensor → screen" for the latest packet and "Water crossed threshold → alert" for the latest alert. */
export function Timers() {
  const live = useLive();
  const { t } = useTranslation();
  const item = (label: string, sample: { ms: number; subject: string } | null, emptyKey: string) => (
    <div className="inline-flex items-baseline gap-1.5 font-dense text-[13px]" title={sample ? sample.subject : undefined}>
      <span className="text-muted">{label}</span>
      {sample ? (
        <span className="ff-num font-semibold text-strong">{formatDuration(sample.ms)}</span>
      ) : (
        <span className="text-muted">
          <span aria-hidden="true">— </span>
          {t(emptyKey)}
        </span>
      )}
    </div>
  );
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-1">
      {item(t('timers.sensorToScreen'), live.sensorToScreen, 'reason.NO_PACKET_YET')}
      {item(t('timers.thresholdToAlert'), live.thresholdToAlert, 'reason.NO_ALERT_YET')}
    </div>
  );
}
