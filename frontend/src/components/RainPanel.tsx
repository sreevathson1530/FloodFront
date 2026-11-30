import { Fragment, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { formatNumber } from '../lib/format';
import { dailyTotals, RAIN_CATEGORIES, rainCategory, wettest } from '../lib/rain';
import type { HotspotsResponse, HotspotView } from '../lib/types';
import { Freshness } from './chips';
import { Icon } from './Icon';
import { Value } from './Value';

const mm = (v: number) => `${formatNumber(v, 1)} mm`;

/** One sentence that says how wet it is now compared with the past week. */
export function RainSummary({ data }: { data: HotspotsResponse }) {
  const { t } = useTranslation();
  const spots = data.hotspots;
  const hour = wettest(spots, 'mm_60');
  const day = wettest(spots, 'mm_24h');
  const week = wettest(spots, 'mm_7d');
  const known60 = spots.filter((h) => h.rain.mm_60.value !== null).length;
  if (known60 === 0) return null;
  const nowText =
    hour && (hour.rain.mm_60.value ?? 0) > 0
      ? t('rain.summaryWet', { mm: mm(hour.rain.mm_60.value as number), name: hour.name })
      : t('rain.summaryDry', { count: known60 });
  const dayText =
    day && (day.rain.mm_24h.value ?? 0) > 0
      ? t('rain.summaryDay', { mm: mm(day.rain.mm_24h.value as number), name: day.name })
      : t('rain.summaryDayDry');
  const weekText =
    week && (week.rain.mm_7d.value ?? 0) > 0
      ? t('rain.summaryWeek', { mm: mm(week.rain.mm_7d.value as number), name: week.name })
      : t('rain.summaryWeekDry');
  return (
    <p className="text-[15px] leading-snug text-strong">
      {nowText} <span className="text-fg">{dayText} {weekText}</span>
    </p>
  );
}

export function RainLegend() {
  const { t } = useTranslation();
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-dense text-[12px] text-fg">
      <span className="text-muted">{t('rain.legendTitle')}</span>
      {RAIN_CATEGORIES.slice(0, 6).map((c, i) => (
        <span key={c.key} className="inline-flex items-center gap-1.5">
          <span
            aria-hidden="true"
            className="inline-block size-3 rounded-full border-2"
            style={
              i === 0
                ? { borderColor: 'var(--ff-muted)', background: 'var(--ff-surface)' }
                : { borderColor: 'var(--ff-surface)', background: `var(--ff-rain-${i})`, outline: '1px solid var(--ff-line)' }
            }
          />
          {i === 5 ? t('rain.cat.veryHeavyPlus') : t(`rain.cat.${c.key}`)}
        </span>
      ))}
    </div>
  );
}

function WeekBars({ h, scaleMax }: { h: HotspotView; scaleMax: number }) {
  const { t } = useTranslation();
  const days = dailyTotals(h.rain.series_7d);
  if (days.length === 0) return <span className="font-dense text-[12px] text-muted">{t('rain.noSeries')}</span>;
  const label = days
    .map((d) => `${new Date(d.end).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}: ${d.mm === null ? t('rain.dayMissing') : mm(d.mm)}`)
    .join(', ');
  return (
    <span role="img" aria-label={label} title={label} className="inline-flex h-6 items-end gap-[2px]">
      {days.map((d) => (
        <span
          key={d.end}
          className="w-[7px] rounded-t-[2px]"
          style={
            d.mm === null
              ? { height: 24, border: '1px dashed var(--ff-line-strong)' }
              : { height: Math.max(2, Math.round((d.mm / scaleMax) * 24)), background: d.mm > 0 ? 'var(--ff-water)' : 'var(--ff-line)' }
          }
        />
      ))}
    </span>
  );
}

