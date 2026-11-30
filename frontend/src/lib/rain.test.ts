import { describe, expect, it } from 'vitest';
import { dailyTotals, rainCategory } from './rain';

describe('rainCategory (IMD 24-hour categories)', () => {
  it('puts each boundary in the right class', () => {
    expect(rainCategory(0)).toBe(0);
    expect(rainCategory(0.1)).toBe(1);
    expect(rainCategory(2.4)).toBe(1);
    expect(rainCategory(2.5)).toBe(2);
    expect(rainCategory(15.5)).toBe(2);
    expect(rainCategory(15.6)).toBe(3);
    expect(rainCategory(64.5)).toBe(4);
    expect(rainCategory(115.6)).toBe(5);
    expect(rainCategory(204.5)).toBe(6);
  });

  it('never calls a missing total "no rain"', () => {
    expect(rainCategory(null)).toBeNull();
    expect(rainCategory(undefined)).toBeNull();
    expect(rainCategory(Number.NaN)).toBeNull();
  });
});

describe('dailyTotals', () => {
  const hours = (n: number, v: number | null = 0.5): [string, number | null][] =>
    Array.from({ length: n }, (_, i) => [new Date(Date.UTC(2026, 10, 23, i + 1)).toISOString(), v]);

  it('makes 24-hour blocks that end at the last hour', () => {
    const days = dailyTotals(hours(168));
    expect(days).toHaveLength(7);
    expect(days[6].end).toBe(hours(168)[167][0]);
    expect(days.every((d) => d.mm === 12)).toBe(true);
  });

  it('gives a day with a missing hour no total, and drops a partial day', () => {
    const s = hours(50);
    s[40] = [s[40][0], null];
    const days = dailyTotals(s);
    expect(days).toHaveLength(2);
    expect(days[1].mm).toBeNull();
    expect(days[0].mm).toBe(12);
  });
});
