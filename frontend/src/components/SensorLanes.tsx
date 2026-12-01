import { LineChart } from 'echarts/charts';
import { AxisPointerComponent, GridComponent, MarkLineComponent } from 'echarts/components';
import { init, use, type ECharts } from 'echarts/core';
import { CanvasRenderer } from 'echarts/renderers';
import type { TFunction } from 'i18next';
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { formatClock, formatDateTime, formatDay, formatNumber, formatShortTime } from '../lib/format';
import {
  compareWindow,
  depthAxisMax,
  direction,
  LANE_DIGITS,
  LANE_KEYS,
  LANE_UNIT,
  laneSeries,
  nearest,
  type Comparison,
  type LaneKey,
  type LanePoint,
} from '../lib/lanes';
import { useTheme } from '../lib/prefs';
import type { ReadingsResponse, Severity, Threshold } from '../lib/types';
import { Age } from './chips';
import { Icon } from './Icon';
import { useReasonText } from './Value';

use([LineChart, GridComponent, AxisPointerComponent, MarkLineComponent, CanvasRenderer]);

const SEV_VAR: Record<Severity, string> = {
  low: '--ff-sev-low',
  moderate: '--ff-sev-moderate',
  high: '--ff-sev-high',
  critical: '--ff-sev-critical',
};

/** Plot heights: depth is the story, so its lane is the tallest. */
const PLOT_H: Record<LaneKey, number> = { depth: 150, turbidity: 86, ph: 86, temp: 86 };
/** Room above the top grid line for its label and a line label, and below the 0 line for its label. */
const GRID_TOP = 16;
const GRID_BOTTOM = 10;
const TIME_AXIS_H = 22;
/** Every lane uses the same side margins, so one moment sits at the same x in all three. */
const GRID_LEFT = 68;
const GRID_RIGHT = 14;
const DAY_MS = 24 * 3_600_000;
const FONT = 'Barlow Semi Condensed';

function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || '#888';
}

function fmt(lane: LaneKey, v: number): string {
  return formatNumber(v, LANE_DIGITS[lane]);
}

function withUnit(lane: LaneKey, v: number): string {
  return `${fmt(lane, v)} ${LANE_UNIT[lane]}`;
}

/** "14:32" within a day, "29 Nov 14:32:05" beyond. */
function sinceText(ms: number, rangeMs: number): string {
  return rangeMs > DAY_MS ? (formatDateTime(new Date(ms).toISOString()) ?? '') : formatShortTime(ms);
}

/** "14:32:05" within a day, "29 Nov 14:32:05" beyond. */
function pointText(ms: number, rangeMs: number): string {
  return rangeMs > DAY_MS ? (formatDateTime(new Date(ms).toISOString()) ?? '') : formatClock(ms);
}

interface LanesProps {
  data: ReadingsResponse;
  fromMs: number;
  toMs: number;
  rangeMs: number;
  /** "1 h", for sentences */
  rangeLabel: string;
  expectedIntervalS: number;
}

/**
 * The live sensor chart: water depth (ultrasonic), turbidity and air temperature, one lane each on
 * a shared time axis. Each lane has its own scale (never two scales on one plot) and compares its
 * latest value with where it stood at the start of the range, so the size of the change is the
 * first thing read. New packets arrive through the live connection and appear without a refetch.
 */
export function SensorLanes({ data, fromMs, toMs, rangeMs, rangeLabel, expectedIntervalS }: LanesProps) {
  const series = useMemo(() => laneSeries(data), [data]);
  const [hoverT, setHoverT] = useState<number | null>(null);
  const latest = data.mode === 'raw' ? data.points[data.points.length - 1] : undefined;

  return (
    <div className="flex flex-col gap-4" onMouseLeave={() => setHoverT(null)}>
      {LANE_KEYS.map((lane, i) => (
        <Lane
          key={lane}
          lane={lane}
          points={series[lane]}
          fromMs={fromMs}
          toMs={toMs}
          rangeMs={rangeMs}
          rangeLabel={rangeLabel}
          expectedIntervalS={expectedIntervalS}
          bucketS={data.mode === 'buckets' ? data.bucket_s : null}
          hoverT={hoverT}
          onHover={setHoverT}
          last={i === LANE_KEYS.length - 1}
          thresholds={lane === 'depth' ? data.thresholds : []}
          subtitle={<LaneSource lane={lane} data={data} />}
          emptyReason={lane === 'depth' && latest && latest.depth_cm === null ? latest.depth_reason : null}
        />
      ))}
    </div>
  );
}

