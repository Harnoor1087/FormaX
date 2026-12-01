import { useEffect, useState } from 'react';
import { OUTPUT_TYPES, PARAMS, DEFAULTS } from './options';
import { extractText } from './extract';
import { generate, getQueueSummary, identifyAccessToken, inspectSourceSecurity } from './api';
import Results from './Results.jsx';
import History from './History.jsx';
import TokenManager from './TokenManager.jsx';
import UserManager from './UserManager.jsx';
import SecurityAudit from './SecurityAudit.jsx';
import { SecurityGatePanel, SecurityReceipt } from './SecurityGate.jsx';
import { Sidebar, TopBar } from './Shell.jsx';

const ENV_MOCK = import.meta.env.VITE_USE_MOCK === 'true';
const MAX_CHARS = 50000;

const MOCK_PERMISSIONS = [
  'pipeline:run',
  'ingestion:classify',
  'generations:read_all',
  'draft:edit',
  'draft:approve',
  'export:download',
  'video:render',
  'audit:read',
];

export default function App({ onLogout, initialToken = '', initialIdentity = null }) {
  const [file, setFile] = useState(null);
  const [text, setText] = useState('');
  const [extracting, setExtracting] = useState(false);
  const [srcError, setSrcError] = useState('');
  const [drag, setDrag] = useState(false);
  const [types, setTypes] = useState(['advisory']);
  const [params, setParams] = useState(DEFAULTS);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const hasRealToken = Boolean(initialToken && initialToken !== 'mock-token');
  const MOCK = ENV_MOCK && !hasRealToken;
  const [outputs, setOutputs] = useState(null);
  const [generationMode, setGenerationMode] = useState(MOCK ? 'mock' : null);
  const [generationMeta, setGenerationMeta] = useState(null);
  const [securityScan, setSecurityScan] = useState(null);
  const [scanning, setScanning] = useState(false);
  const [scanError, setScanError] = useState('');
  const [scannedTextSnapshot, setScannedTextSnapshot] = useState('');
  const [accessToken, setAccessToken] = useState(() => (MOCK ? '' : initialToken));
  const [identity, setIdentity] = useState(() =>
    MOCK
      ? { role: 'reviewer', display_name: 'Demo Reviewer', permissions: MOCK_PERMISSIONS }
      : initialIdentity,
  );
  const [page, setPage] = useState(() => {
    if (!MOCK && initialIdentity?.permissions?.includes('users:manage') && !initialIdentity?.permissions?.includes('pipeline:run')) {
      return 'users';
    }
    return 'transform';
  });
  const [authError, setAuthError] = useState('');
  const [connecting, setConnecting] = useState(false);
  const [queueSummary, setQueueSummary] = useState(null);

  const role = MOCK ? 'reviewer' : identity?.role || null;
  const permissions = MOCK ? MOCK_PERMISSIONS : identity?.permissions || [];
  const canPipeline = MOCK || permissions.includes('pipeline:run');
  const canReview = MOCK || permissions.includes('draft:approve');
  const canReadAudit = !MOCK && permissions.includes('audit:read');
  const canManageUsers = !MOCK && permissions.includes('users:manage');
  const canManageTokens = !MOCK && permissions.includes('tokens:manage');

  async function refreshQueueSummary(tokenOverride = accessToken) {
    if (MOCK || !tokenOverride) {
      setQueueSummary(null);
      return;
    }
    try {
      setQueueSummary(await getQueueSummary(tokenOverride));
    } catch {
      /* ignore background badge errors */
    }
  }

  async function runSecurityScan(rawText = text, filename = file?.name || null) {
    const trimmed = (rawText || '').trim();
    if (!trimmed || (!MOCK && !accessToken)) return null;
    setScanning(true);
    setScanError('');
    try {
      const result = await inspectSourceSecurity(
        { source_text: trimmed, source_filename: filename },
        accessToken,
      );
      setSecurityScan(result);
      setScannedTextSnapshot(trimmed);
      return result;
    } catch (e) {
      setScanError(e.message);
      setSecurityScan(null);
      return null;
    } finally {
      setScanning(false);
    }
  }

  async function handleFile(f) {
    if (!f) return;
    setSrcError('');
    setScanError('');
    setSecurityScan(null);
    setScannedTextSnapshot('');
    setFile(f);
    setText('');
    setExtracting(true);
    try {
      const extracted = await extractText(f);
      setText(extracted);
      if (extracted.trim() && (MOCK || accessToken) && canPipeline) {
        await runSecurityScan(extracted, f.name);
      }
    } catch (e) {
      setSrcError(e.message);
      setFile(null);
    } finally {
      setExtracting(false);
    }
  }

  function clearSource() {
    setFile(null);
    setText('');
    setSrcError('');
    setSecurityScan(null);
    setScanError('');
    setScannedTextSnapshot('');
    setOutputs(null);
    setGenerationMeta(null);
    setError('');
  }

  const toggleType = (id) =>
    setTypes((t) => (t.includes(id) ? t.filter((x) => x !== id) : [...t, id]));

  const tooLong = text.length > MAX_CHARS;
  const canScan = Boolean(text.trim() && !extracting && !scanning && !loading && !tooLong && canPipeline && (MOCK || role));
  const canGenerate = text.trim() && types.length && !extracting && !scanning && !loading && !tooLong && canPipeline && (MOCK || role);

  useEffect(() => {
    if (!MOCK && initialToken && !identity) {
      connect(initialToken);
    }
  }, [initialToken]);

  useEffect(() => {
    if (!MOCK && accessToken && identity) {
      refreshQueueSummary(accessToken);
    }
  }, [accessToken, identity]);

  async function connect(token) {
    setConnecting(true);
    setAuthError('');
    try {
      const nextIdentity = await identifyAccessToken(token);
      setAccessToken(token);
      setIdentity(nextIdentity);
      const nextPerms = nextIdentity?.permissions || [];
      if (nextPerms.includes('users:manage') && !nextPerms.includes('pipeline:run')) {
        setPage('users');
      } else if (page === 'users' && !nextPerms.includes('users:manage')) {
        setPage('transform');
      } else if (page === 'tokens' && !nextPerms.includes('tokens:manage')) {
        setPage('transform');
      } else if (page === 'audit' && !nextPerms.includes('audit:read')) {
        setPage('transform');
      }
    } catch (e) {
      setAccessToken('');
      setIdentity(null);
      setAuthError(e.message);
    } finally {
      setConnecting(false);
    }
  }

  function disconnect() {
    setAccessToken('');
    setIdentity(null);
    setAuthError('');
    setPage('transform');
  }

  async function onGenerate() {
    setPage('transform');
    setError('');
    setOutputs(null);
    setGenerationMode(null);
    setGenerationMeta(null);

    const trimmed = text.trim();
    let activeScan = securityScan;
    if (!MOCK && (!activeScan || scannedTextSnapshot !== trimmed)) {
      activeScan = await runSecurityScan(trimmed, file ? file.name : null);
    }
    if (activeScan?.security?.decision === 'block') {
      return;
    }

    setLoading(true);
    const payload = {
      source_text: trimmed,
      source_type: file ? 'file' : 'text',
      source_filename: file ? file.name : null,
      output_types: types,
      ...params,
    };
    try {
      const data = await generate(payload, accessToken);
      setOutputs(data.outputs);
      setGenerationMode(data.generation_mode || 'template');
      setGenerationMeta({
        request_id: data.request_id || null,
        security: data.security || activeScan?.security || null,
        validation: data.validation || null,
        sanitized_source: data.sanitized_source || activeScan?.sanitized_preview || trimmed,
        missing_information: data.context_summary?.missing_information || [],
      });
      refreshQueueSummary(accessToken);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  function applySuggestedOutputs(suggested = []) {
    const validIds = new Set(OUTPUT_TYPES.map((o) => o.id));
    const filtered = suggested.filter((id) => validIds.has(id));
    if (filtered.length > 0) {
      setTypes(filtered);
    }
  }

  return (
    <div className="shell">
      <Sidebar
        onLogout={onLogout}
        page={page}
        onNavigate={setPage}
        onConnect={connect}
        onDisconnect={disconnect}
        role={role}
        identity={identity}
        permissions={permissions}
        authError={authError}
        connecting={connecting}
        mock={MOCK}
        queueCount={(queueSummary?.pending_review_outputs || 0) + (queueSummary?.changes_requested_outputs || 0)}
      />
      <div className="main">
        <TopBar mock={MOCK} page={page} />
        <div className="content">
          {page === 'history' ? (
            <History
              accessToken={accessToken}
              role={role}
              permissions={permissions}
              onQueueUpdated={() => refreshQueueSummary(accessToken)}
            />
          ) : page === 'audit' && canReadAudit ? (
            <SecurityAudit accessToken={accessToken} />
          ) : page === 'users' && canManageUsers ? (
            <UserManager accessToken={accessToken} currentUserId={identity?.user_id} />
          ) : page === 'tokens' && canManageTokens ? (
            <TokenManager accessToken={accessToken} />
          ) : !canPipeline ? (
            <section className="panel">
              <h2>Workspace access</h2>
              <p className="muted">
                Your current role (<strong>{role}</strong>) manages governance, history, users, and API tokens.
                Use the sidebar to open History, Users, or Tokens.
              </p>
            </section>
          ) : (
            <>
              <header className="top">
                <h1>FormaX AI</h1>
                <p>Add a source, choose the outputs, then review every draft before it leaves the platform.</p>
              </header>

              <main className="grid">
                <section className="panel" aria-labelledby="src-h">
                  <h2 id="src-h">Source content</h2>

                  <label
                    className={`drop${drag ? ' over' : ''}`}
                    onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
                    onDragLeave={() => setDrag(false)}
                    onDrop={(e) => { e.preventDefault(); setDrag(false); handleFile(e.dataTransfer.files[0]); }}
                  >
                    <input type="file" accept=".pdf,.docx,.txt" onChange={(e) => { handleFile(e.target.files[0]); e.target.value = ''; }} />
                    {extracting ? <strong>Reading {file?.name}…</strong> : file ? <strong>{file.name}</strong> : <strong>Drop a PDF, DOCX or TXT file here</strong>}
                    <span>{file && !extracting ? 'Drop another file to replace it' : 'or click to browse (max 10 MB)'}</span>
                  </label>
                  {srcError && <p className="err" role="alert">{srcError}</p>}

                  <label className="field" htmlFor="src-text">
                    {file ? 'Extracted text (you can edit it)' : 'Or paste your text'}
                  </label>
                  <textarea
                    id="src-text" rows={14} value={text}
                    onChange={(e) => setText(e.target.value)}
                    placeholder="Paste an article, report or incident description…"
                  />
                  <div className="meta">
                    <span className={tooLong ? 'bad' : ''}>{text.length.toLocaleString()} / {MAX_CHARS.toLocaleString()} characters</span>
                    <span className="meta-actions">
                      {!MOCK && canScan && (
                        <button
                          type="button"
                          className="link"
                          onClick={() => runSecurityScan(text, file ? file.name : null)}
                        >
                          {scanning ? 'Scanning…' : 'Run security scan'}
                        </button>
                      )}
                      {(text || file) && <button type="button" className="link" onClick={clearSource}>Clear source</button>}
                    </span>
                  </div>
                  {tooLong && <p className="err">The text is too long. Shorten it to {MAX_CHARS.toLocaleString()} characters or fewer.</p>}
                </section>

                <section className="panel" aria-labelledby="set-h">
                  <h2 id="set-h">What to create</h2>
                  <div className="chips" role="group" aria-label="Output types">
                    {OUTPUT_TYPES.map((o) => (
                      <label key={o.id} className={`chip${types.includes(o.id) ? ' on' : ''}`}>
                        <input type="checkbox" checked={types.includes(o.id)} onChange={() => toggleType(o.id)} />
                        {o.label}
                      </label>
                    ))}
                  </div>
                  {!types.length && <p className="err">Select at least one output type.</p>}

                  <h2 className="sub">Settings</h2>
                  <div className="params">
                    {PARAMS.map((p) => (
                      <div key={p.key} className="param">
                        <label htmlFor={p.key} className="field">{p.label}</label>
                        <select id={p.key} value={params[p.key]} onChange={(e) => setParams({ ...params, [p.key]: e.target.value })}>
                          {p.options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                        </select>
                      </div>
                    ))}
                  </div>

                  <button className="primary" disabled={!canGenerate} onClick={onGenerate}>
                    {scanning ? 'Scanning security…' : loading ? 'Generating…' : `Generate ${types.length > 1 ? `${types.length} drafts` : 'draft'}`}
                  </button>
                  {error && <p className="err" role="alert">{error}</p>}
                </section>
              </main>

              <SecurityGatePanel
                scan={securityScan}
                scanning={scanning}
                error={scanError}
                stale={Boolean(securityScan && text.trim() !== scannedTextSnapshot)}
                onApplySuggestedOutputs={applySuggestedOutputs}
              />

              {outputs && (
                <>
                  <SecurityReceipt
                    security={generationMeta?.security}
                    validation={generationMeta?.validation}
                    requestId={generationMeta?.request_id}
                    generationMode={generationMode}
                  />
                  <Results
                    outputs={outputs}
                    accessToken={accessToken}
                    canReview={canReview}
                    canResubmit={canPipeline}
                    generationMode={generationMode}
                    sourceText={generationMeta?.sanitized_source || ''}
                    missingInformation={generationMeta?.missing_information || []}
                    onOutputUpdated={() => refreshQueueSummary(accessToken)}
                  />
                </>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
