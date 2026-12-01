const rawBase = (import.meta.env.VITE_API_URL || '').trim().replace(/\/+$/, '');
const BASE = /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/i.test(rawBase) ? '' : rawBase;
const USE_MOCK = import.meta.env.VITE_USE_MOCK === 'true';
const MOCK_AUTH = import.meta.env.VITE_MOCK_AUTH === 'true';

function isMockSession(accessToken) {
  return USE_MOCK && (!accessToken || accessToken === 'mock-token');
}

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

async function request(path, options = {}, accessToken = '') {
  let res;
  try {
    const headers = new Headers(options.headers || {});
    if (accessToken && !headers.has('Authorization')) {
      headers.set('Authorization', `Bearer ${accessToken}`);
    }
    res = await fetch(`${BASE}${path}`, { ...options, headers });
  } catch {
    throw new Error('Cannot reach the server. Check that the backend is running.');
  }
  if (!res.ok) {
    let detail = '';
    try {
      const body = await res.json();
      detail = typeof body.detail === 'string' ? body.detail : body.detail?.message;
    } catch { /* non-JSON error body */ }
    throw new Error(detail || `The server returned an error (${res.status}).`);
  }

  const text = await res.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

export async function getBootstrapStatus() {
  if (USE_MOCK || MOCK_AUTH) {
    return { bootstrap_required: false, has_users: true, static_tokens_configured: true };
  }
  return request('/api/v1/auth/bootstrap-status');
}

export async function bootstrapAdmin(payload) {
  return request('/api/v1/auth/bootstrap-admin', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export async function loginWithPassword(payload) {
  if (MOCK_AUTH) {
    await new Promise((r) => setTimeout(r, 400));
    return {
      access_token: 'mock-token',
      user: { username: payload.username || 'demo', display_name: 'Demo Reviewer', role: 'reviewer' },
      permissions: MOCK_PERMISSIONS,
    };
  }
  return request('/api/v1/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export async function logoutSession(accessToken) {
  if (!accessToken || accessToken === 'mock-token' || MOCK_AUTH || USE_MOCK) return;
  try {
    await request('/api/v1/auth/logout', { method: 'POST' }, accessToken);
  } catch {
    /* ignore logout network errors on client sign-out */
  }
}

export async function getSessionInfo(accessToken) {
  if (USE_MOCK) {
    return {
      role: 'reviewer',
      username: 'demo',
      display_name: 'Demo Reviewer',
      auth_type: 'mock',
      permissions: MOCK_PERMISSIONS,
    };
  }
  return request('/api/v1/auth/session', {}, accessToken);
}

export async function identifyAccessToken(accessToken) {
  return getSessionInfo(accessToken);
}

export async function listUsers(accessToken) {
  const result = await request('/api/v1/users', {}, accessToken);
  return result.users || [];
}

export async function createUser(payload, accessToken) {
  const result = await request('/api/v1/users', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  }, accessToken);
  return result.user;
}

export async function updateUser(userId, payload, accessToken) {
  const result = await request(`/api/v1/users/${encodeURIComponent(userId)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  }, accessToken);
  return result.user;
}

/**
 * Hand-off to Member 2. POST /api/generate with:
 * { source_text, source_type, source_filename, output_types[], audience, tone,
 *   language, detail_level, objective }
 */
export async function generate(payload, accessToken) {
  if (isMockSession(accessToken)) return mockGenerate(payload);
  return request('/api/generate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  }, accessToken);
}

export async function inspectSourceSecurity(payload, accessToken) {
  if (isMockSession(accessToken)) {
    return {
      request_id: 'sec_demo',
      security: {
        decision: 'allow',
        risk_score: 0.0,
        detected_signals: [],
        reason_code: 'SEC_CLEAN',
        explanation: 'Demo mode: source cleared security validation.',
        sensitive_flags: [],
        pii_redacted_count: 0,
        sandbox_wrapped: true,
      },
      sanitized_preview: payload?.source_text || '',
      redacted_counts: {},
      total_redactions: 0,
      content_type: 'General Communication',
      domain: 'General Operations',
      suggested_outputs: [],
      source_length: (payload?.source_text || '').length,
      sanitized_length: (payload?.source_text || '').length,
      sandbox_tag: '<untrusted_source_content>',
      policy_thresholds: { review_threshold: 0.4, block_threshold: 0.8 },
    };
  }
  return request('/api/v1/security/inspect', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  }, accessToken);
}

export async function getSecurityAuditTrail(limit = 50, accessToken) {
  if (isMockSession(accessToken)) return { total_records: 0, integrity: { valid: true, total_events: 0, verified_events: 0, head_hash: 'GENESIS' }, events: [] };
  const safeLimit = Math.max(1, Math.min(200, Number(limit) || 50));
  return request(`/api/v1/security/audit-trail?limit=${safeLimit}`, {}, accessToken);
}

export async function exportSecurityAudit(format = 'csv', accessToken) {
  const safeFormat = format === 'json' ? 'json' : 'csv';
  let response;
  try {
    response = await fetch(
      `${BASE}/api/v1/security/audit-trail/export?format=${safeFormat}`,
      { headers: { Authorization: `Bearer ${accessToken}` } },
    );
  } catch {
    throw new Error('Cannot reach the server. Check that the backend is running.');
  }
  if (!response.ok) {
    let detail = '';
    try {
      const body = await response.json();
      detail = typeof body.detail === 'string' ? body.detail : body.detail?.message;
    } catch { /* non-JSON error body */ }
    throw new Error(detail || `The server returned an error (${response.status}).`);
  }
  return {
    blob: await response.blob(),
    filename: response.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)?.[1]
      || `formax-security-audit.${safeFormat}`,
  };
}

export async function getQueueSummary(accessToken) {
  if (isMockSession(accessToken)) {
    return {
      total_generations: 0,
      pending_review_outputs: 0,
      changes_requested_outputs: 0,
      approved_outputs: 0,
      rejected_outputs: 0,
    };
  }
  return request('/api/v1/generations/queue-summary', {}, accessToken);
}

export async function listGenerations(accessToken, filters = {}) {
  if (isMockSession(accessToken)) return [];
  const params = new URLSearchParams();
  if (filters.reviewStatus && filters.reviewStatus !== 'all') {
    params.set('review_status', filters.reviewStatus);
  }
  if (filters.search && filters.search.trim()) {
    params.set('search', filters.search.trim());
  }
  const qs = params.toString();
  const result = await request(`/api/v1/generations${qs ? `?${qs}` : ''}`, {}, accessToken);
  return result.generations;
}

export async function getGeneration(generationId, accessToken) {
  return request(`/api/v1/generations/${encodeURIComponent(generationId)}`, {}, accessToken);
}

export async function updateOutput(outputId, output, accessToken) {
  return request(`/api/v1/outputs/${encodeURIComponent(outputId)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(output),
  }, accessToken);
}

export async function approveOutput(outputId, accessToken) {
  return request(`/api/v1/outputs/${encodeURIComponent(outputId)}/approve`, { method: 'POST' }, accessToken);
}

export async function requestOutputChanges(outputId, note, accessToken) {
  return request(`/api/v1/outputs/${encodeURIComponent(outputId)}/request-changes`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ note }),
  }, accessToken);
}

