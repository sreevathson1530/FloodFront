import type { GeoJSONSource, Map as MlMap, MapMouseEvent, StyleSpecification } from 'maplibre-gl';
import * as maplibregl from 'maplibre-gl';
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';
import 'maplibre-gl/dist/maplibre-gl.css';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useTheme } from '../lib/prefs';
import { rainCategory, rainColors } from '../lib/rain';
import type { HotspotsResponse, HotspotView } from '../lib/types';
import { Freshness } from './chips';
import { Value } from './Value';

// Load the worker as a bundled file from this site. MapLibre's default wraps it in a blob: URL,
// which the Content-Security-Policy (default-src 'self') would block.
maplibregl.setWorkerUrl(workerUrl);

const SOURCE = 'hotspots';

function css(name: string, fallback: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
}

/** No basemap configured: a plain background, fully offline. */
function plainStyle(): StyleSpecification {
  return {
    version: 8,
    sources: {},
    layers: [{ id: 'background', type: 'background', paint: { 'background-color': css('--ff-raised', '#2b2727') } }],
  };
}

function features(hotspots: HotspotView[]) {
  const colors = rainColors();
  const surface = css('--ff-surface', '#221f1f');
  const muted = css('--ff-muted', '#a0979a');
  return {
    type: 'FeatureCollection' as const,
    features: hotspots.map((h) => {
      const cat = rainCategory(h.rain.mm_24h.value);
      // no rain: hollow ring; missing: dashed look is not possible in a circle layer, so a muted dot
      const fill = cat === null ? muted : cat === 0 ? surface : colors[cat - 1];
      const ring = cat === 0 ? muted : surface;
      return {
        type: 'Feature' as const,
        id: h.hotspot_id,
        geometry: { type: 'Point' as const, coordinates: [h.lon, h.lat] },
        properties: { id: h.hotspot_id, fill, ring },
      };
    }),
  };
}

interface Hover {
  id: string;
  x: number;
  y: number;
}

