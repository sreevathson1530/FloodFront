import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { Age } from '../../components/chips';
import { Icon } from '../../components/Icon';
import { mm, ModelKindBadge, PriorityChip, ScoreCell } from '../../components/ModelReview';
import { EmptyState, Panel, QueryView } from '../../components/states';
import { useReasonText } from '../../components/Value';
import { api, errorText, type ApiError } from '../../lib/api';
import { canUseConsole, useUser } from '../../lib/auth';
import { noteServerTime } from '../../lib/clock';
import { formatDateTime, formatNumber } from '../../lib/format';
import { lastHourRain, PRIORITIES, useModelReview, type ModelReview, type ReviewResponse, type ReviewSite } from '../../lib/model';
import { PageHeader } from './Shell';

/** The model service's ranked risk review for every hotspot, exactly as it returned it. */
export function ForecastPage() {
  const { t } = useTranslation();
  const review = useModelReview();
  useEffect(() => {
    if (review.data?.server_now) noteServerTime(review.data.server_now);
  }, [review.data]);

  return (
    <>
      <PageHeader title={t('nav.forecast')} actions={review.data?.configured ? <RunNow /> : null}>
        {t('model.intro')}
      </PageHeader>
      <QueryView query={review}>{(data) => <Body data={data} />}</QueryView>
    </>
  );
}

function RunNow() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const user = useUser();
  const run = useMutation<{ review: ModelReview }, ApiError>({
    mutationFn: () => api('/model/review', { method: 'POST' }),
    onSuccess: (res) => qc.setQueryData<ReviewResponse>(['model-review'], (old) => (old ? { ...old, review: res.review, last_error: null } : old)),
  });
  if (!canUseConsole(user?.role)) return null;
  return (
    <div className="flex flex-col items-end gap-1">
      <button type="button" className="ff-btn ff-btn-primary" disabled={run.isPending} onClick={() => run.mutate()}>
        <Icon name="replay" size={14} />
        {run.isPending ? t('model.running') : t('model.runNow')}
      </button>
      {run.isError ? (
        <span className="font-dense text-[12px] text-down" role="alert">
          {errorText(run.error)}
        </span>
      ) : null}
    </div>
  );
}

function Body({ data }: { data: ReviewResponse }) {
  const { t } = useTranslation();
  const reasonText = useReasonText();
  if (!data.configured) {
    return (
      <Panel>
        <EmptyState size="page" icon="forecast" title={reasonText('MODEL_NOT_CONFIGURED')}
          action={<Link to="/console/health" className="ff-btn">{t('notBuilt.seeHealth')}</Link>}>
          {t('model.notConfiguredBody')}
        </EmptyState>
      </Panel>
    );
  }
  const review = data.review;
  return (
    <div className="flex flex-col gap-4">
      {data.last_error && (!review || data.last_error.at > review.received_at) ? (
        <p className="flex items-start gap-2 rounded-[4px] border border-down bg-surface px-3 py-2 text-[13px] text-down" role="alert">
          <Icon name="warn" size={15} />
          <span>
            {t('model.lastFailed', { at: formatDateTime(data.last_error.at) })} {data.last_error.message}
            {review ? ` ${t('model.showingLast')}` : ''}
          </span>
        </p>
      ) : null}
      {review ? (
        <>
          <ModelCard review={review} refreshS={data.refresh_s} />
          <Counts review={review} />
          <ReviewTable review={review} />
        </>
      ) : (
        <Panel>
          <EmptyState size="page" icon="forecast" title={t('model.noReviewYet')}>
            {t('model.noReviewYetBody', { minutes: Math.round(data.refresh_s / 60) })}
          </EmptyState>
        </Panel>
      )}
    </div>
  );
}

function ModelCard({ review, refreshS }: { review: ModelReview; refreshS: number }) {
  const { t } = useTranslation();
  const p = review.flood_model_provenance;
  return (
    <Panel title={t('model.cardTitle')} actions={<ModelKindBadge status={review.flood_model_status} />}>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-[13px] md:grid-cols-4">
        <div>
          <dt className="font-dense text-[12px] text-muted">{t('model.asOfLabel')}</dt>
          <dd className="text-strong">
            {formatDateTime(review.as_of)} <Age at={review.as_of} expectedIntervalS={refreshS} />
          </dd>
        </div>
        <div>
          <dt className="font-dense text-[12px] text-muted">{t('model.validThrough')}</dt>
          <dd className="text-strong">{formatDateTime(review.valid_through) ?? '—'}</dd>
        </div>
        <div>
          <dt className="font-dense text-[12px] text-muted">{t('model.trainedOn')}</dt>
          <dd className="text-strong">
            {p?.training_rows !== undefined
              ? t('model.trainedDetail', { rows: p.training_rows, floods: p.training_flood_onsets ?? '—' })
              : '—'}
          </dd>
        </div>
        <div>
          <dt className="font-dense text-[12px] text-muted">{t('model.howOften')}</dt>
          <dd className="text-strong">{t(review.trigger === 'manual' ? 'model.triggerManual' : review.trigger === 'simulated' ? 'model.triggerSimulated' : 'model.triggerSchedule', { minutes: Math.round(refreshS / 60) })}</dd>
        </div>
      </dl>
      <div className="mt-3 flex flex-col gap-1 border-t border-line pt-3 font-dense text-[12px] text-fg">
        <p className="flex items-start gap-1.5 font-semibold text-strong">
          <Icon name="warn" size={13} />
          {t('model.personConfirms')}
        </p>
        {review.thresholds_note ? <p>{review.thresholds_note}</p> : null}
        <p className="text-muted">{t('model.scoreNote')}</p>
        <p className="text-muted">{t('model.sources')}</p>
      </div>
    </Panel>
  );
}

