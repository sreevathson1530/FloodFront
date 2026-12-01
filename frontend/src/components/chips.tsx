import { useTranslation } from 'react-i18next';
import { ageParts, ageSeconds, isStale, originKind } from '../lib/format';
import { useNow } from '../lib/now';
import type { IntegrationState, NodeStatus, Severity } from '../lib/types';
import { Icon, type IconName } from './Icon';

type Size = 'sm' | 'md' | 'wall';

const TEXT: Record<Size, string> = {
  sm: 'text-[12px] gap-1',
  md: 'text-[13px] gap-1.5',
  wall: 'text-[24px] gap-2',
};
const ICON: Record<Size, number> = { sm: 13, md: 15, wall: 26 };

// Severity colours are used for severity and nothing else (§5.3).
const SEVERITY_ICON: Record<Severity, IconName> = {
  low: 'sevLow',
  moderate: 'sevModerate',
  high: 'sevHigh',
  critical: 'sevCritical',
};
const SEVERITY_TEXT: Record<Severity, string> = {
  low: 'text-sev-low border-sev-low',
  moderate: 'text-sev-moderate border-sev-moderate',
  high: 'text-sev-high border-sev-high',
  critical: 'text-sev-critical border-sev-critical',
};

export function SeverityChip({ severity, size = 'md' }: { severity: Severity | null | undefined; size?: Size }) {
  const { t } = useTranslation();
  if (!severity) {
    return (
      <span className={`inline-flex items-center rounded-[3px] border border-dashed border-line-strong px-1.5 font-dense font-medium text-muted ${TEXT[size]}`}>
        <Icon name="sevUnset" size={ICON[size]} />
        {t('severity.unset')}
      </span>
    );
  }
  return (
    <span className={`inline-flex items-center rounded-[3px] border px-1.5 font-dense font-semibold ${SEVERITY_TEXT[severity]} ${TEXT[size]}`}>
      <Icon name={SEVERITY_ICON[severity]} size={ICON[size]} />
      {t(`severity.${severity}`)}
    </span>
  );
}

export type StatusKind = NodeStatus | IntegrationState | 'unknown';

const STATUS: Record<StatusKind, { icon: IconName; cls: string; key: string }> = {
  online: { icon: 'dot', cls: 'text-ok', key: 'nodeStatus.online' },
  connected: { icon: 'dot', cls: 'text-ok', key: 'state.connected' },
  stale: { icon: 'clock', cls: 'text-idle', key: 'state.stale' },
  never_seen: { icon: 'dashed', cls: 'text-idle', key: 'nodeStatus.never_seen' },
  never_connected: { icon: 'dashed', cls: 'text-idle', key: 'state.never_connected' },
  offline: { icon: 'slash', cls: 'text-down', key: 'nodeStatus.offline' },
  error: { icon: 'warn', cls: 'text-down', key: 'state.error' },
  unknown: { icon: 'question', cls: 'text-idle', key: 'state.unknown' },
};

/** Status = colour + icon + text, never colour alone. */
export function StatusChip({ status, size = 'md', label }: { status: StatusKind; size?: Size; label?: string }) {
  const { t } = useTranslation();
  const s = STATUS[status] ?? STATUS.unknown;
  return (
    <span className={`inline-flex items-center whitespace-nowrap font-dense font-medium ${s.cls} ${TEXT[size]}`}>
      <Icon name={s.icon} size={ICON[size]} />
      <span>{label ?? t(s.key)}</span>
    </span>
  );
}

const BADGE: Record<string, string> = {
  live: 'border-ok text-ok',
  replay: 'border-replay bg-replay text-on-solid',
  manual: 'border-line-strong text-fg',
  exercise: 'border-dashed border-line-strong text-fg',
  model: 'border-water text-water',
};

/** LIVE, REPLAY, MANUAL or EXERCISE (§0 rule 3). */
export function OriginBadge({ origin, size = 'sm' }: { origin: string | null | undefined; size?: Size }) {
  const { t } = useTranslation();
  const kind = originKind(origin);
  if (!kind) return null;
  const pad = size === 'wall' ? 'px-2 py-0.5 text-[24px]' : size === 'md' ? 'px-1.5 text-[12px]' : 'px-1 text-[11px]';
  return (
    <span className={`inline-flex items-center gap-1 rounded-[3px] border font-dense font-semibold tracking-wide ${BADGE[kind]} ${pad}`}>
      {kind === 'live' ? <Icon name="dot" size={size === 'wall' ? 18 : 9} /> : null}
      {t(`badge.${kind}`)}
    </span>
  );
}

export function useAgeText() {
  const { t } = useTranslation();
  return (seconds: number) => {
    const { unit, n } = ageParts(seconds);
    return unit === 'now' ? t('age.now') : t(`age.${unit}`, { n });
  };
}

/** "12 s ago", greyed with a "stale" chip once older than 3x the expected interval (N2). */
export function Age({
  at,
  expectedIntervalS,
  size = 'sm',
  showStale = true,
}: {
  at: string | null | undefined;
  expectedIntervalS?: number | null;
  size?: Size;
  showStale?: boolean;
}) {
  const now = useNow();
  const ageText = useAgeText();
  const { t } = useTranslation();
  const seconds = ageSeconds(at, now);
  if (seconds === null) return null;
  const stale = showStale && isStale(at, expectedIntervalS, now);
  return (
    <span className={`inline-flex items-center whitespace-nowrap font-dense text-muted ${TEXT[size]}`} title={at ?? undefined}>
      {stale ? (
        <span className="inline-flex items-center gap-1 rounded-[3px] border border-line-strong px-1 text-idle">
          <Icon name="clock" size={ICON[size] - 2} />
          {t('badge.stale')}
        </span>
      ) : null}
      <span className="ff-num">{ageText(seconds)}</span>
    </span>
  );
}

/** Source badge plus age: shown next to every number (§0 rule 3). */
export function Freshness({
  origin,
  at,
  expectedIntervalS,
  size = 'sm',
}: {
  origin: string | null | undefined;
  at: string | null | undefined;
  expectedIntervalS?: number | null;
  size?: Size;
}) {
  if (!origin && !at) return null;
  return (
    <span className={`inline-flex flex-wrap items-center ${size === 'wall' ? 'gap-3' : 'gap-1.5'}`}>
      <OriginBadge origin={origin} size={size} />
      <Age at={at} expectedIntervalS={expectedIntervalS} size={size} />
    </span>
  );
}
