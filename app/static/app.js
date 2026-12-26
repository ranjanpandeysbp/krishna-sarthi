// The conversation lives only in this tab: nothing is stored in the browser or on the server.
const $ = id => document.getElementById(id);
const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
};

let turns = [];
let ctl = null;
const PROBLEM = 'The answer did not come through. Please try again.';

// Text is always inserted as text, never as HTML. [2.47] becomes a link to that verse.
function paint(box, text, ids, prefix) {
  box.replaceChildren(...text.trim().split(/\n\s*\n/).map(para => {
    const p = el('p');
    for (const part of para.split(/(\s?\[[\d.,;\s]+\])/)) {
      if (!/^\s?\[[\d.,;\s]+\]$/.test(part)) { p.append(part); continue; }
      for (const id of part.match(/\d+\.\d+/g) || []) {
        if (!ids.includes(id)) continue;
        const b = el('button', 'cite', id);
        b.type = 'button';
        b.setAttribute('aria-label', 'Show verse ' + id);
        b.onclick = () => $(prefix + id)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
        p.append(' ', b);
      }
    }
    return p;
  }));
}

function verseCard(v, prefix) {
  const card = el('article', 'verse');
  card.id = prefix + v.id;
  const sanskrit = el('p', 'sanskrit', v.sanskrit);
  sanskrit.lang = 'sa';
  card.append(el('h2', '', `Bhagavad Gita ${v.id}, spoken by ${v.speaker}`), sanskrit, el('p', 'latin', v.latin));
  if (v.meaning) card.append(el('p', '', v.meaning));
  return card;
}

function wisdomCard(w) {
  const card = el('article', 'wisdom');
  card.append(el('h3', '', w.source), el('p', '', w.text));
  return card;
}

function copyButton(text) {
  const b = el('button', 'copy', 'Copy answer');
  b.type = 'button';
  b.onclick = async () => {
    try { await navigator.clipboard.writeText(text); b.textContent = 'Copied'; }
    catch { b.textContent = 'Could not copy'; }
  };
  return b;
}

// Reading aloud and listening both use the browser's own speech features.
const synth = window.speechSynthesis;
synth?.getVoices(); // some browsers load the list only after it is first asked for
let endReading = null;

function stopReading() {
  const end = endReading;
  endReading = null;
  synth?.cancel();
  end?.();
}

const SCRIPTS = [
  [/[\u0900-\u097f]/, 'hi-IN'], [/[\u0980-\u09ff]/, 'bn-IN'], [/[\u0a00-\u0a7f]/, 'pa-IN'], [/[\u0a80-\u0aff]/, 'gu-IN'],
  [/[\u0b80-\u0bff]/, 'ta-IN'], [/[\u0c00-\u0c7f]/, 'te-IN'], [/[\u0c80-\u0cff]/, 'kn-IN'], [/[\u0d00-\u0d7f]/, 'ml-IN'],
];

function voiceFor(text) {
  const lang = SCRIPTS.find(([re]) => re.test(text))?.[1]
    || (/[a-z]/i.test(text) ? 'en-IN' : document.documentElement.lang);
  const all = synth.getVoices().map(v => [v, v.lang.replace('_', '-')]);
  const voice = (all.find(([, l]) => l === lang) || all.find(([, l]) => l.split('-')[0] === lang.split('-')[0]))?.[0];
  return { lang, voice, missing: all.length > 0 && !voice };
}

// Leaves out verse numbers, and the Latin spelling that follows a Hindi saying.
function spokenSource(source) {
  if (/[\u0900-\u097f]/.test(source)) source = source.replace(/\s*\([^)]*\)/, '');
  return source.replace(/\s\d[\d.-]*/g, '');
}

