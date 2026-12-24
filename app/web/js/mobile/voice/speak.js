/* Odpowiedz na glos z telefonu. */
import {mvLiveStop} from './live.js';
import {mbPrefs} from './prefs.js';
import {MV, mvStatus} from './state.js';
import {mvIdle} from './talk.js';

function plVoice() { return (window.speechSynthesis ? speechSynthesis.getVoices() : []).find((v) => /^pl(-|_|$)/i.test(v.lang)); }

export function mvStopSpeaking(user) {
  MV.token++;
  mvLiveStop(); MV.live = null;
  if (window.speechSynthesis) speechSynthesis.cancel();
  if (MV.audio) { MV.audio.pause(); MV.audio = null; }
  if (user && MV.state === 'speaking') mvIdle();
}

export function mvSay(text, done) {
  const p = mbPrefs(), finish = () => { if (done) done(); };
  if (!text || !p.tts) return finish();
  mvStopSpeaking();
  const tok = MV.token;
  let ended = false;
  const end = () => { if (ended || tok !== MV.token) return; ended = true; MV.audio = null; finish(); };
  const guard = setTimeout(end, 8000 + text.length * 110);          // gdyby przegladarka nie zglosila konca
  const endG = () => { clearTimeout(guard); end(); };
  const phone = () => {
    if (!window.speechSynthesis) return endG();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = 'pl-PL';
    const v = plVoice();
    try { if (v) u.voice = v; } catch (e) { /* zostaje glos dla pl-PL */ }
    u.onend = endG; u.onerror = endG;
    speechSynthesis.speak(u);
  };
  const hub = () => {
    const a = new Audio('/api/tts?text=' + encodeURIComponent(text.slice(0, 500)));
    MV.audio = a;
    a.onended = endG;
    a.onerror = () => { if (tok === MV.token && MV.audio === a) { MV.audio = null; phone(); } };   // DomHub nie mowi -> glos telefonu
    a.play().catch(() => { if (tok === MV.token && MV.audio === a) { MV.audio = null; phone(); } });
  };
  if (MV.state !== 'idle' || done) mvStatus('speaking');
  if (p.voice === 'hub' || (p.voice === 'auto' && window.speechSynthesis && speechSynthesis.getVoices().length && !plVoice()) || !window.speechSynthesis) hub();
  else phone();
}
