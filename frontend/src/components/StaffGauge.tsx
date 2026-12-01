import { useId, type ReactElement } from 'react';
import { useTranslation } from 'react-i18next';
import { formatNumber } from '../lib/format';
import type { Severity, Threshold } from '../lib/types';

// The FloodFront staff gauge: the painted depth board at an underpass, drawn from real readings.
// Graduations follow the hydrological "E" pattern (1 cm bars, an E every 5 cm, numerals every 10).
// The water fill exists only when a depth was measured, and a threshold line only when the rule
// has a value (§11: threshold lines only if set).

type GaugeSize = 'sm' | 'md' | 'lg' | 'wall';

const DIMS: Record<GaugeSize, { h: number; face: number; num: number; label: number; font: number; pad: number }> = {
  sm: { h: 40, face: 14, num: 0, label: 0, font: 0, pad: 2 },
  md: { h: 200, face: 30, num: 24, label: 118, font: 11.5, pad: 8 },
  lg: { h: 280, face: 40, num: 28, label: 150, font: 12.5, pad: 10 },
  wall: { h: 380, face: 58, num: 44, label: 230, font: 24, pad: 16 },
};

const SEV_VAR: Record<Severity, string> = {
  low: 'var(--ff-sev-low)',
  moderate: 'var(--ff-sev-moderate)',
  high: 'var(--ff-sev-high)',
  critical: 'var(--ff-sev-critical)',
};

function niceCeil(x: number): number {
  const step = x <= 60 ? 10 : x <= 200 ? 20 : x <= 500 ? 50 : 100;
  return Math.max(step, Math.ceil(x / step) * step);
}

export function gaugeScale(top: number | null, depth: number | null, thresholds: Threshold[]): number {
  const candidates = [20, top ?? 0, (depth ?? 0) * 1.1, ...thresholds.map((t) => t.threshold * 1.15)];
  return niceCeil(Math.max(...candidates));
}

