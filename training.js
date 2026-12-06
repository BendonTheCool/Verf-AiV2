const samples = [
  { src: '/training_samples/real_1.mp4', label: 'real' },
  { src: '/training_samples/real_2.mp4', label: 'real' },
  { src: '/training_samples/fake_1.mp4', label: 'fake' },
  { src: '/training_samples/fake_2.mp4', label: 'fake' }
];
const video = document.getElementById('game-video');
const buttons = [...document.querySelectorAll('[data-guess]')];
let deck = [];
let current;
let round = 0;
let correct = 0;
let answered = false;
let selectedGuess = null;
const revealButton = document.getElementById('game-reveal');

buttons.forEach(button => button.addEventListener('click', () => {
  if (answered || !current) return;
  selectedGuess = button.dataset.guess;
  buttons.forEach(item => {
    const selected = item === button;
    item.classList.toggle('selected', selected);
    item.setAttribute('aria-pressed', String(selected));
  });
  revealButton.disabled = false;
  revealButton.focus();
}));

revealButton.addEventListener('click', () => {
  if (answered || !current || !selectedGuess) return;
  answered = true;
  const wasCorrect = selectedGuess === current.label;
  const unsure = selectedGuess === 'unsure';
  if (wasCorrect) correct++;
  document.getElementById('game-score').textContent = `${correct} / ${round}`;
  const feedback = document.getElementById('game-feedback');
  feedback.hidden = false;
  feedback.className = `game-feedback ${unsure ? 'uncertain' : wasCorrect ? 'correct' : 'incorrect'}`;
  const answer = current.label === 'fake' ? 'manipulated' : 'real';
  const reaction = unsure ? 'It is okay to be unsure.' : wasCorrect ? 'Good call.' : 'That one was tricky.';
  feedback.innerHTML = `<span class="answer-kicker">PRACTICE ANSWER</span><strong>${answer === 'manipulated' ? 'Deepfake / manipulated' : 'Real'}.</strong><p>${reaction} These examples are for practice, not a reliable test of your instincts. Compression, lighting, and motion can fool the eye.</p>`;
  document.getElementById('game-next').hidden = false;
  buttons.forEach(item => { item.disabled = true; });
  revealButton.disabled = true;
  revealButton.hidden = true;
  video.pause();
  feedback.focus({ preventScroll: true });
  feedback.scrollIntoView({ behavior: 'smooth', block: 'center' });
});

document.getElementById('game-next').addEventListener('click', nextRound);

function nextRound() {
  if (!deck.length) deck = shuffle([...samples]);
  current = deck.pop();
  round++;
  answered = false;
  selectedGuess = null;
  video.src = current.src;
  video.load();
  document.getElementById('round-number').textContent = String(round).padStart(2, '0');
  document.getElementById('game-score').textContent = `${correct} / ${round - 1}`;
  document.getElementById('game-feedback').hidden = true;
  document.getElementById('game-next').hidden = true;
  revealButton.hidden = false;
  revealButton.disabled = true;
  buttons.forEach(item => {
    item.disabled = false;
    item.classList.remove('selected');
    item.setAttribute('aria-pressed', 'false');
  });
  document.getElementById('game-prompt').textContent = 'Do you think this video is real or manipulated?';
}

function shuffle(items) {
  for (let i = items.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [items[i], items[j]] = [items[j], items[i]];
  }
  return items;
}

nextRound();
