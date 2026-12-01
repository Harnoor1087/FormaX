import { useEffect, useState } from 'react';
import { OUTPUT_TYPES } from './options';
import TraceabilityDrawer from './TraceabilityDrawer.jsx';
import {
  approveOutput,
  downloadSubtitlesSrt,
  exportPresentationPptx,
  fetchVideoDownload,
  getOutputVideoJob,
  getVideoJob,
  recordExport,
  rejectOutput,
  requestOutputChanges,
  startVideoGeneration,
  updateOutput,
} from './api';

const labelOf = (id) => OUTPUT_TYPES.find((o) => o.id === id)?.label ?? id;

function statusBadge(status) {
  if (status === 'approved') return { label: 'Approved', cls: ' ok' };
  if (status === 'changes_requested') return { label: 'Changes Requested', cls: ' warn' };
  if (status === 'rejected') return { label: 'Rejected', cls: ' bad' };
  return { label: 'Draft', cls: '' };
}

function toText(o) {
  const points = (o.key_points || []).filter(Boolean).map((p) => `• ${p}`);
  return [o.title, '', o.summary, '', ...points, '', o.body].join('\n').trim();
}

function toMarkdown(o) {
  const points = (o.key_points || []).filter(Boolean).map((point) => `- ${point}`);
  return [
    `# ${o.title}`,
    '',
    o.summary,
    '',
    ...(points.length ? ['## Key points', ...points, ''] : []),
    '## Draft',
    '',
    o.body,
  ].join('\n').trim();
}

