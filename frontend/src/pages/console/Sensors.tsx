import { useQuery } from '@tanstack/react-query';
import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { Freshness, StatusChip } from '../../components/chips';
import { Icon } from '../../components/Icon';
import { StaffGauge } from '../../components/StaffGauge';
import { EmptyState, Panel, QueryView } from '../../components/states';
import { Value } from '../../components/Value';
import { api } from '../../lib/api';
import { isAdmin, useUser } from '../../lib/auth';
import { noteServerTime } from '../../lib/clock';
import { formatInterval, isStale } from '../../lib/format';
import { useNow } from '../../lib/now';
import type { NodesResponse, NodeView, Threshold, WallSummary } from '../../lib/types';
import { PageHeader } from './Shell';

/** §5.2 item 4: every node, its status and every derived value, each with a reason when missing. */
export function SensorsPage() {
  const { t } = useTranslation();
  const user = useUser();
  const nodes = useQuery({ queryKey: ['nodes'], queryFn: () => api<NodesResponse>('/nodes'), refetchInterval: 30_000 });
  // Thresholds for the gauges come with the wall summary (drawn only when set).
  const wall = useQuery({ queryKey: ['wall'], queryFn: () => api<WallSummary>('/wall/summary') });
  const thresholds = wall.data?.thresholds ?? [];

  useEffect(() => {
    if (nodes.data) noteServerTime(nodes.data.server_now);
  }, [nodes.data]);

  return (
    <>
      <PageHeader
        title={t('nav.sensors')}
        actions={
          isAdmin(user?.role) ? (
            <Link to="/console/settings/nodes" className="ff-btn">
              <Icon name="plus" size={14} />
              {t('sensors.addNode')}
            </Link>
          ) : null
        }
      >
        {t('sensors.intro')}
      </PageHeader>
      <Panel bodyClassName="p-0">
        <QueryView query={nodes}>
          {(data) =>
            data.nodes.length === 0 ? (
              <div className="px-4">
                <EmptyState
                  size="page"
                  icon="gauge"
                  title={t('reason.NO_NODES')}
                  action={
                    isAdmin(user?.role) ? (
                      <Link to="/console/settings/nodes" className="ff-btn ff-btn-primary">
                        <Icon name="plus" size={14} />
                        {t('sensors.addNode')}
                      </Link>
                    ) : null
                  }
                >
                  {isAdmin(user?.role) ? t('sensors.emptyAdmin') : t('sensors.emptyOther')}
                </EmptyState>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="ff-table min-w-[960px]">
                  <thead>
                    <tr>
                      <th scope="col">{t('sensors.col.node')}</th>
                      <th scope="col">{t('sensors.col.status')}</th>
                      <th scope="col" colSpan={2}>
                        {t('quantity.depth')}
                      </th>
                      <th scope="col">{t('quantity.rise')}</th>
                      <th scope="col">{t('quantity.projected')}</th>
                      <th scope="col">{t('sensors.col.temp')}</th>
                      <th scope="col">{t('sensors.col.rain')}</th>
                      <th scope="col">{t('quantity.battery')}</th>
                      <th scope="col">{t('sensors.col.signal')}</th>
                      <th scope="col">{t('sensors.col.loss')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.nodes.map((n) => (
                      <NodeRow key={n.node_id} node={n} thresholds={thresholds} />
                    ))}
                  </tbody>
                </table>
              </div>
            )
          }
        </QueryView>
      </Panel>
    </>
  );
}

function NodeRow({ node, thresholds }: { node: NodeView; thresholds: Threshold[] }) {
  const { t } = useTranslation();
  const now = useNow();
  const v = node.values;
  const stale = isStale(v.depth.observed_at, node.expected_interval_s, now);

  const nameCell = (
    <td>
      <Link to={`/console/sensors/${encodeURIComponent(node.node_id)}`} className="font-semibold text-strong hover:underline">
        {node.name}
      </Link>
      <div className="ff-code text-muted">{node.node_id}</div>
    </td>
  );

  const statusCell = (
    <td>
      <StatusChip status={node.status} size="sm" />
      <div className="mt-0.5">
        {node.last_seen_at ? (
          <Freshness origin={node.latest_reading?.origin ?? 'live'} at={node.last_seen_at} expectedIntervalS={node.expected_interval_s} />
        ) : (
          <span className="text-[11px] text-muted">{t('sensors.every', { interval: formatInterval(node.expected_interval_s) })}</span>
        )}
      </div>
    </td>
  );

  if (node.status === 'never_seen' || !node.latest_reading) {
    // One reason for the whole row instead of eleven identical dashes.
    return (
      <tr>
        {nameCell}
        {statusCell}
        <td colSpan={9}>
          <span className="inline-flex items-baseline gap-2 text-muted">
            <span aria-hidden="true">—</span>
            {t('sensors.neverSeenRow', { interval: formatInterval(node.expected_interval_s) })}
            {!node.calibrated ? ` ${t('sensors.alsoNotCalibrated')}` : ''}
          </span>
        </td>
      </tr>
    );
  }

  return (
    <tr className={stale ? 'opacity-80' : undefined}>
      {nameCell}
      {statusCell}
      <td className="w-[26px] pr-0">
        <StaffGauge
          size="sm"
          depth={v.depth.value}
          top={node.gauge_top_cm}
          thresholds={thresholds}
          calibrated={node.calibrated}
          stale={stale}
          atCeiling={node.flags.includes('CEILING')}
        />
      </td>
      <td>
        <Value env={v.depth} kind="depth" size="md" />
        {node.flags.length ? (
          <div className="mt-0.5 inline-flex items-center gap-1 text-[11px] text-down" title={node.flags.map((f) => t(`flag.${f}`)).join('\n')}>
            <Icon name="warn" size={12} />
            {t('sensors.flags', { count: node.flags.length })}
          </div>
        ) : null}
      </td>
      <td>
        <Value env={v.rise} kind="rise" size="sm" />
      </td>
      <td>
        <Value env={v.projected} kind="projected" size="sm" />
      </td>
      <td>
        <Value env={v.temp} kind="temp" size="sm" />
      </td>
      <td>
        <div className="flex flex-col gap-1">
          <Value env={v.rain_15} kind="rain_15" size="sm" stack={false} />
          <Value env={v.rain_60} kind="rain_60" size="sm" stack={false} />
        </div>
      </td>
      <td>
        <Value env={v.battery} kind="battery" size="sm" />
      </td>
      <td>
        <div className="flex flex-col gap-1">
          <Value env={v.rssi} kind="rssi" size="sm" stack={false} />
          <Value env={v.snr} kind="snr" size="sm" stack={false} />
        </div>
      </td>
      <td>
        <Value env={v.packet_loss} kind="packet_loss" size="sm" />
      </td>
    </tr>
  );
}