function LaneSource({ lane, data }: { lane: LaneKey; data: ReadingsResponse }) {
  const { t } = useTranslation();
  if (lane !== 'turbidity') return <>{t(`lanes.${lane}.source`)}</>;
  const { basis, divider_ratio } = data.turbidity;
  return (
    <>
      {basis === 'sensor' && divider_ratio
        ? t('lanes.turbidity.sourceSensor', { ratio: divider_ratio.toLocaleString('en-IN', { maximumFractionDigits: 3 }) })
        : t('lanes.turbidity.sourcePin')}{' '}
      {t('lanes.turbidity.note')}
    </>
  );
}

interface LaneProps {
  lane: LaneKey;
  points: LanePoint[];
  fromMs: number;
  toMs: number;
  rangeMs: number;
  rangeLabel: string;
  expectedIntervalS: number;
  bucketS: number | null;
  hoverT: number | null;
  onHover: (t: number | null) => void;
  last: boolean;
  thresholds: Threshold[];
  subtitle: ReactNode;
  emptyReason: string | null;
}

function Lane(props: LaneProps) {
  const { lane, points, fromMs, toMs, rangeMs, rangeLabel, hoverT, emptyReason } = props;
  const { t } = useTranslation();
  const reasonText = useReasonText();
  const cmp = useMemo(() => compareWindow(points, fromMs, toMs), [points, fromMs, toMs]);
  const name = t(`lanes.${lane}.name`);
  const hovered = hoverT !== null ? nearest(points, hoverT) : null;
  const emptyText = emptyReason ? reasonText(emptyReason) : t('lanes.empty', { range: rangeLabel });

  return (
    <section aria-label={name} className="min-w-0">
      <header className="mb-1 flex flex-wrap items-end justify-between gap-x-6 gap-y-1">
        <div className="min-w-0">
          <h3 className="font-dense text-[15px] font-semibold text-strong">{name}</h3>
          <p className="max-w-[62ch] font-dense text-[12px] text-muted">{props.subtitle}</p>
        </div>
        <div className="flex min-w-0 flex-col items-end text-right">
          {hovered ? (
            <HoverReadout lane={lane} point={hovered} rangeMs={rangeMs} />
          ) : (
            <Readout lane={lane} cmp={cmp} rangeMs={rangeMs} bucketS={props.bucketS} expectedIntervalS={props.expectedIntervalS} emptyText={emptyText} />
          )}
        </div>
      </header>
      <div className="relative">
        <LanePlot {...props} cmp={cmp} ariaLabel={`${name}, ${t('lanes.last', { range: rangeLabel })}: ${summary(t, lane, cmp, rangeMs, emptyText)}`} />
        {cmp ? null : (
          <p className="pointer-events-none absolute inset-x-0 top-0 flex items-center justify-center font-dense text-[13px] text-muted" style={{ height: PLOT_H[lane] }}>
            {emptyText}
          </p>
        )}
      </div>
    </section>
  );
}

/** The sentence a screen reader hears for a lane, and the same facts the header shows. */
function summary(t: TFunction, lane: LaneKey, cmp: Comparison | null, rangeMs: number, emptyText: string): string {
  if (!cmp) return emptyText;
  const now = t('lanes.nowValue', { value: withUnit(lane, cmp.now.v) });
  if (!cmp.before || cmp.change === null) return `${now}. ${t('lanes.oneReading')}`;
  const dir = direction(cmp.change, LANE_DIGITS[lane]);
  return `${now}. ${t(`lanes.${dir}`, {
    change: withUnit(lane, Math.abs(cmp.change)),
    time: sinceText(cmp.before.t, rangeMs),
    before: withUnit(lane, cmp.before.v),
  })}`;
}

