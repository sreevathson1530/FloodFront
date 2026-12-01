import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { isStale } from '../lib/format';
import { useNow } from '../lib/now';
import type { Threshold, WallNode } from '../lib/types';
import { Age, OriginBadge, StatusChip } from './chips';
import { StaffGauge } from './StaffGauge';
import { Value } from './Value';

/** A node as the map would mark it: staff gauge, depth, rise rate and time to unsafe depth. */
export function NodeCard({
  node,
  thresholds,
  size,
  link = false,
}: {
  node: WallNode;
  thresholds: Threshold[];
  size: 'wall' | 'console';
  link?: boolean;
}) {
  const { t } = useTranslation();
  const now = useNow();
  const wall = size === 'wall';
  const depth = node.values.depth;
  const stale = isStale(depth.observed_at, depth.expected_interval_s, now) || node.status === 'stale' || node.status === 'offline';
  const neverSeen = node.status === 'never_seen';
  const label = `font-dense text-muted ${wall ? 'text-[24px]' : 'text-[12px]'}`;

  const title = (
    <span className={`block truncate font-semibold text-strong ${wall ? 'text-[32px]' : 'text-[15px]'}`}>{node.name}</span>
  );

  return (
    <article className={`flex min-w-0 gap-4 ${wall ? 'gap-6' : ''}`} aria-label={node.name}>
      <StaffGauge
        depth={depth.value}
        top={node.gauge_top_cm}
        thresholds={thresholds}
        calibrated={node.calibrated}
        stale={stale && !neverSeen}
        atCeiling={node.flags.includes('CEILING')}
        size={wall ? 'wall' : 'md'}
        height={wall ? undefined : 176}
      />
      <div className={`flex min-w-0 flex-col ${wall ? 'gap-4' : 'gap-2'}`}>
        <div className="min-w-0">
          {link ? (
            <Link to={`/console/sensors/${encodeURIComponent(node.node_id)}`} className="hover:underline">
              {title}
            </Link>
          ) : (
            title
          )}
          <span className={`flex flex-wrap items-center gap-x-3 gap-y-1 ${label}`}>
            <span className="ff-code">{node.node_id}</span>
            <StatusChip status={node.status} size={wall ? 'wall' : 'sm'} />
          </span>
        </div>
        <div className="flex flex-col gap-1">
          <span className={label}>{t('quantity.depth')}</span>
          <Value env={depth} kind="depth" size={wall ? 'wall' : 'lg'} />
          <span className="flex flex-wrap items-center gap-2">
            <OriginBadge origin={depth.observed_at ? depth.origin : null} size={wall ? 'wall' : 'sm'} />
            <Age at={node.last_seen_at} expectedIntervalS={node.expected_interval_s} size={wall ? 'wall' : 'sm'} />
          </span>
        </div>
        <div className="flex flex-col gap-0.5">
          <span className={label}>{t('quantity.rise')}</span>
          <Value env={node.values.rise} kind="rise" size={wall ? 'wallSm' : 'md'} />
        </div>
        <div className="flex flex-col gap-0.5">
          <span className={label}>{t('quantity.projected')}</span>
          <Value env={node.values.projected} kind="projected" size={wall ? 'wallSm' : 'md'} />
        </div>
      </div>
    </article>
  );
}
