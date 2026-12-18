const API = '';
const ROLE = 'ceo';
const ACTOR = 'ceo-web';
const chatLog = document.getElementById('chat-log');
const form = document.getElementById('chat-form');
const input = document.getElementById('question');
const mic = document.getElementById('mic');
const voiceNote = document.getElementById('voice-note');

function escapeHtml(value) {
  return String(value == null ? '' : value).replace(/[&<>'"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' }[c]));
}

function scrollToEnd() { chatLog.scrollTop = chatLog.scrollHeight; }

function addUserBubble(question) {
  const bubble = document.createElement('article');
  bubble.className = 'bubble user';
  bubble.innerHTML = '<p class="bubble-text">' + escapeHtml(question) + '</p>';
  chatLog.appendChild(bubble);
  scrollToEnd();
}

function addAssistantBubble(result) {
  const bubble = document.createElement('article');
  bubble.className = 'bubble assistant';
  const lines = Array.isArray(result.lines) ? result.lines : [];
  const unknowns = Array.isArray(result.unknowns) ? result.unknowns : [];
  const evidence = result.evidence || {};
  const tools = Array.isArray(evidence.tools) ? evidence.tools : [];
  const counts = evidence.counts && typeof evidence.counts === 'object' ? Object.entries(evidence.counts) : [];
  const suggestions = Array.isArray(result.suggestions) ? result.suggestions : [];

  let html = '<p class="bubble-text">' + escapeHtml(result.answer || 'Not recorded.') + '</p>';
  if (lines.length > 1) {
    html += '<ul class="bubble-lines">' + lines.slice(1).map(line => '<li>' + escapeHtml(line) + '</li>').join('') + '</ul>';
  }
  if (unknowns.length) {
    html += '<p class="unknown-note">Unknown (not zero): ' + escapeHtml(unknowns.join(', ')) + '</p>';
  }
  html += '<details class="evidence"><summary>Where this came from</summary><ul>' +
    '<li>Intent: ' + escapeHtml(result.intent || 'Not recorded') + '</li>' +
    '<li>Tools: ' + escapeHtml(tools.join(', ') || 'None') + '</li>' +
    '<li>Sources: ' + escapeHtml((evidence.sources || []).join(', ') || 'Not recorded') + '</li>' +
    counts.map(([key, value]) => '<li>' + escapeHtml(key.replace(/_/g, ' ')) + ': ' + escapeHtml(value) + '</li>').join('') +
    '<li>Generated: ' + escapeHtml(evidence.generated_at || 'Not recorded') + '</li>' +
    '<li>Read-only answer; it is not an approval, posting or payment.</li>' +
    '</ul></details>';
  if (suggestions.length) {
    html += '<div class="suggestions">' + suggestions.map(question =>
      '<button type="button" class="chip" data-question="' + escapeHtml(question) + '">' + escapeHtml(question) + '</button>'
    ).join('') + '</div>';
  }
  html += '<div class="bubble-actions"><button type="button" class="icon-btn speak" title="Read aloud" aria-label="Read aloud">🔊</button></div>';
  bubble.innerHTML = html;

  const spoken = [result.answer || ''].concat(lines.slice(1)).join('. ');
  bubble.querySelector('.speak').addEventListener('click', () => {
    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel();
      window.speechSynthesis.speak(new SpeechSynthesisUtterance(spoken));
    }
  });
  chatLog.appendChild(bubble);
  scrollToEnd();
}

function addErrorBubble(message) {
  const bubble = document.createElement('article');
  bubble.className = 'bubble assistant error';
  bubble.innerHTML = '<p class="bubble-text">' + escapeHtml(message) + '</p>';
  chatLog.appendChild(bubble);
  scrollToEnd();
}

async function ask(question) {
  const text = String(question || '').trim();
  if (!text) return;
  addUserBubble(text);
  input.value = '';
  input.disabled = true;
  try {
    const response = await fetch(API + '/v1/executive/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Role': ROLE, 'X-Actor': ACTOR },
      body: JSON.stringify({ question: text }),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail || body);
      throw new Error(detail);
    }
    addAssistantBubble(body);
  } catch (error) {
    addErrorBubble('Could not answer: ' + (error && error.message ? error.message : String(error)));
  } finally {
    input.disabled = false;
    input.focus();
  }
}

form.addEventListener('submit', event => { event.preventDefault(); ask(input.value); });

chatLog.addEventListener('click', event => {
  const chip = event.target.closest('[data-question]');
  if (chip) ask(chip.dataset.question);
});

// Voice input via the browser Speech API; text always works as a fallback.
const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
if (!SpeechRecognition) {
  mic.disabled = true;
  voiceNote.hidden = false;
} else {
  const recognition = new SpeechRecognition();
  recognition.lang = 'en-PH';
  recognition.interimResults = false;
  recognition.maxAlternatives = 1;
  mic.addEventListener('click', () => {
    try { recognition.start(); mic.classList.add('listening'); } catch (error) { /* already listening */ }
  });
  recognition.addEventListener('result', event => {
    const transcript = event.results[0][0].transcript;
    input.value = transcript;
    ask(transcript);
  });
  recognition.addEventListener('end', () => mic.classList.remove('listening'));
  recognition.addEventListener('error', () => mic.classList.remove('listening'));
}
