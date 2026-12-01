import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { Age, OriginBadge, SeverityChip } from '../../components/chips';
import { Icon } from '../../components/Icon';
import { EmptyState, Panel, QueryView } from '../../components/states';
import { API_BASE, api, ApiError } from '../../lib/api';
import { canApprove, useUser } from '../../lib/auth';
import { formatDateTime, formatDuration, formatNumber, formatValue } from '../../lib/format';
import { sortAlerts } from '../../lib/live';
import type { Alert, AlertDetailResponse, AlertsResponse, AuditEvent, Role } from '../../lib/types';
import { PageHeader } from './Shell';

type Tab = 'active' | 'closed' | 'audit';

/** §9.3: open -> acknowledged (operator) -> approved (approver) -> issued -> resolved, or dismissed. */
export function AlertsPage() {
  const { t } = useTranslation();
  const [tab, setTab] = useState<Tab>('active');
  const active = useQuery({ queryKey: ['alerts', 'active'], queryFn: () => api<AlertsResponse>('/alerts?scope=active') });

  return (
    <>
      <PageHeader title={t('nav.alerts')}>{t('alerts.intro')}</PageHeader>
      <div className="mb-3 inline-flex rounded-[4px] border border-line-strong p-0.5" role="tablist" aria-label={t('alerts.tabs')}>
        {(['active', 'closed', 'audit'] as Tab[]).map((k) => (
          <button
            key={k}
            type="button"
            role="tab"
            aria-selected={tab === k}
            onClick={() => setTab(k)}
            className={`rounded-[3px] px-3 py-1 font-dense text-[13px] ${tab === k ? 'bg-raised font-semibold text-strong' : 'text-muted'}`}
          >
            {t(`alerts.tab.${k}`)}
            {k === 'active' && active.data ? <span className="ff-num ml-1.5 text-muted">{active.data.alerts.length}</span> : null}
          </button>
        ))}
      </div>
      {tab === 'active' ? (
        <QueryView query={active}>
          {(data) =>
            data.alerts.length === 0 ? (
              <Panel>
                <EmptyState size="page" icon="check" title={t('alerts.noneActive')}>
                  {t('alerts.noneActiveHint')}{' '}
                  <Link to="/console/settings/rules" className="ff-link">
                    {t('alerts.reviewRules')}
                  </Link>
                </EmptyState>
              </Panel>
            ) : (
              <ul className="flex flex-col gap-3">
                {sortAlerts(data.alerts).map((a) => (
                  <li key={a.id}>
                    <AlertItem alert={a} />
                  </li>
                ))}
              </ul>
            )
          }
        </QueryView>
      ) : tab === 'closed' ? (
        <ClosedAlerts />
      ) : (
        <AuditLog />
      )}
    </>
  );
}

const NEXT_STEP: Record<string, { action: string; roles: Role[] } | null> = {
  open: { action: 'acknowledge', roles: ['operator', 'approver', 'admin'] },
  acknowledged: { action: 'approve', roles: ['approver', 'admin'] },
  approved: { action: 'issue', roles: ['approver', 'admin'] },
  issued: { action: 'resolve', roles: ['approver', 'admin'] },
  resolved: null,
  dismissed: null,
};
const DISMISSABLE = ['open', 'acknowledged', 'approved'];

function Evidence({ alert }: { alert: Alert }) {
  const { t } = useTranslation();
  const e = alert.evidence ?? {};
  const num = (k: string) => (typeof e[k] === 'number' ? (e[k] as number) : null);
  const depth = num('depth_cm');
  const rise = num('rise_cm_per_min');
  const projected = num('projected_min_to_unsafe');
  const items: string[] = [];
  if (depth !== null) items.push(t('alerts.ev.depth', { v: formatNumber(depth, 1) }));
  if (rise !== null) items.push(t('alerts.ev.rise', { v: formatValue('rise', rise) }));
  if (projected !== null) items.push(projected <= 0 ? t('alerts.ev.reached') : t('alerts.ev.projected', { v: formatValue('projected', projected) }));
  if (typeof e.last_seen_at === 'string') items.push(t('alerts.ev.lastSeen', { at: formatDateTime(e.last_seen_at) }));
  if (!items.length) return null;
  return (
    <p className="font-dense text-[13px] text-fg">
      <span className="text-muted">{t('alerts.evidence')} </span>
      {items.join(', ')}
    </p>
  );
}

