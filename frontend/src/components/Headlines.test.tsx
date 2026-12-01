import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { Envelope, WallSummary } from '../lib/types';
import { Headlines } from './Headlines';

function missing(reason: string): Envelope {
  return { value: null, unit: null, reason, origin: 'live', observed_at: null, expected_interval_s: null };
}

/** Exactly what /wall/summary returns on a fresh install (tests/backend/test_api.py checks the server side). */
const freshInstall: WallSummary = {
  server_now: '2026-11-29T15:30:00Z',
  nodes: [],
  thresholds: [],
  people_in_water: { confirmed: missing('NO_CAMERAS'), unverified: missing('NO_CAMERAS'), note: '' },
  max_depth_now: missing('NO_NODES'),
  critical_alerts: missing('NOTHING_MONITORED'),
  nodes_online: { ...missing('NO_NODES'), total: null },
  priority_hotspots: { items: [], reason: 'NO_HOTSPOTS' },
  map: { reason: 'NO_HOTSPOTS' },
};

describe('Headlines on a fresh install', () => {
  for (const size of ['wall', 'console'] as const) {
    it(`shows no numbers and a reason for every missing value (${size})`, () => {
      const { container } = render(<Headlines data={freshInstall} size={size} />);
      expect(container.textContent).not.toMatch(/\d/);
      expect(screen.getAllByText('No cameras').length).toBeGreaterThan(0);
      expect(screen.getAllByText('No nodes registered')).toHaveLength(2);
      expect(screen.getByText('Nothing monitored yet')).toBeTruthy();
    });
  }
});
