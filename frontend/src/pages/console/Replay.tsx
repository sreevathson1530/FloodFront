import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Scrubber } from '../../components/CityMap';
import { EmptyState, Panel, QueryView } from '../../components/states';
import { formatNumber, formatShortTime } from '../../lib/format';
import { at, timeline, useHistory, useScrubber, type HistoryResponse } from '../../lib/situation';
import { PageHeader } from './Shell';

// Fixed order, one hue per node; identity is also given by the direct labels in the list beside it.
const HUES = ['#5b8ff9', '#e8a33d', '#3fb68b', '#c86fc1', '#e0625a', '#8f95e0', '#a3a3a3'];
const WINDOWS = [60, 180, 360];

/** Play back the stored readings: every node's water depth over the last hours, minute by minute. */
export function ReplayPage() {
  const { t } = useTranslation();
  const [minutes, setMinutes] = useState(180);
  const history = useHistory(minutes);
  return (
    <>
      <PageHeader
        title={t('nav.replay')}
        actions={
          <div className="flex gap-1" role="group" aria-label={t('replayPage.window')}>
            {WINDOWS.map((m) => (
              <button key={m} type="button" className={`ff-btn ${m === minutes ? 'ff-btn-primary' : ''}`} onClick={() => setMinutes(m)}>
                {t('replayPage.hours', { n: m / 60 })}
              </button>
            ))}
          </div>
        }
      >
        {t('replayPage.intro')}
      </PageHeader>
      <QueryView query={history}>{(d) => <Body data={d} />}</QueryView>
    </>
  );
}

function Body({ data }: { data: HistoryResponse }) {
  const { t } = useTranslation();
  const times = timeline(data);
  const s = useScrubber(times, 120);
  if (times.length === 0) {
    return (
      <Panel>
        <EmptyState size="page" icon="replay" title={t('overlay.noReadings')}>{t('overlay.noReadingsBody')}</EmptyState>
      </Panel>
    );
  }
  return (
    <div className="flex flex-col gap-4">
      <Panel>
        <Scrubber times={times} index={s.index} playing={s.playing} following={s.following}
          onSet={s.set} onPlay={s.play} onPause={s.pause} onLive={s.live} />
      </Panel>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,3fr)_minmax(260px,1fr)]">
        <Panel title={t('replayPage.chartTitle')}>
          <Chart data={data} times={times} cursor={s.time} />
        </Panel>
        <Panel title={t('replayPage.atTime', { time: s.time ? formatShortTime(s.time * 1000) : '—' })} bodyClassName="p-0">
          <ul className="divide-y divide-line">
            {data.nodes.map((n, i) => {
              const p = s.time === null ? null : at(n, s.time);
              return (
                <li key={n.node_id} className="flex items-center gap-2 px-3 py-2">
                  <span className="inline-block h-3 w-3 shrink-0 rounded-full" style={{ background: HUES[i % HUES.length] }} />
                  <span className="min-w-0 flex-1 truncate text-[13px] text-strong">{n.hotspot_name ?? n.name}</span>
                  <span className="ff-num text-[13px] text-strong">{p?.depth_cm == null ? '—' : `${formatNumber(p.depth_cm, 1)} cm`}</span>
                  <span className="ff-num w-[86px] text-right text-[12px] text-muted">
                    {p?.rise_cm_per_min == null ? '' : `${p.rise_cm_per_min > 0 ? '+' : ''}${formatNumber(p.rise_cm_per_min, 2)}/min`}
                  </span>
                </li>
              );
            })}
          </ul>
        </Panel>
      </div>
    </div>
  );
}

const W = 900;
const H = 320;
const L = 44;
const R = 12;
const T = 12;
const B = 28;

function Chart({ data, times, cursor }: { data: HistoryResponse; times: number[]; cursor: number | null }) {
  const { t } = useTranslation();
  const t0 = times[0];
  const t1 = Math.max(times[times.length - 1], t0 + 60);
  const depths = data.nodes.flatMap((n) => n.points.map((p) => p.depth_cm ?? 0));
  const top = Math.max(50, Math.ceil(Math.max(...depths, ...data.thresholds.map((x) => x.threshold)) / 10) * 10 + 5);
  const x = (s: number) => L + ((s - t0) / (t1 - t0)) * (W - L - R);
  const y = (cm: number) => T + (1 - cm / top) * (H - T - B);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => t0 + f * (t1 - t0));
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={t('replayPage.chartTitle')}>
      {[0, top / 2, top].map((v) => (
        <g key={v}>
          <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="var(--ff-line)" />
          <text x={L - 6} y={y(v) + 4} textAnchor="end" fontSize={11} fill="var(--ff-muted)">{formatNumber(v, 0)} cm</text>
        </g>
      ))}
      {data.thresholds.filter((x0) => x0.enabled).map((th) => (
        <g key={th.rule_key}>
          <line x1={L} x2={W - R} y1={y(th.threshold)} y2={y(th.threshold)} stroke="var(--ff-muted)" strokeDasharray="4 4" />
          <text x={L + 6} y={y(th.threshold) - 4} fontSize={10.5} fill="var(--ff-muted)">{th.label}</text>
        </g>
      ))}
      {ticks.map((s) => (
        <text key={s} x={x(s)} y={H - 8} textAnchor="middle" fontSize={11} fill="var(--ff-muted)">{formatShortTime(s * 1000)}</text>
      ))}
      {data.nodes.map((n, i) => {
        const d = n.points
          .filter((p) => p.depth_cm !== null)
          .map((p, j) => `${j ? 'L' : 'M'}${x(p.t).toFixed(1)},${y(p.depth_cm!).toFixed(1)}`)
          .join('');
        return <path key={n.node_id} d={d} fill="none" stroke={HUES[i % HUES.length]} strokeWidth={2} strokeLinejoin="round" />;
      })}
      {cursor !== null ? <line x1={x(cursor)} x2={x(cursor)} y1={T} y2={H - B} stroke="var(--ff-strong)" strokeWidth={1.5} /> : null}
    </svg>
  );
}
