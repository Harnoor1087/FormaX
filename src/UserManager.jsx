import { useEffect, useState } from 'react';
import { createUser, listUsers, updateUser } from './api';

export default function UserManager({ accessToken, currentUserId = '' }) {
  const [users, setUsers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [statusMessage, setStatusMessage] = useState('');
  const [creating, setCreating] = useState(false);
  const [updatingId, setUpdatingId] = useState('');

  const [username, setUsername] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [role, setRole] = useState('operator');
  const [password, setPassword] = useState('');

  async function loadUsers() {
    if (!accessToken) return;
    setLoading(true);
    setError('');
    try {
      const data = await listUsers(accessToken);
      setUsers(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadUsers();
  }, [accessToken]);

  async function handleCreate(event) {
    event.preventDefault();
    setError('');
    setStatusMessage('');

    if (!username.trim() || !displayName.trim()) {
      setError('Username and display name are required.');
      return;
    }
    if (password.length < 8) {
      setError('Password must be at least 8 characters long.');
      return;
    }

    setCreating(true);
    try {
      const created = await createUser(
        {
          username: username.trim().toLowerCase(),
          display_name: displayName.trim(),
          role,
          password,
        },
        accessToken,
      );
      setUsers((prev) => [created, ...prev]);
      setUsername('');
      setDisplayName('');
      setRole('operator');
      setPassword('');
      setStatusMessage(`Created @${created.username} (${created.role}).`);
    } catch (err) {
      setError(err.message);
    } finally {
      setCreating(false);
    }
  }

  async function handleRoleChange(userId, nextRole) {
    setError('');
    setStatusMessage('');
    setUpdatingId(userId);
    try {
      const updated = await updateUser(userId, { role: nextRole }, accessToken);
      setUsers((prev) => prev.map((u) => (u.user_id === userId ? updated : u)));
      setStatusMessage(`Updated @${updated.username} role to ${updated.role}.`);
    } catch (err) {
      setError(err.message);
    } finally {
      setUpdatingId('');
    }
  }

  async function handleToggleActive(user) {
    setError('');
    setStatusMessage('');
    setUpdatingId(user.user_id);
    try {
      const updated = await updateUser(
        user.user_id,
        { is_active: !user.is_active },
        accessToken,
      );
      setUsers((prev) => prev.map((u) => (u.user_id === user.user_id ? updated : u)));
      setStatusMessage(
        updated.is_active
          ? `Reactivated @${updated.username}.`
          : `Deactivated @${updated.username} and revoked active sessions.`,
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setUpdatingId('');
    }
  }

  if (loading) {
    return (
      <div className="panel">
        <p>Loading users…</p>
      </div>
    );
  }

  return (
    <div className="token-manager">
      <header className="top">
        <h1>User Management</h1>
        <p>Create operator, reviewer, and admin accounts and control workspace role assignments.</p>
      </header>

      {error && <p className="err" role="alert">{error}</p>}
      {statusMessage && <p className="note ok-text" role="status">{statusMessage}</p>}

      <div className="grid">
        <section className="panel">
          <h2>Create User Account</h2>
          <form onSubmit={handleCreate}>
            <label className="field" htmlFor="new-user-name">Username</label>
            <input
              id="new-user-name"
              type="text"
              autoComplete="off"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="e.g., operator.maya"
              required
            />

            <label className="field" htmlFor="new-user-display">Display name</label>
            <input
              id="new-user-display"
              type="text"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              placeholder="e.g., Maya Patel"
              required
            />

            <label className="field" htmlFor="new-user-role">Role</label>
            <select
              id="new-user-role"
              value={role}
              onChange={(e) => setRole(e.target.value)}
            >
              <option value="operator">Operator (generate &amp; own history)</option>
              <option value="reviewer">Reviewer (edit, approve, export &amp; audit)</option>
              <option value="admin">Admin (users, tokens &amp; audit)</option>
            </select>

            <label className="field" htmlFor="new-user-pass">Password (min 8 characters)</label>
            <input
              id="new-user-pass"
              type="password"
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Minimum 8 characters"
              required
            />

            <button type="submit" className="primary" disabled={creating}>
              {creating ? 'Creating…' : 'Create User'}
            </button>
          </form>
        </section>

        <section className="panel">
          <h2>Workspace Accounts ({users.length})</h2>
          {users.length === 0 ? (
            <p className="muted">No user accounts found.</p>
          ) : (
            <div className="token-list">
              {users.map((user) => {
                const isSelf = Boolean(currentUserId && user.user_id === currentUserId);
                const busy = updatingId === user.user_id;
                return (
                  <div
                    key={user.user_id}
                    className={`token-card${!user.is_active ? ' revoked' : ''}`}
                  >
                    <div className="token-header">
                      <div>
                        <strong>{user.display_name}</strong>{' '}
                        <span className="mono tiny muted">@{user.username}</span>
                        {isSelf && <span className="mono tiny muted"> · You</span>}
                      </div>
                      <span className={`badge ${user.role}`}>{user.role}</span>
                    </div>

                    <div className="token-meta">
                      <span className="tiny">
                        Status: {user.is_active ? 'Active' : 'Inactive'}
                      </span>
                      <span className="tiny">
                        Created: {new Date(user.created_at).toLocaleDateString()}
                      </span>
                      {user.last_login_at && (
                        <span className="tiny">
                          Last sign-in: {new Date(user.last_login_at).toLocaleString()}
                        </span>
                      )}
                    </div>

                    <div className="user-controls">
                      <label htmlFor={`role-${user.user_id}`} className="tiny muted">
                        Role
                      </label>
                      <select
                        id={`role-${user.user_id}`}
                        value={user.role}
                        disabled={isSelf || busy}
                        onChange={(e) => handleRoleChange(user.user_id, e.target.value)}
                      >
                        <option value="operator">operator</option>
                        <option value="reviewer">reviewer</option>
                        <option value="admin">admin</option>
                      </select>

                      <button
                        type="button"
                        className={`link${user.is_active ? ' danger' : ''}`}
                        disabled={isSelf || busy}
                        onClick={() => handleToggleActive(user)}
                      >
                        {user.is_active ? 'Deactivate' : 'Reactivate'}
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