function listenButton(text, verses, others) {
  const b = el('button', 'copy', 'Listen');
  b.type = 'button';
  b.onclick = () => {
    const wasReading = b.textContent === 'Stop reading';
    stopReading();
    if (wasReading) return;
    stopListening();
    const parts = [text.replace(/\s?\[[\d.,;\s]+\]/g, ''), ...verses.flatMap(v => [v.sanskrit.replace(/[\d.।॥|]+/g, ' '), v.meaning]), ...others.flatMap(w => [spokenSource(w.source), w.text])]
      // Sentence by sentence, because some browsers cut off long passages.
      .flatMap(t => t.match(/[^.!?।\n]+[.!?।]*/g) || []).map(t => t.trim()).filter(t => /[\p{L}\p{N}]/u.test(t));
    const queue = parts.map(t => [t, voiceFor(t)]).filter(([, v]) => !v.missing).map(([t, v]) => {
      const u = new SpeechSynthesisUtterance(t);
      u.lang = v.lang;
      if (v.voice) u.voice = v.voice;
      u.rate = 0.95;
      return u;
    });
    if (!queue.length || voiceFor(text).missing) { b.textContent = 'No voice for this language on this device'; return; }
    const end = endReading = () => { b.textContent = 'Listen'; };
    const next = () => {
      if (endReading !== end) return;
      const u = queue.shift();
      if (!u) { stopReading(); return; }
      u.onend = next;
      u.onerror = () => {
        if (endReading !== end) return;
        stopReading();
        b.textContent = 'Could not read aloud';
      };
      synth.speak(u);
    };
    b.textContent = 'Stop reading';
    next();
  };
  return b;
}

const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let hearing = null;

function voiceMessage(text) {
  $('voice-msg').textContent = text;
  $('voice-msg').hidden = !text;
}

function stopListening() {
  const r = hearing;
  hearing = null;
  $('mic').setAttribute('aria-pressed', 'false');
  voiceMessage('');
  r?.abort();
}

function startListening() {
  stopReading();
  const r = hearing = new Recognition();
  const before = $('q').value.trim();
  r.lang = $('lang').value;
  r.interimResults = true;
  r.onresult = e => {
    if (hearing !== r) return;
    const heard = [...e.results].map(x => x[0].transcript).join(' ').trim();
    $('q').value = (before ? before + ' ' : '') + heard;
    $('q').value = $('q').value.slice(0, 2000);
    grow();
  };
  r.onerror = e => {
    if (hearing !== r) return;
    stopListening();
    voiceMessage({
      'not-allowed': 'Allow the microphone in your browser to speak your question.',
      'audio-capture': 'No microphone was found.',
      'no-speech': 'Nothing was heard. Tap the microphone and try again.',
      'language-not-supported': 'This browser cannot listen in that language.',
    }[e.error] || 'Listening did not work. Please type your question.');
  };
  r.onend = () => {
    if (hearing !== r) return;
    stopListening();
    $('q').focus();
  };
  $('mic').setAttribute('aria-pressed', 'true');
  voiceMessage('Listening… speak now');
  try { r.start(); } catch { r.onerror({}); }
}

if (Recognition) {
  $('mic').hidden = $('lang-box').hidden = false;
  const mine = navigator.language.split('-')[0];
  const match = [...$('lang').options].find(o => o.value.startsWith(mine + '-'));
  if (match) $('lang').value = match.value;
  // Tapping again stops the microphone but keeps the words heard so far.
  $('mic').addEventListener('click', () => { hearing ? hearing.stop() : startListening(); });
}
window.addEventListener('pagehide', () => { stopReading(); stopListening(); });

async function* lines(response) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = '';
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    const parts = buffer.split('\n');
    buffer = parts.pop();
    for (const line of parts) if (line) yield JSON.parse(line);
  }
}

