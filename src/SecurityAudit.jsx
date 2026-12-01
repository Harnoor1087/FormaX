import { useEffect, useMemo, useState } from 'react';
import { exportSecurityAudit, getSecurityAuditTrail } from './api';

const FILTERS = [
  { id: 'all', label: 'All Events' },
  { id: 'allow', label: 'Allowed' },
  { id: 'review', label: 'Review' },
  { id: 'block', label: 'Blocked' },
];

export default function SecurityAudit({ accessToken }) {
  const [events, setEvents] = useState([]);
  const [integrity, setIntegrity] = useState(null);
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState('');
  const [error, setError] = useState('');
  const [filter, setFilter] = useState('all');
  const [query, setQuery] = useState('');

  async function loadAudit() {
    if (!accessToken) {
      setEvents([]);
      setIntegrity(null);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError('');
    try {
      const data = await getSecurityAuditTrail(100, accessToken);
      const list = Array.isArray(data?.events) ? [...data.events].reverse() : [];
      setEvents(list);
      setIntegrity(data?.integrity || null);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleExport(format) {
    if (!accessToken) return;
    setExporting(format);
    setError('');
    try {
      const { blob, filename } = await exportSecurityAudit(format, accessToken);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = filename;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err.message);
    } finally {
      setExporting('');
    }
  }

  useEffect(() => {
    loadAudit();
  }, [accessToken]);

  const counts = useMemo(() => {
    let allow = 0;
    let review = 0;
    let block = 0;
    let piiEvents = 0;
    for (const ev of events) {
      if (ev.decision === 'allow') allow += 1;
      else if (ev.decision === 'review') review += 1;
      else if (ev.decision === 'block') block += 1;
      if (Array.isArray(ev.sensitive_flags) && ev.sensitive_flags.length > 0) {
        piiEvents += 1;
      }
    }
    return { total: events.length, allow, review, block, piiEvents };
  }, [events]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return events.filter((ev) => {
      if (filter !== 'all' && ev.decision !== filter) return false;
      if (!q) return true;
      const haystack = [
        ev.request_id,
        ev.reason_code,
        ev.decision,
        ...(ev.detected_signals || []),
        ...(ev.sensitive_flags || []),
        ...(ev.output_types || []),
      ]
        .join(' ')
        .toLowerCase();
      return haystack.includes(q);
    });
  }, [events, filter, query]);

  const chainOk = integrity ? integrity.valid : true;
  const shortHead = integrity?.head_hash && integrity.head_hash !== 'GENESIS'
    ? integrity.head_hash.slice(0, 10)
    : 'GENESIS';

  return (
    <section className="sec-audit">
      <header className="top sec-audit-header">
        <div>
          <h1>Security Audit Trail</h1>
          <p>
            Persistent, SHA-256 hash-chained record of validations, PII redactions, and prompt-injection decisions without storing raw secrets.
          </p>
        </div>
        <div className="sec-audit-actions">
          <button
            type="button"
            className="ghost"
            onClick={() => handleExport('csv')}
            disabled={loading || Boolean(exporting) || !accessToken}
          >
            {exporting === 'csv' ? 'Exporting…' : 'Export CSV'}
          </button>
          <button
            type="button"
            className="ghost"
            onClick={() => handleExport('json')}
            disabled={loading || Boolean(exporting) || !accessToken}
          >
            {exporting === 'json' ? 'Exporting…' : 'Export JSON'}
          </button>
          <button type="button" className="ghost" onClick={loadAudit} disabled={loading}>
            {loading ? 'Refreshing…' : 'Refresh'}
          </button>
        </div>
      </header>

      <div className="audit-kpis" aria-label="Audit summary">
        <div className="audit-kpi">
          <span>Total Events</span>
          <strong className="mono tabular">{counts.total}</strong>
        </div>
        <div className="audit-kpi">
          <span>Allowed</span>
          <strong className="mono tabular ok-text">{counts.allow}</strong>
        </div>
        <div className="audit-kpi">
          <span>Flagged Review</span>
          <strong className="mono tabular warn-text">{counts.review}</strong>
        </div>
        <div className="audit-kpi">
          <span>Blocked Attacks</span>
          <strong className="mono tabular bad">{counts.block}</strong>
        </div>
        <div className="audit-kpi">
          <span>Chain Integrity</span>
          <strong className={`mono ${chainOk ? 'ok-text' : 'bad'}`} style={{ fontSize: '.95rem' }}>
            {integrity ? (chainOk ? `Verified · ${shortHead}` : 'Tampered!') : `${counts.piiEvents} PII`}
          </strong>
        </div>
      </div>

      <div className="panel audit-panel">
        <div className="audit-toolbar">
          <div className="seg-group" role="group" aria-label="Filter by security decision">
            {FILTERS.map((item) => (
              <button
                key={item.id}
                type="button"
                className={`seg-btn${filter === item.id ? ' active' : ''}`}
                onClick={() => setFilter(item.id)}
              >
                {item.label}
              </button>
            ))}
          </div>
          <input
            type="search"
            className="audit-search"
            aria-label="Search audit events"
            placeholder="Filter by request ID, reason code, PII flag, or signal…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>

        {loading && <p className="muted">Loading security audit trail…</p>}
        {error && <p className="err" role="alert">{error}</p>}

        {!loading && !error && filtered.length === 0 && (
          <p className="note" style={{ marginTop: 12 }}>
            {events.length === 0
              ? 'No security events recorded yet. Run a security scan or generation on the Transform page to populate this log.'
              : 'No events match your current filter.'}
          </p>
        )}

        {!loading && !error && filtered.length > 0 && (
          <div className="audit-table-wrap">
            <table className="audit-table">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Request ID</th>
                  <th>Decision</th>
                  <th className="num">Risk</th>
                  <th>Reason Code</th>
                  <th>PII Screened</th>
                  <th>Signals &amp; Scope</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((ev, index) => {
                  const decision = ev.decision || 'allow';
                  const flags = ev.sensitive_flags || [];
                  const signals = ev.detected_signals || [];
                  const types = ev.output_types || [];
                  return (
                    <tr key={`${ev.request_id || 'req'}-${index}`}>
                      <td className="mono tabular">
                        {ev.timestamp ? new Date(ev.timestamp).toLocaleTimeString() : '—'}
                      </td>
                      <td className="mono">{ev.request_id || '—'}</td>
                      <td>
                        <span className={`sec-decision-text ${decision}`}>
                          {decision.toUpperCase()}
                        </span>
                      </td>
                      <td className="mono tabular num">
                        {Number(ev.risk_score || 0).toFixed(2)}
                      </td>
                      <td className="mono">{ev.reason_code || 'SEC_CLEAN'}</td>
                      <td>
                        {flags.length > 0 ? flags.join(', ') : 'None'}
                      </td>
                      <td className="audit-signals-cell">
                        {signals.length > 0
                          ? signals.join(' · ')
                          : `${types.join(', ') || 'pipeline'} · ${(ev.source_length || 0).toLocaleString()} chars`}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}
