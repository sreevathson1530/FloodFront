import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { Threshold } from '../lib/types';
import { gaugeScale, StaffGauge } from './StaffGauge';

const people: Threshold = { rule_key: 'people_unsafe', label: 'People unsafe', threshold: 15, severity: 'moderate', enabled: true, preset_source: null };
const cars: Threshold = { rule_key: 'small_car_unsafe', label: 'Small cars unsafe', threshold: 30, severity: 'high', enabled: true, preset_source: null };

describe('StaffGauge', () => {
  it('describes a measured depth and the thresholds that are set', () => {
    render(<StaffGauge depth={12.34} top={80} thresholds={[people, cars]} />);
    const img = screen.getByRole('img');
    expect(img.getAttribute('aria-label')).toBe('Staff gauge: water depth 12.3 cm, scale 0 to 80 cm. Thresholds at 15 cm, 30 cm.');
  });

  it('draws no water and says so when there is no depth reading', () => {
    render(<StaffGauge depth={null} top={80} thresholds={[]} />);
    expect(screen.getByRole('img').getAttribute('aria-label')).toBe('Staff gauge: no depth reading, scale 0 to 80 cm.');
  });

  it('says the node is not calibrated instead of showing a depth', () => {
    render(<StaffGauge depth={12} top={null} thresholds={[]} calibrated={false} />);
    expect(screen.getByRole('img').getAttribute('aria-label')).toBe('Staff gauge: node not calibrated.');
  });

  it('draws a threshold line only for thresholds that are set', () => {
    const { container: none } = render(<StaffGauge depth={5} top={80} thresholds={[]} />);
    expect(none.textContent).not.toContain('people');
    const { container: one } = render(<StaffGauge depth={5} top={80} thresholds={[people]} />);
    expect(one.textContent).toContain('people');
  });
});

describe('gaugeScale', () => {
  it('fits the sensor range, the water and every threshold', () => {
    expect(gaugeScale(null, null, [])).toBe(20);
    expect(gaugeScale(80, 12, [])).toBe(80);
    expect(gaugeScale(null, 5, [people, cars])).toBe(40);
    expect(gaugeScale(80, 95, [])).toBe(120);
  });
});
