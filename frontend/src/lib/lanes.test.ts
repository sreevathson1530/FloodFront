import { describe, expect, it } from 'vitest';
import { compareWindow, depthAxisMax, direction, laneSeries, nearest, type LanePoint } from './lanes';
import type { RawPoint, ReadingsResponse } from './types';

const base = { node_id: 'FF-N01', from: '', to: '', thresholds: [], turbidity: { basis: 'pin' as const, divider_ratio: null } };

function raw(t: string, depth: number | null, extra: Partial<RawPoint> = {}): RawPoint {
  return {
    t, depth_cm: depth, depth_reason: null, plotted: true, rise_cm_per_min: null, projected_min_to_unsafe: null,
    temp_c: 27.0, turbidity_mv: 2800, battery_mv: 3920, rain_mm_15: null, flags: [], ...extra,
  };
}

describe('laneSeries', () => {
  it('splits raw readings into three lanes and leaves gaps where a value is missing or not plotted', () => {
    const data: ReadingsResponse = {
      ...base,
      mode: 'raw',
      points: [
        raw('2026-11-29T15:30:00Z', 5),
        raw('2026-11-29T15:30:02Z', 80, { plotted: false, flags: ['SPIKE'] }),
        raw('2026-11-29T15:30:04Z', 6, { temp_c: null, turbidity_mv: null }),
      ],
    };
    const s = laneSeries(data);
    const t0 = Date.parse('2026-11-29T15:30:00Z');
    expect(s.depth).toEqual([[t0, 5], [t0 + 2000, null], [t0 + 4000, 6]]);
    expect(s.turbidity.map((p) => p[1])).toEqual([2800, 2800, null]);
    expect(s.temp.map((p) => p[1])).toEqual([27, 27, null]);
  });

  it('plots bucket means for long ranges', () => {
    const data: ReadingsResponse = {
      ...base,
      mode: 'buckets',
      bucket_s: 60,
      points: [{ t: '2026-11-29T15:30:00Z', min: 1, max: 9, mean: 4.5, n: 30, temp_mean: 26.4, turbidity_mean: null }],
    };
    const s = laneSeries(data);
    expect(s.depth[0][1]).toBe(4.5);
    expect(s.temp[0][1]).toBe(26.4);
    expect(s.turbidity[0][1]).toBeNull();
  });
});

describe('compareWindow: how big it is now, against the start of the range', () => {
  const pts: LanePoint[] = [[1000, 2], [2000, null], [3000, 5.4], [4000, 9], [5000, 23.5], [9000, 40]];

  it('compares the last value with the first one inside the range', () => {
    expect(compareWindow(pts, 2500, 6000)).toEqual({ now: { t: 5000, v: 23.5 }, before: { t: 3000, v: 5.4 }, change: 23.5 - 5.4 });
  });

  it('ignores values outside the range and missing values', () => {
    expect(compareWindow(pts, 1500, 2500)).toBeNull(); // only a gap in range
    expect(compareWindow([], 0, 10)).toBeNull();
  });

  it('has nothing to compare with a single reading', () => {
    expect(compareWindow(pts, 4500, 6000)).toEqual({ now: { t: 5000, v: 23.5 }, before: null, change: null });
  });
});

describe('direction', () => {
  it('is judged at the precision shown on screen', () => {
    expect(direction(18.1, 1)).toBe('up');
    expect(direction(-0.06, 1)).toBe('down');
    expect(direction(0.04, 1)).toBe('same');
    expect(direction(-0.4, 0)).toBe('same');
  });
});

describe('nearest', () => {
  const pts: LanePoint[] = [[1000, 1], [2000, 2], [4000, null]];
  it('finds the closest reading to the pointer, including a gap', () => {
    expect(nearest(pts, 0)).toEqual([1000, 1]);
    expect(nearest(pts, 1400)).toEqual([1000, 1]);
    expect(nearest(pts, 1600)).toEqual([2000, 2]);
    expect(nearest(pts, 3500)).toEqual([4000, null]);
    expect(nearest([], 10)).toBeNull();
  });
});

describe('depthAxisMax', () => {
  it('keeps the lowest danger line in sight even when the water is shallow', () => {
    expect(depthAxisMax([[0, 2], [1, 3]], [15, 30, 45])).toBe(20); // 15 cm x 1.15, rounded up
  });
  it('follows the water once it passes the lines', () => {
    expect(depthAxisMax([[0, 52]], [15, 30, 45])).toBe(60);
  });
  it('without thresholds or water, still draws an axis', () => {
    expect(depthAxisMax([[0, null], [1, 0]], [])).toBe(10);
  });
});
