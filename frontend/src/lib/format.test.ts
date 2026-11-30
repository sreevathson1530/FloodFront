import { describe, expect, it } from 'vitest';
import {
  ageParts,
  formatClock,
  formatCount,
  formatDateTime,
  formatDay,
  formatDuration,
  formatInterval,
  formatNumber,
  formatShortTime,
  formatValue,
  hasValue,
  isStale,
  originKind,
} from './format';
import type { Envelope } from './types';

// 29 Nov 2026 15:30:00 UTC is 21:00:00 in Asia/Kolkata (UTC+05:30).
const T = Date.parse('2026-11-29T15:30:00Z');

describe('time is shown in IST, 24-hour', () => {
  it('formats clock, short time, day and date-time', () => {
    expect(formatClock(T)).toBe('21:00:00');
    expect(formatShortTime(T)).toBe('21:00');
    expect(formatDay(T)).toBe('29 Nov');
    expect(formatDateTime('2026-11-29T15:30:05Z')).toBe('29 Nov 21:00:05');
  });

  it('rolls the date over at IST midnight, not UTC midnight', () => {
    expect(formatDay(Date.parse('2026-11-29T18:45:00Z'))).toBe('30 Nov');
    expect(formatShortTime(Date.parse('2026-11-29T18:45:00Z'))).toBe('00:15');
  });

  it('returns null for a missing or broken time instead of inventing one', () => {
    expect(formatDateTime(null)).toBeNull();
    expect(formatDateTime(undefined)).toBeNull();
    expect(formatDateTime('not a time')).toBeNull();
  });
});

describe('numbers', () => {
  it('uses Indian digit grouping and fixed decimals', () => {
    expect(formatNumber(123456.789, 1)).toBe('1,23,456.8');
    expect(formatNumber(2, 1)).toBe('2.0');
    expect(formatCount(1500)).toBe('1,500');
  });

  it('signs rise rates and keeps a true minus sign', () => {
    expect(formatValue('rise', 0.456)).toBe('+0.46');
    expect(formatValue('rise', -0.5)).toBe('−0.50');
    expect(formatValue('rise', 0)).toBe('0.00');
    expect(formatValue('depth', -1.24)).toBe('−1.2');
  });

  it('shows projected time as approximate, under a minute, or reached', () => {
    expect(formatValue('projected', 12.4)).toBe('~12');
    expect(formatValue('projected', 0.4)).toBe('<1');
    expect(formatValue('projected', 0)).toBe('0');
    expect(formatValue('projected', -3)).toBe('0');
  });

  it('formats turbidity in whole millivolts', () => {
    expect(formatValue('turbidity', 2949.6)).toBe('2,950');
  });
});

describe('durations and intervals', () => {
  it('formats the timer durations', () => {
    expect(formatDuration(428)).toBe('0.4 s');
    expect(formatDuration(12_300)).toBe('12 s');
    expect(formatDuration(125_000)).toBe('2 min 5 s');
    expect(formatDuration(120_000)).toBe('2 min');
    expect(formatDuration(-50)).toBe('0.0 s');
  });

  it('formats expected intervals', () => {
    expect(formatInterval(2)).toBe('2 s');
    expect(formatInterval(60)).toBe('1 min');
    expect(formatInterval(3600)).toBe('1 h');
    expect(formatInterval(90)).toBe('90 s');
  });

  it('splits ages into translatable parts', () => {
    expect(ageParts(0.4)).toEqual({ unit: 'now', n: 0 });
    expect(ageParts(42.9)).toEqual({ unit: 's', n: 42 });
    expect(ageParts(185)).toEqual({ unit: 'min', n: 3 });
    expect(ageParts(7200)).toEqual({ unit: 'h', n: 2 });
    expect(ageParts(3 * 86400)).toEqual({ unit: 'd', n: 3 });
  });
});

describe('staleness (N2) and missing values (rule 2)', () => {
  it('is stale only beyond three expected intervals', () => {
    const at = new Date(T).toISOString();
    expect(isStale(at, 2, T + 6_000)).toBe(false);
    expect(isStale(at, 2, T + 6_001)).toBe(true);
    expect(isStale(null, 2, T)).toBe(false);
    expect(isStale(at, null, T + 60_000)).toBe(false);
  });

  it('treats null and NaN as missing, but 0 as a real value', () => {
    const env = (value: number | null): Envelope => ({ value, unit: 'cm', reason: value === null ? 'NO_SENSOR' : null, origin: 'live', observed_at: null, expected_interval_s: 2 });
    expect(hasValue(env(null))).toBe(false);
    expect(hasValue(env(Number.NaN))).toBe(false);
    expect(hasValue(null)).toBe(false);
    expect(hasValue(env(0))).toBe(true);
  });

  it('reads the origin badge from the origin string', () => {
    expect(originKind('live')).toBe('live');
    expect(originKind('replay:musi-2025')).toBe('replay');
    expect(originKind('manual:priya')).toBe('manual');
    expect(originKind('something-else')).toBeNull();
    expect(originKind(null)).toBeNull();
  });
});
