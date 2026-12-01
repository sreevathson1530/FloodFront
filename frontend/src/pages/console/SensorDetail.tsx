import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useMemo, useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useParams } from 'react-router-dom';
import { Age, Freshness, StatusChip } from '../../components/chips';
import { Icon } from '../../components/Icon';
import { LanesTable, SensorLanes } from '../../components/SensorLanes';
import { StaffGauge } from '../../components/StaffGauge';
import { EmptyState, Panel, QueryView } from '../../components/states';
import { Value } from '../../components/Value';
import { api, ApiError, type Problem } from '../../lib/api';
import { isAdmin, useUser } from '../../lib/auth';
import { serverNow } from '../../lib/clock';
import { formatDateTime, formatInterval, formatNumber, hasValue, isStale } from '../../lib/format';
import { useNow } from '../../lib/now';
import type { NodeConfig, NodeDetailResponse, NodeView, Packet, ReadingsResponse, ValueKey } from '../../lib/types';
import { PageHeader } from './Shell';

const RANGES = [
  { key: '15m', ms: 15 * 60_000 },
  { key: '1h', ms: 3_600_000 },
  { key: '6h', ms: 6 * 3_600_000 },
  { key: '24h', ms: 24 * 3_600_000 },
  { key: '7d', ms: 7 * 24 * 3_600_000 },
] as const;
type RangeKey = (typeof RANGES)[number]['key'];

export function SensorDetailPage() {
  const { nodeId = '' } = useParams();
  const { t } = useTranslation();
  const detail = useQuery({
    queryKey: ['node', nodeId],
    queryFn: () => api<NodeDetailResponse>(`/nodes/${encodeURIComponent(nodeId)}`),
    refetchInterval: 30_000,
  });

  if (detail.error instanceof ApiError && detail.error.status === 404) {
    return (
      <>
        <BackLink />
        <EmptyState size="page" icon="gauge" title={detail.error.message}>
          {t('sensor.notFound')}
        </EmptyState>
      </>
    );
  }

  return (
    <QueryView query={detail}>
      {(data) => <NodeDetail data={data} />}
    </QueryView>
  );
}

function BackLink() {
  const { t } = useTranslation();
  return (
    <Link to="/console/sensors" className="ff-link mb-2 inline-flex items-center gap-1 font-dense text-[13px]">
      <Icon name="back" size={14} />
      {t('nav.sensors')}
    </Link>
  );
}

const TILES: ValueKey[] = ['distance', 'turbidity', 'ph', 'temp', 'rssi', 'snr', 'packet_loss'];
/** Not part of the node kit (no rain gauge, mains powered): shown only when a node does report them. */
const EXTRA_TILES: ValueKey[] = ['rain_15', 'rain_60', 'battery'];