function AlertItem({ alert }: { alert: Alert }) {
  const { t } = useTranslation();
  const user = useUser();
  const qc = useQueryClient();
  const [showHistory, setShowHistory] = useState(false);
  const [dismissing, setDismissing] = useState(false);
  const [reason, setReason] = useState('');
  const [note, setNote] = useState('');

  const act = useMutation<{ alert: Alert }, ApiError, { action: string; body?: Record<string, string> }>({
    mutationFn: ({ action, body }) => api(`/alerts/${alert.id}/${action}`, { method: 'POST', body: body ?? {} }),
    onSuccess: (res) => {
      setDismissing(false);
      setReason('');
      setNote('');
      qc.setQueryData<AlertsResponse>(['alerts', 'active'], (old) =>
        old ? { ...old, alerts: sortAlerts(old.alerts.map((a) => (a.id === res.alert.id ? res.alert : a)).filter((a) => !['resolved', 'dismissed'].includes(a.status))) } : old,
      );
      void qc.invalidateQueries({ queryKey: ['alert', alert.id] });
      void qc.invalidateQueries({ queryKey: ['alerts', 'closed'] });
      void qc.invalidateQueries({ queryKey: ['wall'] });
    },
  });

  const step = NEXT_STEP[alert.status];
  const role = user?.role;
  const mayStep = !!step && !!role && step.roles.includes(role);
  const mayDismiss = DISMISSABLE.includes(alert.status) && canApprove(role);
  const crossToOpen = alert.crossed_at ? Date.parse(alert.opened_at) - Date.parse(alert.crossed_at) : null;

  return (
    <article className={`rounded-[4px] border bg-surface ${alert.severity === 'critical' ? 'border-sev-critical' : 'border-line'}`}>
      <div className="flex flex-col gap-2 p-3">
        <div className="flex flex-wrap items-center gap-2">
          <SeverityChip severity={alert.severity} />
          <span className="rounded-[3px] bg-raised px-1.5 font-dense text-[12px] font-semibold text-strong">{t(`alertStatus.${alert.status}`)}</span>
          <OriginBadge origin={alert.origin} />
          <span className="font-dense text-[12px] text-muted">#{alert.id}</span>
          {alert.supersedes_id ? <span className="font-dense text-[12px] text-muted">{t('alerts.supersedes', { id: alert.supersedes_id })}</span> : null}
        </div>
        <h3 className="text-[16px]">{alert.title}</h3>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 font-dense text-[13px] text-muted">
          <span>
            {t('alerts.opened', { at: formatDateTime(alert.opened_at) })} <Age at={alert.opened_at} showStale={false} />
          </span>
          {crossToOpen !== null ? <span>{t('alerts.crossToOpen', { d: formatDuration(crossToOpen) })}</span> : null}
          {alert.trigger_count > 1 ? <span>{t('alerts.triggered', { n: alert.trigger_count })}</span> : null}
          {alert.node_id ? (
            <Link to={`/console/sensors/${encodeURIComponent(alert.node_id)}`} className="ff-link">
              {alert.node_id}
            </Link>
          ) : null}
        </div>
        <Evidence alert={alert} />
        {alert.cleared_at ? (
          <p className="flex items-center gap-1.5 font-dense text-[13px] text-fg">
            <Icon name="check" size={14} />
            {t('alerts.cleared', { at: formatDateTime(alert.cleared_at) })}
          </p>
        ) : null}
        {alert.preset_source ? (
          <p className="font-dense text-[12px] text-sev-moderate">
            <Icon name="warn" size={12} className="mr-1 inline" />
            {alert.preset_source}
          </p>
        ) : null}
        <Signatures alert={alert} />

        {act.error ? (
          <p role="alert" className="font-dense text-[13px] text-down">
            {act.error.message}
          </p>
        ) : null}

        <div className="flex flex-wrap items-center gap-2 pt-1">
          {step && mayStep ? (
            <>
              {step.action !== 'acknowledge' ? (
                <input
                  className="ff-input max-w-[260px] py-1 text-[13px]"
                  placeholder={t('alerts.notePlaceholder')}
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  aria-label={t('alerts.note')}
                />
              ) : null}
              <button
                type="button"
                className="ff-btn ff-btn-primary"
                disabled={act.isPending}
                onClick={() => act.mutate({ action: step.action, body: note.trim() ? { note: note.trim() } : undefined })}
              >
                {t(`alerts.do.${step.action}`)}
              </button>
            </>
          ) : step ? (
            <span className="font-dense text-[13px] text-muted">{t(`alerts.waiting.${step.action}`)}</span>
          ) : null}
          {mayDismiss && !dismissing ? (
            <button type="button" className="ff-btn" onClick={() => setDismissing(true)}>
              {t('alerts.do.dismiss')}
            </button>
          ) : null}
          <button type="button" className="ff-btn ff-btn-quiet ml-auto" aria-expanded={showHistory} onClick={() => setShowHistory((s) => !s)}>
            <Icon name={showHistory ? 'down' : 'next'} size={14} />
            {t('alerts.history')}
          </button>
        </div>
        {step?.action === 'issue' && mayStep ? <p className="font-dense text-[12px] text-muted">{t('alerts.issueNote')}</p> : null}

        {dismissing ? (
          <div className="flex flex-wrap items-center gap-2 rounded-[4px] border border-line bg-raised p-2">
            <label className="flex min-w-[260px] flex-1 flex-col gap-1">
              <span className="font-dense text-[12px] text-fg">{t('alerts.dismissReason')}</span>
              <input className="ff-input" value={reason} onChange={(e) => setReason(e.target.value)} autoFocus />
            </label>
            <button
              type="button"
              className="ff-btn ff-btn-primary"
              disabled={!reason.trim() || act.isPending}
              onClick={() => act.mutate({ action: 'dismiss', body: { reason: reason.trim() } })}
            >
              {t('alerts.confirmDismiss')}
            </button>
            <button type="button" className="ff-btn ff-btn-quiet" onClick={() => setDismissing(false)}>
              {t('common.cancel')}
            </button>
          </div>
        ) : null}
      </div>
      {showHistory ? <AlertHistory id={alert.id} /> : null}
    </article>
  );
}