async function ask(question) {
  question = question.trim();
  if (!question || ctl) return;
  stopReading();
  stopListening();
  const mine = ctl = new AbortController();
  const live = () => ctl === mine;
  $('hero').hidden = true;
  $('log').hidden = $('new').hidden = false;
  $('go').textContent = 'Stop';

  turns.push({ role: 'user', text: question });
  const prefix = `v${turns.length}-`;
  const me = el('div', 'me', question), ans = el('div', 'ans'), body = el('div');
  body.append(el('p', 'wait', 'Finding the verses that speak to this…'));
  ans.append(body);
  $('log').append(me, ans);
  me.scrollIntoView({ block: 'start' });

  let text = '', ids = [], verses = [], others = [], help = false, finished = false, problem = '';
  try {
    const response = await fetch('/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      // At most 9 messages, starting with a question.
      body: JSON.stringify({ messages: turns.slice(-9).map(t => ({ ...t, text: t.text.slice(0, 4000) })) }),
      signal: mine.signal,
    });
    if (!response.ok) {
      const detail = (await response.json().catch(() => ({}))).detail;
      throw Error(typeof detail === 'string' ? detail : PROBLEM);
    }
    for await (const e of lines(response)) {
      if (!live()) return;
      if (e.type === 'help') { help = true; ans.prepend($('help').content.cloneNode(true)); }
      else if (e.type === 'verses') ids = e.ids;
      else if (e.type === 'text') { text += e.text; paint(body, text, ids, prefix); }
      else if (e.type === 'verse') { verses.push(e); ans.append(verseCard(e, prefix)); }
      else if (e.type === 'wisdom') {
        if (others.at(-1)?.section !== e.section) ans.append(el('h2', 'more', e.section));
        others.push(e);
        ans.append(wisdomCard(e));
      }
      else if (e.type === 'error') problem = e.text;
      else if (e.type === 'done') finished = true;
    }
    if (!finished && !problem) problem = PROBLEM;
  } catch (e) {
    problem = mine.signal.aborted ? 'Stopped.' : e instanceof TypeError ? PROBLEM : e.message;
  }
  if (!live()) return;
  ctl = null;
  $('go').textContent = 'Ask';

  // The teachings go along too, so a follow-up question can refer to them.
  if (text) turns.push({ role: 'assistant', text: [text, ...others.map(w => `${w.source}: ${w.text}`)].join('\n\n') });
  if (problem) {
    if (!text) {
      showAsk(true); // the question goes back in the box
      turns.pop();
      body.replaceChildren();
      if (!$('q').value) { $('q').value = question; grow(); }
    }
    body.append(el('p', 'wait', problem));
  } else {
    const actions = el('div', 'actions');
    if (synth) actions.append(listenButton(text, verses, others));
    if (!help) actions.append(copyButton([text, ...verses.map(v => `Bhagavad Gita ${v.id}\n${v.sanskrit}\n${v.meaning}`), ...others.map(w => `${w.source}\n${w.text}`)].join('\n\n')));
    ans.append(actions);
  }
}

// Hides everything at the bottom of the page, to leave more room for reading.
function showAsk(open) {
  $('ask-box').hidden = !open;
  $('fold').setAttribute('aria-expanded', open);
  $('fold-text').textContent = open ? 'Hide' : 'Ask a question';
  if (open) grow(); else stopListening();
}
$('fold').addEventListener('click', () => showAsk($('ask-box').hidden));

function grow() {
  $('q').style.height = 'auto';
  $('q').style.height = $('q').scrollHeight + 4 + 'px';
}
$('q').addEventListener('input', grow);
$('q').addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    if (!ctl) $('form').requestSubmit();
  }
});
$('form').addEventListener('submit', e => {
  e.preventDefault();
  if (ctl) { ctl.abort(); return; }
  const question = $('q').value;
  $('q').value = '';
  grow();
  ask(question);
});
$('starters').addEventListener('click', e => {
  const b = e.target.closest('button');
  if (b) ask(b.textContent);
});
$('new').addEventListener('click', () => {
  stopReading();
  stopListening();
  const old = ctl;
  ctl = null;
  old?.abort();
  turns = [];
  $('log').replaceChildren();
  $('log').hidden = $('new').hidden = true;
  $('hero').hidden = false;
  $('go').textContent = 'Ask';
  $('q').value = '';
  grow();
});
