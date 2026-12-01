import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { formatCount, hasValue } from '../lib/format';
import type { Envelope, WallSummary } from '../lib/types';
import { Freshness, OriginBadge, SeverityChip } from './chips';
import { useReasonText, Value } from './Value';

type Size = 'wall' | 'console';

const NUMBER: Record<Size, string> = {
  wall: 'text-[76px] leading-[0.95]',
  console: 'text-[30px] leading-none',
};
const NOTE: Record<Size, string> = {
  wall: 'text-[24px]',
  console: 'text-[12px]',
};

function Missing({ reason, size, pair = false }: { reason: string | null; size: Size; pair?: boolean }) {
  const reasonText = useReasonText();
  return (
    <span className="flex flex-col">
      <span className={`font-semibold text-muted ${NUMBER[size]}`} aria-hidden="true">
        {pair ? '— / —' : '—'}
      </span>
      <span className={`font-dense text-muted ${NOTE[size]}`}>{reasonText(reason)}</span>
    </span>
  );
}

function Count({ env, total, size }: { env: Envelope; total?: number | null; size: Size }) {
  if (!hasValue(env)) return <Missing reason={env.reason} size={size} />;
  return (
    <span className="flex flex-col gap-1">
      <span className={`ff-num font-semibold text-strong ${NUMBER[size]}`}>
        {formatCount(env.value)}
        {total !== undefined && total !== null ? <span className="text-muted">{` / ${formatCount(total)}`}</span> : null}
      </span>
      <Freshness origin={env.origin} at={env.observed_at} size={size === 'wall' ? 'wall' : 'sm'} />
    </span>
  );
}

/** Confirmed and unverified are kept apart and never summed over time (§5.1). */
function People({ data, size }: { data: WallSummary; size: Size }) {
  const { t } = useTranslation();
  const people = data.people_in_water;
  if (!hasValue(people.confirmed) && !hasValue(people.unverified) && people.confirmed.reason === people.unverified.reason) {
    return <Missing reason={people.confirmed.reason} size={size} pair />;
  }
  const label = `font-dense font-medium text-fg ${NOTE[size]}`;
  return (
    <span className="flex items-end gap-4">
      <span className="flex flex-col">
        <Count env={people.confirmed} size={size} />
        <span className={label}>{t('headline.confirmed')}</span>
      </span>
      <span className="flex flex-col">
        <Count env={people.unverified} size={size} />
        <span className={label}>{t('headline.unverified')}</span>
      </span>
    </span>
  );
}

function Critical({ data, size }: { data: WallSummary; size: Size }) {
  const env = data.critical_alerts;
  if (!hasValue(env) || env.value === 0) return <Count env={env} size={size} />;
  return (
    <span className="flex flex-col gap-2">
      <span className="ff-pulse-critical inline-flex w-fit items-center gap-3 rounded-[6px] px-2">
        <span className={`ff-num font-semibold text-sev-critical ${NUMBER[size]}`}>{formatCount(env.value)}</span>
        <SeverityChip severity="critical" size={size === 'wall' ? 'wall' : 'md'} />
      </span>
      <OriginBadge origin={env.origin} size={size === 'wall' ? 'wall' : 'sm'} />
    </span>
  );
}

function MaxDepth({ data, size }: { data: WallSummary; size: Size }) {
  const { t } = useTranslation();
  const env = data.max_depth_now;
  if (!hasValue(env)) return <Missing reason={env.reason} size={size} />;
  return (
    <span className="flex flex-col gap-1">
      <Value env={env} kind="depth" size={size === 'wall' ? 'wall' : 'xl'} meta />
      {data.max_depth_now.node_name ? <span className={`font-dense text-muted ${NOTE[size]}`}>{t('headline.atNode', { node: data.max_depth_now.node_name })}</span> : null}
    </span>
  );
}

/** Wall: one row per number, label on the left and the number on the right, as in the §5.1 layout. */
function WallRow({ label, note, children }: { label: string; note?: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)_auto] items-start gap-x-8 border-b border-line py-4 last:border-b-0">
      <dt className="flex min-w-0 flex-col gap-1 pt-1">
        <span className="font-dense text-[30px] font-medium text-fg">{label}</span>
        {note ? <span className="font-dense text-[24px] text-muted">{note}</span> : null}
      </dt>
      <dd className="flex flex-col items-end text-right">{children}</dd>
    </div>
  );
}

/** The four headline numbers (§5.1: at most four). */
export function Headlines({ data, size }: { data: WallSummary; size: Size }) {
  const { t } = useTranslation();

  if (size === 'wall') {
    return (
      <dl className="flex flex-col">
        <WallRow label={t('headline.people')} note={`${t('headline.confirmed')} / ${t('headline.unverified')}. ${t('headline.peopleNote')}`}>
          <People data={data} size="wall" />
        </WallRow>
        <WallRow label={t('headline.maxDepth')}>
          <MaxDepth data={data} size="wall" />
        </WallRow>
        <WallRow label={t('headline.critical')}>
          <Critical data={data} size="wall" />
        </WallRow>
        <WallRow label={t('headline.nodesOnline')}>
          <Count env={data.nodes_online} total={data.nodes_online.total} size="wall" />
        </WallRow>
      </dl>
    );
  }

  const label = 'font-dense text-[13px] font-medium text-fg';
  const cell = 'flex min-w-0 flex-col gap-1.5 border-l border-line pl-4 first:border-l-0 first:pl-0';
  return (
    <dl className="grid grid-cols-2 gap-4 lg:grid-cols-4">
      <div className={cell}>
        <dt className={label}>{t('headline.people')}</dt>
        <dd className="flex flex-col gap-1">
          <People data={data} size="console" />
          <span className="font-dense text-[12px] text-muted">
            {t('headline.peopleScale')} {t('headline.peopleNote')}
          </span>
        </dd>
      </div>
      <div className={cell}>
        <dt className={label}>{t('headline.maxDepth')}</dt>
        <dd>
          <MaxDepth data={data} size="console" />
        </dd>
      </div>
      <div className={cell}>
        <dt className={label}>{t('headline.critical')}</dt>
        <dd>
          <Critical data={data} size="console" />
        </dd>
      </div>
      <div className={cell}>
        <dt className={label}>{t('headline.nodesOnline')}</dt>
        <dd>
          <Count env={data.nodes_online} total={data.nodes_online.total} size="console" />
        </dd>
      </div>
    </dl>
  );
}
