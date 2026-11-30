import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { OriginBadge, SeverityChip } from '../../components/chips';
import { Icon, type IconName } from '../../components/Icon';
import { EmptyState, Panel, QueryView } from '../../components/states';
import { useReasonText } from '../../components/Value';
import { api } from '../../lib/api';
import { formatNumber } from '../../lib/format';
import type { Severity } from '../../lib/types';
import { PageHeader } from './Shell';

interface Team {
  team_id: string;
  name: string;
  kind: 'response_team' | 'pump' | 'boat';
  base: string;
  status: 'available' | 'assigned';
  assignment: { alert_id: number; place: string | null; distance_km: number; eta_min: number } | null;
  origin: string;
}

interface Assignment {
  alert_id: number;
  title: string;
  severity: string | null;
  status: string;
  place: string | null;
  depth_cm: number | null;
  team_id: string | null;
  team_name: string | null;
  distance_km: number | null;
  eta_min: number | null;
}

interface ResourcesResponse {
  teams: Team[];
  assignments: Assignment[];
  reason: string | null;
  speed_kmh?: number;
}

const KIND_ICON: Record<Team['kind'], IconName> = { response_team: 'team', pump: 'gauge', boat: 'layers' };

export function ResourcesPage() {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ['resources'], queryFn: () => api<ResourcesResponse>('/resources'), refetchInterval: 15_000 });
  return (
    <>
      <PageHeader title={t('nav.resources')}>{t('resources.intro')}</PageHeader>
      <QueryView query={q}>{(d) => <Body data={d} />}</QueryView>
    </>
  );
}

function Body({ data }: { data: ResourcesResponse }) {
  const { t } = useTranslation();
  const reasonText = useReasonText();
  if (data.teams.length === 0) {
    return (
      <Panel>
        <EmptyState size="page" icon="team" title={reasonText(data.reason ?? 'NO_TEAMS')}>{t('resources.noTeamsBody')}</EmptyState>
      </Panel>
    );
  }
  const assigned = data.teams.filter((x) => x.status === 'assigned').length;
  return (
    <div className="flex flex-col gap-4">
      <dl className="grid grid-cols-2 gap-2 md:grid-cols-4">
        <Tile label={t('resources.total')} value={data.teams.length} />
        <Tile label={t('resources.available')} value={data.teams.length - assigned} />
        <Tile label={t('resources.assigned')} value={assigned} />
        <Tile label={t('resources.waiting')} value={data.assignments.filter((a) => !a.team_id).length} />
      </dl>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Panel title={t('resources.alertsTitle')} bodyClassName="p-0">
          {data.assignments.length === 0 ? (
            <EmptyState icon="check" title={t('resources.noAlerts')}>{t('resources.noAlertsBody')}</EmptyState>
          ) : (
            <ul className="divide-y divide-line">
              {data.assignments.map((a) => (
                <li key={a.alert_id} className="flex flex-col gap-1 px-3 py-2.5">
                  <span className="flex flex-wrap items-center gap-2">
                    <SeverityChip severity={a.severity as Severity} size="sm" />
                    <Link to="/console/alerts" className="ff-link text-[13px] font-semibold text-strong">{a.place ?? a.title}</Link>
                    {a.depth_cm !== null ? <span className="ff-num text-[12px] text-water">{formatNumber(a.depth_cm, 1)} cm</span> : null}
                  </span>
                  <span className="text-[13px] text-fg">
                    {a.team_name
                      ? t('resources.sent', { team: a.team_name, km: formatNumber(a.distance_km ?? 0, 1), min: a.eta_min })
                      : t('resources.noneFree')}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Panel>
        <Panel title={t('resources.teamsTitle')} bodyClassName="p-0">
          <table className="ff-table text-[13px]">
            <thead>
              <tr>
                <th scope="col">{t('resources.unit')}</th>
                <th scope="col">{t('resources.status')}</th>
                <th scope="col">{t('resources.where')}</th>
              </tr>
            </thead>
            <tbody>
              {data.teams.map((x) => (
                <tr key={x.team_id}>
                  <th scope="row" className="font-semibold text-strong">
                    <span className="flex items-center gap-1.5"><Icon name={KIND_ICON[x.kind]} size={14} />{x.name}</span>
                    <span className="flex items-center gap-2 font-normal">
                      <span className="ff-code text-muted">{x.team_id}</span>
                      <OriginBadge origin={x.origin} />
                    </span>
                  </th>
                  <td>
                    <span className={`inline-flex items-center gap-1 rounded-[3px] border px-1.5 font-dense text-[12px] ${x.status === 'assigned' ? 'border-water text-water' : 'border-ok text-ok'}`}>
                      <Icon name={x.status === 'assigned' ? 'next' : 'check'} size={12} />
                      {t(`resources.state.${x.status}`)}
                    </span>
                  </td>
                  <td className="text-fg">
                    {x.assignment
                      ? t('resources.goingTo', { place: x.assignment.place ?? '—', min: x.assignment.eta_min })
                      : t('resources.atBase', { base: x.base })}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="px-3 py-2 font-dense text-[12px] text-muted">{t('resources.note', { speed: data.speed_kmh ?? 20 })}</p>
        </Panel>
      </div>
    </div>
  );
}

function Tile({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex flex-col gap-1 rounded-[4px] border border-line bg-surface px-3 py-2">
      <dt className="font-dense text-[12px] text-muted">{label}</dt>
      <dd className="ff-num text-[26px] font-semibold leading-none text-strong">{value}</dd>
    </div>
  );
}
