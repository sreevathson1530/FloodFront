import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { Brand, Disclaimer } from '../components/chrome';
import { homeFor, useLogin, useMe } from '../lib/auth';

// HYDRAA only: no public pages and no self sign-up (§0 rule 7).
export function LoginPage() {
  const { t } = useTranslation();
  const me = useMe();
  const login = useLogin();
  const navigate = useNavigate();
  const location = useLocation();
  const expired = (location.state as { expired?: boolean } | null)?.expired === true;
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');

  if (me.data) return <Navigate to={homeFor(me.data.user.role)} replace />;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    login.mutate(
      { username: username.trim(), password },
      { onSuccess: (r) => navigate(homeFor(r.user.role), { replace: true }) },
    );
  };

  return (
    <div className="flex min-h-full flex-col">
      <main className="grid flex-1 place-items-center px-6 py-10">
        <div className="w-full max-w-[400px]">
          <Brand />
          <form onSubmit={submit} className="mt-10 flex flex-col gap-4" noValidate>
            <h1 className="text-[22px]">{t('login.title')}</h1>
            {expired ? (
              <p role="status" className="font-dense text-[13px] text-fg">
                {t('login.expired')}
              </p>
            ) : null}
            <label className="flex flex-col gap-1.5">
              <span className="font-dense text-[13px] text-fg">{t('login.username')}</span>
              <input
                className="ff-input"
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
              />
            </label>
            <label className="flex flex-col gap-1.5">
              <span className="font-dense text-[13px] text-fg">{t('login.password')}</span>
              <input
                className="ff-input"
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </label>
            {login.error ? (
              <p role="alert" className="font-dense text-[13px] text-down">
                {login.error.message}
              </p>
            ) : null}
            <button
              type="submit"
              className="ff-btn ff-btn-primary justify-center py-2"
              disabled={login.isPending || !username.trim() || !password}
            >
              {login.isPending ? t('login.signingIn') : t('login.signIn')}
            </button>
          </form>
          <div className="mt-8 flex flex-col gap-2 border-t border-line pt-4 text-[13px] text-muted">
            <p>{t('login.noSignup')}</p>
            <p>
              {t('login.firstRun')} <code className="ff-code text-fg">python -m app.cli create-admin</code>
            </p>
          </div>
        </div>
      </main>
      <footer className="border-t border-line px-6 py-2">
        <Disclaimer />
      </footer>
    </div>
  );
}
