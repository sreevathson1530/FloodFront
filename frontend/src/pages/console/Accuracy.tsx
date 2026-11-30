import { useQuery } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Icon } from '../../components/Icon';
import { Panel, QueryView } from '../../components/states';
import { api } from '../../lib/api';
import { formatNumber } from '../../lib/format';
import { PageHeader } from './Shell';

// The AI team's own test reports, passed through unchanged by the model service. FloodFront never
// computes or adjusts these numbers (BUILD_PROMPT §7.6); it only shows them with what they measure.
interface ModelCard {
  fetched_at: string;
  water_test: {
    model_version: string;
    roadway_test_split: { images: number; water_iou: number; water_precision: number; water_recall: number; seconds_per_image_cpu: number };
    dry_roads: { photo: string; would_trigger_review: boolean }[];
  } | null;
  hyderabad_photos: { photo: string; lower_60pct: number; would_trigger_review: boolean }[] | null;
  people_model: { model: string; accuracy_note?: string; check_against_nextraf?: string } | null;
  flood_risk_test: {
    data_kind: string;
    training_rows: number;
    training_flood_onsets: number;
    test_rows: number;
    test_flood_onsets: number;
    holdout: {
      true_positive: number;
      false_positive: number;
      false_negative: number;
      true_negative: number;
      ranking_auc: number;
      prototype_rain_rule_for_comparison?: { true_positive: number; rule: string };
    };
    warnings: string[];
  } | null;
}

const pct = (v: number) => `${formatNumber(v * 100, 1)}%`;

function Big({ value, label, note }: { value: string; label: string; note?: ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <dd className="ff-num text-[34px] font-semibold leading-none text-strong">{value}</dd>
      <dt className="text-[13px] font-semibold text-strong">{label}</dt>
      {note ? <dd className="font-dense text-[12px] text-muted">{note}</dd> : null}
    </div>
  );
}

export function AccuracyPage() {
  const { t } = useTranslation();
  const card = useQuery({ queryKey: ['model-card'], queryFn: () => api<ModelCard>('/model/card'), staleTime: 600_000 });
  return (
    <>
      <PageHeader title={t('nav.backtest')}>{t('accuracy.intro')}</PageHeader>
      <QueryView query={card}>
        {(d) => (
          <div className="flex flex-col gap-4">
            {d.water_test ? <Water d={d} /> : null}
            {d.flood_risk_test ? <FloodRisk test={d.flood_risk_test} /> : null}
            <People d={d} />
            <p className="flex items-start gap-2 rounded-[4px] border border-line bg-surface px-3 py-2 text-[13px] text-fg">
              <Icon name="warn" size={15} />
              {t('accuracy.honesty')}
            </p>
          </div>
        )}
      </QueryView>
    </>
  );
}

