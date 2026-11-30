import { describe, expect, it } from 'vitest';
import { LANE_KEYS } from '../lib/lanes';
import { SEVERITIES, type ValueKey } from '../lib/types';
import en from './en';

// Every text key the app asks for must exist in en.ts, so no screen ever shows a raw key.
const sources = import.meta.glob(['../**/*.{ts,tsx}', '!../**/*.test.{ts,tsx}', '!../locales/**'], {
  query: '?raw',
  import: 'default',
  eager: true,
}) as Record<string, string>;

function has(path: string): boolean {
  let node: unknown = en;
  for (const part of path.split('.')) {
    if (typeof node !== 'object' || node === null || !(part in node)) return false;
    node = (node as Record<string, unknown>)[part];
  }
  return typeof node === 'string';
}

/** A key used with { count } resolves through its plural forms (flags_one, flags_other). */
function hasKey(path: string): boolean {
  return has(path) || (has(`${path}_one`) && has(`${path}_other`));
}

/** Literal keys: t('a.b'), t("a.b"), i18n.exists('a.b'), and key: 'a.b' entries passed to t() later. */
function literalKeys(code: string): string[] {
  const out = new Set<string>();
  const patterns = [/\bt\(\s*'([a-zA-Z][\w.]*)'/g, /\bt\(\s*"([a-zA-Z][\w.]*)"/g, /\bkey:\s*'([a-z][\w]*\.[\w.]+)'/g];
  for (const re of patterns) for (const m of code.matchAll(re)) out.add(m[1]);
  return [...out];
}

describe('translation keys', () => {
  it('finds the source files', () => {
    expect(Object.keys(sources).length).toBeGreaterThan(20);
  });

  it('has every literal key used in the code', () => {
    const missingKeys: string[] = [];
    for (const [file, code] of Object.entries(sources)) {
      for (const key of literalKeys(code)) if (!hasKey(key)) missingKeys.push(`${file}: ${key}`);
    }
    expect(missingKeys).toEqual([]);
  });

  it('has the keys built from known values', () => {
    const values: ValueKey[] = ['depth', 'rise', 'projected', 'distance', 'temp', 'turbidity', 'rain_15', 'rain_60', 'battery', 'rssi', 'snr', 'packet_loss'];
    const keys = [
      ...values.map((k) => `quantity.${k}`),
      ...SEVERITIES.map((s) => `severity.${s}`),
      ...LANE_KEYS.map((k) => `lanes.${k}.name`),
      ...(['depth', 'temp'] as const).map((k) => `lanes.${k}.source`),
      ...(['up', 'down', 'same'] as const).map((k) => `lanes.${k}`),
      ...(['15m', '1h', '6h', '24h', '7d'] as const).map((k) => `sensor.ranges.${k}`),
    ];
    expect(keys.filter((k) => !has(k))).toEqual([]);
  });
});