function Signatures({ alert }: { alert: Alert }) {
  const { t } = useTranslation();
  const rows = [
    ['acknowledged', alert.acknowledged_at, alert.acknowledged_by],
    ['approved', alert.approved_at, alert.approved_by],
    ['issued', alert.issued_at, alert.issued_by],
    ['closed', alert.closed_at, alert.closed_by],
  ].filter(([, at]) => at) as [string, string, string | null][];
  if (!rows.length) return null;
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 font-dense text-[12px] text-fg">
      {rows.map(([k, at, by]) => (
        <li key={k}>{t(`alerts.sig.${k}`, { by: by ?? t('alerts.someone'), at: formatDateTime(at) })}</li>
      ))}
    </ul>
  );
}

function AlertHistory({ id }: { id: number }) {
  const { t } = useTranslation();
  const detail = useQuery({ queryKey: ['alert', id], queryFn: () => api<AlertDetailResponse>(`/alerts/${id}`) });
  return (
    <div className="border-t border-line px-3 py-2">
      <QueryView query={detail}>
        {(data) => (
          <ol className="flex flex-col gap-1.5">
            {data.events.map((e) => (
              <li key={e.id} className="grid grid-cols-[150px_minmax(0,1fr)] gap-3 font-dense text-[13px]">
                <time className="ff-num text-muted">{formatDateTime(e.at)}</time>
                <span className="text-fg">
                  <span className="font-semibold text-strong">{e.actor ?? t('audit.system')}</span> {actionText(t, e)}
                  {e.note ? <span className="text-muted">{` (${e.note})`}</span> : null}
                </span>
              </li>
            ))}
          </ol>
        )}
      </QueryView>
    </div>
  );
}

function actionText(t: TFunction, e: AuditEvent): string {
  return t(`audit.action.${e.action}`, { defaultValue: e.action.replace(/_/g, ' ') });
}

