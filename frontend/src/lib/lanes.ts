// Data for the live sensor chart (components/SensorLanes.tsx): one lane per sensor on a shared
// time axis, each lane comparing its latest value with where it stood at the start of the range.
import type { ReadingsResponse } from './types';

export type LaneKey = 'depth' | 'turbidity' | 'ph' | 'temp';
export const LANE_KEYS: readonly LaneKey[] = ['depth', 'turbidity', 'ph', 'temp'];

export const LANE_UNIT: Record<LaneKey, string> = { depth: 'cm', turbidity: 'mV', ph: 'pH', temp: '°C' };
export const LANE_DIGITS: Record<LaneKey, number> = { depth: 1, turbidity: 0, ph: 2, temp: 1 };

/** [time in ms, value]. A null breaks the line: a missing reading is a gap, never 0. */
export type LanePoint = [number, number | null];

/**
 * One series per lane, oldest first. Raw ranges plot every reading (depth only when it passed the
 * spike and range checks, §6.4); longer ranges plot the bucket means the server computed (§11).
 */
export function laneSeries(data: ReadingsResponse): Record<LaneKey, LanePoint[]> {
  if (data.mode === 'raw') {
    return {
      depth: data.points.map((p) => [Date.parse(p.t), p.plotted ? p.depth_cm : null]),
      turbidity: data.points.map((p) => [Date.parse(p.t), p.turbidity_mv]),
      ph: data.points.map((p) => [Date.parse(p.t), p.ph ?? null]),
      temp: data.points.map((p) => [Date.parse(p.t), p.temp_c]),
    };
  }
  return {
    depth: data.points.map((p) => [Date.parse(p.t), p.mean]),
    turbidity: data.points.map((p) => [Date.parse(p.t), p.turbidity_mean]),
    ph: data.points.map((p) => [Date.parse(p.t), p.ph_mean ?? null]),
    temp: data.points.map((p) => [Date.parse(p.t), p.temp_mean]),
  };
}

export interface Measured {
  t: number;
  v: number;
}

export interface Comparison {
  /** the latest value inside the range */
  now: Measured;
  /** the earliest value inside the range: what "before" means on screen; null with a single reading */
  before: Measured | null;
  /** now − before; null with a single reading */
  change: number | null;
}

function measured(t: number, v: number | null): v is number {
  return v !== null && Number.isFinite(v) && Number.isFinite(t);
}

/** The first and last values inside [fromMs, toMs]. Null when the range holds no value at all. */
export function compareWindow(points: readonly LanePoint[], fromMs: number, toMs: number): Comparison | null {
  let first: Measured | null = null;
  let last: Measured | null = null;
  for (const [t, v] of points) {
    if (!measured(t, v) || t < fromMs || t > toMs) continue;
    if (!first || t < first.t) first = { t, v };
    if (!last || t >= last.t) last = { t, v };
  }
  if (!first || !last) return null;
  if (first.t === last.t) return { now: last, before: null, change: null };
  return { now: last, before: first, change: last.v - first.v };
}

export type Direction = 'up' | 'down' | 'same';

/** Up, down or the same, judged at the precision shown on screen (0.04 cm reads as "no change"). */
export function direction(change: number, digits: number): Direction {
  const shown = Math.round(Math.abs(change) * 10 ** digits);
  if (shown === 0) return 'same';
  return change > 0 ? 'up' : 'down';
}

/** The point nearest to a time, for the hover readout. Points must be sorted by time. */
export function nearest(points: readonly LanePoint[], t: number): LanePoint | null {
  if (points.length === 0) return null;
  let lo = 0;
  let hi = points.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (points[mid][0] < t) lo = mid + 1;
    else hi = mid;
  }
  const after = points[lo];
  const before = lo > 0 ? points[lo - 1] : null;
  return before && t - before[0] <= after[0] - t ? before : after;
}

function niceCeil(x: number): number {
  const step = x <= 10 ? 1 : x <= 50 ? 5 : x <= 200 ? 10 : 50;
  return Math.ceil(x / step) * step;
}

/**
 * Top of the depth axis: the deepest reading or the lowest threshold that is set, whichever is
 * higher, plus headroom. The first danger line is always in sight, so the lane answers "how far
 * from unsafe" as well as "how much deeper than before".
 */
export function depthAxisMax(points: readonly LanePoint[], thresholds: readonly number[]): number {
  let top = 0;
  for (const [, v] of points) if (v !== null && Number.isFinite(v) && v > top) top = v;
  if (thresholds.length) top = Math.max(top, Math.min(...thresholds));
  return top > 0 ? niceCeil(top * 1.15) : 10;
}
