const input = document.getElementById('voice-input');
const card = document.getElementById('voice-card');
const result = document.getElementById('voice-result');
const output = document.getElementById('voice-output');
const preview = document.getElementById('voice-preview');
const reset = document.getElementById('voice-reset');
const state = document.getElementById('voice-state');
let previewUrl;

fetch('/api/status').then(response => response.json()).then(status => {
  const label = document.getElementById('voice-device');
  label.innerHTML = status.audio_dependencies_installed
    ? `<span class="status-dot"></span> ${status.cuda ? 'LOCAL GPU READY' : 'LOCAL CPU READY'} · ${escapeHtml(status.device)}`
    : '<span class="status-dot" style="background:#e49a71"></span> SETUP NEEDED · RUN .\\setup.ps1';
}).catch(() => { document.getElementById('voice-device').textContent = 'LOCAL SERVER OFFLINE'; });

input.addEventListener('change', () => analyze(input.files[0]));
reset.addEventListener('click', () => {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = undefined;
  input.value = '';
  result.hidden = true;
  card.hidden = false;
  output.replaceChildren();
});

async function analyze(file) {
  if (!file) return;
  if (file.size > 100 * 1024 * 1024) return showError('This audio file is larger than 100 MB. Choose a smaller file.');
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = URL.createObjectURL(file);
  const player = document.createElement('audio');
  player.controls = true;
  player.src = previewUrl;
  player.setAttribute('aria-label', 'Selected speech audio');
  preview.replaceChildren(player);
  document.getElementById('voice-title').textContent = `Checking ${file.name}`;
  document.getElementById('voice-message').textContent = 'Sending audio to the local model. First use may download about 380 MB of voice-model weights; this may take a few minutes.';
  document.getElementById('voice-state').hidden = false;
  output.hidden = true;
  output.replaceChildren();
  card.hidden = true;
  result.hidden = false;
  result.scrollIntoView({ behavior: 'smooth', block: 'start' });
  const body = new FormData();
  body.append('file', file);
  try {
    const response = await fetch('/api/analyze-audio', { method: 'POST', body });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Voice analysis could not be completed.');
    showResult(data);
  } catch (error) {
    showError(error.message || 'The local voice model could not analyze this audio.');
  }
}

function showResult(data) {
  document.getElementById('voice-state').hidden = true;
  output.hidden = false;
  const average = Math.round(data.fake_score * 100);
  const peak = Math.round(data.peak_fake_score * 100);
  const mixed = data.verdict.toLowerCase().includes('mixed segment');
  const resultClass = mixed ? 'inconclusive' : average >= 75 ? 'likely_manipulated' : average >= 45 ? 'inconclusive' : '';
  const bars = data.segment_scores.map((score, index) => {
    const percent = Math.round(score * 100);
    const time = formatTime(data.timestamps[index]);
    return `<span class="audio-score-bar ${percent >= 75 ? 'high' : percent >= 45 ? 'mid' : ''}" style="height:${Math.max(7, percent)}%" title="${time}: ${percent} model score" aria-label="At ${time}, ${percent} model score"></span>`;
  }).join('');
  output.innerHTML = `<div class="result-summary ${resultClass}">
    <div class="eyebrow"><span class="eyebrow-line"></span> LOCAL VOICE MODEL · ${escapeHtml(data.device)}</div>
    <h3>${escapeHtml(data.verdict)}</h3>
    <div class="prob-row"><span class="prob-value">${average}%</span><span class="prob-label">Mean model score · not a calibrated probability</span></div>
    <div class="meter" role="meter" aria-label="Mean model score" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${average}"><span style="width:${average}%"></span></div>
    <p>Scored ${data.segments_scanned} four-second audio segments across ${formatTime(data.duration_scanned)}. Highest segment model score: <strong>${peak}%</strong>.</p>
    <div class="audio-score-timeline" aria-label="Segment-level synthetic voice signals">${bars}</div>
    <div class="timeline-labels"><span>Start</span><span>End</span></div>
    <p class="model-caveat">${escapeHtml(data.score_note)}</p>
  </div>`;
}

function showError(message) {
  document.getElementById('voice-state').hidden = true;
  output.hidden = false;
  output.innerHTML = `<div class="error-note">${escapeHtml(message)}</div>`;
}

function formatTime(value) {
  const seconds = Math.max(0, Math.floor(Number(value) || 0));
  return `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`;
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]);
}
