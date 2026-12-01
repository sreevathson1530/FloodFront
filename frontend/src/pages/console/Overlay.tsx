import { useTranslation } from 'react-i18next';
import { CityMap, Scrubber } from '../../components/CityMap';
import { OriginBadge } from '../../components/chips';
import { PriorityChip } from '../../components/ModelReview';
import { EmptyState, Panel, QueryView } from '../../components/states';
import { formatNumber } from '../../lib/format';
import { at, timeline, useHistory, useScrubber, type HistoryResponse } from '../../lib/situation';
import { PageHeader } from './Shell';

/** Where the water is: sensor depth at each site over the last 3 hours, camera water and the model's flags. */
export function OverlayPage() {
  const { t } = useTranslation();
  const history = useHistory(180);
  return (
    <>
      <PageHeader title={t('nav.overlay')}>{t('overlay.intro')}</PageHeader>
      <QueryView query={history}>{(d) => <Body data={d} />}</QueryView>
    </>
  );
}

function Body({ data }: { data: HistoryResponse }) {
  const { t } = useTranslation();
  const times = timeline(data);
  const s = useScrubber(times);
  if (times.length === 0) {
    return (
      <Panel>
        <EmptyState size="page" icon="layers" title={t('overlay.noReadings')}>{t('overlay.noReadingsBody')}</EmptyState>
      </Panel>
    );
  }
  const live = s.following;
  const rows = data.nodes
    .map((n) => ({ n, p: s.time === null ? null : at(n, s.time) }))
    .sort((a, b) => (b.p?.depth_cm ?? -1) - (a.p?.depth_cm ?? -1));
  const spot = new Map(data.hotspots.map((h) => [h.hotspot_id, h]));
  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,3fr)_minmax(300px,2fr)]">
      <Panel title={t('overlay.mapTitle')}>
        <div className="flex flex-col gap-3">
          <Scrubber times={times} index={s.index} playing={s.playing} following={s.following}
            onSet={s.set} onPlay={s.play} onPause={s.pause} onLive={s.live} />
          <CityMap spots={data.hotspots} nodes={data.nodes} time={s.time} showLive={live} />
          <ul className="flex flex-wrap gap-x-5 gap-y-1 font-dense text-[12px] text-muted">
            <li className="flex items-center gap-1.5"><span className="inline-block h-3 w-3 rounded-full border border-water bg-[var(--ff-water-fill)]" />{t('overlay.legendWater')}</li>
            <li className="flex items-center gap-1.5"><span className="inline-block h-2 w-2 bg-strong" />{t('overlay.legendSensor')}</li>
            <li className="flex items-center gap-1.5"><span className="inline-block h-3 w-3 rounded-full border border-strong" />{t('overlay.legendFlag')}</li>
            <li className="flex items-center gap-1.5"><span className="inline-block h-2 w-2 rounded-full bg-water" />{t('overlay.legendCamera')}</li>
          </ul>
          {!live ? <p className="font-dense text-[12px] text-replay">{t('overlay.pastNote')}</p> : null}
        </div>
      </Panel>
      <Panel title={t('overlay.sitesTitle')} bodyClassName="p-0">
        <table className="ff-table text-[13px]">
          <thead>
            <tr>
              <th scope="col">{t('overlay.site')}</th>
              <th scope="col">{t('overlay.depth')}</th>
              <th scope="col">{t('overlay.rise')}</th>
              <th scope="col">{t('overlay.camera')}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ n, p }) => {
              const h = n.hotspot_id ? spot.get(n.hotspot_id) : undefined;
              return (
                <tr key={n.node_id}>
                  <th scope="row" className="font-semibold text-strong">
                    {n.hotspot_name ?? n.name}
                    <div className="ff-code font-normal text-muted">{n.node_id}</div>
                    {live && h?.priority ? <div className="mt-1"><PriorityChip priority={h.priority} /></div> : null}
                  </th>
                  <td className="ff-num whitespace-nowrap text-strong">{p?.depth_cm == null ? '—' : `${formatNumber(p.depth_cm, 1)} cm`}</td>
                  <td className="ff-num whitespace-nowrap">{p?.rise_cm_per_min == null ? '—' : `${p.rise_cm_per_min > 0 ? '+' : ''}${formatNumber(p.rise_cm_per_min, 2)} cm/min`}</td>
                  <td>
                    {live && h?.camera ? (
                      <span className="flex flex-col gap-0.5">
                        <span className="ff-num text-water">{t('model.waterPct', { pct: formatNumber(h.camera.water_fraction * 100, 1) })}</span>
                        <OriginBadge origin={h.camera.origin} />
                      </span>
                    ) : (
                      <span className="text-muted">{live ? t('overlay.noPhoto') : '—'}</span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <p className="px-3 py-2 font-dense text-[12px] text-muted">{t('overlay.sources')}</p>
      </Panel>
    </div>
  );
}
