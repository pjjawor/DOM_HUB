/* Karta Mochi na telefonie: przyciski i ustawienia. */
import {api} from '../../core/api.js';
import {navRoot} from '../../core/dialog.js';
import {$} from '../../core/dom.js';
import {S} from '../../core/state.js';
import {toast} from '../../core/toast.js';
import {mbPrefs, mbSet} from './prefs.js';
import {mvSay, mvStopSpeaking} from './speak.js';
import {MV, mvRenderChat, mvStatus, SRClass} from './state.js';
import {mvMicOff, mvReconnect, mvWakeResume, mvWakeToggle} from './stream.js';
import {mvAsk, mvCapture, mvIdle, mvStopListening} from './talk.js';
import {mvTone} from './tones.js';
import {openAssistant} from '../../settings/assistant.js';
import {ENGINE_NAMES} from '../../settings/menu.js';

export function mvInit() {
  const p = mbPrefs(), SR = SRClass();
  try { MV.hist = JSON.parse(sessionStorage.getItem('domhub.mbchat') || '[]'); } catch (e) { MV.hist = []; }
  mvRenderChat();
  const bind = (id, key, prop, after) => {
    const el = $(id);
    el[prop] = p[key];
    el.onchange = () => { mbSet(key, el[prop]); if (after) after(el[prop]); };
  };
  bind('mb-tts', 'tts', 'checked');
  bind('mb-home', 'home', 'checked', () => mvReconnect());
  bind('mb-snd', 'sounds', 'checked');
  bind('mb-tmr', 'timers', 'checked');
  bind('mb-vsel', 'voice', 'value', () => mvSay('Tak będę teraz mówić.'));
  bind('mb-follow', 'follow', 'value');
  bind('mb-level', 'level', 'value', () => mvReconnect());
  // 2026-12-16: Google gubil poczatek pytania mowionego jednym tchem - raz przenosimy na "DomHub + Gemini"
  if (!p.sttv2) { if (p.stt === 'google') mbSet('stt', 'gemini'); mbSet('sttv2', 1); }
  if (SR && SR.available) $('mb-stt').querySelector('[value=local]').hidden = false;
  if (!SR) $('mb-stt').querySelector('[value=google]').disabled = true;
  if (p.stt === 'local' && !(SR && SR.available)) mbSet('stt', SR ? 'google' : 'hub');
  if (!SR && !['hub', 'gemini'].includes(mbPrefs().stt)) mbSet('stt', 'gemini');
  bind('mb-stt', 'stt', 'value', (v) => { mvSttHelp(); mvReconnect(); if (v === 'local') mvLocalCheck(true); });
  $('mb-stt').value = mbPrefs().stt;
  mvSttHelp();
  const eng = ((S.state || {}).voice || {}).engine || {};
  if (eng.engine) $('mb-eng').value = eng.engine;
  $('mb-eng').onchange = async () => {
    const r = await api('/api/settings', {voice: {engine: $('mb-eng').value}}, 'PUT');
    toast(r.ok ? 'Mochi rozumie teraz przez: ' + ENGINE_NAMES[r.voice.engine] : 'Błąd: ' + (r.error || ''), r.ok ? '' : 'err');
    if (r.ok) { MV.engine = (r.voice.status || {}).now_phone || r.voice.engine; mvSttHelp(); mvReconnect(); }
  };
  $('mb-eng-more').onclick = (ev) => { ev.preventDefault(); navRoot(openAssistant); };
  $('mb-send').onclick = () => mvAsk($('mb-q').value);
  $('mb-q').addEventListener('keydown', (ev) => { if (ev.key === 'Enter') mvAsk($('mb-q').value); });
  $('mb-live').onclick = () => { if (MV.state === 'speaking') mvStopSpeaking(true); };
  $('mb-mic').onclick = () => {
    if (MV.state === 'listening') return mvStopListening();
    if (MV.state === 'speaking') return mvStopSpeaking(true);
    if (MV.state === 'idle') mvCapture('tap');
  };
  $('mb-wake').onclick = () => mvWakeToggle(!MV.wanted);
  document.addEventListener('visibilitychange', () => {
    if (!MV.wanted) return;
    if (document.hidden) mvMicOff();                    // w tle przegladarka i tak odcina mikrofon
    else if (MV.state === 'idle') mvWakeResume();
  });
  if (window.speechSynthesis) { speechSynthesis.getVoices(); speechSynthesis.onvoiceschanged = () => speechSynthesis.getVoices(); }
  MV.flashTs = ((S.state || {}).flash || {}).ts || 0;
  mvStatus('idle');
  if (p.wake) mvWakeToggle(true, true);
  if (/[?&]ask=1\b/.test(location.search)) {          // skrot "Zapytaj Mochi" z ikony na ekranie glownym
    history.replaceState(null, '', location.pathname + location.search.replace(/[?&]ask=1\b/, '').replace(/^&/, '?'));
    setTimeout(() => { if (MV.state === 'idle') mvCapture('tap'); }, 500);
  }
}

