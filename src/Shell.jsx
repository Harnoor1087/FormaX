import { useState } from 'react';

const I = (d) => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{d}</svg>
);
const WandIcon = () => I(<><path d="M15 4V2M15 16v-2M8 9h2M20 9h2M17.8 11.8 19 13M17.8 6.2 19 5M12.2 6.2 11 5M3 21l9-9" /></>);
const ClockIcon = () => I(<><path d="M3 12a9 9 0 1 0 3-6.7L3 8" /><path d="M3 3v5h5M12 7v5l3 2" /></>);
const ShieldIcon = () => I(<><path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z" /><path d="m9 12 2 2 4-4" /></>);
const KeyIcon = () => I(<><path d="M21 2l-2 2m-7.61 7.61a5.5 5.5 0 1 1-7.778 7.778 5.5 5.5 0 0 1 7.777-7.777zm0 0L15.5 7.5m0 0l3 3L22 7l-3-3m-3.5 3.5L19 4" /></>);
const UsersIcon = () => I(<><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" /><circle cx="9" cy="7" r="4" /><path d="M22 21v-2a4 4 0 0 0-3-3.87" /><path d="M16 3.13a4 4 0 0 1 0 7.75" /></>);

function initialsFor(name) {
  const parts = String(name || 'FX').trim().split(/\s+/);
  if (parts.length >= 2) return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  return String(name || 'FX').slice(0, 2).toUpperCase();
}

const PAGE_LABELS = {
  transform: 'Transform',
  history: 'History',
  audit: 'Security Audit',
  users: 'Users',
  tokens: 'Tokens',
};

export function Sidebar({
  onLogout,
  page = 'transform',
  onNavigate = () => {},
  onConnect = () => {},
  onDisconnect = () => {},
  role = null,
  identity = null,
  permissions = [],
  authError = '',
  connecting = false,
  mock = false,
  queueCount = 0,
}) {
  const [token, setToken] = useState('');

  const canPipeline = mock || !role || permissions.includes('pipeline:run');
  const canHistory = mock || !role || permissions.includes('generations:read_all') || permissions.includes('generations:read_own');
  const canReadAudit = !mock && permissions.includes('audit:read');
  const canManageUsers = !mock && permissions.includes('users:manage');
  const canManageTokens = !mock && permissions.includes('tokens:manage');

  const displayName = identity?.display_name
    || (role === 'admin'
      ? 'Workspace Admin'
      : role === 'reviewer'
        ? 'Content Reviewer'
        : role === 'operator'
          ? 'Analyst Operator'
          : 'Not signed in');
  const subtitle = identity?.username
    ? `@${identity.username} · ${role}`
    : role
      ? `${role} access`
      : 'Operations team';

  return (
    <aside className="side">
      <div className="brand">
        <span className="logo" aria-hidden="true">↻</span>
        <div>
          <div className="name">FormaX<span>AI</span></div>
          <div className="mono tiny">Operational workspace</div>
        </div>
      </div>

      <div className="ws mono">
        <i className="dot" />
        <span>{role ? `${role.toUpperCase()} WORKSPACE` : 'Secure workspace'}</span>
      </div>

      {!mock && (
        <form
          className="auth-box"
          onSubmit={(event) => {
            event.preventDefault();
            onConnect(token);
          }}
        >
          <label htmlFor="api-token">Switch API token</label>
          <input
            id="api-token"
            type="password"
            autoComplete="off"
            value={token}
            onChange={(event) => setToken(event.target.value)}
            placeholder="Paste operator, reviewer, or admin token"
          />
          <div className="auth-actions">
            <button type="submit" disabled={connecting || !token}>
              {connecting ? 'Checking…' : role ? `Connected: ${role}` : 'Connect'}
            </button>
            {role && (
              <button
                type="button"
                className="auth-disconnect"
                onClick={() => { setToken(''); onDisconnect(); }}
              >
                Disconnect
              </button>
            )}
          </div>
          {authError && <span className="auth-error" role="alert">{authError}</span>}
          {!role && !authError && <span>Token stays in memory for this tab only.</span>}
        </form>
      )}

      <nav aria-label="Main">
        <div className="mono tiny navhead">Workspace</div>
        {canPipeline && (
          <button
            className={`nav${page === 'transform' ? ' active' : ''}`}
            aria-current={page === 'transform' ? 'page' : undefined}
            onClick={() => onNavigate('transform')}
          >
            <WandIcon /> Transform
          </button>
        )}
        {canHistory && (
          <button
            className={`nav${page === 'history' ? ' active' : ''}`}
            aria-current={page === 'history' ? 'page' : undefined}
            onClick={() => onNavigate('history')}
          >
            <ClockIcon /> History {queueCount > 0 && <em className="mono">{queueCount}</em>}
          </button>
        )}
        {canReadAudit && (
          <button
            className={`nav${page === 'audit' ? ' active' : ''}`}
            aria-current={page === 'audit' ? 'page' : undefined}
            onClick={() => onNavigate('audit')}
          >
            <ShieldIcon /> Security Audit
          </button>
        )}
        {canManageUsers && (
          <button
            className={`nav${page === 'users' ? ' active' : ''}`}
            aria-current={page === 'users' ? 'page' : undefined}
            onClick={() => onNavigate('users')}
          >
            <UsersIcon /> Users
          </button>
        )}
        {canManageTokens && (
          <button
            className={`nav${page === 'tokens' ? ' active' : ''}`}
            aria-current={page === 'tokens' ? 'page' : undefined}
            onClick={() => onNavigate('tokens')}
          >
            <KeyIcon /> Tokens
          </button>
        )}
      </nav>

      <div className="side-foot">
        <div className="ground">
          <ShieldIcon />
          <div><strong>Source-grounded</strong><span>Every claim stays traceable.</span></div>
        </div>
        <div className="user">
          <span className="avatar">{initialsFor(displayName)}</span>
          <div>
            <strong>
              {displayName}
              {onLogout && <button className="signout" onClick={onLogout}>Sign out</button>}
            </strong>
            <span>{subtitle}</span>
          </div>
        </div>
      </div>
    </aside>
  );
}

export function TopBar({ mock, page = 'transform' }) {
  const date = new Date().toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
  const label = PAGE_LABELS[page] || 'Transform';
  return (
    <div className="topbar mono">
      <span className="crumbs">FormaX / <b>{label}</b></span>
      <span className="status">
        <i className={`dot${mock ? ' warn' : ''}`} />
        {mock ? 'Demo mode · mock data' : 'Connected to backend'}
        <span className="sep" />
        <span className="date">{date}</span>
      </span>
    </div>
  );
}
