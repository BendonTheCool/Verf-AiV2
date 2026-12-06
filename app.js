const input = document.getElementById('file-input');
const zone = document.getElementById('drop-zone');
const browse = document.getElementById('browse');
const result = document.getElementById('result');
const title = document.getElementById('result-title');
const preview = document.getElementById('preview');
const state = document.getElementById('analysis-state');
const progressBar = document.getElementById('analysis-progress');
const progressMessage = document.getElementById('progress-message');
const output = document.getElementById('analysis-output');
const reset = document.getElementById('reset');
const downloadReport = document.getElementById('download-report');
const scanMode = document.getElementById('scan-mode');
const linkForm = document.getElementById('link-form');
const linkInput = document.getElementById('media-link');
const linkSubmit = document.getElementById('link-submit');
let activeUrl;
let activeRequest;
let progressTimer;
let activeJobId;
let activeFileName = '';
let lastResult;
let activeLinkAnalysis = false;
const pageMode = document.body.dataset.page || 'video';
const linkDivider = document.querySelector('.upload-divider');
if (pageMode === 'video') {
  input.accept = 'video/mp4,video/webm,video/quicktime,video/x-matroska,video/x-msvideo';
  linkForm.hidden = true;
  linkDivider.hidden = true;
  document.querySelector('#scan-option label').textContent = 'Video scan depth';
} else if (pageMode === 'photo') {
  input.accept = 'image/jpeg,image/png,image/webp,image/bmp';
  linkForm.hidden = true;
  linkDivider.hidden = true;
  document.getElementById('scan-option').hidden = true;
} else if (pageMode === 'links') {
  zone.hidden = true;
  linkDivider.hidden = true;
  document.getElementById('scan-option').querySelector('label').textContent = 'Video scan depth';
}
if (pageMode !== 'links') {
  const statusLabel = document.querySelector('.upload-foot > span:last-child');
  if (statusLabel) statusLabel.textContent = pageMode === 'photo' ? 'Photo' : 'Video';
}

fetch('api/status')
  .then(response => response.json())
  .then(status => {
    const badge = document.getElementById('device-status');
    const limits = status.scan_limits;
    if (limits) {
      const fmt = value => Number(value).toLocaleString('en-US');
      const options = document.querySelectorAll('#scan-mode option');
      if (options[0]) options[0].textContent = `Standard · up to ${fmt(limits.standard)} frames`;
      if (options[1]) options[1].textContent = `Thorough · up to ${fmt(limits.thorough)} frames`;
      const scanFact = document.querySelectorAll('.limits-side strong')[1];
      if (scanFact) scanFact.textContent = `Standard ${fmt(limits.standard)} · Thorough ${fmt(limits.thorough)} frames max`;
    }
    const where = status.hosted ? 'SERVER' : 'LOCAL';
    if (!status.model_installed) {
      badge.innerHTML = status.hosted
        ? '<span class="status-dot" style="background:#c59151"></span> MODEL DOWNLOADS ON FIRST USE'
        : '<span class="status-dot" style="background:#c59151"></span> MODEL SETUP NEEDED';
      return;
    }
    const color = status.cuda ? '#78a98a' : '#c59151';
    badge.innerHTML = `<span class="status-dot" style="background:${color}"></span> ${where} ${status.cuda ? 'GPU' : 'CPU'} READY · ${escapeHtml(status.device)}`;
  })
  .catch(() => { document.getElementById('device-status').textContent = 'LOCAL SERVER OFFLINE'; });

function selectFile(file) {
  if (!file) return;
  stopCurrentRequest();
  const photo = file.type.startsWith('image/');
  const video = file.type.startsWith('video/');
  if (!photo && !video) return showError('Choose a supported photo or video file.');
  if (pageMode === 'photo' && !photo) return showError('This page checks photos. Open Video to analyze a video clip.');
  if (pageMode === 'video' && !video) return showError('This page checks videos. Open Photo to analyze a still image.');
  if (file.size > 100 * 1024 * 1024) return showError('This file is larger than 100 MB. Choose a smaller file.');

  activeFileName = file.name;
  lastResult = undefined;
  activeLinkAnalysis = false;
  downloadReport.hidden = true;

  result.hidden = false;
  document.getElementById('upload-card').hidden = true;
  result.scrollIntoView({ behavior: 'smooth', block: 'start' });
  title.textContent = photo ? 'Checking your photo' : 'Checking your video';
  preview.replaceChildren();
  if (activeUrl) URL.revokeObjectURL(activeUrl);
  activeUrl = URL.createObjectURL(file);
  const media = document.createElement(photo ? 'img' : 'video');
  media.src = activeUrl;
  media.alt = photo ? 'Selected photo' : 'Selected video';
  if (video) { media.controls = true; media.muted = true; media.playsInline = true; }
  preview.append(media);
  state.hidden = false;
  progressBar.value = 0;
  progressMessage.textContent = photo ? 'Uploading photo to the local analyzer…' : 'Uploading video to the local analyzer…';
  output.hidden = true;
  output.replaceChildren();
  reset.disabled = true;

  const jobId = crypto.randomUUID();
  activeJobId = jobId;
  const body = new FormData();
  body.append('file', file);
  body.append('job_id', jobId);
  body.append('scan_mode', scanMode.value);
  sendAnalysis(body, jobId, 'api/analyze');
}

