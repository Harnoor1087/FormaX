import { useMemo, useState } from 'react';

const STOPWORDS = new Set([
  'the', 'and', 'for', 'that', 'with', 'this', 'from', 'have', 'been', 'will',
  'were', 'are', 'was', 'has', 'had', 'not', 'but', 'all', 'any', 'can', 'our',
  'your', 'their', 'about', 'into', 'than', 'then', 'only', 'when', 'where',
]);

function tokenize(text) {
  return String(text || '')
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, ' ')
    .split(/\s+/)
    .filter((w) => w.length >= 3 && !STOPWORDS.has(w));
}

function splitSentences(text) {
  const raw = String(text || '').trim();
  if (!raw) return [];
  return raw
    .split(/(?<=[.!?])\s+|\n+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

function findBestMatch(claim, sentences) {
  const claimTokens = new Set(tokenize(claim));
  if (!claimTokens.size || !sentences.length) return { index: -1, overlap: 0, sentence: '' };

  let bestIdx = -1;
  let bestScore = 0;
  let bestOverlap = 0;

  sentences.forEach((sentence, idx) => {
    const sentTokens = new Set(tokenize(sentence));
    if (!sentTokens.size) return;
    let overlap = 0;
    claimTokens.forEach((tok) => {
      if (sentTokens.has(tok)) overlap += 1;
    });
    const ratio = overlap / Math.max(1, Math.min(claimTokens.size, sentTokens.size));
    if (overlap >= 2 && ratio > bestScore) {
      bestScore = ratio;
      bestOverlap = overlap;
      bestIdx = idx;
    } else if (overlap === 1 && bestOverlap === 0 && ratio >= 0.25) {
      bestScore = ratio;
      bestOverlap = overlap;
      bestIdx = idx;
    }
  });

  return {
    index: bestIdx,
    overlap: bestOverlap,
    sentence: bestIdx >= 0 ? sentences[bestIdx] : '',
  };
}

function computeLineDiff(beforeText, afterText) {
  const before = String(beforeText || '').split('\n');
  const after = String(afterText || '').split('\n');
  const m = before.length;
  const n = after.length;
  const dp = Array.from({ length: m + 1 }, () => Array(n + 1).fill(0));

  for (let i = m - 1; i >= 0; i -= 1) {
    for (let j = n - 1; j >= 0; j -= 1) {
      if (before[i] === after[j]) dp[i][j] = dp[i + 1][j + 1] + 1;
      else dp[i][j] = Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }

  const lines = [];
  let i = 0;
  let j = 0;
  while (i < m && j < n) {
    if (before[i] === after[j]) {
      lines.push({ kind: 'same', text: before[i] });
      i += 1;
      j += 1;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      lines.push({ kind: 'del', text: before[i] });
      i += 1;
    } else {
      lines.push({ kind: 'add', text: after[j] });
      j += 1;
    }
  }
  while (i < m) {
    lines.push({ kind: 'del', text: before[i] });
    i += 1;
  }
  while (j < n) {
    lines.push({ kind: 'add', text: after[j] });
    j += 1;
  }
  return lines;
}

export default function TraceabilityDrawer({
  mode = 'traceability',
  output,
  sourceText = '',
  missingInformation = [],
  onClose,
}) {
  const [activeClaimIdx, setActiveClaimIdx] = useState(null);

  const sentences = useMemo(() => splitSentences(sourceText), [sourceText]);
  const claims = useMemo(() => {
    const pts = (output?.key_points || []).filter(Boolean);
    return pts.map((claim, idx) => ({
      idx,
      claim,
      ...findBestMatch(claim, sentences),
    }));
  }, [output?.key_points, sentences]);

  const highlightedIndices = useMemo(() => {
    if (activeClaimIdx !== null) {
      const target = claims.find((c) => c.idx === activeClaimIdx);
      return new Set(target && target.index >= 0 ? [target.index] : []);
    }
    return new Set(claims.filter((c) => c.index >= 0).map((c) => c.index));
  }, [claims, activeClaimIdx]);

  const diffData = useMemo(() => {
    if (!output?.previous_version) return null;
    const prev = output.previous_version;
    return {
      titleChanged: prev.title !== output.title,
      prevTitle: prev.title,
      summaryChanged: prev.summary !== output.summary,
      prevSummary: prev.summary,
      bodyLines: computeLineDiff(prev.body, output.body),
      prevPoints: prev.key_points || [],
      currPoints: output.key_points || [],
    };
  }, [output]);

  if (mode === 'diff' && diffData) {
    return (
      <section className="trace-drawer" aria-label="Revision diff">
        <div className="trace-head">
          <strong>Edit diff (previous revision vs current draft)</strong>
          <button type="button" className="link" onClick={onClose}>Close</button>
        </div>

        {diffData.titleChanged && (
          <div className="diff-block">
            <div className="diff-label">Title</div>
            <div className="diff-line del">- {diffData.prevTitle}</div>
            <div className="diff-line add">+ {output.title}</div>
          </div>
        )}

        {diffData.summaryChanged && (
          <div className="diff-block">
            <div className="diff-label">Summary</div>
            <div className="diff-line del">- {diffData.prevSummary}</div>
            <div className="diff-line add">+ {output.summary}</div>
          </div>
        )}

        <div className="diff-block">
          <div className="diff-label">Draft body changes</div>
          <div className="diff-lines">
            {diffData.bodyLines.map((line, i) => (
              <div key={i} className={`diff-line ${line.kind}`}>
                <span>{line.kind === 'del' ? '- ' : line.kind === 'add' ? '+ ' : '  '}</span>
                <span>{line.text || ' '}</span>
              </div>
            ))}
          </div>
        </div>
      </section>
    );
  }

  return (
    <section className="trace-drawer" aria-label="Claim-to-source traceability">
      <div className="trace-head">
        <strong>Claim-to-source traceability</strong>
        <button type="button" className="link" onClick={onClose}>Close</button>
      </div>

      {missingInformation?.length > 0 && (
        <div className="missing-banner">
          <strong>Missing source details noted during extraction:</strong>
          <ul>
            {missingInformation.map((item, idx) => <li key={idx}>{item}</li>)}
          </ul>
        </div>
      )}

      <div className="trace-grid">
        <div className="trace-col">
          <div className="trace-col-title">Draft claims ({claims.length})</div>
          {claims.length === 0 ? (
            <p className="note">No bullet key points in this draft.</p>
          ) : (
            <ul className="trace-claims">
              {claims.map((item) => (
                <li key={item.idx}>
                  <button
                    type="button"
                    className={`trace-claim-btn${activeClaimIdx === item.idx ? ' active' : ''}`}
                    onClick={() => setActiveClaimIdx((prev) => (prev === item.idx ? null : item.idx))}
                  >
                    <span className="trace-claim-text">{item.claim}</span>
                    <span className={`trace-badge ${item.overlap >= 2 ? 'ok' : 'warn'}`}>
                      {item.overlap >= 2 ? `Grounded (${item.overlap} terms)` : item.index >= 0 ? 'Partial match' : 'Verify manually'}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="trace-col">
          <div className="trace-col-title">Sanitized source evidence</div>
          <div className="trace-source">
            {sentences.length === 0 ? (
              <span className="muted">Sanitized source text unavailable.</span>
            ) : (
              sentences.map((sentence, idx) => (
                <span key={idx}>
                  {highlightedIndices.has(idx) ? (
                    <mark className="trace-mark">{sentence}</mark>
                  ) : (
                    sentence
                  )}{' '}
                </span>
              ))
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