function Readout({
  lane,
  cmp,
  rangeMs,
  bucketS,
  expectedIntervalS,
  emptyText,
}: {
  lane: LaneKey;
  cmp: Comparison | null;
  rangeMs: number;
  bucketS: number | null;
  expectedIntervalS: number;
  emptyText: string;
}) {
  const { t } = useTranslation();
  if (!cmp) {
    return (
      <>
        <span className="text-[22px] font-semibold leading-tight text-muted" aria-hidden="true">
          —
        </span>
        <span className="font-dense text-[12px] text-muted">{emptyText}</span>
      </>
    );
  }
  const dir = cmp.change === null ? null : direction(cmp.change, LANE_DIGITS[lane]);
  return (
    <>
      <span className="flex items-baseline gap-2">
        <span className="flex items-baseline gap-1">
          <span className="text-[22px] font-semibold leading-tight text-strong">{fmt(lane, cmp.now.v)}</span>
          <span className="font-dense text-[13px] text-muted">{LANE_UNIT[lane]}</span>
        </span>
        {bucketS ? (
          <span className="font-dense text-[12px] text-muted">{t('lanes.bucketNow', { s: bucketS })}</span>
        ) : (
          <Age at={new Date(cmp.now.t).toISOString()} expectedIntervalS={expectedIntervalS} />
        )}
      </span>
      <span className="inline-flex items-center gap-1 font-dense text-[13px] text-fg">
        {dir === null || !cmp.before || cmp.change === null ? (
          <span className="text-muted">{t('lanes.oneReading')}</span>
        ) : (
          <>
            {dir === 'same' ? null : <Icon name={dir} size={14} />}
            {t(`lanes.${dir}`, {
              change: withUnit(lane, Math.abs(cmp.change)),
              time: sinceText(cmp.before.t, rangeMs),
              before: withUnit(lane, cmp.before.v),
            })}
          </>
        )}
      </span>
    </>
  );
}

function HoverReadout({ lane, point, rangeMs }: { lane: LaneKey; point: LanePoint; rangeMs: number }) {
  const { t } = useTranslation();
  const [at, v] = point;
  const time = pointText(at, rangeMs);
  return (
    <>
      <span className="flex items-baseline gap-1">
        <span className={`text-[22px] font-semibold leading-tight ${v === null ? 'text-muted' : 'text-strong'}`}>{v === null ? '—' : fmt(lane, v)}</span>
        {v === null ? null : <span className="font-dense text-[13px] text-muted">{LANE_UNIT[lane]}</span>}
      </span>
      <span className="font-dense text-[13px] text-fg">{v === null ? t('lanes.noValueAt', { time }) : t('lanes.at', { time })}</span>
    </>
  );
}