function submitLink(event) {
  event.preventDefault();
  const link = linkInput.value.trim();
  let parsed;
  try { parsed = new URL(link); }
  catch { return showError('Paste a complete YouTube, X, Instagram, Facebook, or TikTok video URL.'); }
  if (!['http:', 'https:'].includes(parsed.protocol)) return showError('Use an http or https public video link.');

  stopCurrentRequest();
  activeLinkAnalysis = true;
  activeFileName = `${parsed.hostname}-linked-video`;
  lastResult = undefined;
  downloadReport.hidden = true;
  result.hidden = false;
  document.getElementById('upload-card').hidden = true;
  result.scrollIntoView({ behavior: 'smooth', block: 'start' });
  title.textContent = 'Checking the linked video';
  if (activeUrl) URL.revokeObjectURL(activeUrl);
  activeUrl = undefined;
  preview.replaceChildren();
  const linkCard = document.createElement('div');
  linkCard.className = 'link-preview';
  const sourceLabel = document.createElement('span');
  sourceLabel.className = 'link-preview-label';
  sourceLabel.textContent = `${parsed.hostname} · PUBLIC VIDEO`;
  const sourceTitle = document.createElement('strong');
  sourceTitle.textContent = 'A temporary local copy will be analyzed';
  const sourceAnchor = document.createElement('a');
  sourceAnchor.href = parsed.href;
  sourceAnchor.target = '_blank';
  sourceAnchor.rel = 'noopener noreferrer';
  sourceAnchor.textContent = 'Open original post ↗';
  linkCard.append(sourceLabel, sourceTitle, sourceAnchor);
  preview.append(linkCard);
  state.hidden = false;
  progressBar.value = 0;
  progressMessage.textContent = 'Connecting to the public video…';
  output.hidden = true;
  output.replaceChildren();
  reset.disabled = true;
  linkSubmit.disabled = true;

  const jobId = crypto.randomUUID();
  activeJobId = jobId;
  const body = new FormData();
  body.append('url', link);
  body.append('job_id', jobId);
  body.append('scan_mode', scanMode.value);
  sendAnalysis(body, jobId, 'api/analyze-link');
}

function sendAnalysis(body, jobId, endpoint) {
  const request = new XMLHttpRequest();
  activeRequest = request;
  request.open('POST', endpoint);
  request.timeout = 15 * 60 * 1000;
  linkSubmit.disabled = true;
  request.upload.addEventListener('progress', event => {
    if (!event.lengthComputable) return;
    const percent = Math.round(event.loaded / event.total * 100);
    progressBar.value = percent * 0.18;
    progressMessage.textContent = activeLinkAnalysis
      ? (percent < 100 ? `Sending link to this computer… ${percent}%` : 'Link received. Fetching the public video…')
      : (percent < 100 ? `Sending file to this computer… ${percent}%` : 'Upload complete. Preparing the local model…');
  });
  request.upload.addEventListener('load', () => startProgressPolling(jobId));
  request.addEventListener('load', () => {
    if (activeRequest !== request) return;
    stopProgressPolling();
    activeRequest = null;
    reset.disabled = false;
    linkSubmit.disabled = false;
    let data;
    try { data = JSON.parse(request.responseText); }
    catch { return showError(`Local analysis failed (HTTP ${request.status}). Check server-error.log.`); }
    if (request.status < 200 || request.status >= 300) return showError(data.detail || 'Analysis failed.');
    showResult(data);
  });
  request.addEventListener('error', () => { if (activeRequest === request) finishRequestError('Could not reach the local analysis service. Check that Verif-AI is running.'); });
  request.addEventListener('timeout', () => { if (activeRequest === request) finishRequestError('Analysis took too long. Try a shorter video.'); });
  request.addEventListener('abort', () => { if (activeRequest === request) finishRequestError('Analysis was interrupted.'); });
  request.send(body);
}

