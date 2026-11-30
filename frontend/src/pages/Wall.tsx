import { useQuery } from '@tanstack/react-query';
import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { Brand, Clock, ConnectionBar, Disclaimer, ReplayBanner, SimulationBanner } from '../components/chrome';
import { Freshness, OriginBadge, StatusChip } from '../components/chips';
import { Headlines } from '../components/Headlines';
import { NodeCard } from '../components/NodeCard';
import { EmptyState, ErrorBoundary } from '../components/states';
import { mm, PriorityChip } from '../components/ModelReview';
import { useReasonText, Value } from '../components/Value';
import { api, errorText } from '../lib/api';
import { noteServerTime } from '../lib/clock';
import { useLive } from '../lib/live';
import type { WallSummary } from '../lib/types';

// The wall view (§5.1): read from 5 m, no clicks, at least 24 px text, at most four headline
// numbers. Until the map exists (Phase 2), the nodes it would mark are listed on its left side.
export function WallPage() {
  const { t } = useTranslation();
  const live = useLive();
  const wall = useQuery({ queryKey: ['wall'], queryFn: () => api<WallSummary>('/wall/summary'), refetchInterval: 15_000 });

  useEffect(() => {
    if (wall.data) noteServerTime(wall.data.server_now);
  }, [wall.data]);

  return (
    <div className="flex min-h-screen flex-col bg-bg">
      <ReplayBanner size="wall" />
      <SimulationBanner size="wall" />
      <ConnectionBar size="wall" />
      <header className="flex items-center justify-between gap-8 border-b border-line px-10 py-5">
        <Brand size="wall" />
        <span className="inline-flex items-center gap-3">
          {live.mode === 'live' ? <OriginBadge origin="live" size="wall" /> : <OriginBadge origin="replay:" size="wall" />}
        </span>
        <Clock size="wall" />
      </header>

      <main className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_minmax(540px,34%)] gap-10 px-10 py-8">
        <ErrorBoundary>
          {wall.data ? (
            <WallNodes data={wall.data} />
          ) : (
            <WallLoading error={wall.error ? errorText(wall.error) : null} />
          )}
        </ErrorBoundary>
        <aside className="flex min-w-0 flex-col gap-8">
          <ErrorBoundary>
            <section aria-labelledby="wall-priority">
              <h2 id="wall-priority" className="text-[30px]">
                {t('wall.priority')}
              </h2>
              {wall.data ? <WallPriority data={wall.data} /> : null}
            </section>
          </ErrorBoundary>
          <ErrorBoundary>
            <section aria-label={t('wall.headlines')} className="border-t border-line pt-2">
              {wall.data ? <Headlines data={wall.data} size="wall" /> : null}
            </section>
          </ErrorBoundary>
        </aside>
      </main>

      <footer className="border-t border-line px-10 py-4">
        <Disclaimer size="wall" />
      </footer>
    </div>
  );
}

function WallLoading({ error }: { error: string | null }) {
  const { t } = useTranslation();
  return (
    <EmptyState size="wall" icon={error ? 'warn' : 'dashed'} title={error ? error : t('common.loading')}>
      {error ? t('wall.retrying') : null}
    </EmptyState>
  );
}

function WallPriority({ data }: { data: WallSummary }) {
  const { t } = useTranslation();
  const reasonText = useReasonText();
  if (data.priority_hotspots.items.length === 0) {
    return (
      <EmptyState size="wall" icon="map" title={reasonText(data.priority_hotspots.reason)}>
        {t('wall.priorityEmpty')}
      </EmptyState>
    );
  }
  return (
    <div className="flex flex-col gap-4">
      <ol className="flex flex-col divide-y divide-line">
        {data.priority_hotspots.items.map((p) => (
          <li key={p.hotspot_id} className="flex items-center gap-5 py-3">
            <span className="ff-num w-10 text-right text-[30px] text-muted">{p.rank}</span>
            <span className="min-w-0 flex-1">
              <span className="block truncate text-[32px] font-semibold text-strong">{p.name}</span>
              <span className="font-dense text-[22px] text-muted">
                {t('wall.priorityRain', { last: mm(p.last_hour_mm), next: mm(p.next_hour_mm) })}
              </span>
            </span>
            <PriorityChip priority={p.priority} />
          </li>
        ))}
      </ol>
      <p className="font-dense text-[22px] text-muted">{t('wall.priorityNote')}</p>
    </div>
  );
}

function WallNodes({ data }: { data: WallSummary }) {
  const { t } = useTranslation();
  const nodes = data.nodes;
  return (
    <section aria-labelledby="wall-nodes" className="flex min-w-0 flex-col gap-5">
      <div>
        <h2 id="wall-nodes" className="text-[30px]">
          {t('wall.nodes')}
        </h2>
        <p className="mt-1 font-dense text-[24px] text-muted">{t('wall.mapNote')}</p>
      </div>
      {nodes.length === 0 ? (
        <EmptyState size="wall" icon="gauge" title={t('reason.NO_NODES')}>
          {t('wall.noNodes')}
        </EmptyState>
      ) : nodes.length <= 4 ? (
        <div className="grid min-h-0 grid-cols-2 gap-x-10 gap-y-8">
          {nodes.map((n) => (
            <NodeCard key={n.node_id} node={n} thresholds={data.thresholds} size="wall" />
          ))}
        </div>
      ) : (
        <WallNodeList data={data} />
      )}
    </section>
  );
}

/** More than four nodes: deepest first, one line each, still with source and age. */
function WallNodeList({ data }: { data: WallSummary }) {
  const { t } = useTranslation();
  const sorted = [...data.nodes].sort((a, b) => (b.values.depth.value ?? -1) - (a.values.depth.value ?? -1));
  const shown = sorted.slice(0, 10);
  return (
    <div className="flex flex-col">
      <div className="grid grid-cols-[minmax(0,1.4fr)_1fr_1fr_1fr] gap-6 border-b border-line pb-2 font-dense text-[24px] text-muted">
        <span>{t('wall.node')}</span>
        <span>{t('quantity.depth')}</span>
        <span>{t('quantity.rise')}</span>
        <span>{t('quantity.projected')}</span>
      </div>
      {shown.map((n) => (
        <div key={n.node_id} className="grid grid-cols-[minmax(0,1.4fr)_1fr_1fr_1fr] items-start gap-6 border-b border-line py-3">
          <span className="flex min-w-0 flex-col">
            <span className="truncate text-[28px] font-semibold text-strong">{n.name}</span>
            <StatusChip status={n.status} size="wall" />
          </span>
          <span className="flex flex-col gap-1">
            <Value env={n.values.depth} kind="depth" size="wallSm" />
            <Freshness origin={n.values.depth.origin} at={n.last_seen_at} expectedIntervalS={n.expected_interval_s} size="wall" />
          </span>
          <Value env={n.values.rise} kind="rise" size="wallSm" />
          <Value env={n.values.projected} kind="projected" size="wallSm" />
        </div>
      ))}
      {sorted.length > shown.length ? (
        <p className="pt-3 font-dense text-[24px] text-muted">{t('wall.moreNodes', { n: sorted.length - shown.length })}</p>
      ) : null}
    </div>
  );
}
