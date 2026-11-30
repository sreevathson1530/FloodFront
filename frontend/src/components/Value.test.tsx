import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { Envelope } from '../lib/types';
import { Value } from './Value';

function env(value: number | null, reason: string | null, unit = 'cm'): Envelope {
  return { value, unit, reason, origin: 'live', observed_at: new Date().toISOString(), expected_interval_s: 2 };
}

describe('Value (rule 2: missing is not zero)', () => {
  it('shows a dash and the reason in words when a value is missing', () => {
    const { container } = render(<Value env={env(null, 'NOT_CALIBRATED')} kind="depth" />);
    expect(screen.getByText('Node not calibrated')).toBeTruthy();
    expect(container.textContent).toContain('—');
    expect(container.textContent).not.toMatch(/\d/);
  });

  it('still says something for an unknown reason code, never a bare dash', () => {
    render(<Value env={env(null, 'SOMETHING_NEW')} kind="depth" />);
    expect(screen.getByText('Missing (SOMETHING_NEW)')).toBeTruthy();
  });

  it('falls back to "No sensor" when no envelope arrived at all', () => {
    render(<Value env={undefined} kind="temp" />);
    expect(screen.getByText('No sensor')).toBeTruthy();
  });

  it('shows a real zero as 0.0 with its unit', () => {
    const { container } = render(<Value env={env(0, null)} kind="depth" />);
    expect(container.textContent).toBe('0.0cm');
  });

  it('shows "reached" when the projected time is up', () => {
    render(<Value env={env(0, null, 'min')} kind="projected" />);
    expect(screen.getByText('reached')).toBeTruthy();
  });

  it('formats turbidity in millivolts', () => {
    const { container } = render(<Value env={env(2949.6, null, 'mV')} kind="turbidity" />);
    expect(container.textContent).toBe('2,950mV');
  });
});