function LanePlot({
  lane,
  points,
  fromMs,
  toMs,
  rangeMs,
  last,
  hoverT,
  onHover,
  thresholds,
  cmp,
  ariaLabel,
}: LaneProps & { cmp: Comparison | null; ariaLabel: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const chart = useRef<ECharts | null>(null);
  // Where the pointer is over this lane, so a redraw (a new packet every few seconds) can put the crosshair back.
  const pointer = useRef<[number, number] | null>(null);
  const [theme] = useTheme();
  const { t } = useTranslation();

  useEffect(() => {
    if (!ref.current) return;
    const c = init(ref.current, undefined, { renderer: 'canvas' });
    // Linked crosshair: the lane under the pointer reports the time it snapped to, and the
    // other lanes draw their line at that time (see syncPointer).
    c.on('updateAxisPointer', (event: unknown) => {
      if (!pointer.current) return; // moved by syncPointer, not by the mouse
      const info = (event as { axesInfo?: { axisDim?: string; value?: unknown }[] }).axesInfo?.find((a) => a.axisDim === 'x');
      onHover(typeof info?.value === 'number' ? info.value : null);
    });
    c.getZr().on('mousemove', (e: { offsetX: number; offsetY: number }) => {
      pointer.current = [e.offsetX, e.offsetY];
    });
    c.getZr().on('globalout', () => {
      pointer.current = null;
      onHover(null);
    });
    chart.current = c;
    const resize = new ResizeObserver(() => c.resize());
    resize.observe(ref.current);
    return () => {
      resize.disconnect();
      c.dispose();
      chart.current = null;
    };
  }, [onHover]);

  const hoverRef = useRef(hoverT);
  hoverRef.current = hoverT;
  /** Put the crosshair where it belongs: under the mouse on this lane, or at the shared hover time on the others. */
  const syncPointer = (c: ECharts) => {
    if (pointer.current) {
      c.dispatchAction({ type: 'updateAxisPointer', currTrigger: 'mousemove', x: pointer.current[0], y: pointer.current[1] });
    } else if (hoverRef.current === null) {
      c.dispatchAction({ type: 'updateAxisPointer', currTrigger: 'leave' });
    } else {
      const x = c.convertToPixel({ xAxisIndex: 0 }, hoverRef.current);
      if (Number.isFinite(x)) c.dispatchAction({ type: 'updateAxisPointer', currTrigger: 'mousemove', x, y: GRID_TOP + PLOT_H[lane] / 2 });
    }
  };

  useEffect(() => {
    if (chart.current) syncPointer(chart.current);
  }, [hoverT]);

  // The parts that move every second: the time window, the "before" line and the end dot.
  const windowPart = () => {
    const muted = cssVar('--ff-muted');
    const water = cssVar('--ff-water');
    const surface = cssVar('--ff-surface');
    const fg = cssVar('--ff-fg');
    const lines: object[] = thresholds.map((th) => {
      const colour = th.severity ? cssVar(SEV_VAR[th.severity]) : muted;
      const who = t(`gauge.${th.rule_key}`, { defaultValue: th.label });
      const cm = formatNumber(th.threshold, th.threshold % 1 ? 1 : 0);
      return {
        yAxis: th.threshold,
        lineStyle: { color: colour, width: 1.5, type: th.enabled ? 'solid' : 'dashed' },
        label: {
          position: 'insideEndTop',
          formatter: `{k| }  {v|${t(th.enabled ? 'lanes.threshold' : 'lanes.thresholdOff', { who, cm })}}`,
          rich: {
            k: { backgroundColor: colour, width: 12, height: 3, borderRadius: 1 },
            v: { color: fg, fontFamily: FONT, fontSize: 11, backgroundColor: surface, padding: [1, 3] },
          },
        },
      };
    });
    if (cmp?.before) {
      lines.push({
        yAxis: cmp.before.v,
        lineStyle: { color: muted, width: 1, type: 'dashed' },
        label: {
          position: 'insideStartTop',
          formatter: t('lanes.beforeLine', { value: withUnit(lane, cmp.before.v), time: sinceText(cmp.before.t, rangeMs) }),
          color: muted,
          fontFamily: FONT,
          fontSize: 11,
        },
      });
    }
    return {
      xAxis: { min: fromMs, max: toMs },
      series: [
        { id: 'main', markLine: { silent: true, symbol: 'none', animation: false, data: lines } },
        {
          id: 'end',
          data: cmp ? [[cmp.now.t, cmp.now.v]] : [],
          itemStyle: { color: water, borderColor: surface, borderWidth: 2 },
        },
      ],
    };
  };

  // Full redraw when the readings, thresholds or theme change.
  useEffect(() => {
    const c = chart.current;
    if (!c) return;
    const muted = cssVar('--ff-muted');
    const line = cssVar('--ff-line');
    const water = cssVar('--ff-water');
    const strong = cssVar('--ff-strong');
    const raised = cssVar('--ff-raised');
    const inRange = points.filter(([at]) => at >= fromMs && at <= toMs).length;
    const yLabel = (v: number) => `${formatNumber(v, Number.isInteger(v) ? 0 : Math.max(1, LANE_DIGITS[lane]))} ${LANE_UNIT[lane]}`;
    const part = windowPart();

    c.setOption(
      {
        animation: false,
        grid: { left: GRID_LEFT, right: GRID_RIGHT, top: GRID_TOP, bottom: last ? TIME_AXIS_H : GRID_BOTTOM },
        textStyle: { fontFamily: FONT },
        xAxis: {
          type: 'time',
          ...part.xAxis,
          axisLine: { lineStyle: { color: line } },
          axisTick: { show: last, lineStyle: { color: line } },
          axisLabel: {
            show: last,
            color: muted,
            hideOverlap: true,
            formatter: (v: number) => (rangeMs > DAY_MS ? formatDay(v) : formatShortTime(v)),
          },
          splitLine: { show: false },
          axisPointer: {
            show: true,
            snap: true,
            triggerTooltip: false,
            lineStyle: { color: muted, width: 1 },
            label: {
              show: last,
              backgroundColor: raised,
              color: strong,
              fontFamily: FONT,
              formatter: (p: { value: unknown }) => pointText(Number(p.value), rangeMs),
            },
          },
        },
        yAxis: {
          type: 'value',
          ...(lane === 'depth'
            ? { min: 0, max: depthAxisMax(points, thresholds.map((th) => th.threshold)), splitNumber: 4 }
            : { scale: true, splitNumber: 2 }),
          axisLabel: { color: muted, fontSize: 11, formatter: yLabel },
          splitLine: { lineStyle: { color: line, opacity: 0.7 } },
        },
        series: [
          {
            ...part.series[0],
            type: 'line',
            data: points,
            connectNulls: false,
            showSymbol: inRange <= 60,
            symbolSize: 5,
            lineStyle: { color: water, width: 2, cap: 'round', join: 'round' },
            itemStyle: { color: water },
            areaStyle: lane === 'depth' ? { color: water, opacity: 0.1 } : undefined,
            emphasis: { disabled: true },
          },
          {
            ...part.series[1],
            type: 'line',
            showSymbol: true,
            symbol: 'circle',
            symbolSize: 10,
            lineStyle: { opacity: 0 },
            silent: true,
            z: 5,
            emphasis: { disabled: true },
          },
        ],
      },
      { notMerge: true },
    );
    syncPointer(c);
    // windowPart() reads the current props; the effect below keeps the window moving between redraws.
  }, [points, thresholds, lane, last, rangeMs, theme, t]);

  // Every tick: slide the window and move the "before" line without re-reading the data.
  useEffect(() => {
    const c = chart.current;
    if (!c) return;
    c.setOption(windowPart());
    syncPointer(c);
  }, [fromMs, toMs, cmp?.now.t, cmp?.now.v, cmp?.before?.t, cmp?.before?.v]);

  return <div ref={ref} style={{ height: PLOT_H[lane] + (last ? TIME_AXIS_H : GRID_BOTTOM) }} className="w-full" role="img" aria-label={ariaLabel} />;
}

const TABLE_ROWS = 300;

/** The same values as the chart, readable without hovering (and by screen readers). Newest first. */
export function LanesTable({ data, fromMs, toMs }: { data: ReadingsResponse; fromMs: number; toMs: number }) {
  const { t } = useTranslation();
  const rows = useMemo(() => {
    const s = laneSeries(data);
    const out: { i: number; t: number; depth: number | null; turbidity: number | null; ph: number | null; temp: number | null; hidden: boolean }[] = [];
    for (let i = s.depth.length - 1; i >= 0; i -= 1) {
      const at = s.depth[i][0];
      if (at < fromMs || at > toMs) continue;
      const hidden = data.mode === 'raw' && !data.points[i].plotted && data.points[i].depth_cm !== null;
      out.push({ i, t: at, depth: s.depth[i][1], turbidity: s.turbidity[i][1], ph: s.ph[i][1], temp: s.temp[i][1], hidden });
    }
    return out;
  }, [data, fromMs, toMs]);
  const cell = (lane: LaneKey, v: number | null) => (v === null ? <span className="text-muted">—</span> : fmt(lane, v));

  return (
    <div className="mt-3">
      <div className="max-h-[320px] overflow-auto rounded-[4px] border border-line">
        <table className="ff-table text-[12px]">
          <thead>
            <tr>
              <th scope="col">{t('lanes.col.time')}</th>
              <th scope="col">{t('lanes.col.depth')}</th>
              <th scope="col">{t('lanes.col.turbidity')}</th>
              <th scope="col">{t('lanes.col.ph')}</th>
              <th scope="col">{t('lanes.col.temp')}</th>
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, TABLE_ROWS).map((r) => (
              <tr key={r.i}>
                <td className="ff-num whitespace-nowrap">{formatDateTime(new Date(r.t).toISOString())}</td>
                <td className="ff-num">{r.hidden ? <span className="text-muted">{t('lanes.notPlotted')}</span> : cell('depth', r.depth)}</td>
                <td className="ff-num">{cell('turbidity', r.turbidity)}</td>
                <td className="ff-num">{cell('ph', r.ph)}</td>
                <td className="ff-num">{cell('temp', r.temp)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-1 font-dense text-[12px] text-muted">
        {t('lanes.tableNote', { n: Math.min(rows.length, TABLE_ROWS), total: rows.length })}
        {data.mode === 'buckets' ? ` ${t('lanes.tableBuckets', { s: data.bucket_s })}` : ''}
      </p>
    </div>
  );
}
