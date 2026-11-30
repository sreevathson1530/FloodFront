import { useQuery } from '@tanstack/react-query';
import { useEffect, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { Age, StatusChip, type StatusKind } from '../../components/chips';
import { Icon } from '../../components/Icon';
import { EmptyState, Panel, QueryView } from '../../components/states';
import { useReasonText } from '../../components/Value';
import { api } from '../../lib/api';
import { isAdmin, useUser } from '../../lib/auth';
import { clockOffsetMs, noteServerTime } from '../../lib/clock';
import { formatCount, formatDateTime, formatDuration } from '../../lib/format';
import { useLive } from '../../lib/live';
import type { GatewayView, HealthSnapshot, IngestError, UnknownNode } from '../../lib/types';
import { PageHeader } from './Shell';

/** §5.2 item 10: every integration with its state, last message, counts, errors and how to connect it. */
export function HealthPage() {
  const { t } = useTranslation();
  const health = useQuery({ queryKey: ['health'], queryFn: () => api<HealthSnapshot>('/health'), refetchInterval: 5_000 });

  useEffect(() => {
    if (health.data?.server_now) noteServerTime(health.data.server_now);
  }, [health.data]);

  return (
    <>
      <PageHeader title={t('nav.health')}>{t('health.intro')}</PageHeader>
      <QueryView query={health}>
        {(data) => (
          <div className="flex flex-col gap-4">
            <Integrations data={data} />
            <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
              <IngestCounts data={data} />
              <UnknownNodes items={data.sensor_ingest?.unknown_node_ids ?? []} />
            </div>
            <IngestErrors errors={data.sensor_ingest?.last_errors ?? []} />
            <HowToConnect />
          </div>
        )}
      </QueryView>
    </>
  );
}

function Row({ name, code, state, label, at, children }: { name: string; code?: string; state: StatusKind; label?: string; at?: string | null; children?: ReactNode }) {
  return (
    <tr>
      <th scope="row" className="font-semibold text-strong">
        {name}
        {code ? <div className="ff-code font-normal text-muted">{code}</div> : null}
      </th>
      <td>
        <StatusChip status={state} size="sm" label={label} />
      </td>
      <td className="whitespace-nowrap">{at ? <Age at={at} showStale={false} /> : <span className="text-muted">—</span>}</td>
      <td className="text-fg">{children}</td>
    </tr>
  );
}

function GatewayRow({ gw }: { gw: GatewayView }) {
  const { t } = useTranslation();
  const lines: string[] = [];
  if (gw.last_heartbeat_at && gw.heartbeat_sender) lines.push(t(`health.heartbeatFrom.${gw.heartbeat_sender}`, { defaultValue: gw.heartbeat_sender }));
  if (gw.serial_state) lines.push(t(`health.serial.${gw.serial_state}`, { defaultValue: gw.serial_state }));
  if (gw.detail) lines.push(gw.detail);
  return (
    <Row
      name={t('health.gateway', { name: gw.name })}
      code={gw.gateway_id}
      state={gw.revoked ? 'error' : gw.state}
      label={gw.revoked ? t('health.revoked') : undefined}
      at={gw.last_heartbeat_at ?? gw.last_seen_at}
    >
      {lines.length ? (
        <ul className="flex flex-col">
          {lines.map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
      ) : gw.state === 'never_connected' ? (
        <span className="text-muted">{t('health.gatewayNever')}</span>
      ) : null}
      {gw.last_seen_at ? <div className="text-muted">{t('health.lastPacket', { at: formatDateTime(gw.last_seen_at) })}</div> : null}
    </Row>
  );
}

function Integrations({ data }: { data: HealthSnapshot }) {
  const { t } = useTranslation();
  const reasonText = useReasonText();
  const live = useLive();
  const user = useUser();
  const screenState: StatusKind = live.lost ? 'error' : live.status === 'open' ? 'connected' : live.lastMessageAt ? 'stale' : 'never_connected';
  const lastMessage = live.lastMessageAt ? new Date(live.lastMessageAt + clockOffsetMs()).toISOString() : null;
  const offset = clockOffsetMs();

  return (
    <Panel title={t('health.integrations')} bodyClassName="p-0">
      <div className="overflow-x-auto">
        <table className="ff-table">
          <thead>
            <tr>
              <th scope="col">{t('health.col.integration')}</th>
              <th scope="col">{t('health.col.state')}</th>
              <th scope="col">{t('health.col.last')}</th>
              <th scope="col">{t('health.col.detail')}</th>
            </tr>
          </thead>
          <tbody>
            <Row name={t('health.db')} state={data.db.state}>
              {data.db.state === 'error' ? reasonText('DATABASE_UNREACHABLE') : t('health.dbOk')}
            </Row>
            <Row name={t('health.ingest')} state={data.sensors.state} at={data.sensors.last_message_at}>
              {data.sensors.state === 'never_connected' ? t('health.ingestNever') : t('health.ingestDetail')}
            </Row>
            {data.gateways.length === 0 ? (
              <Row name={t('health.gateways')} state="never_connected">
                <span className="text-muted">{t('health.noGateways')}.</span>{' '}
                {isAdmin(user?.role) ? (
                  <Link to="/console/settings/gateways" className="ff-link">
                    {t('health.addGateway')}
                  </Link>
                ) : null}
              </Row>
            ) : (
              data.gateways.map((g) => <GatewayRow key={g.gateway_id} gw={g} />)
            )}
            <Row name={t('health.model')} state={data.model.state}>
              {reasonText(data.model.reason)}
            </Row>
            <Row name={t('health.cameras')} state={data.cameras.state}>
              {reasonText(data.cameras.reason)}
            </Row>
            {data.rain ? (
              <Row name={t('health.rain')} state={data.rain.state} at={data.rain.last_message_at}>
                {data.rain.reason ? reasonText(data.rain.reason) : t('health.rainDetail')}
              </Row>
            ) : null}
            <Row name={t('health.screen')} state={screenState} label={live.lost ? t('connection.lostShort') : undefined} at={lastMessage}>
              {t(data.backend?.live_transport === 'poll' ? 'health.screenDetailPoll' : 'health.screenDetail', {
                offset: Math.abs(offset) < 50 ? formatDuration(0) : `${offset > 0 ? '+' : '−'}${formatDuration(Math.abs(offset))}`,
                clients: data.backend?.websocket_clients ?? 0,
                seconds: data.backend?.poll_interval_s ?? 4,
              })}
              {data.backend?.version ? <div className="text-muted">{t('health.version', { v: data.backend.version })}</div> : null}
            </Row>
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

function IngestCounts({ data }: { data: HealthSnapshot }) {
  const { t } = useTranslation();
  const ingest = data.sensor_ingest;
  const items = [
    { key: 'messages', value: ingest?.messages ?? 0 },
    { key: 'duplicates', value: ingest?.duplicates ?? 0 },
    { key: 'rejected', value: ingest?.rejected ?? 0 },
  ];
  return (
    <Panel title={t('health.counts')}>
      <dl className="grid grid-cols-3 gap-4">
        {items.map((it) => (
          <div key={it.key} className="flex flex-col gap-1">
            <dt className="font-dense text-[12px] text-muted">{t(`health.count.${it.key}`)}</dt>
            <dd className={`ff-num text-[26px] font-semibold leading-none ${it.key === 'rejected' && it.value > 0 ? 'text-down' : 'text-strong'}`}>
              {formatCount(it.value)}
            </dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 font-dense text-[12px] text-muted">
        {t('health.countsNote')}{' '}
        {ingest?.last_message_at ? (
          <>
            {t('health.lastAccepted')} <Age at={ingest.last_message_at} showStale={false} />
          </>
        ) : null}
      </p>
    </Panel>
  );
}

function UnknownNodes({ items }: { items: UnknownNode[] }) {
  const { t } = useTranslation();
  const user = useUser();
  const admin = isAdmin(user?.role);
  return (
    <Panel title={t('health.unknown')} bodyClassName="p-0">
      {items.length === 0 ? (
        <div className="px-3">
          <EmptyState icon="check" title={t('health.unknownNone')}>
            {t('health.unknownHint')}
          </EmptyState>
        </div>
      ) : (
        <table className="ff-table text-[13px]">
          <thead>
            <tr>
              <th scope="col">{t('health.col.nodeId')}</th>
              <th scope="col">{t('health.col.packets')}</th>
              <th scope="col">{t('health.col.lastSeen')}</th>
              <th scope="col">
                <span className="sr-only">{t('health.col.register')}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {items.map((n) => (
              <tr key={n.node_id}>
                <td>
                  <span className="ff-code text-strong">{n.node_id}</span>
                  {n.gateway_id ? <div className="text-[12px] text-muted">{t('health.via', { gateway: n.gateway_id })}</div> : null}
                </td>
                <td className="ff-num">{formatCount(n.count)}</td>
                <td className="whitespace-nowrap">
                  <Age at={n.last_seen_at} showStale={false} />
                  <div className="text-[12px] text-muted">{t('health.firstSeen', { at: formatDateTime(n.first_seen_at) })}</div>
                </td>
                <td className="text-right">
                  {admin ? (
                    <Link to={`/console/settings/nodes?node_id=${encodeURIComponent(n.node_id)}`} className="ff-btn">
                      <Icon name="plus" size={14} />
                      {t('health.register')}
                    </Link>
                  ) : (
                    <span className="text-[12px] text-muted">{t('health.askAdmin')}</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}

function IngestErrors({ errors }: { errors: IngestError[] }) {
  const { t } = useTranslation();
  return (
    <Panel title={t('health.errors', { n: errors.length })} bodyClassName="p-0">
      {errors.length === 0 ? (
        <div className="px-3">
          <EmptyState icon="check" title={t('health.errorsNone')}>
            {t('health.errorsHint')}
          </EmptyState>
        </div>
      ) : (
        <div className="max-h-[480px] overflow-auto">
          <table className="ff-table text-[13px]">
            <thead>
              <tr>
                <th scope="col">{t('health.col.at')}</th>
                <th scope="col">{t('health.col.error')}</th>
                <th scope="col">{t('health.col.problems')}</th>
                <th scope="col">{t('health.col.source')}</th>
              </tr>
            </thead>
            <tbody>
              {errors.map((e, i) => (
                <tr key={`${e.at}-${i}`}>
                  <td className="ff-num whitespace-nowrap">{formatDateTime(e.at)}</td>
                  <td>
                    <span className="text-strong">{e.message}</span>
                    <div className="ff-code text-[12px] text-muted">
                      {e.status} {e.code}
                    </div>
                  </td>
                  <td>
                    {e.problems?.length ? (
                      <ul className="flex flex-col gap-0.5">
                        {e.problems.map((p, j) => (
                          <li key={j}>
                            <span className="ff-code text-fg">{p.field}</span> <span className="text-muted">{p.problem}</span>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <span className="text-muted">—</span>
                    )}
                  </td>
                  <td className="whitespace-nowrap">
                    {e.gateway_id ? <div className="ff-code">{t('health.gatewayShort', { id: e.gateway_id })}</div> : null}
                    {e.node_id ? <div className="ff-code">{t('health.nodeShort', { id: e.node_id })}</div> : null}
                    {!e.gateway_id && !e.node_id ? <span className="text-muted">—</span> : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

function Command({ children }: { children: string }) {
  return <pre className="ff-code mt-1 overflow-x-auto rounded-[3px] border border-line bg-bg px-2 py-1.5 text-fg">{children}</pre>;
}

/** The connection steps are a real sequence, so they are numbered. */
function HowToConnect() {
  const { t } = useTranslation();
  return (
    <Panel title={t('health.howTo')}>
      <ol className="flex max-w-[80ch] list-decimal flex-col gap-3 pl-5 text-[13px] text-fg marker:text-muted">
        <li>
          {t('health.step1')}{' '}
          <Link to="/console/settings/gateways" className="ff-link">
            {t('settings.gateways')}
          </Link>
        </li>
        <li>
          {t('health.step2')}{' '}
          <Link to="/console/settings/nodes" className="ff-link">
            {t('settings.nodes')}
          </Link>
        </li>
        <li>
          {t('health.step3')}
          <Command>{'python tools/serial_bridge.py --list-ports'}</Command>
        </li>
        <li>
          {t('health.step4')}
          <Command>{'set FLOODFRONT_GATEWAY_KEY=<key from step 1>\npython tools/serial_bridge.py --port <COM port> --gateway-id <gateway ID>'}</Command>
        </li>
        <li>{t('health.step5')}</li>
      </ol>
      <p className="mt-3 font-dense text-[12px] text-muted">{t('health.contractNote')}</p>
    </Panel>
  );
}
