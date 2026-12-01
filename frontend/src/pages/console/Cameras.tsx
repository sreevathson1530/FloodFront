import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Age, OriginBadge } from '../../components/chips';
import { Icon } from '../../components/Icon';
import { EmptyState, Panel, QueryView } from '../../components/states';
import { api, errorText, type ApiError } from '../../lib/api';
import { formatDateTime, formatNumber } from '../../lib/format';
import { useCameraChecks, type CameraCheck, type CameraCheckResult } from '../../lib/model';
import type { HotspotsResponse } from '../../lib/types';
import { PageHeader } from './Shell';

const MAX_SIDE = 1280; // the model service takes up to 4 megapixels and 2 MB

/** Draw an image or video frame to a JPEG no wider or taller than MAX_SIDE; returns base64 without the prefix. */
function toJpeg(source: CanvasImageSource, width: number, height: number): string {
  const scale = Math.min(1, MAX_SIDE / Math.max(width, height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  canvas.getContext('2d')?.drawImage(source, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL('image/jpeg', 0.85).split(',')[1] ?? '';
}

async function fileToJpeg(file: File): Promise<string> {
  const bitmap = await createImageBitmap(file);
  try {
    return toJpeg(bitmap, bitmap.width, bitmap.height);
  } finally {
    bitmap.close();
  }
}

interface Shot {
  image: string;
  source: 'camera' | 'upload';
  capturedAt: string | null;
}

export function CamerasPage() {
  const { t } = useTranslation();
  return (
    <>
      <PageHeader title={t('nav.cameras')}>{t('camera.intro')}</PageHeader>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        <CheckPanel />
        <RecentChecks />
      </div>
    </>
  );
}

function CheckPanel() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const hotspots = useQuery({ queryKey: ['hotspots'], queryFn: () => api<HotspotsResponse>('/hotspots') });
  const [hotspotId, setHotspotId] = useState('');
  const [roadPercent, setRoadPercent] = useState(60);
  const [shot, setShot] = useState<Shot | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [cameraOn, setCameraOn] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);

  const check = useMutation<CameraCheckResult, ApiError, Shot>({
    mutationFn: (s) =>
      api('/camera-checks', {
        method: 'POST',
        body: { image_base64: s.image, source: s.source, captured_at: s.capturedAt, hotspot_id: hotspotId || null, road_percent: roadPercent },
      }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['camera-checks'] }),
  });

  const stopCamera = () => {
    stream.current?.getTracks().forEach((tr) => tr.stop());
    stream.current = null;
    setCameraOn(false);
  };
  useEffect(() => stopCamera, []);

  const startCamera = async () => {
    setCameraError(null);
    try {
      const s = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' }, audio: false });
      stream.current = s;
      setCameraOn(true);
      requestAnimationFrame(() => {
        if (video.current) {
          video.current.srcObject = s;
          void video.current.play();
        }
      });
    } catch (err) {
      setCameraError(t('camera.cameraBlocked', { message: errorText(err) }));
    }
  };

  const take = () => {
    const v = video.current;
    if (!v || !v.videoWidth) return;
    const image = toJpeg(v, v.videoWidth, v.videoHeight);
    const s: Shot = { image, source: 'camera', capturedAt: new Date().toISOString() };
    stopCamera();
    setShot(s);
    setPreview(`data:image/jpeg;base64,${image}`);
    check.reset();
  };

  const upload = async (file: File | undefined) => {
    if (!file) return;
    stopCamera();
    try {
      const image = await fileToJpeg(file);
      setShot({ image, source: 'upload', capturedAt: null });
      setPreview(`data:image/jpeg;base64,${image}`);
      check.reset();
    } catch {
      setCameraError(t('camera.unreadable'));
    }
  };

  const result = check.data;
  return (
    <Panel title={t('camera.checkTitle')}>
      <div className="flex flex-col gap-3 text-[13px]">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="flex flex-col gap-1">
            <span className="font-dense text-[12px] text-muted">{t('camera.where')}</span>
            <select className="ff-input" value={hotspotId} onChange={(e) => setHotspotId(e.target.value)}>
              <option value="">{t('camera.noHotspot')}</option>
              {(hotspots.data?.hotspots ?? []).map((h) => (
                <option key={h.hotspot_id} value={h.hotspot_id}>
                  {h.name} ({h.hotspot_id})
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className="font-dense text-[12px] text-muted">{t('camera.roadArea', { pct: roadPercent })}</span>
            <input type="range" min={10} max={100} step={5} value={roadPercent} onChange={(e) => setRoadPercent(Number(e.target.value))} />
          </label>
        </div>

        <div className="flex flex-wrap gap-2">
          {cameraOn ? (
            <>
              <button type="button" className="ff-btn ff-btn-primary" onClick={take}>
                <Icon name="camera" size={14} />
                {t('camera.take')}
              </button>
              <button type="button" className="ff-btn" onClick={stopCamera}>
                {t('common.cancel')}
              </button>
            </>
          ) : (
            <button type="button" className="ff-btn" onClick={() => void startCamera()}>
              <Icon name="camera" size={14} />
              {t('camera.useCamera')}
            </button>
          )}
          <label className="ff-btn cursor-pointer">
            <Icon name="up" size={14} />
            {t('camera.upload')}
            <input type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" onChange={(e) => void upload(e.target.files?.[0])} />
          </label>
        </div>
        {cameraError ? <p className="text-down" role="alert">{cameraError}</p> : null}

        {cameraOn ? <video ref={video} className="w-full rounded-[4px] border border-line bg-bg" playsInline muted /> : null}

        {preview && !cameraOn ? (
          <div className="flex flex-col gap-2">
            <img
              src={result?.overlay_jpeg_base64 ? `data:image/jpeg;base64,${result.overlay_jpeg_base64}` : preview}
              alt={result ? t('camera.overlayAlt') : t('camera.photoAlt')}
              className="w-full rounded-[4px] border border-line"
            />
            <p className="font-dense text-[12px] text-muted">
              {shot?.source === 'camera' ? t('camera.takenNow', { at: formatDateTime(shot.capturedAt) }) : t('camera.uploadNote')}
            </p>
            {!result ? (
              <button type="button" className="ff-btn ff-btn-primary self-start" disabled={check.isPending || !shot} onClick={() => shot && check.mutate(shot)}>
                {check.isPending ? t('camera.checking') : t('camera.check')}
              </button>
            ) : null}
            {check.isError ? <p className="text-down" role="alert">{errorText(check.error)}</p> : null}
          </div>
        ) : null}

        {result ? <ResultCard check={result.check} /> : null}
        <p className="font-dense text-[12px] text-muted">{t('camera.privacy')}</p>
      </div>
    </Panel>
  );
}

function ResultCard({ check }: { check: CameraCheck }) {
  const { t } = useTranslation();
  const p = check.people;
  return (
    <div className="rounded-[4px] border border-line bg-raised p-3">
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <div>
          <dt className="font-dense text-[12px] text-muted">{t('camera.water')}</dt>
          <dd className="ff-num text-[26px] font-semibold leading-none text-water">{formatNumber(check.water_fraction * 100, 1)}%</dd>
          <dd className="font-dense text-[11px] text-muted">{t('camera.ofRoad', { pct: check.road_percent })}</dd>
        </div>
        <div>
          <dt className="font-dense text-[12px] text-muted">{t('camera.people')}</dt>
          <dd className="ff-num text-[26px] font-semibold leading-none text-strong">{p.count ?? '—'}</dd>
          <dd className="font-dense text-[11px] text-muted">
            {p.count === null ? t(`camera.peopleStatus.${p.status}`, { defaultValue: p.status }) : t('camera.peopleRange', { low: p.count_low, high: p.count_high })}
          </dd>
        </div>
        <div>
          <dt className="font-dense text-[12px] text-muted">{t('camera.inRoad')}</dt>
          <dd className="ff-num text-[26px] font-semibold leading-none text-strong">{p.in_road_area ?? '—'}</dd>
        </div>
      </dl>
      <p className="mt-3 font-dense text-[12px] text-fg">{t(`camera.status.${check.status}`, { defaultValue: check.status })}</p>
      <p className="mt-1 font-dense text-[11px] text-muted">
        {t('camera.models', { water: check.model_version, people: p.model ?? '—' })}
      </p>
    </div>
  );
}

function RecentChecks() {
  const { t } = useTranslation();
  const checks = useCameraChecks();
  return (
    <Panel title={t('camera.recent')} bodyClassName="p-0">
      <QueryView query={checks}>
        {(data) =>
          data.checks.length === 0 ? (
            <div className="px-3">
              <EmptyState icon="camera" title={t('camera.noneYet')}>
                {t('camera.noneYetBody')}
              </EmptyState>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="ff-table text-[13px]">
                <thead>
                  <tr>
                    <th scope="col">{t('camera.col.when')}</th>
                    <th scope="col">{t('camera.col.where')}</th>
                    <th scope="col">{t('camera.col.water')}</th>
                    <th scope="col">{t('camera.col.people')}</th>
                    <th scope="col">{t('camera.col.source')}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.checks.map((c) => (
                    <tr key={c.id}>
                      <td className="whitespace-nowrap">
                        <Age at={c.received_at} showStale={false} />
                        <div className="ff-num text-[11px] text-muted">{formatDateTime(c.received_at)}</div>
                      </td>
                      <td>{c.hotspot_name ?? <span className="text-muted">{t('camera.noHotspot')}</span>}</td>
                      <td className="ff-num text-water">{formatNumber(c.water_fraction * 100, 1)}%</td>
                      <td className="ff-num">
                        {c.people.count ?? '—'}
                        {c.people.in_road_area !== null ? <span className="text-muted"> ({t('camera.inRoadShort', { n: c.people.in_road_area })})</span> : null}
                      </td>
                      <td>
                        <span className="flex items-center gap-1.5">
                          <OriginBadge origin={c.origin} />
                          <span className="font-dense text-[12px] text-muted">{t(`camera.source.${c.source}`)}</span>
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }
      </QueryView>
    </Panel>
  );
}
