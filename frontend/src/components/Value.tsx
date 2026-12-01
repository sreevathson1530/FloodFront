import { useTranslation } from 'react-i18next';
import { formatValue, hasValue, isStale } from '../lib/format';
import { useNow } from '../lib/now';
import type { Envelope, ValueKey } from '../lib/types';
import { Freshness } from './chips';

/** Reason code -> plain words. Unknown codes still say something (never a bare dash). */
export function useReasonText() {
  const { t, i18n } = useTranslation();
  return (code: string | null | undefined) => {
    const c = code || 'NO_SENSOR';
    return i18n.exists(`reason.${c}`) ? t(`reason.${c}`) : t('reason.unknown', { code: c });
  };
}

type Size = 'sm' | 'md' | 'lg' | 'xl' | 'wallSm' | 'wall';

const NUMBER: Record<Size, string> = {
  sm: 'text-[13px]',
  md: 'text-[17px]',
  lg: 'text-[26px]',
  xl: 'text-[40px] leading-none',
  wallSm: 'text-[46px] leading-none',
  wall: 'text-[76px] leading-[0.95]',
};
const UNIT: Record<Size, string> = {
  sm: 'text-[11px]',
  md: 'text-[12px]',
  lg: 'text-[14px]',
  xl: 'text-[18px]',
  wallSm: 'text-[24px]',
  wall: 'text-[30px]',
};
const REASON: Record<Size, string> = {
  sm: 'text-[11px]',
  md: 'text-[12px]',
  lg: 'text-[13px]',
  xl: 'text-[15px]',
  wallSm: 'text-[24px]',
  wall: 'text-[28px]',
};

/**
 * One measured value: the number with its unit, or "—" with the reason it is missing
 * (§0 rule 2: missing is not zero). Greyed and labelled when stale (N2).
 */
export function Value({
  env,
  kind,
  size = 'md',
  meta = false,
  stack = true,
  className = '',
}: {
  env: Envelope | null | undefined;
  kind: ValueKey;
  size?: Size;
  meta?: boolean;
  stack?: boolean;
  className?: string;
}) {
  const { t } = useTranslation();
  const reasonText = useReasonText();
  const now = useNow();
  const stale = !!env && isStale(env.observed_at, env.expected_interval_s, now);

  if (!hasValue(env)) {
    return (
      <span className={`${stack ? 'flex flex-col' : 'inline-flex items-baseline gap-1.5'} min-w-0 ${className}`}>
        <span className={`font-semibold text-muted ${NUMBER[size]}`} aria-hidden="true">
          —
        </span>
        <span className={`font-dense text-muted ${REASON[size]}`}>{reasonText(env?.reason)}</span>
      </span>
    );
  }

  const reached = kind === 'projected' && env.value <= 0;
  return (
    <span className={`${stack ? 'flex flex-col' : 'inline-flex items-baseline gap-1.5'} min-w-0 ${className}`}>
      <span className={`inline-flex items-baseline gap-1 ${stale ? 'ff-stale' : ''}`}>
        <span className={`ff-num font-semibold text-strong ${NUMBER[size]}`}>
          {reached ? t('value.reached') : formatValue(kind, env.value)}
        </span>
        {!reached && env.unit ? <span className={`font-dense text-muted ${UNIT[size]}`}>{env.unit}</span> : null}
      </span>
      {meta ? (
        <Freshness
          origin={env.origin}
          at={env.observed_at}
          expectedIntervalS={env.expected_interval_s}
          size={size === 'wall' || size === 'wallSm' ? 'wall' : 'sm'}
        />
      ) : null}
    </span>
  );
}