export async function rejectOutput(outputId, note, accessToken) {
  return request(`/api/v1/outputs/${encodeURIComponent(outputId)}/reject`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ note }),
  }, accessToken);
}

export async function recordExport(outputId, accessToken) {
  return request(`/api/v1/outputs/${encodeURIComponent(outputId)}/export`, { method: 'POST' }, accessToken);
}

export async function downloadSubtitlesSrt(outputId, accessToken) {
  let response;
  try {
    response = await fetch(
      `${BASE}/api/v1/outputs/${encodeURIComponent(outputId)}/subtitles.srt`,
      { headers: { Authorization: `Bearer ${accessToken}` } },
    );
  } catch {
    throw new Error('Cannot reach the server. Check that the backend is running.');
  }
  if (!response.ok) {
    let detail = '';
    try {
      const body = await response.json();
      detail = typeof body.detail === 'string' ? body.detail : body.detail?.message;
    } catch { /* non-JSON error body */ }
    throw new Error(detail || `The server returned an error (${response.status}).`);
  }
  return {
    blob: await response.blob(),
    filename: response.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)?.[1]
      || 'formax-subtitles.srt',
  };
}

export async function exportPresentationPptx(outputId, accessToken) {
  let response;
  try {
    response = await fetch(
      `${BASE}/api/v1/outputs/${encodeURIComponent(outputId)}/presentation.pptx`,
      {
        method: 'POST',
        headers: { Authorization: `Bearer ${accessToken}` },
      },
    );
  } catch {
    throw new Error('Cannot reach the server. Check that the backend is running.');
  }
  if (!response.ok) {
    let detail = '';
    try {
      const body = await response.json();
      detail = typeof body.detail === 'string' ? body.detail : body.detail?.message;
    } catch { /* non-JSON error body */ }
    throw new Error(detail || `The server returned an error (${response.status}).`);
  }
  return {
    blob: await response.blob(),
    filename: response.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)?.[1]
      || 'formax-presentation.pptx',
  };
}

