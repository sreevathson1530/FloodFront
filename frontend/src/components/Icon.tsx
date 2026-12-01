import type { SVGProps } from 'react';

// A small hand-drawn icon set (24 x 24, 2 px strokes). Status and severity each get their own
// shape so meaning never rests on colour alone (§5.3).
const PATHS = {
  // status shapes
  dot: <circle cx="12" cy="12" r="5.5" fill="currentColor" stroke="none" />,
  clock: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 7.5V12l3 2" />
    </>
  ),
  dashed: <circle cx="12" cy="12" r="8" strokeDasharray="3.2 3.2" />,
  slash: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M6 18 18 6" />
    </>
  ),
  warn: (
    <>
      <path d="M12 3.5 22 20.5H2z" strokeLinejoin="round" />
      <path d="M12 10v4.5M12 17.5v.01" />
    </>
  ),
  question: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M9.6 9.6a2.5 2.5 0 1 1 3.4 2.3c-.7.3-1 .8-1 1.5v.3M12 16.8v.01" />
    </>
  ),
  // severity shapes: low -> critical gets heavier
  sevLow: (
    <>
      <circle cx="12" cy="12" r="7.5" />
      <circle cx="12" cy="12" r="2" fill="currentColor" stroke="none" />
    </>
  ),
  sevModerate: (
    <>
      <path d="M12 4 21 19.5H3z" strokeLinejoin="round" />
      <path d="M12 10.5v3.5M12 16.6v.01" />
    </>
  ),
  sevHigh: (
    <>
      <path d="M12 3 22 20.5H2z" fill="currentColor" strokeLinejoin="round" />
      <path d="M12 9.5v5M12 17.4v.01" stroke="var(--ff-bg)" strokeWidth="2.4" />
    </>
  ),
  sevCritical: (
    <>
      <path d="M8.2 2.8h7.6l5.4 5.4v7.6l-5.4 5.4H8.2l-5.4-5.4V8.2z" fill="currentColor" strokeLinejoin="round" />
      <path d="M12 7.5v6M12 16.6v.01" stroke="var(--ff-bg)" strokeWidth="2.4" />
    </>
  ),
  sevUnset: <path d="M12 4 21 19.5H3z" strokeLinejoin="round" strokeDasharray="3 3" />,
  // interface
  bell: (
    <>
      <path d="M6 16V11a6 6 0 1 1 12 0v5l1.5 2h-15z" strokeLinejoin="round" />
      <path d="M10 20.5a2.2 2.2 0 0 0 4 0" />
    </>
  ),
  bellOff: (
    <>
      <path d="M8.5 5.6A6 6 0 0 1 18 11v4M6 11v5l-1.5 2H17" strokeLinejoin="round" />
      <path d="M10 20.5a2.2 2.2 0 0 0 4 0M3.5 3.5l17 17" />
    </>
  ),
  sun: (
    <>
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" />
    </>
  ),
  moon: <path d="M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10z" strokeLinejoin="round" />,
  logout: <path d="M14 4.5H6.5v15H14M10.5 12h10M17 8.5l3.5 3.5-3.5 3.5" strokeLinejoin="round" />,
  back: <path d="M14.5 6 8.5 12l6 6" strokeLinejoin="round" />,
  next: <path d="m9.5 6 6 6-6 6" strokeLinejoin="round" />,
  down: <path d="m6 9.5 6 6 6-6" strokeLinejoin="round" />,
  up: <path d="m6 14.5 6-6 6 6" strokeLinejoin="round" />,
  copy: (
    <>
      <rect x="8.5" y="8.5" width="11" height="11" rx="1.5" />
      <path d="M15.5 8.5v-3a1 1 0 0 0-1-1h-9a1 1 0 0 0-1 1v9a1 1 0 0 0 1 1h3" />
    </>
  ),
  check: <path d="m5 12.5 4.5 4.5L19 7.5" strokeLinejoin="round" />,
  x: <path d="M6 6l12 12M18 6 6 18" />,
  plus: <path d="M12 5v14M5 12h14" />,
  download: <path d="M12 4v11M7.5 10.5 12 15l4.5-4.5M5 19.5h14" strokeLinejoin="round" />,
  external: <path d="M13.5 4.5h6v6M19.5 4.5 11 13M18 14v5.5H4.5V6H10" strokeLinejoin="round" />,
  key: (
    <>
      <circle cx="8" cy="15.5" r="3.8" />
      <path d="m10.8 12.8 8.7-8.6M16.5 7.2l2.3 2.3M14.4 9.3l1.8 1.8" />
    </>
  ),
  // navigation
  overview: (
    <>
      <rect x="3.5" y="3.5" width="7" height="9" rx="1" />
      <rect x="13.5" y="3.5" width="7" height="5" rx="1" />
      <rect x="13.5" y="11.5" width="7" height="9" rx="1" />
      <rect x="3.5" y="15.5" width="7" height="5" rx="1" />
    </>
  ),
  forecast: <path d="M3.5 18.5 9 12.5l4 3.5 7.5-9M15.5 7h5v5" strokeLinejoin="round" />,
  alerts: (
    <>
      <path d="M5 21V4.5M5 5h12l-2.5 4L17 13H5" strokeLinejoin="round" />
    </>
  ),
  gauge: (
    <>
      <path d="M8 3.5v17M8 4.5h5M8 8h3M8 11.5h5M8 15h3M8 18.5h5" />
      <path d="M3 16.5c2-1.3 3.8-1.3 5.6 0s3.6 1.3 5.4 0 3.8-1.3 6 0" />
    </>
  ),
  camera: (
    <>
      <path d="M3.5 7.5h4l1.6-2.5h5.8l1.6 2.5h4v11h-17z" strokeLinejoin="round" />
      <circle cx="12" cy="13" r="3.5" />
    </>
  ),
  layers: <path d="m12 4 8.5 4.5L12 13 3.5 8.5zM3.5 12.5 12 17l8.5-4.5M3.5 16.5 12 21l8.5-4.5" strokeLinejoin="round" />,
  team: (
    <>
      <circle cx="9" cy="8.5" r="3" />
      <path d="M3.5 19.5a5.5 5.5 0 0 1 11 0M15.5 5.8a3 3 0 0 1 0 5.4M17.5 14.2a5.5 5.5 0 0 1 3 5.3" />
    </>
  ),
  backtest: (
    <>
      <path d="M4 20.5h16.5M6.5 17V11M11 17V6M15.5 17v-4M20 17V8.5" />
    </>
  ),
  replay: (
    <>
      <path d="M4 12a8 8 0 1 0 2.4-5.7L4 8.5" strokeLinejoin="round" />
      <path d="M4 4v4.5h4.5M10.5 9l4 3-4 3z" strokeLinejoin="round" />
    </>
  ),
  health: <path d="M3 12h4l2-5 4 10 2.5-5H21" strokeLinejoin="round" />,
  settings: (
    <>
      <path d="M4 7h9M17 7h3M4 17h3M11 17h9" />
      <circle cx="15" cy="7" r="2" />
      <circle cx="9" cy="17" r="2" />
    </>
  ),
  map: <path d="m3.5 6.5 5.5-2 6 2 5.5-2v13l-5.5 2-6-2-5.5 2zM9 4.5v13M15 6.5v13" strokeLinejoin="round" />,
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 16, title, ...rest }: { name: IconName; size?: number; title?: string } & SVGProps<SVGSVGElement>) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      aria-hidden={title ? undefined : true}
      role={title ? 'img' : undefined}
      focusable="false"
      {...rest}
    >
      {title ? <title>{title}</title> : null}
      {PATHS[name]}
    </svg>
  );
}
