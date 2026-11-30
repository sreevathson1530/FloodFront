import { useQuery } from '@tanstack/react-query';
import { lazy, Suspense, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { Age, SeverityChip, StatusChip } from '../../components/chips';
import { Headlines } from '../../components/Headlines';
import { Icon } from '../../components/Icon';
import { TopSites } from '../../components/ModelReview';
import { NodeCard } from '../../components/NodeCard';
import { RainLegend, RainSourceLine, RainSummary, RainTable } from '../../components/RainPanel';
import { EmptyState, Panel, QueryView } from '../../components/states';
import { useReasonText } from '../../components/Value';
import { api } from '../../lib/api';
import { isAdmin, useUser } from '../../lib/auth';
import { noteServerTime } from '../../lib/clock';
import { formatClock } from '../../lib/format';
import { useLive } from '../../lib/live';
import { useModelReview } from '../../lib/model';
import type { AlertsResponse, HotspotsResponse, WallSummary } from '../../lib/types';
import { PageHeader } from './Shell';

// MapLibre is large and needs WebGL: load it only where the map is shown.
const HotspotMap = lazy(() => import('../../components/HotspotMap'));

export function OverviewPage() {
  const { t } = useTranslation();
  const user = useUser();
  const reasonText = useReasonText();
  const wall = useQuery({ queryKey: ['wall'], queryFn: () => api<WallSummary>('/wall/summary'), refetchInterval: 15_000 });
  const alerts = useQuery({ queryKey: ['alerts', 'active'], queryFn: () => api<AlertsResponse>('/alerts?scope=active') });
  const review = useModelReview();
  const hotspots = useQuery({ queryKey: ['hotspots'], queryFn: () => api<HotspotsResponse>('/hotspots'), refetchInterval: 60_000 });

  useEffect(() => {
    if (wall.data) noteServerTime(wall.data.server_now);
  }, [wall.data]);

  return (
    <>
      <PageHeader title={t('nav.overview')} />
      <Panel className="mb-4">
        <QueryView query={wall}>{(data) => <Headlines data={data} size="console" />}</QueryView>
      </Panel>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.55fr)_minmax(320px,1fr)] lg:grid-cols-[minmax(0,1.4fr)_minmax(300px,1fr)]">
        <div className="flex min-w-0 flex-col gap-4">
          <Panel
            title={t('overview.nodes')}
            actions={
              <Link to="/console/sensors" className="ff-link font-dense text-[13px]">
                {t('overview.allSensors')}
              </Link>
            }
          >
            <QueryView query={wall}>
              {(data) =>
                data.nodes.length === 0 ? (
                  <EmptyState
                    icon="gauge"
                    title={t('reason.NO_NODES')}
                    action={
                      isAdmin(user?.role) ? (
                        <Link to="/console/settings/nodes" className="ff-btn">
                          <Icon name="plus" size={14} />
                          {t('sensors.addNode')}
                        </Link>
                      ) : null
                    }
                  >
                    {isAdmin(user?.role) ? t('sensors.emptyAdmin') : t('sensors.emptyOther')}
                  </EmptyState>
                ) : (
                  <div className="grid grid-cols-[repeat(auto-fill,minmax(250px,1fr))] gap-x-6 gap-y-5">
                    {data.nodes.map((n) => (
                      <NodeCard key={n.node_id} node={n} thresholds={data.thresholds} size="console" link />
                    ))}
                  </div>
                )
              }
            </QueryView>
          </Panel>
          <Panel title={t('overview.map')} actions={hotspots.data ? <RainSourceLine data={hotspots.data} /> : null}>
            <QueryView query={hotspots}>
              {(data) =>
                data.hotspots.length === 0 ? (
                  <EmptyState icon="map" title={reasonText('NO_HOTSPOTS')}>
                    {t('overview.mapEmpty')}
                  </EmptyState>
                ) : (
                  <div className="flex flex-col gap-3">
                    <RainSummary data={data} />
                    <Suspense fallback={<div className="h-[340px] rounded-[3px] bg-raised" />}>
                      <HotspotMap data={data} />
                    </Suspense>
                    <RainLegend />
                  </div>
                )
              }
            </QueryView>
          </Panel>
          {hotspots.data && hotspots.data.hotspots.length > 0 ? (
            <Panel title={t('rain.title', { count: hotspots.data.hotspots.length })} bodyClassName="p-0">
              <p className="px-3 pt-3 text-[13px] text-fg">{t('rain.intro')}</p>
              <RainTable data={hotspots.data} />
            </Panel>
          ) : null}
        </div>

        <div className="flex min-w-0 flex-col gap-4">
          <Panel title={review.data?.review ? t('overview.priorityModel') : t('overview.priority')} bodyClassName={review.data?.review ? 'p-0' : 'p-3'}>
            {review.data?.review ? (
              <TopSites review={review.data.review} />
            ) : (
              <QueryView query={wall}>
                {(data) => (
                  <EmptyState icon="forecast" title={reasonText(review.data?.configured ? 'MODEL_NOT_CALLED_YET' : data.priority_hotspots.reason)}>
                    {t('overview.priorityEmpty')}
                  </EmptyState>
                )}
              </QueryView>
            )}
          </Panel>
          <Panel
            title={t('overview.activeAlerts')}
            actions={
              <Link to="/console/alerts" className="ff-link font-dense text-[13px]">
                {t('overview.allAlerts')}
              </Link>
            }
            bodyClassName="p-0"
          >
            <QueryView query={alerts}>
              {(data) =>
                data.alerts.length === 0 ? (
                  <div className="px-3">
                    <EmptyState icon="check" title={t('alerts.noneActive')}>
                      {t('alerts.noneActiveHint')}
                    </EmptyState>
                  </div>
                ) : (
                  <ul className="divide-y divide-line">
                    {data.alerts.slice(0, 6).map((a) => (
                      <li key={a.id} className="flex flex-col gap-1 px-3 py-2">
                        <span className="flex flex-wrap items-center gap-2">
                          <SeverityChip severity={a.severity} size="sm" />
                          <span className="font-dense text-[12px] text-muted">{t(`alertStatus.${a.status}`)}</span>
                          <Age at={a.opened_at} size="sm" showStale={false} />
                        </span>
                        <Link to="/console/alerts" className="text-[13px] text-strong hover:underline">
                          {a.title}
                        </Link>
                      </li>
                    ))}
                  </ul>
                )
              }
            </QueryView>
          </Panel>
          <EventFeed />
        </div>
      </div>
    </>
  );
}