function download(name, content) {
  const url = URL.createObjectURL(new Blob([content], { type: 'text/plain;charset=utf-8' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

function Card({
  initial,
  accessToken,
  canReview,
  canResubmit = false,
  sourceText = '',
  missingInformation = [],
  onOutputUpdated = null,
}) {
  const [o, setO] = useState(initial);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [exportingPptx, setExportingPptx] = useState(false);
  const [exportingSrt, setExportingSrt] = useState(false);
  const [error, setError] = useState('');
  const [drawerMode, setDrawerMode] = useState(null); // null | 'traceability' | 'diff'
  const [reviewAction, setReviewAction] = useState(null); // null | 'changes_requested' | 'rejected'
  const [reviewNoteInput, setReviewNoteInput] = useState('');
  const [submittingReview, setSubmittingReview] = useState(false);
  const [videoJob, setVideoJob] = useState(null);
  const [videoError, setVideoError] = useState('');
  const [videoPollError, setVideoPollError] = useState('');
  const [videoUrl, setVideoUrl] = useState('');

  useEffect(() => {
    setO(initial);
  }, [initial]);

  const approved = o.review_status === 'approved';
  const canEditThisCard = canReview || (canResubmit && o.review_status === 'changes_requested');
  const badge = statusBadge(o.review_status);

  const set = (k, v) => {
    setO({ ...o, [k]: v, review_status: 'draft' });
    setVideoJob(null);
    setVideoError('');
    setVideoPollError('');
    setVideoUrl('');
  };

  useEffect(() => {
    if (o.output_type !== 'video_package' || !o.output_id || !approved || !canReview) return undefined;
    let active = true;
    getOutputVideoJob(o.output_id, accessToken)
      .then((job) => { if (active) setVideoJob(job); })
      .catch((err) => { if (active) setVideoError(err.message); });
    return () => { active = false; };
  }, [o.output_id, o.output_type, approved, canReview, accessToken]);

  useEffect(() => {
    if (!videoJob || !['processing', 'downloading'].includes(videoJob.status) || videoPollError) return undefined;
    let active = true;
    const timer = window.setTimeout(async () => {
      try {
        const updated = await getVideoJob(videoJob.video_job_id, accessToken);
        if (active) setVideoJob(updated);
      } catch (err) {
        if (active) setVideoPollError(err.message);
      }
    }, 5000);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [videoJob, accessToken, videoPollError]);

  useEffect(() => {
    if (!videoJob || videoJob.status !== 'completed' || !accessToken) return undefined;
    let active = true;
    let objectUrl = '';
    fetchVideoDownload(videoJob.video_job_id, accessToken)
      .then((blob) => {
        if (!active) return;
        objectUrl = URL.createObjectURL(blob);
        setVideoUrl(objectUrl);
      })
      .catch((err) => { if (active) setVideoError(err.message); });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [videoJob, accessToken]);

  async function renderVideo() {
    setVideoError('');
    setVideoPollError('');
    setVideoUrl('');
    setVideoJob({ status: 'starting' });
    try {
      setVideoJob(await startVideoGeneration(o.output_id, accessToken));
    } catch (err) {
      setVideoJob(null);
      setVideoError(err.message);
    }
  }

  async function finishEditing() {
    if (o.output_id) {
      setSaving(true);
      setError('');
      try {
        const updated = await updateOutput(o.output_id, {
          title: o.title,
          summary: o.summary,
          key_points: o.key_points,
          body: o.body,
        }, accessToken);
        setO(updated);
        onOutputUpdated?.(updated);
      } catch (err) {
        setError(err.message);
        setSaving(false);
        return;
      }
      setSaving(false);
    }
    setEditing(false);
  }

  async function approve() {
    setError('');
    try {
      const updated = o.output_id ? await approveOutput(o.output_id, accessToken) : { ...o, review_status: 'approved' };
      setO(updated);
      setReviewAction(null);
      onOutputUpdated?.(updated);
    } catch (err) {
      setError(err.message);
    }
  }

  async function submitReviewNote(e) {
    e.preventDefault();
    const trimmed = reviewNoteInput.trim();
    if (trimmed.length < 3) {
      setError('Enter at least 3 characters explaining your review decision.');
      return;
    }
    setSubmittingReview(true);
    setError('');
    try {
      const updated = reviewAction === 'rejected'
        ? await rejectOutput(o.output_id, trimmed, accessToken)
        : await requestOutputChanges(o.output_id, trimmed, accessToken);
      setO(updated);
      setReviewAction(null);
      setReviewNoteInput('');
      onOutputUpdated?.(updated);
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmittingReview(false);
    }
  }

  async function exportDraft(format) {
    setError('');
    try {
      if (o.output_id) await recordExport(o.output_id, accessToken);
      const formats = {
        txt: toText(o),
        md: toMarkdown(o),
        json: JSON.stringify({
          output_type: o.output_type,
          title: o.title,
          summary: o.summary,
          key_points: o.key_points,
          body: o.body,
          validation: o.validation,
        }, null, 2),
      };
      download(`${o.output_type}.${format}`, formats[format]);
    } catch (err) {
      setError(err.message);
    }
  }

  async function exportPptx() {
    setError('');
    setExportingPptx(true);
    try {
      const { blob, filename } = await exportPresentationPptx(o.output_id, accessToken);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = filename;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err.message);
    } finally {
      setExportingPptx(false);
    }
  }

  async function exportSrt() {
    setError('');
    setExportingSrt(true);
    try {
      const { blob, filename } = await downloadSubtitlesSrt(o.output_id, accessToken);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = filename;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err.message);
    } finally {
      setExportingSrt(false);
    }
  }

  return (
    <article className="out">
      <header>
        <h3>{labelOf(o.output_type)}</h3>
        <div className="out-tags">
          {sourceText && (
            <button
              type="button"
              className="link tiny-link"
              onClick={() => setDrawerMode((m) => (m === 'traceability' ? null : 'traceability'))}
            >
              {drawerMode === 'traceability' ? 'Hide traceability' : 'Source & traceability'}
            </button>
          )}
          {o.previous_version && (
            <button
              type="button"
              className="link tiny-link"
              onClick={() => setDrawerMode((m) => (m === 'diff' ? null : 'diff'))}
            >
              {drawerMode === 'diff' ? 'Hide diff' : 'Edit diff'}
            </button>
          )}
          {o.generation_mode === 'template_fallback' && <span className="tag fallback">Template fallback</span>}
          <span className={`tag${badge.cls}`}>{badge.label}</span>
        </div>
      </header>

      {o.review_note && (
        <div className={`review-feedback ${o.review_status === 'rejected' ? 'bad' : 'warn'}`} role="note">
          <strong>
            {o.review_status === 'rejected' ? 'Rejected' : 'Changes requested'}
            {o.reviewed_by_username ? ` by @${o.reviewed_by_username}` : ''}:
          </strong>{' '}
          <span>{o.review_note}</span>
        </div>
      )}

      {editing ? (
        <div className="edit">
          <label className="field">Title<input value={o.title || ''} onChange={(e) => set('title', e.target.value)} /></label>
          <label className="field">Summary<textarea rows={3} value={o.summary || ''} onChange={(e) => set('summary', e.target.value)} /></label>
          <label className="field">Key points (one per line)
            <textarea rows={4} value={(o.key_points || []).join('\n')} onChange={(e) => set('key_points', e.target.value.split('\n'))} />
          </label>
          <label className="field">Body<textarea rows={8} value={o.body || ''} onChange={(e) => set('body', e.target.value)} /></label>
        </div>
      ) : (
        <div className="read">
          <h4>{o.title}</h4>
          {o.summary && <p className="lead">{o.summary}</p>}
          {o.key_points?.some(Boolean) && <ul>{o.key_points.filter(Boolean).map((p, i) => <li key={i}>{p}</li>)}</ul>}
          <p className="body">{o.body}</p>
        </div>
      )}

      {drawerMode && (
        <TraceabilityDrawer
          mode={drawerMode}
          output={o}
          sourceText={sourceText}
          missingInformation={missingInformation}
          onClose={() => setDrawerMode(null)}
        />
      )}

      {o.validation && (
        <div className="validation" aria-label="Output validation">
          <span className={o.validation.schema_valid ? 'valid' : 'invalid'}>
            Schema {o.validation.schema_valid ? 'passed' : 'failed'}
          </span>
          <span className={o.validation.consistency_valid ? 'valid' : 'invalid'}>
            Source consistency {o.validation.consistency_valid ? 'passed' : 'failed'}
          </span>
          {!!o.validation.issues?.length && (
            <ul>{o.validation.issues.map((issue, i) => <li key={i}>{issue}</li>)}</ul>
          )}
        </div>
      )}
      {error && <p className="err" role="alert">{error}</p>}

      {reviewAction && (
        <form className="review-note-box" onSubmit={submitReviewNote}>
          <label className="field" htmlFor={`note-${o.output_id}`}>
            {reviewAction === 'rejected' ? 'Rejection reason (sent to operator)' : 'Requested revisions (sent to operator)'}
          </label>
          <textarea
            id={`note-${o.output_id}`}
            rows={2}
            value={reviewNoteInput}
            onChange={(e) => setReviewNoteInput(e.target.value)}
            placeholder="Describe what needs to be corrected or why this draft is rejected…"
          />
          <div className="review-note-actions">
            <button type="submit" disabled={submittingReview}>
              {submittingReview
                ? 'Saving…'
                : reviewAction === 'rejected'
                  ? 'Confirm rejection'
                  : 'Send back for revision'}
            </button>
            <button
              type="button"
              className="ghost"
              onClick={() => { setReviewAction(null); setReviewNoteInput(''); }}
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {o.output_type === 'video_package' && o.output_id && canReview && (
        <section className="video-render" aria-label="Video rendering">
          <div>
            <strong>MP4 video &amp; subtitles</strong>
            <p className="note">
              This draft is a script and storyboard. After approval, render an MP4 clip (with offline narration
              or Google Veo) and export aligned .srt subtitles.
            </p>
          </div>
          <div className="video-btn-row">
            <button
              className="ghost"
              disabled={!approved || ['starting', 'processing', 'downloading', 'completed'].includes(videoJob?.status)}
              onClick={renderVideo}
            >
              {videoJob?.status === 'completed'
                ? 'MP4 ready'
                : ['starting', 'processing', 'downloading'].includes(videoJob?.status)
                  ? 'Rendering…'
                  : videoJob?.status === 'stale' || videoJob?.status === 'failed'
                    ? 'Render MP4 again'
                    : 'Render MP4'}
            </button>
            <button
              type="button"
              className="ghost"
              disabled={!approved || exportingSrt}
              title={approved ? 'Download aligned .srt subtitles' : 'Approve this video brief before exporting subtitles'}
              onClick={exportSrt}
            >
              {exportingSrt ? 'Preparing .SRT…' : 'Download .SRT Subtitles'}
            </button>
          </div>
          {!approved && <p className="note">Approve this video brief before rendering or exporting subtitles.</p>}
          {videoJob?.status === 'processing' && <p role="status">Rendering your clip…</p>}
          {videoJob?.status === 'downloading' && <p role="status">Saving the generated MP4…</p>}
          {videoJob?.status === 'failed' && <p className="err" role="alert">{videoJob.error}</p>}
          {videoJob?.status === 'stale' && <p className="note">The brief changed after this render. Approve the revised brief to generate a new clip.</p>}
          {videoError && <p className="err" role="alert">{videoError}</p>}
          {videoPollError && (
            <div>
              <p className="err" role="alert">{videoPollError}</p>
              <button className="ghost" onClick={() => setVideoPollError('')}>Retry status check</button>
            </div>
          )}
          {videoJob?.status === 'completed' && videoUrl && (
            <div className="video-preview">
              <video controls playsInline src={videoUrl}>Your browser does not support video playback.</video>
              <a className="button-link" href={videoUrl} download={`formax-${videoJob.video_job_id.slice(0, 8)}.mp4`}>
                Download MP4
              </a>
            </div>
          )}
        </section>
      )}

      <footer>
        <button
          className="ghost"
          disabled={saving || !canEditThisCard}
          onClick={() => (editing ? finishEditing() : setEditing(true))}
        >
          {saving
            ? 'Saving…'
            : editing
              ? (canReview ? 'Save changes' : 'Save & Resubmit')
              : (!canReview && o.review_status === 'changes_requested' ? 'Revise & Resubmit' : 'Edit')}
        </button>
        {canReview && (
          <>
            <button className="ghost" disabled={editing || approved} onClick={approve}>Approve</button>
            {o.output_id && (
              <>
                <button
                  type="button"
                  className="ghost"
                  disabled={editing}
                  onClick={() => setReviewAction((a) => (a === 'changes_requested' ? null : 'changes_requested'))}
                >
                  Request Changes
                </button>
                <button
                  type="button"
                  className="ghost danger-ghost"
                  disabled={editing || o.review_status === 'rejected'}
                  onClick={() => setReviewAction((a) => (a === 'rejected' ? null : 'rejected'))}
                >
                  Reject
                </button>
              </>
            )}
          </>
        )}
        <div className="export-actions" aria-label="Export formats">
          {o.output_type === 'presentation' && (
            <button
              disabled={!canReview || !approved || exportingPptx}
              title={approved ? 'Download a PowerPoint presentation' : 'Approve the draft before exporting'}
              onClick={exportPptx}
            >
              {exportingPptx ? 'Creating PPTX…' : 'PPTX'}
            </button>
          )}
          <button disabled={!canReview || !approved} title={approved ? '' : 'Approve the draft before exporting'} onClick={() => exportDraft('txt')}>TXT</button>
          <button disabled={!canReview || !approved} title={approved ? '' : 'Approve the draft before exporting'} onClick={() => exportDraft('md')}>Markdown</button>
          <button disabled={!canReview || !approved} title={approved ? '' : 'Approve the draft before exporting'} onClick={() => exportDraft('json')}>JSON</button>
        </div>
      </footer>
    </article>
  );
}

export default function Results({
  outputs,
  accessToken = '',
  canReview = true,
  canResubmit = false,
  generationMode = '',
  sourceText = '',
  missingInformation = [],
  onOutputUpdated = null,
}) {
  return (
    <section className="results" aria-labelledby="res-h">
      <h2 id="res-h">Review drafts</h2>
      <p className="note">
        {generationMode === 'gemini'
          ? 'AI-assisted draft (Gemini). Review all claims before approval; nothing is published automatically.'
          : generationMode === 'local_llm'
              ? 'Local AI-assisted draft (Ollama). Review all claims before approval; nothing leaves your network automatically.'
          : generationMode === 'template_fallback'
              ? 'Gemini is temporarily busy. Template drafts are English and may only partially reflect tone, objective, or detail settings; review them before approval.'
          : generationMode === 'template'
              ? 'Template draft (no AI provider configured). Templates are English and may only partially reflect tone, objective, or detail settings; review and edit before approval.'
            : generationMode === 'mixed'
                ? 'Some drafts use AI and others use English templates, which may only partially reflect tone, objective, or detail settings. Review all claims before approval.'
            : 'Demo data only. Nothing is published automatically.'}
      </p>

      {missingInformation?.length > 0 && (
        <div className="missing-banner" role="region" aria-label="Missing source information">
          <strong>Missing source details flagged before review:</strong>
          <ul>
            {missingInformation.map((item, idx) => <li key={idx}>{item}</li>)}
          </ul>
        </div>
      )}

      <div className="outs">{outputs.map((o, i) => (
        <Card
          key={o.output_id || `${o.output_type}-${i}`}
          initial={o}
          accessToken={accessToken}
          canReview={canReview}
          canResubmit={canResubmit}
          sourceText={sourceText}
          missingInformation={missingInformation}
          onOutputUpdated={onOutputUpdated}
        />
      ))}</div>
    </section>
  );
}
