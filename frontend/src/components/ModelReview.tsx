import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { formatNumber } from '../lib/format';
import { lastHourRain, modelLabelKey, type ModelReview, type Priority, type ReviewSite } from '../lib/model';
import { Age } from './chips';
import { Icon, type IconName } from './Icon';

// Review priorities are an order of work, not a severity: they never use the severity colours.
const PRIORITY: Record<Priority, { icon: IconName; cls: string }> = {
  water_evidence: { icon: 'camera', cls: 'text-water border-water' },
  model_watch: { icon: 'forecast', cls: 'text-strong border-line-strong' },
  weather_watch: { icon: 'gauge', cls: 'text-strong border-line-strong' },
  check_inputs: { icon: 'question', cls: 'text-idle border-line' },
  monitor: { icon: 'dot', cls: 'text-muted border-line' },
};

/** Priority = icon + text (+ colour only for water seen on camera). */
export function PriorityChip({ priority }: { priority: Priority }) {
  const { t } = useTranslation();
  const p = PRIORITY[priority] ?? PRIORITY.check_inputs;
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-[3px] border px-1.5 font-dense text-[12px] font-medium ${p.cls}`}>
      <Icon name={p.icon} size={12} />
      {t(`model.priority.${priority}`)}
    </span>
  );
}

export function mm(value: number | null | undefined): string {
  return value === null || value === undefined ? '—' : `${formatNumber(value, 1)} mm`;
}

/** A ranking score is never shown as a percentage: it ranks sites, it is not a chance of flooding. */
export function ScoreCell({ site }: { site: ReviewSite }) {
  const { t } = useTranslation();
  const m = site.flood_risk_model;
  if (m.ranking_score === null) {
    return (
      <span className="text-muted" title={m.missing_inputs?.join(', ')}>
        — <span className="font-dense text-[12px]">{t(`model.scoreStatus.${m.status}`, { defaultValue: m.status })}</span>
      </span>
    );
  }
  return (
    <span className="flex flex-col">
      <span className="ff-num text-strong">{formatNumber(m.ranking_score, 3)}</span>
      <span className="font-dense text-[11px] text-muted">
        {t(m.site_effect === 'learned_for_this_site' ? 'model.siteLearned' : 'model.siteShared')}
      </span>
    </span>
  );
}

export function ModelKindBadge({ status }: { status: string | null | undefined }) {
  const { t } = useTranslation();
  return (
    <span className="inline-flex items-center gap-1 rounded-[3px] border border-water px-1 font-dense text-[11px] font-semibold text-water">
      {t('badge.model')} · {t(modelLabelKey(status))}
    </span>
  );
}

/** Overview: the top of the latest review, linked to the full Forecast page. */
export function TopSites({ review, count = 6 }: { review: ModelReview; count?: number }) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col">
      <p className="flex flex-wrap items-center gap-2 px-3 pt-2 font-dense text-[12px] text-muted">
        <ModelKindBadge status={review.flood_model_status} />
        {t('model.asOf')} <Age at={review.as_of} expectedIntervalS={600} />
      </p>
      <ol className="divide-y divide-line">
        {review.priorities.slice(0, count).map((s) => {
          const rain = lastHourRain(s);
          return (
            <li key={s.hotspot_id} className="flex items-center gap-3 px-3 py-2">
              <span className="ff-num w-5 text-right text-muted">{s.rank}</span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13px] font-semibold text-strong">{s.name}</span>
                <span className="font-dense text-[12px] text-muted">
                  {t('model.rainShort', { last: mm(rain.mm), next: mm(s.rain.next_hour_rain_mm) })}
                </span>
              </span>
              <PriorityChip priority={s.priority} />
              <span className="w-24 shrink-0 text-right">
                <ScoreCell site={s} />
              </span>
            </li>
          );
        })}
      </ol>
      <p className="px-3 pb-3 pt-1 font-dense text-[12px] text-muted">
        {t('model.personConfirms')}{' '}
        <Link to="/console/forecast" className="ff-link">
          {t('model.seeAll', { n: review.priorities.length })}
        </Link>
      </p>
    </div>
  );
}
