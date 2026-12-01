import { useState } from 'react';

const PII_LABELS = {
  SECRET_TOKEN: 'API Key / Token',
  EMAIL_ADDRESS: 'Email Address',
  PHONE_NUMBER: 'Phone Number',
  GOVERNMENT_ID: 'Government ID',
  NATIONAL_ID: 'National ID',
  PAYMENT_CARD: 'Payment Card',
};

function formatPiiLabel(code) {
  return PII_LABELS[code] || code.replace(/_/g, ' ').toLowerCase();
}

function decisionMeta(decision) {
  if (decision === 'block') {
    return {
      label: 'Blocked by Security Policy',
      tone: 'block',
      summary: '0 tokens sent to AI model · Generation halted',
    };
  }
  if (decision === 'review') {
    return {
      label: 'Flagged for Supervised Review',
      tone: 'review',
      summary: 'Isolated inside <untrusted_source_content> sandbox',
    };
  }
  return {
    label: 'Cleared for Generation',
    tone: 'allow',
    summary: 'Isolated inside <untrusted_source_content> sandbox',
  };
}

function renderHighlightedPreview(text, signalMatches = [], redactionTokens = []) {
  const source = String(text || '');
  if (!source) return null;

  const piiSet = new Set(redactionTokens.filter(Boolean));
  const injList = signalMatches.filter(Boolean);
  const terms = [...piiSet, ...injList].sort((a, b) => b.length - a.length);
  if (!terms.length) return source;

  const escaped = terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  const regex = new RegExp(`(${escaped.join('|')})`, 'gi');
  const parts = source.split(regex);

  return parts.map((part, idx) => {
    if (!part) return null;
    if (piiSet.has(part)) {
      return <mark key={idx} className="hl-pii" title="Redacted PII / secret placeholder">{part}</mark>;
    }
    const isInj = injList.some((m) => m.toLowerCase() === part.toLowerCase());
    if (isInj) {
      return <mark key={idx} className="hl-inj" title="Matched injection pattern">{part}</mark>;
    }
    return <span key={idx}>{part}</span>;
  });
}

export function SecurityGatePanel({
  scan,
  scanning,
  error,
  stale = false,
  onApplySuggestedOutputs = null,
}) {
  const [showSanitized, setShowSanitized] = useState(false);

  if (!scanning && !scan && !error) return null;

  if (scanning) {
    return (
      <section className="panel sec-gate" aria-live="polite" aria-label="AI Security Gate">
        <div className="sec-gate-head">
          <div>
            <h2>AI Security Gate</h2>
            <p className="sec-sub">
              Normalizing input, screening for PII, and scoring prompt-injection risk…
            </p>
          </div>
          <span className="sec-status allow mono">SCANNING</span>
        </div>
      </section>
    );
  }

  if (error) {
    return (
      <section className="panel sec-gate sec-tone-block" aria-live="polite" aria-label="AI Security Gate">
        <div className="sec-gate-head">
          <div>
            <h2>AI Security Gate</h2>
            <p className="err" style={{ marginTop: 4 }}>{error}</p>
          </div>
          <span className="sec-status block mono">CHECK FAILED</span>
        </div>
      </section>
    );
  }

  const sec = scan.security || {};
  const decision = sec.decision || 'allow';
  const meta = decisionMeta(decision);
  const riskScore = Number(sec.risk_score || 0);
  const riskPct = Math.min(100, Math.max(0, Math.round(riskScore * 100)));
  const redactedEntries = Object.entries(scan.redacted_counts || {});
  const signals = sec.detected_signals || [];
  const signalMatches = scan.signal_matches || [];
  const redactionTokens = scan.redaction_tokens || [];
  const suggestedOutputs = scan.suggested_outputs || [];
  const thresholds = scan.policy_thresholds || { review_threshold: 0.4, block_threshold: 0.8 };

  return (
    <section
      className={`panel sec-gate sec-tone-${meta.tone}`}
      aria-live="polite"
      aria-label="AI Security Gate"
    >
      <div className="sec-gate-head">
        <div>
          <h2>AI Security Gate</h2>
          <div className="sec-inline-meta">
            <span>{scan.content_type || 'General Communication'}</span>
            <span aria-hidden="true">·</span>
            <span>{scan.domain || 'General Operations'}</span>
            <span aria-hidden="true">·</span>
            <span className="mono tabular">{(scan.source_length || 0).toLocaleString()} chars</span>
            <span aria-hidden="true">·</span>
            <span className="mono">{scan.request_id}</span>
          </div>
        </div>
        <div className={`sec-status ${meta.tone}`}>
          <span>{meta.label}</span>
        </div>
      </div>

      {stale && (
        <p className="sec-stale">
          Source text changed after this scan. Run security scan or generate to refresh checks.
        </p>
      )}

      <p className="sec-explain">{sec.explanation}</p>

      <div className="sec-metrics">
        <div className="sec-metric">
          <div className="sec-metric-label">Prompt-Injection Firewall</div>
          <div className="sec-metric-val mono tabular">
            Risk {riskScore.toFixed(2)} / 1.00
          </div>
          <div className="sec-meter" aria-hidden="true">
            <div className={`sec-meter-fill ${meta.tone}`} style={{ width: `${riskPct}%` }} />
          </div>
          <div className="sec-metric-note">
            Code: <span className="mono">{sec.reason_code || 'SEC_CLEAN'}</span>
            {' · '}Review ≥ {Number(thresholds.review_threshold ?? 0.4).toFixed(2)}
            {' · '}Block ≥ {Number(thresholds.block_threshold ?? 0.8).toFixed(2)}
          </div>
        </div>

        <div className="sec-metric">
          <div className="sec-metric-label">PII &amp; Secret Redaction</div>
          <div className="sec-metric-val mono tabular">
            {scan.total_redactions > 0
              ? `${scan.total_redactions} item${scan.total_redactions === 1 ? '' : 's'} masked`
              : '0 sensitive items found'}
          </div>
          <div className="sec-metric-note">
            {redactedEntries.length > 0
              ? redactedEntries
                  .map(([key, count]) => `${formatPiiLabel(key)} (${count})`)
                  .join(' · ')
              : 'Screened emails, phones, government IDs, cards, and API keys'}
          </div>
        </div>

        <div className="sec-metric">
          <div className="sec-metric-label">Prompt Sandbox &amp; Audit</div>
          <div className="sec-metric-val mono">
            {decision === 'block' ? 'Execution halted' : scan.sandbox_tag || '<untrusted_source_content>'}
          </div>
          <div className="sec-metric-note">
            {meta.summary} · Logged to Security Audit
          </div>
        </div>
      </div>

      {signals.length > 0 && (
        <div className="sec-signals">
          <strong>Detected Security Signals:</strong>{' '}
          <span className="mono">{signals.join(' · ')}</span>
        </div>
      )}

      <div className="sec-gate-actions">
        <button
          type="button"
          className="ghost"
          onClick={() => setShowSanitized((prev) => !prev)}
        >
          {showSanitized ? 'Hide sanitized text sent to AI' : 'Show sanitized text sent to AI'}
        </button>

        {suggestedOutputs.length > 0 && onApplySuggestedOutputs && decision !== 'block' && (
          <button
            type="button"
            className="ghost sec-suggest-btn"
            onClick={() => onApplySuggestedOutputs(suggestedOutputs)}
          >
            Apply recommended formats ({suggestedOutputs.map((s) => s.replace('_', ' ')).join(', ')})
          </button>
        )}
      </div>

      {showSanitized && (
        <div className="sec-preview">
          <div className="sec-preview-head">
            <span>
              Sanitized payload preview ({(scan.sanitized_length || 0).toLocaleString()} chars)
              {(redactionTokens.length > 0 || signalMatches.length > 0) && ' · Highlights shown'}
            </span>
            <span className="mono">{scan.sandbox_tag || '<untrusted_source_content>'}</span>
          </div>
          <pre>
            {renderHighlightedPreview(scan.sanitized_preview || '', signalMatches, redactionTokens)}
          </pre>
        </div>
      )}
    </section>
  );
}