function Counts({ review }: { review: ModelReview }) {
  return (
    <dl className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
      {PRIORITIES.map((p) => {
        const n = review.priorities.filter((s) => s.priority === p).length;
        return (
          <div key={p} className="flex flex-col gap-1.5 rounded-[4px] border border-line bg-surface px-3 py-2">
            <dt>
              <PriorityChip priority={p} />
            </dt>
            <dd className={`ff-num text-[26px] font-semibold leading-none ${n ? 'text-strong' : 'text-muted'}`}>{n}</dd>
          </div>
        );
      })}
    </dl>
  );
}

function Camera({ site }: { site: ReviewSite }) {
  const { t } = useTranslation();
  const c = site.camera;
  if (c.water_fraction === null || c.water_fraction === undefined) {
    return <span className="font-dense text-[12px] text-muted">{t(`model.cameraStatus.${c.status}`, { defaultValue: c.status })}</span>;
  }
  return (
    <span className="flex flex-col">
      <span className="ff-num text-water">{t('model.waterPct', { pct: formatNumber(c.water_fraction * 100, 1) })}</span>
      {c.people_count !== undefined ? (
        <span className="font-dense text-[11px] text-muted">{t('model.peopleShort', { n: c.people_count, road: c.people_in_road_area ?? 0 })}</span>
      ) : null}
      {c.captured_at ? <Age at={c.captured_at} showStale={false} /> : null}
    </span>
  );
}

function ReviewTable({ review }: { review: ModelReview }) {
  const { t } = useTranslation();
  return (
    <Panel title={t('model.tableTitle', { n: review.priorities.length })} bodyClassName="p-0">
      <div className="overflow-x-auto">
        <table className="ff-table text-[13px]">
          <thead>
            <tr>
              <th scope="col">#</th>
              <th scope="col">{t('model.col.hotspot')}</th>
              <th scope="col">{t('model.col.priority')}</th>
              <th scope="col">{t('model.col.lastHour')}</th>
              <th scope="col">{t('model.col.last3h')}</th>
              <th scope="col">{t('model.col.nextHour')}</th>
              <th scope="col">{t('model.col.score')}</th>
              <th scope="col">{t('model.col.camera')}</th>
              <th scope="col">{t('model.col.why')}</th>
            </tr>
          </thead>
          <tbody>
            {review.priorities.map((s) => {
              const rain = lastHourRain(s);
              const three = s.rain.last_180m_rain_mm ?? s.rain.estimated_last_180m_rain_mm;
              return (
                <tr key={s.hotspot_id}>
                  <td className="ff-num text-muted">{s.rank}</td>
                  <th scope="row" className="font-semibold text-strong">
                    {s.name}
                    <div className="ff-code font-normal text-muted">
                      {s.hotspot_id}
                      {s.known_hotspot ? ` · ${t('model.ghmcListed')}` : ''}
                    </div>
                  </th>
                  <td>
                    <PriorityChip priority={s.priority} />
                  </td>
                  <td className="ff-num whitespace-nowrap">
                    {mm(rain.mm)}
                    <div className="font-dense text-[11px] text-muted">{t(rain.gauge ? 'model.gauge' : 'model.estimate')}</div>
                  </td>
                  <td className="ff-num whitespace-nowrap">{mm(three)}</td>
                  <td className="ff-num whitespace-nowrap">
                    {mm(s.rain.next_hour_rain_mm)}
                    {s.forecast_error ? <div className="font-dense text-[11px] text-down">{s.forecast_error}</div> : null}
                  </td>
                  <td>
                    <ScoreCell site={s} />
                  </td>
                  <td>
                    <Camera site={s} />
                  </td>
                  <td className="min-w-[260px]">
                    <ul className="flex flex-col gap-0.5">
                      {s.reasons.slice(0, 3).map((r) => (
                        <li key={r}>{r}</li>
                      ))}
                    </ul>
                    <div className="mt-1 font-dense text-[12px] text-muted">{s.action}</div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}
