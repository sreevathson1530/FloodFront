import { useTranslation } from 'react-i18next';
import { formatNumber, formatShortTime } from '../lib/format';
import { at, type HistoryNode, type HistorySpot } from '../lib/situation';
import { Icon } from './Icon';

const W = 760;
const H = 520;
const PAD = 40;

/** A schematic of the hotspots (no basemap, works offline): water at each sensor, sized by depth. */
export function CityMap({ spots, nodes, time, showLive }: { spots: HistorySpot[]; nodes: HistoryNode[]; time: number | null; showLive: boolean }) {
  const { t } = useTranslation();
  const pts = [...spots.map((s) => [s.lat, s.lon]), ...nodes.filter((n) => n.lat !== null).map((n) => [n.lat!, n.lon!])];
  if (pts.length === 0) return null;
  const lats = pts.map((p) => p[0]);
  const lons = pts.map((p) => p[1]);
  const [minLat, maxLat, minLon, maxLon] = [Math.min(...lats), Math.max(...lats), Math.min(...lons), Math.max(...lons)];
  const kx = Math.cos(((minLat + maxLat) / 2) * (Math.PI / 180));
  const spanX = Math.max(1e-6, (maxLon - minLon) * kx);
  const spanY = Math.max(1e-6, maxLat - minLat);
  const scale = Math.min((W - 2 * PAD) / spanX, (H - 2 * PAD) / spanY);
  const ox = (W - spanX * scale) / 2;
  const oy = (H - spanY * scale) / 2;
  const xy = (lat: number, lon: number) => [ox + (lon - minLon) * kx * scale, oy + (maxLat - lat) * scale] as const;
  const kmPx = scale / 111; // pixels per km (1 degree of latitude is about 111 km)

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full rounded-[4px] border border-line bg-raised" role="img" aria-label={t('overlay.mapLabel')}>
      {/* 2 km scale bar */}
      <g transform={`translate(${W - PAD - 2 * kmPx}, ${H - 18})`}>
        <line x1={0} x2={2 * kmPx} y1={0} y2={0} stroke="var(--ff-muted)" strokeWidth={2} />
        <text x={kmPx} y={-6} textAnchor="middle" fontSize={11} fill="var(--ff-muted)">2 km</text>
      </g>
      {spots.map((s) => {
        const [x, y] = xy(s.lat, s.lon);
        const wet = showLive && s.camera && s.camera.water_fraction >= 0.02;
        const flagged = showLive && s.priority === 'water_evidence';
        return (
          <g key={s.hotspot_id}>
            <title>{s.name}</title>
            {flagged ? <circle cx={x} cy={y} r={9} fill="none" stroke="var(--ff-strong)" strokeWidth={1.5} /> : null}
            <circle cx={x} cy={y} r={3.5} fill={wet ? 'var(--ff-water)' : 'var(--ff-muted)'} />
            <text x={x + 7} y={y + 4} fontSize={10} fill="var(--ff-muted)">{s.name}</text>
          </g>
        );
      })}
      {nodes.map((n) => {
        if (n.lat === null || n.lon === null || time === null) return null;
        const p = at(n, time);
        const depth = p?.depth_cm ?? null;
        const [x, y] = xy(n.lat, n.lon);
        // Area shown as wet: grows with depth (a picture of where to look, not a surveyed extent).
        const r = depth && depth > 0.5 ? 10 + depth * 0.9 : 0;
        return (
          <g key={n.node_id}>
            <title>{`${n.name}: ${depth === null ? '—' : `${formatNumber(depth, 1)} cm`}${p ? ` (${formatShortTime(p.t * 1000)})` : ''}`}</title>
            {r ? <circle cx={x} cy={y} r={r} fill="var(--ff-water-fill)" stroke="var(--ff-water)" strokeWidth={1.5} /> : null}
            <rect x={x - 4} y={y - 4} width={8} height={8} fill="var(--ff-strong)" />
            {depth !== null ? (
              <text x={x} y={y - Math.max(r, 8) - 5} textAnchor="middle" fontSize={13} fontWeight={600} fill="var(--ff-strong)">
                {formatNumber(depth, 0)} cm
              </text>
            ) : null}
          </g>
        );
      })}
    </svg>
  );
}

export function Scrubber({ times, index, playing, following, onSet, onPlay, onPause, onLive }: {
  times: number[];
  index: number;
  playing: boolean;
  following: boolean;
  onSet: (i: number) => void;
  onPlay: () => void;
  onPause: () => void;
  onLive: () => void;
}) {
  const { t } = useTranslation();
  if (times.length === 0) return null;
  return (
    <div className="flex flex-wrap items-center gap-3">
      <button type="button" className="ff-btn" onClick={playing ? onPause : onPlay}>
        <Icon name="replay" size={14} />
        {playing ? t('replayPage.pause') : t('replayPage.play')}
      </button>
      <input
        type="range"
        min={0}
        max={times.length - 1}
        value={index}
        onChange={(e) => onSet(Number(e.target.value))}
        className="min-w-[200px] flex-1 accent-[var(--ff-water)]"
        aria-label={t('replayPage.time')}
      />
      <span className="ff-num w-[110px] text-[13px] text-strong">{formatShortTime(times[index] * 1000)}</span>
      <button type="button" className="ff-btn" disabled={following} onClick={onLive}>
        {t('replayPage.now')}
      </button>
    </div>
  );
}
