import type { UseQueryResult } from '@tanstack/react-query';
import { Component, type ErrorInfo, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { errorText } from '../lib/api';
import { Icon, type IconName } from './Icon';

/** Every empty state says what is missing and how to fix it (§5.3). */
export function EmptyState({
  icon = 'dashed',
  title,
  children,
  action,
  size = 'panel',
}: {
  icon?: IconName;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  size?: 'panel' | 'page' | 'wall';
}) {
  const big = size === 'wall';
  return (
    <div className={`flex ${size === 'page' ? 'py-10' : 'py-4'} items-start gap-3 ${big ? 'gap-5' : ''}`} role="status">
      <span className={`mt-0.5 shrink-0 text-muted`}>
        <Icon name={icon} size={big ? 40 : size === 'page' ? 24 : 18} />
      </span>
      <div className="min-w-0">
        <p className={`font-semibold text-strong ${big ? 'text-[32px]' : size === 'page' ? 'text-[17px]' : 'text-[14px]'}`}>{title}</p>
        {children ? (
          <div className={`mt-1 max-w-[62ch] text-muted ${big ? 'text-[24px] leading-snug' : 'text-[13px]'}`}>{children}</div>
        ) : null}
        {action ? <div className="mt-3 flex flex-wrap gap-2">{action}</div> : null}
      </div>
    </div>
  );
}

interface BoundaryState {
  error: Error | null;
}

/** N1: one failing panel never blanks the screen. */
export class ErrorBoundary extends Component<{ children: ReactNode; label?: string }, BoundaryState> {
  state: BoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): BoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('FloodFront panel failed', error, info.componentStack);
  }

  render() {
    if (this.state.error) {
      return <PanelCrash message={this.state.error.message} onRetry={() => this.setState({ error: null })} />;
    }
    return this.props.children;
  }
}

function PanelCrash({ message, onRetry }: { message: string; onRetry: () => void }) {
  const { t } = useTranslation();
  return (
    <div className="flex items-start gap-2 py-2 text-[13px]" role="alert">
      <span className="text-down">
        <Icon name="warn" size={16} />
      </span>
      <div>
        <p className="text-strong">{t('common.panelFailed')}</p>
        <p className="text-muted">{message}</p>
        <button type="button" className="ff-btn mt-2" onClick={onRetry}>
          {t('common.retry')}
        </button>
      </div>
    </div>
  );
}

export function Panel({
  title,
  actions,
  children,
  className = '',
  bodyClassName = 'p-3',
}: {
  title?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
}) {
  return (
    <section className={`flex min-w-0 flex-col rounded-[4px] border border-line bg-surface ${className}`}>
      {title || actions ? (
        <header className="flex min-h-[38px] flex-wrap items-center justify-between gap-x-3 gap-y-1.5 border-b border-line px-3 py-1.5">
          {title ? <h2 className="font-dense text-[14px] font-semibold text-strong">{title}</h2> : <span />}
          {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
        </header>
      ) : null}
      <div className={`min-w-0 ${bodyClassName}`}>
        <ErrorBoundary>{children}</ErrorBoundary>
      </div>
    </section>
  );
}

/** Loading, failure and data for one query. Data already shown stays on screen when a refresh fails. */
export function QueryView<T>({
  query,
  children,
  loading,
}: {
  query: UseQueryResult<T, unknown>;
  children: (data: T) => ReactNode;
  loading?: ReactNode;
}) {
  const { t } = useTranslation();
  if (query.data !== undefined) {
    return (
      <>
        {query.isError ? (
          <p className="mb-2 flex items-center gap-1.5 font-dense text-[12px] text-down" role="status">
            <Icon name="warn" size={13} />
            {t('common.couldNotRefresh', { message: errorText(query.error) })}
          </p>
        ) : null}
        {children(query.data)}
      </>
    );
  }
  if (query.isError) {
    return (
      <div className="flex items-start gap-2 py-2 text-[13px]" role="alert">
        <span className="text-down">
          <Icon name="warn" size={16} />
        </span>
        <div>
          <p className="text-strong">{errorText(query.error)}</p>
          <button type="button" className="ff-btn mt-2" onClick={() => void query.refetch()}>
            {t('common.retry')}
          </button>
        </div>
      </div>
    );
  }
  return <>{loading ?? <p className="py-2 font-dense text-[13px] text-muted">{t('common.loading')}</p>}</>;
}
