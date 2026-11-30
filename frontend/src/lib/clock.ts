// Ages are computed on the server's clock (ARCHITECTURE §3.3): a wall screen with a wrong clock
// must not make old data look fresh. Each server message carries `server_now`; a message is always
// received after it was stamped, so the largest recent (server - client) difference is the best
// estimate of the offset.

const MAX_SAMPLES = 10;
let samples: number[] = [];
let offsetMs = 0;

export function noteServerTime(serverNowIso: string | null | undefined, receivedAt: number = Date.now()): void {
  if (!serverNowIso) return;
  const server = Date.parse(serverNowIso);
  if (!Number.isFinite(server)) return;
  samples.push(server - receivedAt);
  if (samples.length > MAX_SAMPLES) samples = samples.slice(-MAX_SAMPLES);
  offsetMs = Math.max(...samples);
}

/** Milliseconds since the epoch on the server's clock. */
export function serverNow(): number {
  return Date.now() + offsetMs;
}

export function clockOffsetMs(): number {
  return offsetMs;
}

export function resetClockForTests(): void {
  samples = [];
  offsetMs = 0;
}