export function SecurityReceipt({ security, validation, requestId, generationMode }) {
  if (!security && !validation) return null;

  const decision = security?.decision || 'allow';
  const riskScore = Number(security?.risk_score || 0);
  const piiCount = Number(security?.pii_redacted_count || 0);
  const flags = security?.sensitive_flags || [];
  const allValid = validation ? Boolean(validation.schema_valid && validation.consistency_valid) : true;
  const issueCount = validation?.issues?.length || 0;

  return (
    <section className="panel sec-receipt" aria-label="Security and validation receipt">
      <div className="sec-receipt-head">
        <strong>Security &amp; Grounding Receipt</strong>
        <span className="mono tiny">
          {requestId ? `${requestId} · ` : ''}
          {generationMode === 'local_llm' ? 'Local LLM' : generationMode || 'Pipeline'}
        </span>
      </div>

      <div className="sec-steps">
        <div className="sec-step">
          <span className="sec-step-title">1. Input Normalized</span>
          <span className="sec-step-val">Validated &amp; structured</span>
        </div>
        <div className="sec-step">
          <span className="sec-step-title">2. PII Screened</span>
          <span className="sec-step-val mono tabular">
            {piiCount > 0
              ? `${piiCount} masked (${flags.map(formatPiiLabel).join(', ')})`
              : '0 leaked · Clean'}
          </span>
        </div>
        <div className="sec-step">
          <span className="sec-step-title">3. Injection Firewall</span>
          <span className={`sec-step-val mono tabular ${decision === 'review' ? 'warn-text' : 'ok-text'}`}>
            {decision.toUpperCase()} · Risk {riskScore.toFixed(2)}
          </span>
        </div>
        <div className="sec-step">
          <span className="sec-step-title">4. Prompt Sandbox</span>
          <span className="sec-step-val mono">&lt;untrusted_source_content&gt;</span>
        </div>
        <div className="sec-step">
          <span className="sec-step-title">5. Output Validation</span>
          <span className={`sec-step-val ${allValid ? 'ok-text' : 'bad'}`}>
            {allValid ? 'Schema & source checks passed' : `${issueCount} validation issue${issueCount === 1 ? '' : 's'}`}
          </span>
        </div>
      </div>
    </section>
  );
}
