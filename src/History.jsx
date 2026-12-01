import { useEffect, useState } from 'react';
import { getGeneration, listGenerations } from './api';
import Results from './Results.jsx';

const QUEUE_TABS = [
  { id: 'all', label: 'All' },
  { id: 'pending', label: 'Pending Review' },
  { id: 'changes_requested', label: 'Changes Requested' },
  { id: 'approved', label: 'Approved' },
  { id: 'rejected', label: 'Rejected' },
];

export default function History({ accessToken, role, permissions = [], onQueueUpdated = null }) {
  const [generations, setGenerations] = useState([]);
  const [selected, setSelected] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [search, setSearch] = useState('');

  const canReview = permissions.includes('draft:approve') || role === 'reviewer';
  const canResubmit = permissions.includes('pipeline:run');

  async function refreshList(activeFilter = statusFilter, activeSearch = search) {
    if (!accessToken) {
      setGenerations([]);
      setSelected(null);
      setError('');
      setLoading(false);
      return;
    }
    setLoading(true);
    setError('');
    try {
      const items = await listGenerations(accessToken, {
        reviewStatus: activeFilter,
        search: activeSearch,
      });
      setGenerations(items);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    refreshList(statusFilter, search);
  }, [accessToken, statusFilter]);

  async function openGeneration(generationId) {
    setSelected({ loading: true });
    setError('');
    try {
      setSelected(await getGeneration(generationId, accessToken));
    } catch (err) {
      setSelected(null);
      setError(err.message);
    }
  }

  async function handleOutputUpdated() {
    await refreshList(statusFilter, search);
    if (selected?.generation_id) {
      try {
        setSelected(await getGeneration(selected.generation_id, accessToken));
      } catch { /* keep current selection */ }
    }
    onQueueUpdated?.();
  }

  return (
    <section className="history">
      <header className="top">
        <h1>Review Queue &amp; History</h1>
        <p>Filter saved generations by review state, inspect claim traceability, and manage approvals.</p>
      </header>

      {!accessToken && <p className="note">Connect with an operator, reviewer, or admin account to view saved generations.</p>}

      {accessToken && (
        <div className="audit-toolbar history-toolbar">
          <div className="seg-group" role="group" aria-label="Filter queue by review status">
            {QUEUE_TABS.map((tab) => (
              <button
                key={tab.id}
                type="button"
                className={`seg-btn${statusFilter === tab.id ? ' active' : ''}`}
                onClick={() => setStatusFilter(tab.id)}
              >
                {tab.label}
              </button>
            ))}
          </div>
          <form
            className="history-search-form"
            onSubmit={(e) => { e.preventDefault(); refreshList(statusFilter, search); }}
          >
            <input
              type="search"
              className="audit-search"
              aria-label="Search generations"
              placeholder="Search topic, request ID, or author…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <button type="submit" className="ghost">Filter</button>
          </form>
        </div>
      )}

      {loading && accessToken && <p>Loading saved generations…</p>}
      {error && <p className="err" role="alert">{error}</p>}
      {!loading && !error && accessToken && generations.length === 0 && (
        <p className="note">No matching generations found for this queue filter.</p>
      )}

      {accessToken && generations.length > 0 && (
        <div className="history-list">
          {generations.map((item) => (
            <button
              className={`history-item${selected?.generation_id === item.generation_id ? ' selected' : ''}`}
              key={item.generation_id}
              onClick={() => openGeneration(item.generation_id)}
            >
              <span>
                <strong>{item.topic || new Date(item.created_at).toLocaleString()}</strong>
                <small>
                  {new Date(item.created_at).toLocaleString()} · {item.request_id} · {item.generation_mode}
                  {item.created_by_username ? ` · by @${item.created_by_username}` : ''}
                </small>
              </span>
              <span className="history-counts mono">
                {item.draft_count > 0 && <span className="tag">{item.draft_count} pending</span>}
                {item.changes_requested_count > 0 && <span className="tag warn">{item.changes_requested_count} changes</span>}
                {item.rejected_count > 0 && <span className="tag bad">{item.rejected_count} rejected</span>}
                <span className="tag ok">{item.approved_count}/{item.output_count} approved</span>
              </span>
            </button>
          ))}
        </div>
      )}

      {selected?.loading && <p>Loading generation…</p>}
      {selected?.outputs && (
        <Results
          outputs={selected.outputs}
          accessToken={accessToken}
          canReview={canReview}
          canResubmit={canResubmit}
          generationMode={selected.generation_mode}
          sourceText={selected.source_text || ''}
          missingInformation={selected.context?.missing_information || []}
          onOutputUpdated={handleOutputUpdated}
        />
      )}
      {selected?.events?.length > 0 && (
        <section className="audit-events">
          <h2>Review audit trail</h2>
          <ul>
            {selected.events.map((event, index) => (
              <li key={`${event.action}-${index}`}>
                <strong>{event.action}</strong>
                {event.detail && <span>{event.detail}</span>}
                <span className="event-time">{new Date(event.created_at).toLocaleString()}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </section>
  );
}
