// Formatting. Time is stored in UTC and shown in Asia/Kolkata, 24-hour (BUILD_PROMPT §4).
import type { Envelope, ValueKey } from './types';

export const TIME_ZONE = 'Asia/Kolkata';
const LOCALE = 'en-IN';

const clockFormat = new Intl.DateTimeFormat('en-GB', {
  timeZone: TIME_ZONE,
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hourCycle: 'h23',
});

const dateTimeParts = new Intl.DateTimeFormat('en-GB', {
  timeZone: TIME_ZONE,
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hourCycle: 'h23',
});

const shortTime = new Intl.DateTimeFormat('en-GB', {
  timeZone: TIME_ZONE,
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
});

const dayFormat = new Intl.DateTimeFormat('en-GB', { timeZone: TIME_ZONE, day: 'numeric', month: 'short' });

/** "29 Nov" in IST. */
export function formatDay(ms: number): string {
  return dayFormat.format(ms);
}

/** "21:42:05" in IST. */
export function formatClock(ms: number): string {
  return clockFormat.format(ms);
}

/** "21:42" in IST. */
export function formatShortTime(ms: number): string {
  return shortTime.format(ms);
}

/** "29 Nov 21:42:05" in IST, or null for a missing time. */
export function formatDateTime(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const ms = Date.parse(iso);
  if (!Number.isFinite(ms)) return null;
  const parts = Object.fromEntries(dateTimeParts.formatToParts(ms).map((p) => [p.type, p.value]));
  return `${parts.day} ${parts.month} ${parts.hour}:${parts.minute}:${parts.second}`;
}

export interface AgeParts {
  unit: 'now' | 's' | 'min' | 'h' | 'd';
  n: number;
}

/** Age split into a unit and a whole number, so it can be translated. */
export function ageParts(seconds: number): AgeParts {
  const s = Math.max(0, seconds);
  if (s < 1) return { unit: 'now', n: 0 };
  if (s < 60) return { unit: 's', n: Math.floor(s) };
  if (s < 3600) return { unit: 'min', n: Math.floor(s / 60) };
  if (s < 48 * 3600) return { unit: 'h', n: Math.floor(s / 3600) };
  return { unit: 'd', n: Math.floor(s / 86400) };
}

export function ageSeconds(iso: string | null | undefined, nowMs: number): number | null {
  if (!iso) return null;
  const ms = Date.parse(iso);
  if (!Number.isFinite(ms)) return null;
  return (nowMs - ms) / 1000;
}

/** N2: anything older than 3x its expected interval is stale. */
export function isStale(iso: string | null | undefined, expectedIntervalS: number | null | undefined, nowMs: number): boolean {
  const age = ageSeconds(iso, nowMs);
  if (age === null || !expectedIntervalS) return false;
  return age > 3 * expectedIntervalS;
}

export function formatNumber(value: number, digits: number): string {
  return value.toLocaleString(LOCALE, { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

const DIGITS: Record<ValueKey, number> = {
  depth: 1,
  rise: 2,
  projected: 0,
  distance: 1,
  temp: 1,
  turbidity: 0,
  ph: 2,
  rain_15: 1,
  rain_60: 1,
  battery: 0,
  rssi: 0,
  snr: 1,
  packet_loss: 1,
};

const MINUS = '−';

/**
 * The number part of a value, without the unit. Rise rates carry a sign; projected time reads
 * "~12", "<1" or 0 (already reached).
 */
export function formatValue(key: ValueKey, value: number): string {
  if (key === 'rise') {
    const text = formatNumber(Math.abs(value), DIGITS.rise);
    if (value > 0) return `+${text}`;
    if (value < 0) return `${MINUS}${text}`;
    return text;
  }
  if (key === 'projected') {
    if (value <= 0) return '0';
    if (value < 1) return '<1';
    return `~${formatNumber(Math.round(value), 0)}`;
  }
  const text = formatNumber(Math.abs(value), DIGITS[key]);
  return value < 0 ? `${MINUS}${text}` : text;
}

/** A plain count or ratio: "3", "1 / 4". */
export function formatCount(value: number): string {
  return formatNumber(value, 0);
}

/** "0.4 s", "12 s", "2 min 5 s". */
export function formatDuration(ms: number): string {
  const s = Math.max(0, ms) / 1000;
  if (s < 10) return `${formatNumber(s, 1)} s`;
  if (s < 60) return `${formatNumber(Math.round(s), 0)} s`;
  const m = Math.floor(s / 60);
  const rest = Math.round(s - m * 60);
  return rest ? `${m} min ${rest} s` : `${m} min`;
}

/** "2 s", "1 min", "1 h": an expected interval. */
export function formatInterval(seconds: number): string {
  if (seconds < 60) return `${seconds} s`;
  if (seconds < 3600 && seconds % 60 === 0) return `${seconds / 60} min`;
  if (seconds % 3600 === 0) return `${seconds / 3600} h`;
  return `${seconds} s`;
}

export type Origin = 'live' | 'replay' | 'manual' | 'exercise' | 'model';

/** `live`, `replay:<id>`, `manual:<user>`, `exercise:<user>` -> the badge kind. */
export function originKind(origin: string | null | undefined): Origin | null {
  if (!origin) return null;
  const head = origin.split(':', 1)[0];
  return head === 'live' || head === 'replay' || head === 'manual' || head === 'exercise' || head === 'model'
    ? head
    : null;
}

export function hasValue(env: Envelope | null | undefined): env is Envelope & { value: number } {
  return !!env && env.value !== null && env.value !== undefined && Number.isFinite(env.value);
}