export function StaffGauge({
  depth,
  top,
  thresholds,
  stale = false,
  atCeiling = false,
  calibrated = true,
  size = 'md',
  height,
}: {
  depth: number | null;
  top: number | null;
  thresholds: Threshold[];
  stale?: boolean;
  atCeiling?: boolean;
  calibrated?: boolean;
  size?: GaugeSize;
  height?: number;
}) {
  const { t, i18n } = useTranslation();
  const hatchId = useId().replace(/:/g, '');
  const d = DIMS[size];
  const H = height ?? d.h;
  const max = gaugeScale(top, depth, thresholds);
  const innerTop = d.pad;
  const innerBottom = H - d.pad;
  const y = (cm: number) => innerBottom - (Math.min(Math.max(cm, 0), max) / max) * (innerBottom - innerTop);
  const pxPerCm = (innerBottom - innerTop) / max;
  const faceX = d.num ? d.num + 4 : 0;
  const W = faceX + d.face + (d.label ? d.label + 10 : 0);
  const fx = faceX;
  const fw = d.face;
  const showDepth = calibrated && depth !== null && Number.isFinite(depth);

  // Graduations
  const marks: ReactElement[] = [];
  if (pxPerCm >= 2.2 && size !== 'sm') {
    for (let s = 0; s * 5 < max; s++) {
      const left = s % 2 === 0;
      const base = s * 5;
      const spineX = left ? fx + 2 : fx + fw - 2 - fw * 0.12;
      const barX = left ? fx + 2 : fx + fw * 0.5 - 2;
      const barW = fw * 0.5;
      marks.push(
        <rect key={`sp${s}`} x={spineX} y={y(base + 5)} width={fw * 0.12} height={y(base) - y(base + 5)} />,
      );
      for (const off of [0, 2, 4]) {
        marks.push(<rect key={`b${s}-${off}`} x={barX} y={y(base + off + 1)} width={barW} height={pxPerCm} />);
      }
    }
  } else {
    const step = size === 'sm' ? (max <= 60 ? 10 : 20) : 5;
    for (let cm = 0; cm <= max; cm += step) {
      const long = cm % 10 === 0;
      marks.push(<rect key={`t${cm}`} x={fx + 1} y={y(cm) - 0.5} width={long ? fw * 0.7 : fw * 0.4} height={1} />);
    }
  }

  const numStep = max <= 60 ? 10 : max <= 200 ? 20 : 50;
  const numerals: ReactElement[] = [];
  if (d.num) {
    for (let cm = 0; cm <= max; cm += numStep) {
      numerals.push(
        <text key={`n${cm}`} x={d.num} y={y(cm) + d.font * 0.35} textAnchor="end" fontSize={d.font} fill="var(--ff-muted)">
          {cm}
        </text>,
      );
    }
  }

  const label = (rk: string, fallback: string) => (i18n.exists(`gauge.${rk}`) ? t(`gauge.${rk}`) : fallback);
  const ariaParts = [
    showDepth
      ? t('gauge.aria_depth', { depth: formatNumber(depth as number, 1), max })
      : calibrated
        ? t('gauge.aria_no_depth', { max })
        : t('gauge.aria_not_calibrated'),
  ];
  if (thresholds.length) ariaParts.push(t('gauge.aria_thresholds', { list: thresholds.map((x) => `${x.threshold} cm`).join(', ') }));

  return (
    <svg
      width={W}
      height={H}
      viewBox={`0 0 ${W} ${H}`}
      role="img"
      aria-label={ariaParts.join(' ')}
      className={stale ? 'ff-stale' : undefined}
      style={{ fontFamily: 'var(--font-dense)', overflow: 'visible' }}
    >
      <defs>
        <pattern id={`h${hatchId}`} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="6" height="6" fill="var(--ff-surface)" />
          <line x1="0" y1="0" x2="0" y2="6" stroke="var(--ff-line-strong)" strokeWidth="2" />
        </pattern>
      </defs>

      {/* the board */}
      <rect x={fx} y={innerTop} width={fw} height={innerBottom - innerTop} fill="var(--ff-raised)" stroke="var(--ff-line-strong)" />
      <g fill={calibrated ? 'var(--ff-fg)' : 'var(--ff-line-strong)'} opacity={calibrated ? 0.85 : 0.6}>
        {marks}
      </g>
      {numerals}

      {/* dead zone above the deepest measurable water */}
      {calibrated && top !== null && top < max ? (
        <rect x={fx} y={innerTop} width={fw} height={Math.max(0, y(top) - innerTop)} fill={`url(#h${hatchId})`} stroke="var(--ff-line-strong)" />
      ) : null}

      {/* water */}
      {showDepth ? (
        <>
          <rect
            x={fx - 3}
            y={y(depth as number)}
            width={fw + 6}
            height={innerBottom - y(depth as number)}
            fill="var(--ff-water-fill)"
          />
          <line x1={fx - 3} x2={fx + fw + 3} y1={y(depth as number)} y2={y(depth as number)} stroke="var(--ff-water)" strokeWidth={size === 'wall' ? 4 : 2} />
        </>
      ) : null}
      {atCeiling && top !== null ? (
        <line x1={fx - 3} x2={fx + fw + 3} y1={y(top)} y2={y(top)} stroke="var(--ff-water)" strokeWidth={3} strokeDasharray="4 3" />
      ) : null}

      {/* thresholds, only those that are set */}
      {thresholds.map((th) => {
        const colour = th.severity ? SEV_VAR[th.severity] : 'var(--ff-muted)';
        const ty = y(th.threshold);
        return (
          <g key={th.rule_key}>
            <line
              x1={fx - 4}
              x2={fx + fw + (d.label ? 8 : 2)}
              y1={ty}
              y2={ty}
              stroke={colour}
              strokeWidth={size === 'wall' ? 3 : 1.5}
              strokeDasharray={th.enabled ? undefined : '4 3'}
            />
            {d.label ? (
              <text x={fx + fw + 12} y={ty + d.font * 0.35} fontSize={d.font} fill={colour} fontWeight={600}>
                {`${formatNumber(th.threshold, th.threshold % 1 ? 1 : 0)} cm ${label(th.rule_key, th.label)}${th.enabled ? '' : ` (${t('gauge.off')})`}`}
              </text>
            ) : null}
          </g>
        );
      })}

      {d.label && calibrated && top !== null && top < max ? (
        <text x={fx + fw + 12} y={innerTop + d.font} fontSize={d.font} fill="var(--ff-muted)">
          {t('gauge.ceiling', { cm: formatNumber(top, top % 1 ? 1 : 0) })}
        </text>
      ) : null}
      {!calibrated && d.label ? (
        <text x={fx + fw + 12} y={(innerTop + innerBottom) / 2} fontSize={d.font} fill="var(--ff-muted)">
          {t('reason.NOT_CALIBRATED')}
        </text>
      ) : null}
    </svg>
  );
}