function startProgressPolling(jobId) {
  stopProgressPolling();
  const update = async () => {
    if (activeJobId !== jobId) return;
    try {
      const response = await fetch(`api/progress/${encodeURIComponent(jobId)}`, { cache: 'no-store' });
      if (!response.ok) return;
      const data = await response.json();
      if (activeJobId !== jobId) return;
      progressMessage.textContent = data.message || 'Analyzing locally…';
      if (data.phase === 'downloading') {
        progressBar.value = data.total > 0
          ? 18 + Math.round(Math.min(1, data.completed / data.total) * 23)
          : Math.max(progressBar.value, 22);
      } else if (data.phase === 'scanning' && data.total > 0) {
        const start = activeLinkAnalysis ? 42 : 18;
        const span = activeLinkAnalysis ? 55 : 80;
        progressBar.value = start + Math.round(data.completed / data.total * span);
      } else if (data.total > 0) {
        progressBar.value = activeLinkAnalysis ? Math.max(progressBar.value, 42) : 18 + Math.round(data.completed / data.total * 80);
      } else if (data.phase === 'loading' || data.phase === 'analyzing' || data.phase === 'queued') {
        progressBar.value = Math.max(progressBar.value, 20);
      }
    } catch { /* The analysis response still carries the final outcome. */ }
  };
  update();
  progressTimer = window.setInterval(update, 700);
}

function stopProgressPolling() {
  if (progressTimer) window.clearInterval(progressTimer);
  progressTimer = undefined;
}

function stopCurrentRequest() {
  stopProgressPolling();
  activeJobId = undefined;
  const request = activeRequest;
  activeRequest = null;
  if (request && request.readyState !== XMLHttpRequest.DONE) request.abort();
}

function finishRequestError(message) {
  stopProgressPolling();
  activeRequest = null;
  reset.disabled = false;
  linkSubmit.disabled = false;
  showError(message);
}

function formatTime(seconds) {
  const whole = Math.floor(Number(seconds) || 0);
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  const clock = `${String(minutes).padStart(hours ? 2 : 1, '0')}:${String(whole % 60).padStart(2, '0')}`;
  return hours ? `${hours}:${clock}` : clock;
}

function reviewMoments(frames, timestamps) {
  const scored = frames.map((score, index) => ({
    score: Number(score),
    time: Number(timestamps[index] ?? index),
    index
  })).filter(item => Number.isFinite(item.score) && Number.isFinite(item.time));
  if (!scored.length) return [];

  // Combine adjacent high-scoring samples into one moment so a burst does not
  // fill the list with neighboring frames from the same event.
  const flagged = scored.filter(item => item.score >= 0.8);
  const candidates = flagged.length ? flagged : [...scored].sort((a, b) => b.score - a.score);
  const groups = [];
  for (const item of candidates) {
    const group = groups[groups.length - 1];
    if (flagged.length && group && item.time - group.lastTime <= 1.25) {
      group.lastTime = item.time;
      if (item.score > group.peak.score) group.peak = item;
    } else {
      groups.push({ lastTime: item.time, peak: item });
    }
  }
  if (flagged.length) return groups.map(group => group.peak).sort((a, b) => b.score - a.score).slice(0, 5);

  const picks = [];
  for (const item of candidates) {
    if (picks.every(pick => Math.abs(pick.time - item.time) >= 1)) picks.push(item);
    if (picks.length === 3) break;
  }
  return picks;
}

