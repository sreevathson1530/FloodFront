import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, Navigate, NavLink, Outlet, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { Age, SeverityChip, StatusChip } from '../../components/chips';
import { Icon } from '../../components/Icon';
import { EmptyState, Panel, QueryView } from '../../components/states';
import { api, ApiError, type Problem } from '../../lib/api';
import { isAdmin, useOpenAccess, useUser } from '../../lib/auth';
import { formatDateTime, formatInterval } from '../../lib/format';
import {
  SEVERITIES,
  type GatewayKeyResponse,
  type GatewayView,
  type NodesResponse,
  type NodeView,
  type PresetDescription,
  type Role,
  type Rule,
  type RuleState,
  type Severity,
  type User,
} from '../../lib/types';
import { PageHeader } from './Shell';

// §5.2 item 11, in its order. Later items name the phase that builds them.
const SECTIONS: { key: string; phase?: number }[] = [
  { key: 'nodes' },
  { key: 'gateways' },
  { key: 'cameras', phase: 4 },
  { key: 'hotspots', phase: 2 },
  { key: 'rules' },
  { key: 'sop', phase: 3 },
  { key: 'templates', phase: 3 },
  { key: 'ranking', phase: 2 },
  { key: 'users' },
];

export function SettingsPage() {
  const { t } = useTranslation();
  const openAccess = useOpenAccess();
  return (
    <>
      <PageHeader title={t('nav.settings')} />
      <div className="flex flex-col gap-4 lg:flex-row">
        <nav aria-label={t('settings.sections')} className="shrink-0 lg:w-[180px]">
          <ul className="flex flex-wrap gap-1 lg:flex-col">
            {SECTIONS.filter((s) => !(openAccess && s.key === 'users')).map((s) => (
              <li key={s.key}>
                <NavLink
                  to={`/console/settings/${s.key}`}
                  className={({ isActive }) =>
                    `flex items-center justify-between gap-2 rounded-[4px] px-2.5 py-1.5 font-dense text-[13px] ${
                      isActive ? 'bg-raised font-semibold text-strong' : s.phase ? 'text-muted hover:bg-raised' : 'text-fg hover:bg-raised'
                    }`
                  }
                >
                  <span>{t(`settings.${s.key}`)}</span>
                  {s.phase ? <span className="text-[11px] text-muted">{t('settings.phaseShort', { n: s.phase })}</span> : null}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
        <div className="min-w-0 flex-1">
          <Outlet />
        </div>
      </div>
    </>
  );
}

export function LaterSettings() {
  const { t } = useTranslation();
  const { later = '' } = useParams();
  const section = SECTIONS.find((s) => s.key === later && s.phase);
  if (!section) return <Navigate to="/console/settings/nodes" replace />;
  return (
    <Panel title={t(`settings.${section.key}`)}>
      <EmptyState size="page" icon="settings" title={t('settings.laterTitle', { n: section.phase })}>
        {t(`settings.later.${section.key}`)}
      </EmptyState>
    </Panel>
  );
}

function AdminOnly({ what }: { what: string }) {
  const { t } = useTranslation();
  return (
    <Panel title={what}>
      <EmptyState icon="key" title={t('common.adminOnly')}>
        {t('settings.adminOnlyHint')}
      </EmptyState>
    </Panel>
  );
}

// ---- shared form pieces ------------------------------------------------------------------------

function problemFor(problems: Problem[], key: string): Problem | undefined {
  return problems.find((p) => p.field === key || p.field.endsWith(`.${key}`));
}

/** Problems that belong to no single field (for example "give both lat and lon"). */
function FormErrors({ error, fields }: { error: ApiError | null; fields: string[] }) {
  if (!error) return null;
  const loose = error.problems.filter((p) => !fields.some((f) => p.field === f || p.field.endsWith(`.${f}`)));
  return (
    <div role="alert" className="font-dense text-[13px] text-down">
      <p>{error.message}</p>
      {loose.length ? (
        <ul className="mt-1 list-disc pl-5">
          {loose.map((p, i) => (
            <li key={i}>{p.problem}</li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function Field({
  id,
  label,
  hint,
  problem,
  children,
  wide = false,
}: {
  id: string;
  label: string;
  hint?: string;
  problem?: Problem;
  children: ReactNode;
  wide?: boolean;
}) {
  return (
    <div className={`flex flex-col gap-1 ${wide ? 'sm:col-span-2' : ''}`}>
      <label htmlFor={id} className="font-dense text-[12px] text-fg">
        {label}
      </label>
      {children}
      {hint ? <span className="font-dense text-[11px] text-muted">{hint}</span> : null}
      {problem ? <span className="font-dense text-[12px] text-down">{problem.problem}</span> : null}
    </div>
  );
}

function numberOrNull(text: string): number | null {
  const s = text.trim().replace(',', '.');
  return s === '' ? null : Number(s);
}

/** Two-step button for actions that can't be undone from the screen. */
function ConfirmButton({
  label,
  question,
  confirmLabel,
  onConfirm,
  pending,
}: {
  label: string;
  question: string;
  confirmLabel: string;
  onConfirm: () => void;
  pending?: boolean;
}) {
  const { t } = useTranslation();
  const [asking, setAsking] = useState(false);
  if (!asking) {
    return (
      <button type="button" className="ff-btn" onClick={() => setAsking(true)}>
        {label}
      </button>
    );
  }
  return (
    <span className="inline-flex flex-wrap items-center gap-2 rounded-[4px] border border-line-strong bg-raised px-2 py-1">
      <span className="font-dense text-[13px] text-strong">{question}</span>
      <button
        type="button"
        className="ff-btn ff-btn-primary"
        disabled={pending}
        onClick={() => {
          onConfirm();
          setAsking(false);
        }}
      >
        {confirmLabel}
      </button>
      <button type="button" className="ff-btn ff-btn-quiet" onClick={() => setAsking(false)}>
        {t('common.cancel')}
      </button>
    </span>
  );
}

// ---- nodes (§6.3: nothing pre-filled) ----------------------------------------------------------

export function NodesSettings() {
  const { t } = useTranslation();
  const user = useUser();
  const admin = isAdmin(user?.role);
  const nodes = useQuery({ queryKey: ['nodes'], queryFn: () => api<NodesResponse>('/nodes') });
  return (
    <div className="flex flex-col gap-4">
      {admin ? <AddNodeForm /> : null}
      <Panel title={t('settings.nodesRegistered')} bodyClassName="p-0">
        <QueryView query={nodes}>
          {(data) =>
            data.nodes.length === 0 ? (
              <div className="px-3">
                <EmptyState icon="gauge" title={t('reason.NO_NODES')}>
                  {admin ? t('settings.nodesEmptyAdmin') : t('sensors.emptyOther')}
                </EmptyState>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="ff-table text-[13px]">
                  <thead>
                    <tr>
                      <th scope="col">{t('sensors.col.node')}</th>
                      <th scope="col">{t('sensors.col.status')}</th>
                      <th scope="col">{t('field.expected_interval_s')}</th>
                      <th scope="col">{t('settings.calibration')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.nodes.map((n) => (
                      <NodeRegistryRow key={n.node_id} node={n} />
                    ))}
                  </tbody>
                </table>
              </div>
            )
          }
        </QueryView>
      </Panel>
    </div>
  );
}

function NodeRegistryRow({ node }: { node: NodeView }) {
  const { t } = useTranslation();
  return (
    <tr>
      <td>
        <Link to={`/console/sensors/${encodeURIComponent(node.node_id)}`} className="font-semibold text-strong hover:underline">
          {node.name}
        </Link>
        <div className="ff-code text-muted">{node.node_id}</div>
      </td>
      <td>
        <StatusChip status={node.status} size="sm" />
      </td>
      <td className="ff-num">{formatInterval(node.expected_interval_s)}</td>
      <td>
        {node.calibrated ? (
          <span className="inline-flex items-center gap-1 text-ok">
            <Icon name="check" size={13} />
            {t('settings.calibrated')}
          </span>
        ) : (
          <Link to={`/console/sensors/${encodeURIComponent(node.node_id)}`} className="ff-link">
            {t('settings.notCalibrated')}
          </Link>
        )}
      </td>
    </tr>
  );
}

const NODE_FIELDS = ['node_id', 'name', 'expected_interval_s', 'mount_height_cm', 'sensor_offset_cm', 'min_range_cm', 'max_range_cm'] as const;
type NodeField = (typeof NODE_FIELDS)[number];

function AddNodeForm() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [search] = useSearchParams();
  const fromHealth = search.get('node_id') ?? '';
  const empty = Object.fromEntries(NODE_FIELDS.map((f) => [f, ''])) as Record<NodeField, string>;
  const [values, setValues] = useState<Record<NodeField, string>>({ ...empty, node_id: fromHealth });

  const create = useMutation<{ node: NodeView }, ApiError, Record<string, unknown>>({
    mutationFn: (body) => api('/nodes', { method: 'POST', body }),
    onSuccess: (res) => {
      void qc.invalidateQueries({ queryKey: ['nodes'] });
      void qc.invalidateQueries({ queryKey: ['wall'] });
      void qc.invalidateQueries({ queryKey: ['health'] });
      navigate(`/console/sensors/${encodeURIComponent(res.node.node_id)}`, { state: { created: true } });
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const body: Record<string, unknown> = {
      node_id: values.node_id.trim(),
      name: values.name.trim(),
      expected_interval_s: values.expected_interval_s.trim() === '' ? null : Number.parseInt(values.expected_interval_s, 10),
    };
    for (const f of ['mount_height_cm', 'sensor_offset_cm', 'min_range_cm', 'max_range_cm'] as const) {
      const v = numberOrNull(values[f]);
      if (v !== null) body[f] = v;
    }
    create.mutate(body);
  };

  const problems = create.error?.problems ?? [];
  const input = (f: NodeField, kind: 'text' | 'number' | 'int' = 'number') => (
    <input
      id={`node-${f}`}
      className={`ff-input ${kind === 'text' ? '' : 'ff-num'}`}
      inputMode={kind === 'number' ? 'decimal' : kind === 'int' ? 'numeric' : undefined}
      value={values[f]}
      onChange={(e) => setValues((old) => ({ ...old, [f]: e.target.value }))}
      aria-invalid={problemFor(problems, f) ? true : undefined}
      autoCapitalize="none"
      spellCheck={false}
    />
  );
  const ready = values.node_id.trim() && values.name.trim() && values.expected_interval_s.trim();

  return (
    <Panel title={t('sensors.addNode')}>
      {fromHealth ? <p className="mb-3 font-dense text-[13px] text-fg">{t('settings.fromHealth', { id: fromHealth })}</p> : null}
      <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <Field id="node-node_id" label={t('settings.nodeId')} hint={t('settings.nodeIdHint')} problem={problemFor(problems, 'node_id')}>
            {input('node_id', 'text')}
          </Field>
          <Field id="node-name" label={t('field.name')} hint={t('fieldHelp.name')} problem={problemFor(problems, 'name')}>
            {input('name', 'text')}
          </Field>
          <Field
            id="node-expected_interval_s"
            label={`${t('field.expected_interval_s')} (s)`}
            hint={t('fieldHelp.expected_interval_s')}
            problem={problemFor(problems, 'expected_interval_s')}
          >
            {input('expected_interval_s', 'int')}
          </Field>
        </div>
        <fieldset className="grid grid-cols-1 gap-3 sm:grid-cols-4">
          <legend className="mb-1 font-dense text-[13px] font-semibold text-strong">{t('settings.optionalNow')}</legend>
          {(['mount_height_cm', 'sensor_offset_cm', 'min_range_cm', 'max_range_cm'] as const).map((f) => (
            <Field key={f} id={`node-${f}`} label={`${t(`field.${f}`)} (cm)`} problem={problemFor(problems, f)}>
              {input(f)}
            </Field>
          ))}
        </fieldset>
        <FormErrors error={create.error} fields={[...NODE_FIELDS]} />
        <div className="flex flex-wrap items-center gap-3">
          <button type="submit" className="ff-btn ff-btn-primary" disabled={!ready || create.isPending}>
            <Icon name="plus" size={14} />
            {create.isPending ? t('common.saving') : t('settings.registerNode')}
          </button>
          <span className="font-dense text-[12px] text-muted">{t('settings.registerNote')}</span>
        </div>
      </form>
    </Panel>
  );
}

// ---- gateways (key shown once) -----------------------------------------------------------------

function KeyReveal({ reveal, onDone }: { reveal: GatewayKeyResponse; onDone: () => void }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(reveal.key);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };
  return (
    <div className="rounded-[4px] border border-sev-moderate bg-raised p-3" role="status">
      <p className="flex items-center gap-1.5 font-dense text-[13px] font-semibold text-strong">
        <Icon name="key" size={15} />
        {t('settings.keyFor', { id: reveal.gateway.gateway_id })}
      </p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <code className="ff-code select-all break-all rounded-[3px] border border-line bg-bg px-2 py-1 text-[14px] text-strong">{reveal.key}</code>
        <button type="button" className="ff-btn" onClick={() => void copy()}>
          <Icon name={copied ? 'check' : 'copy'} size={14} />
          {copied ? t('common.copied') : t('common.copy')}
        </button>
      </div>
      <p className="mt-2 font-dense text-[13px] text-fg">{reveal.key_note}</p>
      <button type="button" className="ff-btn ff-btn-primary mt-3" onClick={onDone}>
        {t('settings.keyDone')}
      </button>
    </div>
  );
}

export function GatewaysSettings() {
  const { t } = useTranslation();
  const user = useUser();
  if (!isAdmin(user?.role)) return <AdminOnly what={t('settings.gateways')} />;
  return <GatewaysAdmin />;
}

function GatewaysAdmin() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const gateways = useQuery({ queryKey: ['gateways'], queryFn: () => api<{ gateways: GatewayView[] }>('/gateways') });
  const [reveal, setReveal] = useState<GatewayKeyResponse | null>(null);
  const [form, setForm] = useState({ gateway_id: '', name: '' });

  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ['gateways'] });
    void qc.invalidateQueries({ queryKey: ['health'] });
  };
  const create = useMutation<GatewayKeyResponse, ApiError, { gateway_id: string; name: string }>({
    mutationFn: (body) => api('/gateways', { method: 'POST', body }),
    onSuccess: (res) => {
      setReveal(res);
      setForm({ gateway_id: '', name: '' });
      refresh();
    },
  });
  const rotate = useMutation<GatewayKeyResponse, ApiError, string>({
    mutationFn: (id) => api(`/gateways/${encodeURIComponent(id)}/rotate-key`, { method: 'POST' }),
    onSuccess: (res) => {
      setReveal(res);
      refresh();
    },
  });
  const revoke = useMutation<{ gateway: GatewayView }, ApiError, string>({
    mutationFn: (id) => api(`/gateways/${encodeURIComponent(id)}/revoke`, { method: 'POST' }),
    onSuccess: refresh,
  });

  const problems = create.error?.problems ?? [];
  const actionError = rotate.error ?? revoke.error;

  return (
    <div className="flex flex-col gap-4">
      {reveal ? <KeyReveal reveal={reveal} onDone={() => setReveal(null)} /> : null}
      <Panel title={t('settings.addGateway')}>
        <form
          className="flex flex-col gap-3"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate({ gateway_id: form.gateway_id.trim(), name: form.name.trim() });
          }}
        >
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field id="gw-id" label={t('settings.gatewayId')} hint={t('settings.nodeIdHint')} problem={problemFor(problems, 'gateway_id')}>
              <input
                id="gw-id"
                className="ff-input"
                value={form.gateway_id}
                autoCapitalize="none"
                spellCheck={false}
                onChange={(e) => setForm((f) => ({ ...f, gateway_id: e.target.value }))}
              />
            </Field>
            <Field id="gw-name" label={t('field.name')} hint={t('settings.gatewayNameHint')} problem={problemFor(problems, 'name')}>
              <input id="gw-name" className="ff-input" value={form.name} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} />
            </Field>
          </div>
          <FormErrors error={create.error} fields={['gateway_id', 'name']} />
          <div>
            <button type="submit" className="ff-btn ff-btn-primary" disabled={!form.gateway_id.trim() || !form.name.trim() || create.isPending}>
              <Icon name="key" size={14} />
              {t('settings.createGateway')}
            </button>
          </div>
        </form>
      </Panel>

      <Panel title={t('settings.gateways')} bodyClassName="p-0">
        {actionError ? (
          <p role="alert" className="px-3 pt-2 font-dense text-[13px] text-down">
            {actionError.message}
          </p>
        ) : null}
        <QueryView query={gateways}>
          {(data) =>
            data.gateways.length === 0 ? (
              <div className="px-3">
                <EmptyState icon="key" title={t('health.noGateways')}>
                  {t('settings.gatewaysEmpty')}
                </EmptyState>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="ff-table text-[13px]">
                  <thead>
                    <tr>
                      <th scope="col">{t('settings.gateway')}</th>
                      <th scope="col">{t('health.col.state')}</th>
                      <th scope="col">{t('settings.key')}</th>
                      <th scope="col">{t('health.col.last')}</th>
                      <th scope="col">
                        <span className="sr-only">{t('settings.actions')}</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.gateways.map((g) => (
                      <tr key={g.gateway_id}>
                        <td>
                          <span className="font-semibold text-strong">{g.name}</span>
                          <div className="ff-code text-muted">{g.gateway_id}</div>
                        </td>
                        <td>
                          <StatusChip status={g.revoked ? 'error' : g.state} size="sm" label={g.revoked ? t('health.revoked') : undefined} />
                        </td>
                        <td>
                          {g.key_prefix ? <span className="ff-code text-fg">{t('settings.keyPrefix', { prefix: g.key_prefix })}</span> : null}
                          {g.revoked_at ? <div className="text-[12px] text-muted">{t('settings.revokedAt', { at: formatDateTime(g.revoked_at) })}</div> : null}
                        </td>
                        <td className="whitespace-nowrap">
                          {g.last_seen_at || g.last_heartbeat_at ? (
                            <Age at={g.last_heartbeat_at ?? g.last_seen_at} showStale={false} />
                          ) : (
                            <span className="text-muted">{t('state.never_connected')}</span>
                          )}
                        </td>
                        <td>
                          <div className="flex flex-wrap justify-end gap-2">
                            <ConfirmButton
                              label={g.revoked ? t('settings.newKey') : t('settings.rotate')}
                              question={g.revoked ? t('settings.newKeyQ') : t('settings.rotateQ')}
                              confirmLabel={g.revoked ? t('settings.newKey') : t('settings.rotate')}
                              pending={rotate.isPending}
                              onConfirm={() => rotate.mutate(g.gateway_id)}
                            />
                            {!g.revoked ? (
                              <ConfirmButton
                                label={t('settings.revoke')}
                                question={t('settings.revokeQ')}
                                confirmLabel={t('settings.revoke')}
                                pending={revoke.isPending}
                                onConfirm={() => revoke.mutate(g.gateway_id)}
                              />
                            ) : null}
                          </div>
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
    </div>
  );
}

// ---- alert rules (§9.1; numeric rules stay off until a threshold and severity are set) ----------

const RULE_STATE_CHIP: Record<RuleState, { status: 'connected' | 'never_connected' | 'stale' | 'error' }> = {
  ON: { status: 'connected' },
  ON_SEVERITY_NOT_SET: { status: 'stale' },
  OFF: { status: 'never_connected' },
  THRESHOLD_NOT_SET: { status: 'never_connected' },
};

export function RulesSettings() {
  const { t } = useTranslation();
  const user = useUser();
  const admin = isAdmin(user?.role);
  const rules = useQuery({ queryKey: ['rules'], queryFn: () => api<{ rules: Rule[] }>('/rules') });
  return (
    <div className="flex flex-col gap-4">
      <PresetPanel admin={admin} />
      <Panel title={t('settings.rules')} bodyClassName="p-0">
        <QueryView query={rules}>
          {(data) =>
            data.rules.length === 0 ? (
              <div className="px-3">
                <EmptyState icon="alerts" title={t('settings.rulesEmpty')}>
                  {t('settings.rulesEmptyHint')}
                </EmptyState>
              </div>
            ) : (
              <ul className="divide-y divide-line">
                {data.rules.map((r) => (
                  <li key={r.id}>
                    <RuleRow rule={r} admin={admin} />
                  </li>
                ))}
              </ul>
            )
          }
        </QueryView>
      </Panel>
    </div>
  );
}

function PresetPanel({ admin }: { admin: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const preset = useQuery({ queryKey: ['preset'], queryFn: () => api<PresetDescription>('/rules/interim-preset'), staleTime: Infinity });
  const apply = useMutation<{ rules: Rule[] }, ApiError, void>({
    mutationFn: () => api('/rules/interim-preset', { method: 'POST' }),
    onSuccess: (res) => {
      qc.setQueryData(['rules'], res);
      void qc.invalidateQueries({ queryKey: ['wall'] });
      void qc.invalidateQueries({ queryKey: ['audit'] });
    },
  });
  const labels = useQuery({ queryKey: ['rules'], queryFn: () => api<{ rules: Rule[] }>('/rules') });
  const labelFor = (type: string, key: string) => labels.data?.rules.find((r) => r.rule_type === type && r.rule_key === key)?.label ?? key;

  return (
    <Panel title={t('settings.preset')}>
      <QueryView query={preset}>
        {(p) => (
          <div className="flex flex-col gap-3">
            <p className="flex items-start gap-1.5 font-dense text-[13px] text-sev-moderate">
              <Icon name="warn" size={15} className="mt-0.5 shrink-0" />
              <span>
                {p.source}.{' '}
                <a href={p.source_url} target="_blank" rel="noreferrer" className="ff-link">
                  {t('settings.presetSource')}
                </a>
              </span>
            </p>
            <table className="ff-table max-w-[640px] text-[13px]">
              <thead>
                <tr>
                  <th scope="col">{t('settings.rule')}</th>
                  <th scope="col">{t('settings.threshold')}</th>
                  <th scope="col">{t('alerts.col.severity')}</th>
                </tr>
              </thead>
              <tbody>
                {p.values.map((v) => (
                  <tr key={`${v.rule_type}:${v.rule_key}`}>
                    <td>{labelFor(v.rule_type, v.rule_key)}</td>
                    <td className="ff-num">{v.rule_type === 'depth_above_cm' ? t('settings.aboveCm', { v: v.threshold }) : t('settings.belowMin', { v: v.threshold })}</td>
                    <td>
                      <SeverityChip severity={v.severity} size="sm" />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="max-w-[80ch] font-dense text-[12px] text-muted">{p.note}</p>
            {admin ? (
              <div className="flex flex-wrap items-center gap-3">
                <ConfirmButton
                  label={t('settings.applyPreset')}
                  question={t('settings.applyPresetQ')}
                  confirmLabel={t('settings.applyPreset')}
                  pending={apply.isPending}
                  onConfirm={() => apply.mutate()}
                />
                {apply.isSuccess ? (
                  <span role="status" className="font-dense text-[13px] text-ok">
                    {t('settings.presetApplied')}
                  </span>
                ) : null}
                {apply.error ? (
                  <span role="alert" className="font-dense text-[13px] text-down">
                    {apply.error.message}
                  </span>
                ) : null}
              </div>
            ) : (
              <p className="font-dense text-[12px] text-muted">{t('common.adminOnly')}</p>
            )}
          </div>
        )}
      </QueryView>
    </Panel>
  );
}

function RuleRow({ rule, admin }: { rule: Rule; admin: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [threshold, setThreshold] = useState(rule.threshold === null ? '' : String(rule.threshold));
  const [severity, setSeverity] = useState<Severity | ''>(rule.severity ?? '');
  const [suppression, setSuppression] = useState(String(rule.suppression_min));

  const save = useMutation<{ rule: Rule }, ApiError, Record<string, unknown>>({
    mutationFn: (body) => api(`/rules/${rule.id}`, { method: 'PATCH', body }),
    onSuccess: (res) => {
      qc.setQueryData<{ rules: Rule[] }>(['rules'], (old) => (old ? { rules: old.rules.map((r) => (r.id === res.rule.id ? res.rule : r)) } : old));
      void qc.invalidateQueries({ queryKey: ['wall'] });
      void qc.invalidateQueries({ queryKey: ['audit'] });
      setEditing(false);
    },
  });

  const startEdit = () => {
    setThreshold(rule.threshold === null ? '' : String(rule.threshold));
    setSeverity(rule.severity ?? '');
    setSuppression(String(rule.suppression_min));
    save.reset();
    setEditing(true);
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const body: Record<string, unknown> = {};
    if (rule.numeric) {
      const v = numberOrNull(threshold);
      if (v !== rule.threshold) body.threshold = v;
    }
    const sev = severity === '' ? null : severity;
    if (sev !== rule.severity) body.severity = sev;
    const sup = Number.parseInt(suppression, 10);
    if (Number.isFinite(sup) && sup !== rule.suppression_min) body.suppression_min = sup;
    if (Object.keys(body).length === 0) {
      setEditing(false);
      return;
    }
    save.mutate(body);
  };

  const chip = RULE_STATE_CHIP[rule.state];
  const problems = save.error?.problems ?? [];

  return (
    <div className="flex flex-col gap-2 px-3 py-3">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <span className="min-w-[240px] flex-1 font-semibold text-strong">{rule.label}</span>
        <StatusChip status={chip.status} size="sm" label={t(`ruleState.${rule.state}`)} />
        <span className="ff-num text-[13px] text-fg">
          {rule.numeric ? (rule.threshold === null ? t('settings.noThreshold') : `${rule.threshold} ${rule.unit ?? ''}`.trim()) : t('settings.noThresholdNeeded')}
        </span>
        <SeverityChip severity={rule.severity} size="sm" />
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 font-dense text-[12px] text-muted">
        <span>{t('settings.suppression', { n: rule.suppression_min })}</span>
        {rule.preset_source ? <span className="text-sev-moderate">{rule.preset_source}</span> : null}
        {rule.updated_at ? <span>{t('settings.updated', { at: formatDateTime(rule.updated_at) })}</span> : null}
      </div>
      {admin && !editing ? (
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="ff-btn" onClick={startEdit}>
            {t('settings.editRule')}
          </button>
          <button
            type="button"
            className="ff-btn"
            disabled={save.isPending}
            onClick={() => save.mutate({ enabled: !rule.enabled })}
            title={!rule.enabled && rule.numeric && (rule.threshold === null || rule.severity === null) ? t('settings.needBoth') : undefined}
          >
            {rule.enabled ? t('settings.switchOff') : t('settings.switchOn')}
          </button>
          {save.error ? (
            <span role="alert" className="font-dense text-[13px] text-down">
              {save.error.message}
            </span>
          ) : null}
        </div>
      ) : null}
      {admin && editing ? (
        <form onSubmit={submit} className="flex flex-wrap items-end gap-3 rounded-[4px] border border-line bg-raised p-2" noValidate>
          {rule.numeric ? (
            <Field id={`rule-${rule.id}-t`} label={`${t('settings.threshold')}${rule.unit ? ` (${rule.unit})` : ''}`} problem={problemFor(problems, 'threshold')}>
              <input id={`rule-${rule.id}-t`} className="ff-input ff-num w-[120px]" inputMode="decimal" value={threshold} onChange={(e) => setThreshold(e.target.value)} />
            </Field>
          ) : null}
          <Field id={`rule-${rule.id}-s`} label={t('alerts.col.severity')} problem={problemFor(problems, 'severity')}>
            <select id={`rule-${rule.id}-s`} className="ff-input w-[150px]" value={severity} onChange={(e) => setSeverity(e.target.value as Severity | '')}>
              <option value="">{t('severity.unset')}</option>
              {SEVERITIES.map((s) => (
                <option key={s} value={s}>
                  {t(`severity.${s}`)}
                </option>
              ))}
            </select>
          </Field>
          <Field id={`rule-${rule.id}-m`} label={t('settings.suppressionLabel')} problem={problemFor(problems, 'suppression_min')}>
            <input id={`rule-${rule.id}-m`} className="ff-input ff-num w-[100px]" inputMode="numeric" value={suppression} onChange={(e) => setSuppression(e.target.value)} />
          </Field>
          <button type="submit" className="ff-btn ff-btn-primary" disabled={save.isPending}>
            {save.isPending ? t('common.saving') : t('common.save')}
          </button>
          <button type="button" className="ff-btn ff-btn-quiet" onClick={() => setEditing(false)}>
            {t('common.cancel')}
          </button>
          {save.error ? (
            <span role="alert" className="w-full font-dense text-[13px] text-down">
              {save.error.message}
            </span>
          ) : null}
          {rule.preset_source ? <span className="w-full font-dense text-[12px] text-muted">{t('settings.presetCleared')}</span> : null}
        </form>
      ) : null}
    </div>
  );
}

// ---- users (created by an admin only; no default passwords) ------------------------------------

const ROLES: Role[] = ['wall', 'operator', 'approver', 'admin'];

export function UsersSettings() {
  const { t } = useTranslation();
  const user = useUser();
  const openAccess = useOpenAccess();
  if (openAccess) return <Navigate to="/console/settings" replace />; // no accounts on an open-access site
  if (!isAdmin(user?.role)) return <AdminOnly what={t('settings.users')} />;
  return <UsersAdmin me={user as User} />;
}

function UsersAdmin({ me }: { me: User }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const users = useQuery({ queryKey: ['users'], queryFn: () => api<{ users: User[] }>('/users') });
  const [form, setForm] = useState<{ username: string; display_name: string; role: Role | ''; password: string }>({
    username: '',
    display_name: '',
    role: '',
    password: '',
  });
  const create = useMutation<{ user: User }, ApiError, Record<string, unknown>>({
    mutationFn: (body) => api('/users', { method: 'POST', body }),
    onSuccess: () => {
      setForm({ username: '', display_name: '', role: '', password: '' });
      void qc.invalidateQueries({ queryKey: ['users'] });
      void qc.invalidateQueries({ queryKey: ['audit'] });
    },
  });
  const problems = create.error?.problems ?? [];
  const ready = form.username.trim() && form.display_name.trim() && form.role && form.password;

  return (
    <div className="flex flex-col gap-4">
      <Panel title={t('settings.addUser')}>
        <form
          className="flex flex-col gap-3"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate({ username: form.username.trim(), display_name: form.display_name.trim(), role: form.role, password: form.password });
          }}
        >
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <Field id="u-name" label={t('login.username')} hint={t('settings.usernameHint')} problem={problemFor(problems, 'username')}>
              <input
                id="u-name"
                className="ff-input"
                autoComplete="off"
                autoCapitalize="none"
                spellCheck={false}
                value={form.username}
                onChange={(e) => setForm((f) => ({ ...f, username: e.target.value }))}
              />
            </Field>
            <Field id="u-display" label={t('settings.displayName')} problem={problemFor(problems, 'display_name')}>
              <input id="u-display" className="ff-input" value={form.display_name} onChange={(e) => setForm((f) => ({ ...f, display_name: e.target.value }))} />
            </Field>
            <Field id="u-role" label={t('settings.role')} hint={form.role ? t(`roleHelp.${form.role}`) : undefined} problem={problemFor(problems, 'role')}>
              <select id="u-role" className="ff-input" value={form.role} onChange={(e) => setForm((f) => ({ ...f, role: e.target.value as Role | '' }))}>
                <option value="">{t('settings.chooseRole')}</option>
                {ROLES.map((r) => (
                  <option key={r} value={r}>
                    {t(`role.${r}`)}
                  </option>
                ))}
              </select>
            </Field>
            <Field id="u-pass" label={t('login.password')} hint={t('settings.passwordHint')} problem={problemFor(problems, 'password')}>
              <input
                id="u-pass"
                className="ff-input"
                type="password"
                autoComplete="new-password"
                value={form.password}
                onChange={(e) => setForm((f) => ({ ...f, password: e.target.value }))}
              />
            </Field>
          </div>
          <FormErrors error={create.error} fields={['username', 'display_name', 'role', 'password']} />
          <div className="flex flex-wrap items-center gap-3">
            <button type="submit" className="ff-btn ff-btn-primary" disabled={!ready || create.isPending}>
              <Icon name="plus" size={14} />
              {t('settings.createUser')}
            </button>
            {create.isSuccess ? (
              <span role="status" className="font-dense text-[13px] text-ok">
                {t('settings.userCreated', { name: create.data.user.username })}
              </span>
            ) : null}
          </div>
        </form>
      </Panel>

      <Panel title={t('settings.users')} bodyClassName="p-0">
        <QueryView query={users}>
          {(data) => (
            <ul className="divide-y divide-line">
              {data.users.map((u) => (
                <li key={u.id}>
                  <UserRow user={u} isMe={u.id === me.id} />
                </li>
              ))}
            </ul>
          )}
        </QueryView>
      </Panel>
    </div>
  );
}

function UserRow({ user, isMe }: { user: User; isMe: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [resetting, setResetting] = useState(false);
  const [password, setPassword] = useState('');
  const patch = useMutation<{ user: User }, ApiError, Record<string, unknown>>({
    mutationFn: (body) => api(`/users/${user.id}`, { method: 'PATCH', body }),
    onSuccess: (res) => {
      qc.setQueryData<{ users: User[] }>(['users'], (old) => (old ? { users: old.users.map((u) => (u.id === res.user.id ? res.user : u)) } : old));
      void qc.invalidateQueries({ queryKey: ['audit'] });
      setResetting(false);
      setPassword('');
    },
  });

  return (
    <div className={`flex flex-col gap-2 px-3 py-2.5 ${user.active ? '' : 'opacity-70'}`}>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <span className="min-w-[200px] flex-1">
          <span className="font-semibold text-strong">{user.display_name}</span>
          {isMe ? <span className="ml-2 font-dense text-[12px] text-muted">{t('settings.you')}</span> : null}
          <span className="ff-code block text-muted">{user.username}</span>
        </span>
        <label className="flex items-center gap-2 font-dense text-[13px]">
          <span className="text-muted">{t('settings.role')}</span>
          <select
            className="ff-input w-auto py-1"
            value={user.role}
            disabled={isMe || patch.isPending}
            onChange={(e) => patch.mutate({ role: e.target.value })}
          >
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {t(`role.${r}`)}
              </option>
            ))}
          </select>
        </label>
        <StatusChip status={user.active ? 'connected' : 'never_connected'} size="sm" label={user.active ? t('settings.active') : t('settings.inactive')} />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {!isMe ? (
          user.active ? (
            <ConfirmButton
              label={t('settings.deactivate')}
              question={t('settings.deactivateQ', { name: user.username })}
              confirmLabel={t('settings.deactivate')}
              pending={patch.isPending}
              onConfirm={() => patch.mutate({ active: false })}
            />
          ) : (
            <button type="button" className="ff-btn" disabled={patch.isPending} onClick={() => patch.mutate({ active: true })}>
              {t('settings.reactivate')}
            </button>
          )
        ) : null}
        {!resetting ? (
          <button type="button" className="ff-btn" onClick={() => setResetting(true)}>
            {t('settings.setPassword')}
          </button>
        ) : (
          <form
            className="flex flex-wrap items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              patch.mutate({ password });
            }}
          >
            <input
              className="ff-input w-[220px] py-1"
              type="password"
              autoComplete="new-password"
              placeholder={t('settings.newPassword')}
              aria-label={t('settings.newPassword')}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoFocus
            />
            <button type="submit" className="ff-btn ff-btn-primary" disabled={!password || patch.isPending}>
              {t('settings.savePassword')}
            </button>
            <button
              type="button"
              className="ff-btn ff-btn-quiet"
              onClick={() => {
                setResetting(false);
                setPassword('');
              }}
            >
              {t('common.cancel')}
            </button>
          </form>
        )}
        {user.created_at ? <span className="font-dense text-[12px] text-muted">{t('settings.created', { at: formatDateTime(user.created_at) })}</span> : null}
      </div>
      {patch.error ? (
        <p role="alert" className="font-dense text-[13px] text-down">
          {patch.error.problems[0]?.problem ?? patch.error.message}
        </p>
      ) : null}
      {resetting ? <p className="font-dense text-[12px] text-muted">{t('settings.passwordSignsOut')}</p> : null}
    </div>
  );
}