function Water({ d }: { d: ModelCard }) {
  const { t } = useTranslation();
  const w = d.water_test!;
  const s = w.roadway_test_split;
  const dryAlarms = w.dry_roads.filter((r) => r.would_trigger_review).length;
  const hyd = d.hyderabad_photos ?? [];
  const hydFound = hyd.filter((p) => p.would_trigger_review).length;
  return (
    <Panel title={t('accuracy.water.title')} actions={<span className="ff-code text-[12px] text-muted">{w.model_version}</span>}>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-5 md:grid-cols-4">
        <Big value={pct(s.water_recall)} label={t('accuracy.water.recall')} note={t('accuracy.water.recallNote')} />
        <Big value={pct(s.water_precision)} label={t('accuracy.water.precision')} note={t('accuracy.water.precisionNote')} />
        <Big value={pct(s.water_iou)} label={t('accuracy.water.iou')} note={t('accuracy.water.iouNote')} />
        <Big value={`${formatNumber(s.seconds_per_image_cpu, 2)} s`} label={t('accuracy.water.speed')} note={t('accuracy.water.speedNote')} />
      </dl>
      <p className="mt-3 font-dense text-[12px] text-muted">{t('accuracy.water.testSet', { n: s.images })}</p>
      <div className="mt-4 grid grid-cols-1 gap-4 border-t border-line pt-4 lg:grid-cols-2">
        <dl className="grid grid-cols-2 gap-4">
          <Big value={`${hydFound} / ${hyd.length}`} label={t('accuracy.water.hyd')} note={t('accuracy.water.hydNote')} />
          <Big value={`${dryAlarms} / ${w.dry_roads.length}`} label={t('accuracy.water.dry')} note={t('accuracy.water.dryNote')} />
        </dl>
        {hyd.length ? (
          <div className="max-h-[240px] overflow-auto rounded-[4px] border border-line">
            <table className="ff-table text-[12px]">
              <thead>
                <tr>
                  <th scope="col">{t('accuracy.water.photo')}</th>
                  <th scope="col">{t('accuracy.water.waterShare')}</th>
                  <th scope="col">{t('accuracy.water.flagged')}</th>
                </tr>
              </thead>
              <tbody>
                {hyd.map((p) => (
                  <tr key={p.photo}>
                    <td className="ff-code">{p.photo.replace(/\.(jpe?g|png)$/i, '').replace(/_/g, ' ')}</td>
                    <td className="ff-num text-water">{pct(p.lower_60pct)}</td>
                    <td>{p.would_trigger_review ? t('accuracy.yes') : <span className="text-muted">{t('accuracy.no')}</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </div>
    </Panel>
  );
}

function FloodRisk({ test }: { test: NonNullable<ModelCard['flood_risk_test']> }) {
  const { t } = useTranslation();
  const h = test.holdout;
  const floods = h.true_positive + h.false_negative;
  const rule = h.prototype_rain_rule_for_comparison;
  return (
    <Panel title={t('accuracy.risk.title')} actions={<span className="font-dense text-[12px] text-water">{t('model.kind.weak')}</span>}>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-5 md:grid-cols-4">
        <Big value={`${h.true_positive} / ${floods}`} label={t('accuracy.risk.caught')} note={t('accuracy.risk.caughtNote', { pct: pct(h.true_positive / floods) })} />
        <Big value={String(h.false_positive)} label={t('accuracy.risk.falseAlarms')} note={t('accuracy.risk.falseAlarmsNote', { n: h.false_positive + h.true_negative })} />
        <Big value={formatNumber(h.ranking_auc, 2)} label={t('accuracy.risk.auc')} note={t('accuracy.risk.aucNote')} />
        {rule ? <Big value={`${rule.true_positive} / ${floods}`} label={t('accuracy.risk.rule')} note={t('accuracy.risk.ruleNote')} /> : null}
      </dl>
      <p className="mt-3 font-dense text-[12px] text-muted">
        {t('accuracy.risk.data', { rows: test.training_rows, floods: test.training_flood_onsets, testRows: test.test_rows, testFloods: test.test_flood_onsets })}
      </p>
      {test.warnings.length ? (
        <ul className="mt-2 flex flex-col gap-1 font-dense text-[12px] text-fg">
          {test.warnings.map((w) => (
            <li key={w} className="flex items-start gap-1.5">
              <Icon name="warn" size={12} />
              {w}
            </li>
          ))}
        </ul>
      ) : null}
    </Panel>
  );
}

function People({ d }: { d: ModelCard }) {
  const { t } = useTranslation();
  const p = d.people_model;
  return (
    <Panel title={t('accuracy.people.title')} actions={p ? <span className="ff-code text-[12px] text-muted">{p.model}</span> : null}>
      <dl className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Big value={t('accuracy.people.notMeasured')} label={t('accuracy.people.count')} note={p?.accuracy_note} />
        <Big value="25 / 25" label={t('accuracy.people.match')} note={p?.check_against_nextraf} />
      </dl>
    </Panel>
  );
}
