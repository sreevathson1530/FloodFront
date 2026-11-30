import { render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { formatShortTime } from '../lib/format';
import type { RawPoint, ReadingsResponse, Threshold } from '../lib/types';

// jsdom cannot draw on a canvas: a stub chart records what it was asked to draw.
const charts: { setOption: ReturnType<typeof vi.fn> }[] = [];
vi.mock('echarts/core', () => ({
  use: vi.fn(),
  init: vi.fn(() => {
    const chart = { group: '', setOption: vi.fn(), on: vi.fn(), resize: vi.fn(), dispose: vi.fn(), dispatchAction: vi.fn(), convertToPixel: vi.fn(() => 100), getZr: () => ({ on: vi.fn() }) };
    charts.push(chart);
    return chart;
  }),
}));
vi.mock('echarts/charts', () => ({ LineChart: {} }));
vi.mock('echarts/components', () => ({ AxisPointerComponent: {}, GridComponent: {}, MarkLineComponent: {} }));
vi.mock('echarts/renderers', () => ({ CanvasRenderer: {} }));

const { LanesTable, SensorLanes } = await import('./SensorLanes');

const NOW = Date.parse('2026-11-29T15:30:00Z');
const HOUR = 3_600_000;

function point(minutesAgo: number, depth: number | null, extra: Partial<RawPoint> = {}): RawPoint {
  return {
    t: new Date(NOW - minutesAgo * 60_000).toISOString(), depth_cm: depth, depth_reason: null, plotted: true,
    rise_cm_per_min: null, projected_min_to_unsafe: null, temp_c: 27.0, turbidity_mv: 4200, battery_mv: 3920,
    rain_mm_15: null, flags: [], ...extra,
  };
}

function readings(points: RawPoint[], extra: Partial<ReadingsResponse> = {}): ReadingsResponse {
  return {
    node_id: 'FF-N01', from: '', to: '', thresholds: [], turbidity: { basis: 'sensor', divider_ratio: 1.5 },
    mode: 'raw', points, ...extra,
  } as ReadingsResponse;
}

function renderLanes(data: ReadingsResponse) {
  return render(<SensorLanes data={data} fromMs={NOW - HOUR} toMs={NOW} rangeMs={HOUR} rangeLabel="1 h" expectedIntervalS={2} />);
}

const lane = (name: string) => screen.getByRole('region', { name });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(NOW);
  charts.length = 0;
});
afterEach(() => vi.useRealTimers());

describe('SensorLanes: how big it is now, against the start of the range', () => {
  it('leads each lane with the latest value and the change since the first reading in range', () => {
    renderLanes(
      readings([
        point(50, 5.4, { temp_c: 27.6, turbidity_mv: 4200 }),
        point(30, 9.0, { temp_c: 27.2, turbidity_mv: 3900 }),
        point(1, 23.5, { temp_c: 26.9, turbidity_mv: 3300 }),
      ]),
    );
    const since = formatShortTime(NOW - 50 * 60_000);
    expect(within(lane('Water depth')).getByText('23.5')).toBeTruthy();
    expect(within(lane('Water depth')).getByText(`Up 18.1 cm since ${since}, from 5.4 cm`)).toBeTruthy();
    expect(within(lane('Turbidity')).getByText(`Down 900 mV since ${since}, from 4,200 mV`)).toBeTruthy();
    expect(within(lane('Air temperature')).getByText(`Down 0.7 °C since ${since}, from 27.6 °C`)).toBeTruthy();
  });

  it('says which voltage turbidity is: sensor output with the ratio, or the bare pin', () => {
    const { unmount } = renderLanes(readings([point(5, 1)]));
    expect(within(lane('Turbidity')).getByText(/Sensor output voltage \(ESP32 pin × 1\.5\)\./)).toBeTruthy();
    unmount();
    renderLanes(readings([point(5, 1)], { turbidity: { basis: 'pin', divider_ratio: null } }));
    expect(within(lane('Turbidity')).getByText(/Voltage at the ESP32 pin: the divider ratio is not set\./)).toBeTruthy();
  });

  it('shows a dash and a reason, never 0, for a sensor that sends nothing', () => {
    renderLanes(readings([point(20, 4, { temp_c: null }), point(2, 6, { temp_c: null })]));
    const temp = lane('Air temperature');
    expect(within(temp).getAllByText('No readings from this sensor in the last 1 h').length).toBeGreaterThan(0);
    expect(within(temp).getByText('—')).toBeTruthy();
    expect(within(temp).queryByText('0.0')).toBeNull();
  });

  it('uses the reason the server gave when depth is missing', () => {
    renderLanes(readings([point(2, null, { depth_reason: 'NOT_CALIBRATED' })]));
    expect(within(lane('Water depth')).getAllByText('Node not calibrated').length).toBeGreaterThan(0);
  });

  it('has nothing to compare after a single reading', () => {
    renderLanes(readings([point(1, 3)]));
    expect(within(lane('Water depth')).getByText('One reading so far: nothing to compare yet')).toBeTruthy();
  });

  it('ignores readings that have slid out of the range', () => {
    renderLanes(readings([point(90, 1), point(40, 10), point(1, 12)]));
    expect(within(lane('Water depth')).getByText(`Up 2.0 cm since ${formatShortTime(NOW - 40 * 60_000)}, from 10.0 cm`)).toBeTruthy();
  });

  it('draws danger lines only on the depth lane, and only the ones that are set', () => {
    const people: Threshold = { rule_key: 'people_unsafe', label: 'People', threshold: 15, severity: 'moderate', enabled: true, preset_source: null };
    renderLanes(readings([point(30, 2), point(1, 4)], { thresholds: [people] }));
    const markLineValues = (i: number) => {
      const option = charts[i].setOption.mock.calls[0][0] as { series: { markLine?: { data: { yAxis: number }[] } }[] };
      return option.series[0].markLine?.data.map((d) => d.yAxis) ?? [];
    };
    expect(charts).toHaveLength(4); // depth, turbidity, pH, air temperature
    expect(markLineValues(0)).toEqual([15, 2]); // the danger line, then the start-of-range line
    expect(markLineValues(1)).toEqual([4200]); // turbidity: only its start-of-range line
  });
});

describe('LanesTable', () => {
  it('lists the plotted values newest first, marking readings that were not plotted', () => {
    render(
      <LanesTable
        data={readings([point(30, 2), point(20, 80, { plotted: false, flags: ['SPIKE'] }), point(1, 4, { turbidity_mv: null })])}
        fromMs={NOW - HOUR}
        toMs={NOW}
      />,
    );
    const rows = screen.getAllByRole('row').slice(1).map((r) => within(r).getAllByRole('cell').map((c) => c.textContent));
    expect(rows.map((r) => r.slice(1))).toEqual([
      ['4.0', '—', '—', '27.0'],
      ['not plotted', '4,200', '—', '27.0'],
      ['2.0', '4,200', '—', '27.0'],
    ]);
    expect(screen.getByText('Newest first: 3 of 3 rows.')).toBeTruthy();
  });
});
