import { useEffect, useState } from 'react';
import { bootstrapAdmin, getBootstrapStatus, login, loginWithPassword } from './api';

const DEMO = import.meta.env.VITE_MOCK_AUTH === 'true';

export default function Login({ onSuccess, onBack }) {
  const [mode, setMode] = useState('password');
  const [bootstrapRequired, setBootstrapRequired] = useState(false);
  const [checkingStatus, setCheckingStatus] = useState(!DEMO);

  const [username, setUsername] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [token, setToken] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (DEMO) return undefined;
    let active = true;
    getBootstrapStatus()
      .then((status) => {
        if (!active) return;
        const needsBootstrap = Boolean(status?.bootstrap_required);
        setBootstrapRequired(needsBootstrap);
        setMode(needsBootstrap ? 'bootstrap' : 'password');
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setCheckingStatus(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function submit(e) {
    e.preventDefault();
    setError('');

    if (mode === 'bootstrap') {
      if (!username.trim() || !displayName.trim()) {
        return setError('Enter an admin username and display name.');
      }
      if (password.length < 8) {
        return setError('Admin password must be at least 8 characters.');
      }
      if (password !== confirmPassword) {
        return setError('Passwords do not match.');
      }
      setBusy(true);
      try {
        const res = await bootstrapAdmin({
          username: username.trim().toLowerCase(),
          display_name: displayName.trim(),
          password,
        });
        onSuccess({
          access_token: res.access_token,
          identity: { ...res.user, permissions: res.permissions },
        });
      } catch (err) {
        setError(err.message);
        setBusy(false);
      }
      return;
    }

    if (mode === 'password') {
      if (!DEMO && (!username.trim() || !password)) {
        return setError('Enter your username and password.');
      }
      setBusy(true);
      try {
        const res = await loginWithPassword({
          username: username.trim(),
          password,
        });
        onSuccess({
          access_token: res.access_token,
          identity: { ...res.user, permissions: res.permissions },
        });
      } catch (err) {
        setError(err.message);
        setBusy(false);
      }
      return;
    }

    if (!DEMO && !token.trim()) {
      return setError('Enter your access token.');
    }
    setBusy(true);
    try {
      const res = await login(token.trim());
      onSuccess({
        access_token: res.access_token,
        identity: res.session,
      });
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <div className="auth">
      <aside className="auth-side">
        <div className="brand">
          <span className="logo" aria-hidden="true">↻</span>
          <div>
            <div className="name">formax<span>AI</span></div>
            <div className="mono tiny">Operational workspace</div>
          </div>
        </div>
        <div>
          <h2>Every claim stays traceable.</h2>
          <p>Sign in to turn a single source into reviewed, consistent communication drafts.</p>
        </div>
        <div className="mono tiny">Human-reviewed · Audit-logged</div>
      </aside>

      <main className="auth-main">
        <form className="auth-card" onSubmit={submit} noValidate>
          <button type="button" className="link" onClick={onBack}>← Back to home</button>

          {checkingStatus ? (
            <>
              <h1>Sign in</h1>
              <p className="muted">Checking workspace setup…</p>
            </>
          ) : mode === 'bootstrap' ? (
            <>
              <h1>Initial Admin Setup</h1>
              <p className="muted">
                No user accounts exist yet. Claim the first Administrator account to manage users and roles.
              </p>

              <label className="field" htmlFor="boot-user">Admin username</label>
              <input
                id="boot-user"
                type="text"
                autoComplete="username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="e.g., admin"
              />

              <label className="field" htmlFor="boot-name">Display name</label>
              <input
                id="boot-name"
                type="text"
                autoComplete="name"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                placeholder="e.g., Operations Admin"
              />

              <label className="field" htmlFor="boot-pass">Password (min 8 chars)</label>
              <input
                id="boot-pass"
                type="password"
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />

              <label className="field" htmlFor="boot-confirm">Confirm password</label>
              <input
                id="boot-confirm"
                type="password"
                autoComplete="new-password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
              />

              {error && <p className="err" role="alert">{error}</p>}
              <button className="primary" disabled={busy}>
                {busy ? 'Creating admin…' : 'Claim Admin Account'}
              </button>

              <div className="auth-switch">
                <button
                  type="button"
                  className="link"
                  onClick={() => { setError(''); setMode('token'); }}
                >
                  Or sign in with an API token
                </button>
              </div>
            </>
          ) : (
            <>
              <h1>Sign in</h1>
              <p className="muted">
                {mode === 'password'
                  ? 'Sign in with your workspace username and password.'
                  : 'Enter your API access token to open the workspace.'}
              </p>

              <div className="auth-tabs" role="tablist" aria-label="Sign-in method">
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === 'password'}
                  className={`auth-tab${mode === 'password' ? ' active' : ''}`}
                  onClick={() => { setError(''); setMode('password'); }}
                >
                  Username &amp; Password
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === 'token'}
                  className={`auth-tab${mode === 'token' ? ' active' : ''}`}
                  onClick={() => { setError(''); setMode('token'); }}
                >
                  API Token
                </button>
              </div>

              {mode === 'password' ? (
                <>
                  <label className="field" htmlFor="login-user">Username</label>
                  <input
                    id="login-user"
                    type="text"
                    autoComplete="username"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                  />

                  <label className="field" htmlFor="login-pass">Password</label>
                  <input
                    id="login-pass"
                    type="password"
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                </>
              ) : (
                <>
                  <label className="field" htmlFor="tok">Access token</label>
                  <input
                    id="tok"
                    type="password"
                    autoComplete="off"
                    value={token}
                    onChange={(e) => setToken(e.target.value)}
                  />
                </>
              )}

              {error && <p className="err" role="alert">{error}</p>}
              <button className="primary" disabled={busy}>
                {busy ? 'Checking…' : 'Sign in'}
              </button>

              {bootstrapRequired && (
                <div className="auth-switch">
                  <button
                    type="button"
                    className="link"
                    onClick={() => { setError(''); setMode('bootstrap'); }}
                  >
                    Run Initial Admin Setup
                  </button>
                </div>
              )}
              {DEMO && <p className="muted small">Demo mode: any value works.</p>}
            </>
          )}
        </form>
      </main>
    </div>
  );
}