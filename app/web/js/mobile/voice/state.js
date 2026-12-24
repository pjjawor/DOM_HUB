/* Stan rozmowy na telefonie i to, co widac na karcie Mochi. */
import {$, esc} from '../../core/dom.js';

export const MV = {state: 'idle', words: [], rec: null, ws: null, ready: false, ctx: null, node: null, src: null, stream: null, lock: null,
  audioP: null, mode: 'off', wanted: false, keep: false, retry: 0, tries: 0, audio: null, token: 0, why: '', hubT: null,
  vad: {floor: 0.01, hang: 0, pre: []}, hist: [], flashTs: 0, partial: '',
  trackOk: (() => { try { return localStorage.getItem('domhub.srtrack') !== '0'; } catch (e) { return true; } })()};

export const SRClass = () => window.SpeechRecognition || window.webkitSpeechRecognition;
export const MV_TXT = {listening: 'Słucham…', thinking: 'Myślę…', speaking: 'Mówię… (dotknij, aby przerwać)'};

export function mvWakeLabel(text) { const el = $('mb-wake-st'); if (el) el.textContent = text; }

export function mvWaitLabel() { return 'czekam na „' + (MV.words[0] || 'hej mochi') + '”'; }

export function mvStatus(state, live) {
  MV.state = state;
  const box = $('mb-ask');
  if (box) box.dataset.v = state;
  const l = $('mb-live');
  if (l) { const t = live || MV_TXT[state] || ''; l.textContent = t; l.hidden = !t; }
  const mic = $('mb-mic');
  if (mic) { mic.classList.toggle('rec', state === 'listening'); mic.textContent = state === 'listening' || state === 'speaking' ? '■' : '🎤'; }
  if (state === 'idle') mvWakeLabel(MV.wanted ? (MV.mode === 'wake' ? mvWaitLabel() : 'włączam…') : 'wyłączony — dotknij, aby włączyć');
  else if (MV.wanted) mvWakeLabel({listening: 'słucham pytania…', thinking: 'myślę…', speaking: 'mówię — potem znowu nasłuch'}[state] || '');
}

export function mvFlash(text, ms) {        // krotki komunikat w pasku stanu, gdy nic sie nie dzieje
  mvStatus('idle', text);
  setTimeout(() => { if (MV.state === 'idle' && $('mb-live') && $('mb-live').textContent === text) mvStatus('idle'); }, ms || 3500);
}

export function mvRenderChat() {
  const el = $('mb-reply');
  if (!el) return;
  el.innerHTML = MV.hist.slice(-6).map((h) => '<div class="mb-b q">' + esc(h.q) + '</div>' +
    (h.a == null ? '<div class="mb-b a wait"><i></i><i></i><i></i></div>' : '<div class="mb-b a">' + esc(h.a) + '</div>')).join('') +
    (MV.hist.length > 1 ? '<button class="mb-clear" id="mb-clear">Wyczyść rozmowę</button>' : '');
  const c = $('mb-clear');
  if (c) c.onclick = () => { MV.hist = []; mvSaveChat(); mvRenderChat(); };
  el.scrollTop = el.scrollHeight;
}

export function mvSaveChat() { try { sessionStorage.setItem('domhub.mbchat', JSON.stringify(MV.hist.slice(-6))); } catch (e) { /* bez zapisu */ } }