function NodeDetail({ data }: { data: NodeDetailResponse }) {
  const { t } = useTranslation();
  const now = useNow();
  const node = data.node;
  const v = node.values;
  const stale = isStale(v.depth.observed_at, node.expected_interval_s, now);

  return (
    <>
      <BackLink />
      <PageHeader title={node.name}>
        <span className="flex flex-wrap items-center gap-3">
          <span className="ff-code text-fg">{node.node_id}</span>
          <StatusChip status={node.status} size="sm" />
          {node.last_seen_at ? (
            <Freshness origin={node.latest_reading?.origin ?? 'live'} at={node.last_seen_at} expectedIntervalS={node.expected_interval_s} />
          ) : (
            <span>{t('sensor.noPacket', { interval: formatInterval(node.expected_interval_s) })}</span>
          )}
        </span>
      </PageHeader>

      <LiveSensorsPanel node={node} />

      <div className="mb-4 grid grid-cols-1 gap-4 lg:grid-cols-[auto_minmax(0,1fr)]">
        <Panel title={t('sensor.gauge')}>
          <StaffGauge
            size="lg"
            depth={v.depth.value}
            top={node.gauge_top_cm}
            thresholds={data.thresholds}
            calibrated={node.calibrated}
            stale={stale}
            atCeiling={node.flags.includes('CEILING')}
          />
          {data.thresholds.length === 0 ? (
            <p className="mt-2 max-w-[30ch] font-dense text-[12px] text-muted">{t('sensor.noThresholds')}</p>
          ) : null}
        </Panel>
        <div className="flex min-w-0 flex-col gap-4">
          <Panel title={t('sensor.now')}>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <div>
                <p className="font-dense text-[12px] text-muted">{t('quantity.depth')}</p>
                <Value env={v.depth} kind="depth" size="xl" meta />
              </div>
              <div>
                <p className="font-dense text-[12px] text-muted">{t('quantity.rise')}</p>
                <Value env={v.rise} kind="rise" size="lg" />
              </div>
              <div>
                <p className="font-dense text-[12px] text-muted">{t('quantity.projected')}</p>
                <Value env={v.projected} kind="projected" size="lg" />
                {node.latest_reading?.unsafe_depth_cm != null ? (
                  <p className="font-dense text-[12px] text-muted">
                    {t('sensor.unsafeDepth', { cm: formatNumber(node.latest_reading.unsafe_depth_cm, 0) })}
                  </p>
                ) : null}
              </div>
            </div>
            <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 border-t border-line pt-3 sm:grid-cols-4">
              {[...TILES, ...EXTRA_TILES.filter((k) => hasValue(v[k]))].map((k) => (
                <div key={k} className="min-w-0">
                  <dt className="font-dense text-[12px] text-muted">{t(`quantity.${k}`)}</dt>
                  <dd>
                    <Value env={v[k]} kind={k} size="md" />
                    {k === 'turbidity' && v.turbidity.basis === 'pin' && hasValue(v.turbidity) ? (
                      <span className="font-dense text-[11px] text-muted">{t('lanes.atPin')}</span>
                    ) : null}
                  </dd>
                </div>
              ))}
            </dl>
            {node.latest_reading?.float_wet !== null && node.latest_reading?.float_wet !== undefined ? (
              <p className="mt-3 font-dense text-[13px] text-fg">
                {node.latest_reading.float_wet ? t('sensor.floatWet') : t('sensor.floatDry')}
              </p>
            ) : null}
            <Flags node={node} />
          </Panel>
        </div>
      </div>

      <HardwarePanel parts={node.hardware ?? null} />

      <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <CalibrationPanel node={node} />
        <PacketsPanel nodeId={node.node_id} />
      </div>
    </>
  );
}

// The FloodFront node kit, grouped by what each part does. Names and roles are in en.ts (hardware.*).
const KIT_GROUPS: { key: string; parts: string[] }[] = [
  { key: 'measure', parts: ['jsn_sr04t', 'ds18b20', 'sen0189', 'ph_4502c'] },
  { key: 'warn', parts: ['oled_ssd1306', 'leds', 'buzzer', 'mg995_servo'] },
  { key: 'brain', parts: ['esp32_devkit_v1', 'sx1278', 'psu_5v'] },
];