function EventFeed() {
  const { t } = useTranslation();
  const live = useLive();
  return (
    <Panel title={t('overview.events')} bodyClassName="p-0">
      {live.feed.length === 0 ? (
        <div className="px-3">
          <EmptyState icon="health" title={t('overview.eventsEmpty')}>
            {t('overview.eventsHint')}
          </EmptyState>
        </div>
      ) : (
        <ol className="max-h-[320px] divide-y divide-line overflow-y-auto">
          {live.feed.map((e) => (
            <li key={e.id} className="flex items-start gap-3 px-3 py-1.5 font-dense text-[13px]">
              <time className="ff-num shrink-0 text-muted">{formatClock(e.at)}</time>
              <span className="flex min-w-0 flex-wrap items-center gap-2">
                {e.kind === 'alert' || e.kind === 'action' ? <SeverityChip severity={e.severity} size="sm" /> : null}
                {e.status ? (
                  // the chip carries the event text, so the state reads as colour + icon + words
                  <Link to={e.link ?? '/console/health'} className="hover:underline">
                    <StatusChip status={e.status} size="sm" label={t(e.key, e.params)} />
                  </Link>
                ) : e.link ? (
                  <Link to={e.link} className="text-fg hover:underline">
                    {t(e.key, e.params)}
                  </Link>
                ) : (
                  <span className="text-fg">{t(e.key, e.params)}</span>
                )}
              </span>
            </li>
          ))}
        </ol>
      )}
    </Panel>
  );
}