export default function HotspotMap({ data, height = 340 }: { data: HotspotsResponse; height?: number }) {
  const { t } = useTranslation();
  const [theme] = useTheme();
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<MlMap | null>(null);
  const [hover, setHover] = useState<Hover | null>(null);
  const [ready, setReady] = useState(0);
  const styleUrl = theme === 'light' ? data.map.style_url : data.map.style_url_dark ?? data.map.style_url;
  const byId = useMemo(() => new Map(data.hotspots.map((h) => [h.hotspot_id, h])), [data.hotspots]);
  const latest = useRef(data.hotspots);
  latest.current = data.hotspots;

  // (Re)create the map when the basemap or the theme changes.
  useEffect(() => {
    if (!box.current) return;
    const m = new maplibregl.Map({
      container: box.current,
      style: styleUrl ?? plainStyle(),
      center: data.map.center,
      zoom: data.map.zoom,
      attributionControl: {
        compact: true,
        customAttribution: styleUrl
          ? t('map.attributionRain')
          : t('map.attributionPlain'),
      },
      dragRotate: false,
      pitchWithRotate: false,
    });
    m.touchZoomRotate.disableRotation();
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right');
    map.current = m;
    let fitted = false;

    m.on('load', () => {
      m.addSource(SOURCE, { type: 'geojson', data: features(latest.current) });
      // a larger invisible circle: the hover target is bigger than the mark
      m.addLayer({ id: 'hotspot-hit', type: 'circle', source: SOURCE, paint: { 'circle-radius': 14, 'circle-opacity': 0 } });
      m.addLayer({
        id: 'hotspot-dot',
        type: 'circle',
        source: SOURCE,
        paint: {
          'circle-radius': ['case', ['boolean', ['feature-state', 'hover'], false], 9, 7],
          'circle-color': ['get', 'fill'],
          'circle-stroke-color': ['get', 'ring'],
          'circle-stroke-width': 2,
        },
      });
      if (!fitted && latest.current.length > 1) {
        const lons = latest.current.map((h) => h.lon);
        const lats = latest.current.map((h) => h.lat);
        m.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]], { padding: { top: 36, left: 36, right: 56, bottom: 48 }, duration: 0 });
        fitted = true;
      }
      setReady((n) => n + 1);
    });

    let hovered: string | null = null;
    const setHovered = (id: string | null) => {
      if (hovered === id) return;
      if (hovered) m.setFeatureState({ source: SOURCE, id: hovered }, { hover: false });
      hovered = id;
      if (id) m.setFeatureState({ source: SOURCE, id }, { hover: true });
    };
    const onMove = (e: MapMouseEvent & { features?: { properties: Record<string, unknown> }[] }) => {
      const id = (e.features?.[0]?.properties.id as string | undefined) ?? null;
      setHovered(id);
      m.getCanvas().style.cursor = id ? 'pointer' : '';
      setHover(id ? { id, x: e.point.x, y: e.point.y } : null);
    };
    const onLeave = () => {
      setHovered(null);
      m.getCanvas().style.cursor = '';
      setHover(null);
    };
    m.on('mousemove', 'hotspot-hit', onMove);
    m.on('mouseleave', 'hotspot-hit', onLeave);

    const resize = new ResizeObserver(() => m.resize());
    resize.observe(box.current);
    return () => {
      resize.disconnect();
      m.remove();
      map.current = null;
    };
    // data.map center/zoom are config and don't change while the page is open
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [styleUrl, theme]);

  // New rain estimates: recolour the dots in place.
  useEffect(() => {
    const src = map.current?.getSource(SOURCE) as GeoJSONSource | undefined;
    src?.setData(features(data.hotspots));
  }, [data.hotspots, ready]);

  const h = hover ? byId.get(hover.id) : undefined;
  return (
    <div className="relative" style={{ height }}>
      {/* inline position: maplibre-gl.css sets .maplibregl-map { position: relative }, which beats a class */}
      <div ref={box} style={{ position: 'absolute', inset: 0 }} className="overflow-hidden rounded-[3px]" aria-hidden="true" />
      {!styleUrl ? (
        <div className="pointer-events-none absolute left-2 top-2 rounded-[3px] bg-surface/90 px-2 py-1 font-dense text-[12px] text-muted">
          {t('map.noBasemap')}
        </div>
      ) : null}
      {h && hover ? <Tip h={h} x={hover.x} y={hover.y} /> : null}
    </div>
  );
}

function Tip({ h, x, y }: { h: HotspotView; x: number; y: number }) {
  const { t } = useTranslation();
  const left = x > 220 ? x - 236 : x + 16;
  return (
    <div
      role="tooltip"
      className="pointer-events-none absolute z-10 w-[220px] rounded-[3px] border border-line-strong bg-surface p-2.5 shadow-lg"
      style={{ left, top: Math.max(4, y - 30) }}
    >
      <div className="font-semibold text-strong">{h.name}</div>
      <div className="mb-2 font-dense text-[12px] text-muted">
        {[h.zone, t('map.areaCentre')].filter(Boolean).join(', ')}
      </div>
      <dl className="grid grid-cols-[auto_1fr] items-baseline gap-x-3 gap-y-1 font-dense text-[13px]">
        <dt className="text-muted">{t('rain.last60')}</dt>
        <dd><Value env={h.rain.mm_60} kind="rain_60" size="sm" stack={false} /></dd>
        <dt className="text-muted">{t('rain.last24h')}</dt>
        <dd><Value env={h.rain.mm_24h} kind="rain_60" size="sm" stack={false} /></dd>
        <dt className="text-muted">{t('rain.last7d')}</dt>
        <dd><Value env={h.rain.mm_7d} kind="rain_60" size="sm" stack={false} /></dd>
      </dl>
      <div className="mt-2">
        <Freshness origin={h.rain.mm_60.origin} at={h.rain.fetched_at} expectedIntervalS={h.rain.mm_60.expected_interval_s} />
      </div>
    </div>
  );
}
