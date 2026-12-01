import type { HotspotView } from './types';

/**
 * IMD rainfall categories for a 24-hour total (India Meteorological Department terminology).
 * Index 0 is "no rain"; 1..6 map to --ff-rain-1..6. Upper bounds are inclusive, in mm.
 */
export const RAIN_CATEGORIES = [
  { key: 'none', max: 0 },
  { key: 'veryLight', max: 2.4 },
  { key: 'light', max: 15.5 },
  { key: 'moderate', max: 64.4 },
  { key: 'heavy', max: 115.5 },
  { key: 'veryHeavy', max: 204.4 },
  { key: 'extreme', max: Infinity },
] as const;

export type RainCategoryKey = (typeof RAIN_CATEGORIES)[number]['key'];

/** Category index for a 24-hour total, or null when the total is missing (never "no rain"). */
export function rainCategory(mm24: number | null | undefined): number | null {
  if (mm24 === null || mm24 === undefined || !Number.isFinite(mm24) || mm24 < 0) return null;
  if (mm24 === 0) return 0;
  const i = RAIN_CATEGORIES.findIndex((c) => mm24 <= c.max);
  return i < 0 ? RAIN_CATEGORIES.length - 1 : i;
}

export interface DayTotal {
  /** end of the 24-hour block (ISO, UTC) */
  end: string;
  /** null when any hour in the block is missing */
  mm: number | null;
}

/**
 * Hourly [time, mm] pairs -> 24-hour blocks ending at the last hour, oldest first.
 * A block with a missing hour has no total (missing is not zero). Leftover hours at the start are dropped.
 */
export function dailyTotals(series: [string, number | null][]): DayTotal[] {
  const out: DayTotal[] = [];
  for (let end = series.length; end - 24 >= 0; end -= 24) {
    const block = series.slice(end - 24, end);
    const missing = block.some(([, v]) => v === null || v === undefined);
    const mm = missing ? null : Math.round(block.reduce((s, [, v]) => s + (v as number), 0) * 10) / 10;
    out.unshift({ end: block[block.length - 1][0], mm });
  }
  return out;
}

/** The wettest hotspot by a given total, ignoring missing values. */
export function wettest(hotspots: HotspotView[], key: 'mm_60' | 'mm_24h' | 'mm_7d'): HotspotView | null {
  let best: HotspotView | null = null;
  for (const h of hotspots) {
    const v = h.rain[key].value;
    if (v === null) continue;
    if (best === null || v > (best.rain[key].value ?? -1)) best = h;
  }
  return best;
}

/** Read the rain colours from the stylesheet, so the map follows the theme. */
export function rainColors(): string[] {
  const css = getComputedStyle(document.documentElement);
  return [1, 2, 3, 4, 5, 6].map((i) => css.getPropertyValue(`--ff-rain-${i}`).trim() || '#6f9fc8');
}