export async function getOutputVideoJob(outputId, accessToken) {
  const result = await request(
    `/api/v1/outputs/${encodeURIComponent(outputId)}/video`,
    {},
    accessToken,
  );
  return result.job;
}

export async function startVideoGeneration(outputId, accessToken) {
  return request(
    `/api/v1/outputs/${encodeURIComponent(outputId)}/video`,
    { method: 'POST' },
    accessToken,
  );
}

export async function getVideoJob(videoJobId, accessToken) {
  return request(`/api/v1/video-jobs/${encodeURIComponent(videoJobId)}`, {}, accessToken);
}

export async function fetchVideoDownload(videoJobId, accessToken) {
  let response;
  try {
    response = await fetch(
      `${BASE}/api/v1/video-jobs/${encodeURIComponent(videoJobId)}/download`,
      { headers: { Authorization: `Bearer ${accessToken}` } },
    );
  } catch {
    throw new Error('Cannot reach the server. Check that the backend is running.');
  }
  if (!response.ok) {
    let detail = '';
    try {
      const body = await response.json();
      detail = typeof body.detail === 'string' ? body.detail : body.detail?.message;
    } catch { /* non-JSON error body */ }
    throw new Error(detail || `The server returned an error (${response.status}).`);
  }
  return response.blob();
}

async function mockGenerate(p) {
  await new Promise((r) => setTimeout(r, 1200));
  const snippet = p.source_text.slice(0, 280);
  return {
    outputs: p.output_types.map((t) => ({
      output_type: t,
      title: `Sample ${t.replace('_', ' ')} (mock)`,
      summary: `Mock draft for ${p.audience}, ${p.tone} tone, in ${p.language}.`,
      key_points: ['First key point from the source', 'Second key point', 'Third key point'],
      body: snippet + (p.source_text.length > 280 ? '...' : ''),
    })),
  };
}

export async function login(token) {
  if (MOCK_AUTH) {
    await new Promise((r) => setTimeout(r, 400));
    return {
      access_token: 'mock-token',
      session: {
        role: 'reviewer',
        username: 'demo',
        display_name: 'Demo Reviewer',
        auth_type: 'mock',
        permissions: MOCK_PERMISSIONS,
      },
    };
  }
  const session = await getSessionInfo(token);
  return { access_token: token, session };
}
