import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import type { IconName } from '../../components/Icon';
import { EmptyState, Panel } from '../../components/states';
import { useReasonText } from '../../components/Value';
import { api } from '../../lib/api';
import type { HealthSnapshot } from '../../lib/types';
import { PageHeader } from './Shell';

type Which = 'forecast' | 'cameras' | 'overlay' | 'resources' | 'backtest' | 'replay';

// Pages from later phases (§15). Each says what it will show and which phase builds it,
// and never fills the space with sample content (§0 rule 1).
const PAGES: Record<Which, { phase: number; icon: IconName; reason?: string }> = {
  forecast: { phase: 2, icon: 'forecast', reason: 'MODEL' },
  cameras: { phase: 4, icon: 'camera', reason: 'NO_CAMERAS' },
  overlay: { phase: 4, icon: 'layers' },
  resources: { phase: 3, icon: 'team' },
  backtest: { phase: 2, icon: 'backtest' },
  replay: { phase: 2, icon: 'replay' },
};

export function NotBuiltPage({ which }: { which: Which }) {
  const { t } = useTranslation();
  const reasonText = useReasonText();
  const page = PAGES[which];
  // The model's state comes from System Health, so the reason shown is the real one.
  const health = useQuery({
    queryKey: ['health'],
    queryFn: () => api<HealthSnapshot>('/health'),
    enabled: page.reason === 'MODEL',
  });
  const reason =
    page.reason === 'MODEL'
      ? health.data
        ? reasonText(health.data.model.reason)
        : null
      : page.reason
        ? reasonText(page.reason)
        : null;

  return (
    <>
      <PageHeader title={t(`nav.${which}`)} />
      <Panel>
        <EmptyState
          size="page"
          icon={page.icon}
          title={t(`notBuilt.${which}.title`)}
          action={
            <Link to="/console/health" className="ff-btn">
              {t('notBuilt.seeHealth')}
            </Link>
          }
        >
          <p>{t(`notBuilt.${which}.body`)}</p>
          {reason ? <p className="mt-2">{t('notBuilt.now', { reason })}</p> : null}
          <p className="mt-2">{t('notBuilt.phase', { n: page.phase })}</p>
        </EmptyState>
      </Panel>
    </>
  );
}