const ENGINE_TXT = {
  transcribe: 'Teraz: „Przepisanie + asystent” — nagranie przepisuje Gemini Transcribe, odpowiada asystent.',
  audio: 'Teraz: „Jedno zapytanie” — nagranie idzie od razu do asystenta.',
  live: 'Teraz: „Rozmowa na żywo” — Gemini Live odpowiada własnym głosem, od razu.',
  local: 'Teraz: tylko lokalnie — DomHub bez internetu (Vosk), proste polecenia.'};

export function mvSttHelp() {
  const v = mbPrefs().stt;
  const noKey = v === 'gemini' && MV.gemini === false && MV.engine !== 'local';
  $('mb-stt-h').textContent = noKey ? '⚠️ Na DomHubie nie ma klucza Gemini — teraz pytanie rozpoznaje DomHub (Vosk). Klucz: hubctl gemini-key.' : {
    gemini: 'Mów naturalnie, także jednym tchem: „Hej Mochi, jakie jest teraz zużycie”. Jak Mochi rozumie, wybierasz na panelu: ⚙ → Asystent i mowa. ' +
      (ENGINE_TXT[MV.engine] || '') + ' Bez internetu odpowiada DomHub sam.',
    google: 'Rozpoznaje Google w telefonie. Po „Hej Mochi” poczekaj na sygnał — Android potrzebuje chwili na przełączenie mikrofonu.',
    local: 'Rozpoznaje sam telefon (Chrome); za pierwszym razem pobierze polski pakiet mowy.',
    hub: 'Rozpoznaje DomHub, nic nie wychodzi poza dom. Rozumie gorzej niż Gemini, ale możesz mówić jednym tchem: „Hej Mochi, zgaś światło”.'}[v] || '';
}

async function mvLocalCheck(install) {
  const SR = SRClass();
  if (!SR || !SR.available) return false;
  try {
    const st = await SR.available({langs: ['pl-PL'], processLocally: true});
    if (st === 'available') return true;
    if (st === 'unavailable') { toast('Ten telefon nie rozpoznaje polskiej mowy bez internetu — zostaje Google.', 'err', true); mbSet('stt', 'google'); $('mb-stt').value = 'google'; mvSttHelp(); return false; }
    if (install) {
      toast('Pobieram polski pakiet mowy do telefonu…');
      const ok = await SR.install({langs: ['pl-PL'], processLocally: true});
      toast(ok ? 'Gotowe — pytania rozpoznaje teraz telefon.' : 'Nie udało się pobrać pakietu mowy.', ok ? 'ok' : 'err');
      return !!ok;
    }
  } catch (e) { /* starsza przegladarka */ }
  return false;
}

export function mvOnState(s) {             // minutnik skonczony -> dzwonek, wibracja i komunikat tez na telefonie
  const f = (s || {}).flash;
  if (!f || !f.ts || f.ts <= MV.flashTs) return;
  MV.flashTs = f.ts;
  if (f.kind !== 'timer' || !mbPrefs().timers || document.hidden || Date.now() / 1000 - f.ts > 20) return;
  mvTone('timer');
  if (MV.state === 'idle') setTimeout(() => { if (MV.state === 'idle') mvSay(f.text, () => mvIdle()); }, 1900);
}