/** Which parts of the kit this node has, and what each one is for. */
function HardwarePanel({ parts }: { parts: string[] | null }) {
  const { t, i18n } = useTranslation();
  if (!parts || parts.length === 0) return null;
  const fitted = new Set(parts);
  const known = new Set(KIT_GROUPS.flatMap((g) => g.parts));
  const other = parts.filter((p) => !known.has(p));
  const groups = [...KIT_GROUPS.map((g) => ({ key: g.key, parts: g.parts.filter((p) => fitted.has(p)) })), { key: 'other', parts: other }]
    .filter((g) => g.parts.length);
  return (
    <Panel title={t('hardware.title')}>
      <div className="grid grid-cols-1 gap-x-6 gap-y-4 md:grid-cols-3">
        {groups.map((g) => (
          <section key={g.key} className="min-w-0">
            <h3 className="mb-2 font-dense text-[12px] text-muted">{t(`hardware.group.${g.key}`)}</h3>
            <ul className="flex flex-col gap-2.5">
              {g.parts.map((p) => (
                <li key={p} className="min-w-0">
                  <span className="flex flex-wrap items-baseline gap-x-2">
                    <span className="text-[13px] font-semibold text-strong">{i18n.exists(`hardware.part.${p}.name`) ? t(`hardware.part.${p}.name`) : p}</span>
                    {i18n.exists(`hardware.part.${p}.pin`) ? <span className="ff-code text-[11px] text-muted">{t(`hardware.part.${p}.pin`)}</span> : null}
                  </span>
                  {i18n.exists(`hardware.part.${p}.role`) ? <span className="block text-[13px] text-fg">{t(`hardware.part.${p}.role`)}</span> : null}
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </Panel>
  );
}

function Flags({ node }: { node: NodeView }) {
  const { t, i18n } = useTranslation();
  if (!node.flags.length) return null;
  return (
    <ul className="mt-3 flex flex-col gap-1 border-t border-line pt-3">
      {node.flags.map((f) => (
        <li key={f} className="flex items-center gap-1.5 font-dense text-[13px] text-down">
          <Icon name="warn" size={14} />
          {i18n.exists(`flag.${f}`) ? t(`flag.${f}`) : f}
        </li>
      ))}
    </ul>
  );
}

/** The live sensor chart (depth, turbidity, temperature) with its range picker and table view. */
function LiveSensorsPanel({ node }: { node: NodeView }) {
  const { t } = useTranslation();
  const [range, setRange] = useState<RangeKey>('15m');
  const [table, setTable] = useState(false);
  const spec = RANGES.find((r) => r.key === range) ?? RANGES[0];
  const readings = useQuery({
    queryKey: ['readings', node.node_id, range],
    queryFn: () => {
      const from = new Date(serverNow() - spec.ms).toISOString();
      return api<ReadingsResponse>(`/nodes/${encodeURIComponent(node.node_id)}/readings?from=${encodeURIComponent(from)}`);
    },
    // raw ranges get every new packet from the live connection; downsampled ones are re-read each minute
    refetchInterval: spec.ms > 6 * 3_600_000 ? 60_000 : 300_000,
  });
  const now = useNow();
  const rangeLabel = t(`sensor.ranges.${range}`);

  return (
    <Panel
      className="mb-4"
      title={t('lanes.title')}
      actions={
        <div className="inline-flex rounded-[4px] border border-line-strong p-0.5" role="group" aria-label={t('sensor.range')}>
          {RANGES.map((r) => (
            <button
              key={r.key}
              type="button"
              onClick={() => setRange(r.key)}
              aria-pressed={range === r.key}
              className={`rounded-[3px] px-2 py-0.5 font-dense text-[12px] ${range === r.key ? 'bg-raised font-semibold text-strong' : 'text-muted'}`}
            >
              {t(`sensor.ranges.${r.key}`)}
            </button>
          ))}
        </div>
      }
    >
      <QueryView query={readings}>
        {(data) => {
          const points = data.points.length;
          const hidden = data.mode === 'raw' ? data.points.filter((p) => !p.plotted).length : 0;
          if (points === 0) {
            return (
              <EmptyState icon="gauge" title={t('sensor.chartEmpty')}>
                {t('sensor.chartEmptyHint', { range: rangeLabel })}
              </EmptyState>
            );
          }
          return (
            <>
              <SensorLanes
                data={data}
                fromMs={now - spec.ms}
                toMs={now}
                rangeMs={spec.ms}
                rangeLabel={rangeLabel}
                expectedIntervalS={node.expected_interval_s}
              />
              <div className="mt-3 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-t border-line pt-2">
                <p className="font-dense text-[12px] text-muted">
                  {t('lanes.hint')}{' '}
                  {data.mode === 'buckets' ? t('sensor.bucketed', { s: data.bucket_s }) : t('sensor.rawPoints', { n: points })}
                  {hidden ? ` ${t('sensor.hiddenPoints', { n: hidden })}` : ''}
                  {data.thresholds.length === 0 ? ` ${t('sensor.noThresholdLines')}` : ''}
                </p>
                <button type="button" className="ff-link font-dense text-[12px]" onClick={() => setTable((v) => !v)} aria-expanded={table}>
                  {table ? t('lanes.hideTable') : t('lanes.showTable')}
                </button>
              </div>
              {table ? <LanesTable data={data} fromMs={now - spec.ms} toMs={now} /> : null}
            </>
          );
        }}
      </QueryView>
    </Panel>
  );
}

function PacketsPanel({ nodeId }: { nodeId: string }) {
  const { t } = useTranslation();
  const packets = useQuery({
    queryKey: ['packets', nodeId],
    queryFn: () => api<{ packets: Packet[] }>(`/nodes/${encodeURIComponent(nodeId)}/packets?limit=50`),
  });
  const [open, setOpen] = useState<number | null>(null);
  return (
    <Panel title={t('sensor.packets')} bodyClassName="p-0">
      <QueryView query={packets}>
        {(data) =>
          data.packets.length === 0 ? (
            <div className="px-3">
              <EmptyState icon="dashed" title={t('sensor.packetsEmpty')}>
                {t('sensor.packetsHint')}
              </EmptyState>
            </div>
          ) : (
            <div className="max-h-[420px] overflow-auto">
              <table className="ff-table text-[12px]">
                <thead>
                  <tr>
                    <th scope="col">{t('sensor.received')}</th>
                    <th scope="col">{t('sensor.bootSeq')}</th>
                    <th scope="col">{t('sensor.gateway')}</th>
                    <th scope="col">{t('sensor.payload')}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.packets.map((p) => (
                    <tr key={p.id}>
                      <td className="ff-num whitespace-nowrap">
                        {formatDateTime(p.server_received_at)}
                        <div>
                          <Age at={p.server_received_at} showStale={false} />
                        </div>
                      </td>
                      <td className="ff-num whitespace-nowrap">
                        {p.boot_count} / {p.seq}
                      </td>
                      <td className="ff-code">{p.gateway_id ?? '—'}</td>
                      <td className="min-w-0">
                        <button type="button" className="ff-link font-dense" onClick={() => setOpen(open === p.id ? null : p.id)} aria-expanded={open === p.id}>
                          {open === p.id ? t('sensor.hidePayload') : t('sensor.showPayload')}
                        </button>
                        {open === p.id ? (
                          <pre className="ff-code mt-1 max-w-[420px] overflow-x-auto whitespace-pre-wrap break-all rounded-[3px] bg-bg p-2 text-fg">
                            {JSON.stringify(p.payload, null, 2)}
                          </pre>
                        ) : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }
      </QueryView>
    </Panel>
  );
}

// ---- calibration (§6.3) ----------------------------------------------------------------------

type FieldKind = 'number' | 'int' | 'text' | 'textarea' | 'datetime';
interface FieldSpec {
  key: keyof NodeConfig;
  kind: FieldKind;
  unit?: string;
  required?: boolean;
}

const GROUPS: { key: string; fields: FieldSpec[] }[] = [
  {
    key: 'ultrasonic',
    fields: [
      { key: 'mount_height_cm', kind: 'number', unit: 'cm' },
      { key: 'sensor_offset_cm', kind: 'number', unit: 'cm' },
      { key: 'ultrasonic_model', kind: 'text' },
      { key: 'min_range_cm', kind: 'number', unit: 'cm' },
      { key: 'max_range_cm', kind: 'number', unit: 'cm' },
      { key: 'out_of_range_tolerance_cm', kind: 'number', unit: 'cm' },
      { key: 'spike_limit_cm', kind: 'number', unit: 'cm' },
    ],
  },
  {
    key: 'timing',
    fields: [
      { key: 'expected_interval_s', kind: 'int', unit: 's', required: true },
      { key: 'rise_window_s', kind: 'int', unit: 's' },
    ],
  },
  {
    key: 'other',
    fields: [
      { key: 'rain_mm_per_tip', kind: 'number', unit: 'mm' },
      { key: 'float_height_cm', kind: 'number', unit: 'cm' },
      { key: 'low_battery_mv', kind: 'int', unit: 'mV' },
      { key: 'ph_divider_ratio', kind: 'number' },
      { key: 'turbidity_divider_ratio', kind: 'number' },
    ],
  },
  {
    key: 'placement',
    fields: [
      { key: 'name', kind: 'text', required: true },
      { key: 'lat', kind: 'number' },
      { key: 'lon', kind: 'number' },
      { key: 'installed_at', kind: 'datetime' },
      { key: 'notes', kind: 'textarea' },
    ],
  },
];

const ALL_FIELDS = GROUPS.flatMap((g) => g.fields);

function toText(value: unknown, kind: FieldKind): string {
  if (value === null || value === undefined) return '';
  if (kind === 'datetime' && typeof value === 'string') {
    const d = new Date(value);
    if (Number.isNaN(d.getTime())) return '';
    // datetime-local wants local time without zone: show IST so it matches the rest of the console
    const ist = new Date(d.getTime() + 330 * 60_000);
    return ist.toISOString().slice(0, 16);
  }
  return String(value);
}

function fromText(text: string, kind: FieldKind): unknown {
  const s = text.trim();
  if (s === '') return null;
  if (kind === 'number') return Number(s.replace(',', '.'));
  if (kind === 'int') return Number.parseInt(s, 10);
  if (kind === 'datetime') return new Date(`${s}:00+05:30`).toISOString();
  return s;
}

function CalibrationPanel({ node }: { node: NodeView }) {
  const { t } = useTranslation();
  const user = useUser();
  const admin = isAdmin(user?.role);
  const config = node.config;
  if (!config) return null;
  return (
    <Panel title={t('sensor.calibration')}>
      {admin ? <CalibrationForm node={node} config={config} /> : <CalibrationReadOnly config={config} />}
    </Panel>
  );
}

function CalibrationReadOnly({ config }: { config: NodeConfig }) {
  const { t } = useTranslation();
  return (
    <>
      <p className="mb-3 font-dense text-[12px] text-muted">{t('common.adminOnly')}</p>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-2">
        {ALL_FIELDS.map((f) => (
          <div key={f.key} className="min-w-0">
            <dt className="font-dense text-[12px] text-muted">{t(`field.${f.key}`)}</dt>
            <dd className="text-[13px] text-strong">
              {config[f.key] === null || config[f.key] === '' ? (
                <span className="text-muted">{t('sensor.notSet')}</span>
              ) : f.kind === 'datetime' ? (
                formatDateTime(String(config[f.key]))
              ) : (
                `${String(config[f.key])}${f.unit ? ` ${f.unit}` : ''}`
              )}
            </dd>
          </div>
        ))}
      </dl>
    </>
  );
}

function CalibrationForm({ node, config }: { node: NodeView; config: NodeConfig }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const now = useNow();
  const initial = useMemo(
    () => Object.fromEntries(ALL_FIELDS.map((f) => [f.key, toText(config[f.key], f.kind)])) as Record<string, string>,
    [config],
  );
  const [values, setValues] = useState<Record<string, string>>(initial);
  const [problems, setProblems] = useState<Problem[]>([]);
  const dirty = ALL_FIELDS.some((f) => values[f.key] !== initial[f.key]);

  const save = useMutation<{ node: NodeView }, ApiError, Record<string, unknown>>({
    mutationFn: (body) => api(`/nodes/${encodeURIComponent(node.node_id)}`, { method: 'PATCH', body }),
    onSuccess: (res) => {
      setProblems([]);
      qc.setQueryData<NodeDetailResponse>(['node', node.node_id], (old) => (old ? { ...old, node: res.node } : old));
      void qc.invalidateQueries({ queryKey: ['nodes'] });
      void qc.invalidateQueries({ queryKey: ['wall'] });
      if (res.node.config) setValues(Object.fromEntries(ALL_FIELDS.map((f) => [f.key, toText(res.node.config?.[f.key], f.kind)])));
    },
    onError: (err) => setProblems(err.problems),
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const body: Record<string, unknown> = {};
    for (const f of ALL_FIELDS) {
      if (values[f.key] !== initial[f.key]) body[f.key] = fromText(values[f.key], f.kind);
    }
    // lat and lon travel together
    if ('lat' in body || 'lon' in body) {
      body.lat = fromText(values.lat, 'number');
      body.lon = fromText(values.lon, 'number');
    }
    save.mutate(body);
  };

  // Dry-surface helper: with no water under the sensor, mount height = measured distance + offset.
  const r = node.latest_reading;
  const dryFresh = r?.distance_cm != null && !isStale(r.observed_at, node.expected_interval_s, now);
  const offset = Number(values.sensor_offset_cm || 0) || 0;
  const suggested = dryFresh && r?.distance_cm != null ? Math.round((r.distance_cm + offset) * 10) / 10 : null;

  const problemFor = (key: string) => problems.find((p) => p.field === key || p.field.endsWith(`.${key}`));

  return (
    <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
      <div className="rounded-[4px] border border-line bg-raised p-3">
        <p className="font-dense text-[13px] font-semibold text-strong">{t('sensor.dryTitle')}</p>
        {suggested !== null && r ? (
          <div className="mt-1 flex flex-wrap items-center gap-3 font-dense text-[13px] text-fg">
            <span>
              {t('sensor.drySuggest', {
                distance: formatNumber(r.distance_cm as number, 1),
                offset: formatNumber(offset, 1),
                mount: formatNumber(suggested, 1),
              })}
            </span>
            <Age at={r.observed_at} expectedIntervalS={node.expected_interval_s} />
            <button type="button" className="ff-btn" onClick={() => setValues((old) => ({ ...old, mount_height_cm: String(suggested) }))}>
              {t('sensor.dryUse')}
            </button>
          </div>
        ) : (
          <p className="mt-1 font-dense text-[13px] text-muted">{t('sensor.dryNeedsReading')}</p>
        )}
      </div>

      {GROUPS.map((g) => (
        <fieldset key={g.key} className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <legend className="mb-1 font-dense text-[13px] font-semibold text-strong">{t(`sensor.group.${g.key}`)}</legend>
          {g.fields.map((f) => {
            const problem = problemFor(f.key);
            const id = `cal-${f.key}`;
            return (
              <label key={f.key} htmlFor={id} className={`flex flex-col gap-1 ${f.kind === 'textarea' ? 'sm:col-span-2' : ''}`}>
                <span className="font-dense text-[12px] text-fg">
                  {t(`field.${f.key}`)}
                  {f.unit ? <span className="text-muted">{` (${f.unit})`}</span> : null}
                </span>
                {f.kind === 'textarea' ? (
                  <textarea
                    id={id}
                    className="ff-input min-h-[64px]"
                    value={values[f.key]}
                    onChange={(e) => setValues((old) => ({ ...old, [f.key]: e.target.value }))}
                    aria-invalid={problem ? true : undefined}
                  />
                ) : (
                  <input
                    id={id}
                    className="ff-input ff-num"
                    type={f.kind === 'datetime' ? 'datetime-local' : 'text'}
                    inputMode={f.kind === 'number' ? 'decimal' : f.kind === 'int' ? 'numeric' : undefined}
                    value={values[f.key]}
                    onChange={(e) => setValues((old) => ({ ...old, [f.key]: e.target.value }))}
                    aria-invalid={problem ? true : undefined}
                    required={f.required}
                  />
                )}
                <span className="font-dense text-[11px] text-muted">{t(`fieldHelp.${f.key}`)}</span>
                {problem ? <span className="font-dense text-[12px] text-down">{problem.problem}</span> : null}
              </label>
            );
          })}
        </fieldset>
      ))}

      {save.error && save.error.problems.length === 0 ? (
        <p role="alert" className="font-dense text-[13px] text-down">
          {save.error.message}
        </p>
      ) : null}
      <div className="flex items-center gap-3">
        <button type="submit" className="ff-btn ff-btn-primary" disabled={!dirty || save.isPending}>
          {save.isPending ? t('common.saving') : t('common.save')}
        </button>
        {save.isSuccess && !dirty ? (
          <span role="status" className="font-dense text-[13px] text-ok">
            {t('common.saved')}
          </span>
        ) : null}
        {dirty ? (
          <button type="button" className="ff-btn ff-btn-quiet" onClick={() => setValues(initial)}>
            {t('common.discard')}
          </button>
        ) : null}
      </div>
      <p className="font-dense text-[12px] text-muted">{t('sensor.auditNote')}</p>
    </form>
  );
}