function showResult(data) {
  lastResult = data;
  if (data.source_title) activeFileName = data.source_title;
  downloadReport.hidden = false;
  state.hidden = true;
  output.hidden = false;
  const probability = Math.round(data.fake_probability * 100);
  const maxFrame = Math.round((data.max_frame_probability ?? data.fake_probability) * 100);
  const isVideo = data.media_type === 'video';
  const frames = data.frame_probabilities || [];
  const timestamps = data.timestamps || [];
  const moments = reviewMoments(frames, timestamps);
  const binCount = Math.min(frames.length, 250);
  const ticks = Array.from({ length: binCount }, (_, bin) => {
    const start = Math.floor(bin * frames.length / binCount);
    const end = Math.max(start + 1, Math.floor((bin + 1) * frames.length / binCount));
    let peakIndex = start;
    for (let i = start + 1; i < end; i++) if (frames[i] > frames[peakIndex]) peakIndex = i;
    const value = frames[peakIndex];
    const level = value >= 0.8 ? 'high' : value >= 0.2 ? 'mid' : 'low';
    const time = Number(timestamps[peakIndex] ?? peakIndex);
    const percent = Math.round(value * 100);
    const markerLabel = `Peak ${percent}% near ${formatTime(time)}`;
    return data.source_url
      ? `<span class="frame-tick ${level}" title="${markerLabel}" role="img" aria-label="${markerLabel}"></span>`
      : `<button type="button" class="frame-tick ${level}" data-time="${time}" title="${markerLabel}" aria-label="Jump to ${formatTime(time)}, peak frame score ${percent} percent"></button>`;
  }).join('');
  const highFrames = frames.filter(value => value >= 0.8).length;
  const localizedSignal = data.localized_signal;
  const localizedNote = localizedSignal
    ? `<p class="localized-signal-note"><strong>Localized high-signal burst:</strong> ${localizedSignal.frames} sampled frames scored at least 80% (average ${Math.round(localizedSignal.mean_score * 100)}%) from ${formatTime(localizedSignal.start_seconds)} to ${formatTime(localizedSignal.end_seconds)}. The whole-video mean is ${probability}%; inspect this segment in the source.</p>`
    : '';
  const sourceNote = data.source_url
    ? `<p class="source-note">Fetched from ${escapeHtml(data.source_platform || 'the linked platform')}: <a href="${escapeHtml(data.source_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(data.source_title || data.source_url)} ↗</a></p>`
    : '';
  if (data.source_url) {
    const sourceCard = preview.querySelector('.link-preview');
    if (sourceCard) {
      const label = sourceCard.querySelector('.link-preview-label');
      const sourceTitle = sourceCard.querySelector('strong');
      if (label) label.textContent = `${data.source_platform || 'PUBLIC VIDEO'} · ANALYZED ON THIS DEVICE`;
      if (sourceTitle && data.source_title) sourceTitle.textContent = data.source_title;
    }
  }
  const momentRows = moments.map(item => `<li>${data.source_url
    ? `<div class="moment-link moment-static"><span class="moment-time">${formatTime(item.time)}</span><span class="moment-score">${Math.round(item.score * 100)}%</span><span class="moment-action">Review on original</span></div>`
    : `<button class="moment-link" type="button" data-time="${item.time}"><span class="moment-time">${formatTime(item.time)}</span><span class="moment-score">${Math.round(item.score * 100)}%</span><span class="moment-action">Jump to frame ↗</span></button>`}</li>`).join('');
  title.textContent = isVideo ? 'Your video signal' : 'Your photo signal';
  const caveat = '<p class="model-caveat">This research detector was trained for the DFDC benchmark. Its score is an estimate, not proof; edits and generators outside its training data may be missed.</p>';
  output.innerHTML = `
    <div class="result-summary ${escapeHtml(data.zone)}">
      <div class="eyebrow"><span class="eyebrow-line"></span> LOCAL MODEL · ${escapeHtml(data.device)}</div>
      <h3>${escapeHtml(data.verdict)}</h3>
      ${sourceNote}
      <div class="prob-row"><span class="prob-value">${probability}%</span><span class="prob-label">${isVideo ? 'Whole-video mean DFDC score' : 'DFDC model score'} · not a calibrated probability</span></div>
      <div class="meter" role="meter" aria-label="DFDC model score" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${probability}"><span style="width:${probability}%"></span></div>
      ${localizedNote}
      ${isVideo ? `<p>Scored ${data.frames_sampled} face frames across ${data.video_frames} total frames. ${highFrames} frames scored 80% or higher; highest frame score: <strong>${maxFrame}%</strong>.</p><div class="frame-timeline" aria-label="Frame-level manipulation scores">${ticks}</div><div class="timeline-labels"><span>First analyzed frame</span><span>Last analyzed frame</span></div><div class="timeline-legend"><span><i class="legend-low"></i> Lower signal</span><span><i class="legend-mid"></i> Uncertain signal</span><span><i class="legend-high"></i> Higher signal</span></div><p class="timeline-hint">${data.source_url ? 'Frame colors show scores across the linked video; use the listed timestamps to review the original post.' : 'Select a marker to seek the video to the highest-scoring frame in that interval.'}</p><div class="moments-panel"><div class="moments-heading"><h4>${highFrames ? 'High-signal moments to review' : 'Highest-scoring moments to review'}</h4><span>${highFrames ? '80%+ frame scores' : 'No frames reached 80%'}</span></div><ol class="moment-list">${momentRows || '<li class="moment-empty">No frame moments are available.</li>'}</ol><p class="timeline-hint">These are the strongest model signals, not confirmed edits. ${data.source_url ? 'Use the timestamps with the source video.' : 'Select a time to inspect the video yourself.'}</p></div>` : '<p>Analyzed one face crop with the same frame detector. A still photo has no temporal signal.</p>'}
      ${caveat}
    </div>`;
  if (isVideo) {
    const video = preview.querySelector('video');
    output.querySelectorAll('button.frame-tick, button.moment-link').forEach(tick => {
      tick.addEventListener('click', () => {
        if (video) video.currentTime = Number(tick.dataset.time);
        output.querySelectorAll('.active').forEach(active => active.classList.remove('active'));
        tick.classList.add('active');
      });
    });
  }
}