/** Citations: " | "-separated, with any URL made a link. */
function Sources({ text }: { text: string }) {
  return (
    <ul className="list-disc space-y-1 pl-4">
      {text.split(' | ').map((part) => (
        <li key={part}>
          {part.split(/(https?:\/\/\S+)/).map((piece, i) =>
            /^https?:\/\//.test(piece) ? (
              <a key={i} href={piece} target="_blank" rel="noreferrer noopener" className="ff-link break-all">
                {piece.replace(/^https?:\/\//, '').slice(0, 60)}
                {piece.length > 68 ? '…' : ''}
              </a>
            ) : (
              <Fragment key={i}>{piece}</Fragment>
            ),
          )}
        </li>
      ))}
    </ul>
  );
}

export function RainTable({ data }: { data: HotspotsResponse }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState<string | null>(null);
  const rows = useMemo(
    () =>
      [...data.hotspots].sort(
        (a, b) =>
          (b.rain.mm_60.value ?? -1) - (a.rain.mm_60.value ?? -1) ||
          (b.rain.mm_24h.value ?? -1) - (a.rain.mm_24h.value ?? -1) ||
          (b.rain.mm_7d.value ?? -1) - (a.rain.mm_7d.value ?? -1) ||
          a.name.localeCompare(b.name),
      ),
    [data.hotspots],
  );
  // one scale for every row, so the bars compare across areas
  const scaleMax = Math.max(1, ...data.hotspots.flatMap((h) => dailyTotals(h.rain.series_7d).map((d) => d.mm ?? 0)));

  return (
    <div className="overflow-x-auto">
      <table className="ff-table">
        <thead>
          <tr>
            <th scope="col">{t('rain.col.area')}</th>
            <th scope="col">{t('rain.last60')}</th>
            <th scope="col">{t('rain.last24h')}</th>
            <th scope="col">{t('rain.last7d')}</th>
            <th scope="col">
              {t('rain.col.days')}
              <div className="font-normal text-muted">{t('rain.col.daysScale', { mm: mm(scaleMax) })}</div>
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((h) => {
            const cat = rainCategory(h.rain.mm_24h.value);
            const expanded = open === h.hotspot_id;
            return (
              <Fragment key={h.hotspot_id}>
                <tr>
                  <th scope="row" className="font-normal">
                    <button
                      type="button"
                      className="inline-flex items-center gap-1.5 text-left font-semibold text-strong"
                      aria-expanded={expanded}
                      onClick={() => setOpen(expanded ? null : h.hotspot_id)}
                    >
                      <Icon name={expanded ? 'down' : 'next'} size={12} />
                      {h.name}
                    </button>
                    <div className="font-dense text-[12px] text-muted">
                      {[h.hotspot_id, h.zone].filter(Boolean).join(', ')}
                    </div>
                  </th>
                  <td><Value env={h.rain.mm_60} kind="rain_60" size="sm" stack={false} /></td>
                  <td>
                    <Value env={h.rain.mm_24h} kind="rain_60" size="sm" stack={false} />
                    {cat !== null ? (
                      <div className="font-dense text-[12px] text-muted">
                        {cat === 0 ? t('rain.cat.none') : t(`rain.cat.${RAIN_CATEGORIES[cat].key}`)}
                      </div>
                    ) : null}
                  </td>
                  <td><Value env={h.rain.mm_7d} kind="rain_60" size="sm" stack={false} /></td>
                  <td><WeekBars h={h} scaleMax={scaleMax} /></td>
                </tr>
                {expanded ? (
                  <tr>
                    <td colSpan={5} className="bg-raised text-[13px] text-fg">
                      <div className="mb-1 font-semibold text-strong">{t('rain.whyListed')}</div>
                      <Sources text={h.source} />
                      <div className="mt-2 text-muted">
                        {t('rain.estimateNote', {
                          lat: h.rain.grid?.lat?.toFixed(3) ?? '—',
                          lon: h.rain.grid?.lon?.toFixed(3) ?? '—',
                        })}
                      </div>
                    </td>
                  </tr>
                ) : null}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function RainSourceLine({ data }: { data: HotspotsResponse }) {
  const { t } = useTranslation();
  const src = data.rain_source;
  return (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 font-dense text-[12px] text-muted">
      <Freshness origin="model:open-meteo" at={src.last_fetched_at} expectedIntervalS={src.refresh_s} />
      <span>
        {t('rain.sourceLine', { minutes: Math.round(src.refresh_s / 60) })}{' '}
        <a href={src.url} target="_blank" rel="noreferrer noopener" className="ff-link">
          Open-Meteo
        </a>
      </span>
    </div>
  );
}