function ClosedAlerts() {
  const { t } = useTranslation();
  const closed = useQuery({ queryKey: ['alerts', 'closed'], queryFn: () => api<AlertsResponse>('/alerts?scope=closed&limit=200') });
  return (
    <Panel bodyClassName="p-0">
      <QueryView query={closed}>
        {(data) =>
          data.alerts.length === 0 ? (
            <div className="px-4">
              <EmptyState size="page" icon="dashed" title={t('alerts.noneClosed')}>
                {t('alerts.noneClosedHint')}
              </EmptyState>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="ff-table text-[13px]">
                <thead>
                  <tr>
                    <th scope="col">{t('alerts.col.alert')}</th>
                    <th scope="col">{t('alerts.col.severity')}</th>
                    <th scope="col">{t('alerts.col.outcome')}</th>
                    <th scope="col">{t('alerts.col.closed')}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.alerts.map((a) => (
                    <tr key={a.id}>
                      <td>
                        <span className="text-strong">{a.title}</span>
                        <div className="text-[12px] text-muted">#{a.id}</div>
                      </td>
                      <td>
                        <SeverityChip severity={a.severity} size="sm" />
                      </td>
                      <td>
                        {t(`alertStatus.${a.status}`)}
                        {a.dismissed_reason ? <div className="text-[12px] text-muted">{a.dismissed_reason}</div> : null}
                      </td>
                      <td className="whitespace-nowrap">
                        {formatDateTime(a.closed_at)}
                        <div className="text-[12px] text-muted">{a.closed_by}</div>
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

const ENTITY_TYPES = ['', 'alert', 'rule', 'node', 'gateway', 'user'];

function summarise(e: AuditEvent): string {
  const after = e.after ?? {};
  const before = e.before ?? {};
  const keys = Object.keys(after);
  return keys
    .slice(0, 4)
    .map((k) => {
      const b = before[k];
      const a = after[k];
      const fmt = (v: unknown) => (v === null || v === undefined ? '—' : typeof v === 'object' ? JSON.stringify(v) : String(v));
      return k in before ? `${k}: ${fmt(b)} → ${fmt(a)}` : `${k}: ${fmt(a)}`;
    })
    .join('; ');
}

/** Append-only audit log (§9.3): who, what, when, before and after. Filterable, CSV export. */
function AuditLog() {
  const { t } = useTranslation();
  const [entity, setEntity] = useState('');
  const params = new URLSearchParams({ limit: '500' });
  if (entity) params.set('entity_type', entity);
  const audit = useQuery({ queryKey: ['audit', entity], queryFn: () => api<{ events: AuditEvent[] }>(`/audit?${params.toString()}`) });
  const csvParams = new URLSearchParams(params);
  csvParams.set('format', 'csv');
  csvParams.set('limit', '5000');
  return (
    <Panel
      title={t('audit.title')}
      actions={
        <>
          <label className="flex items-center gap-2 font-dense text-[13px]">
            <span className="text-muted">{t('audit.filter')}</span>
            <select className="ff-input w-auto py-1" value={entity} onChange={(e) => setEntity(e.target.value)}>
              {ENTITY_TYPES.map((k) => (
                <option key={k} value={k}>
                  {k ? t(`audit.entity.${k}`) : t('audit.entity.all')}
                </option>
              ))}
            </select>
          </label>
          <a className="ff-btn" href={`${API_BASE}/audit?${csvParams.toString()}`} download>
            <Icon name="download" size={14} />
            {t('audit.csv')}
          </a>
        </>
      }
      bodyClassName="p-0"
    >
      <QueryView query={audit}>
        {(data) =>
          data.events.length === 0 ? (
            <div className="px-4">
              <EmptyState icon="dashed" title={t('audit.empty')}>
                {t('audit.emptyHint')}
              </EmptyState>
            </div>
          ) : (
            <div className="max-h-[560px] overflow-auto">
              <table className="ff-table text-[13px]">
                <thead>
                  <tr>
                    <th scope="col">{t('audit.col.at')}</th>
                    <th scope="col">{t('audit.col.actor')}</th>
                    <th scope="col">{t('audit.col.entity')}</th>
                    <th scope="col">{t('audit.col.action')}</th>
                    <th scope="col">{t('audit.col.change')}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.events.map((e) => (
                    <tr key={e.id}>
                      <td className="ff-num whitespace-nowrap">{formatDateTime(e.at)}</td>
                      <td>{e.actor ?? t('audit.system')}</td>
                      <td className="whitespace-nowrap">
                        {t(`audit.entity.${e.entity_type}`, { defaultValue: e.entity_type })}
                        {e.entity_id ? <span className="ff-code text-muted"> {e.entity_id}</span> : null}
                      </td>
                      <td>{actionText(t, e)}</td>
                      <td className="max-w-[420px] text-muted">
                        <span className="break-words">{summarise(e)}</span>
                        {e.note ? <div className="text-fg">{e.note}</div> : null}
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