function saveReport() {
  if (!lastResult) return;
  const data = lastResult;
  const frames = data.frame_probabilities || [];
  const timestamps = data.timestamps || [];
  const report = {
    application: 'Verif-AI',
    generated_at: new Date().toISOString(),
    file_name: activeFileName,
    media_type: data.media_type,
    source_platform: data.source_platform,
    source_url: data.source_url,
    source_title: data.source_title,
    result: data.verdict,
    zone: data.zone,
    model_score: data.fake_probability,
    score_interpretation: 'Raw DFDC whole-video mean; not a calibrated real-world probability. A localized high-frame burst is reported separately when present.',
    model: data.model_name,
    model_revision: data.model_revision,
    device: data.device,
    face_frames_scored: data.frames_sampled,
    video_frames: data.video_frames,
    scan_frame_limit: data.scan_limit,
    maximum_frame_score: data.max_frame_probability,
    mean_frame_score: data.mean_frame_probability,
    localized_high_signal: data.localized_signal || null,
    frame_scores: frames.map((score, index) => ({ timestamp_seconds: timestamps[index] ?? index, score })),
    limitation: 'Automated media analysis can be wrong. This report is a screening aid, not proof of authenticity.',
    privacy: 'The report contains analysis metadata only; the uploaded media is not included.'
  };
  const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  const baseName = (activeFileName || 'Verif-AI-report').replace(/\.[^.]+$/, '').replace(/[^a-z0-9_-]+/gi, '-').replace(/^-+|-+$/g, '').slice(0, 70) || 'Verif-AI-report';
  link.href = url;
  link.download = `${baseName}-Verif-AI-report.json`;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function showError(message) {
  lastResult = undefined;
  downloadReport.hidden = true;
  reset.disabled = false;
  result.hidden = false;
  document.getElementById('upload-card').hidden = true;
  title.textContent = 'We couldn’t analyze this file';
  state.hidden = true;
  output.hidden = false;
  output.innerHTML = `<div class="error-note">${escapeHtml(message)}</div>`;
  result.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, char => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[char]);
}

function clear() {
  stopCurrentRequest();
  activeJobId = undefined;
  reset.disabled = false;
  if (activeUrl) URL.revokeObjectURL(activeUrl);
  activeUrl = undefined;
  input.value = '';
  activeFileName = '';
  lastResult = undefined;
  activeLinkAnalysis = false;
  linkForm.reset();
  linkSubmit.disabled = false;
  downloadReport.hidden = true;
  result.hidden = true;
  document.getElementById('upload-card').hidden = false;
  state.hidden = false;
  output.hidden = true;
  document.getElementById('upload-card').scrollIntoView({ behavior: 'smooth', block: 'center' });
}

browse.addEventListener('click', event => { event.stopPropagation(); input.click(); });
linkForm.addEventListener('submit', submitLink);
zone.addEventListener('click', event => { if (!event.target.closest('button')) input.click(); });
zone.addEventListener('keydown', event => {
  if (event.target !== zone || !['Enter', ' '].includes(event.key)) return;
  event.preventDefault();
  input.click();
});
input.addEventListener('change', () => selectFile(input.files[0]));
reset.addEventListener('click', clear);
downloadReport.addEventListener('click', saveReport);
for (const event of ['dragenter', 'dragover']) zone.addEventListener(event, e => { e.preventDefault(); zone.classList.add('dragover'); });
for (const event of ['dragleave', 'drop']) zone.addEventListener(event, e => { e.preventDefault(); zone.classList.remove('dragover'); });
zone.addEventListener('drop', event => selectFile(event.dataTransfer.files[0]));
