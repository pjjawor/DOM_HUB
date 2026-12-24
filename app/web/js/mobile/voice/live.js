/* Gemini Live: glos odpowiedzi w kawalkach. */
import {MV_END, wakeStrip} from './phrases.js';
import {mbPrefs} from './prefs.js';
import {mvSay} from './speak.js';
import {MV, mvRenderChat, mvSaveChat, mvStatus} from './state.js';
import {mvAfter, mvIdle} from './talk.js';
import {mvOutCtx, mvTone} from './tones.js';

/* Gemini Live: glos odpowiedzi przychodzi kawalkami (PCM 16 bit, 24 kHz) i gra od razu, jeden za drugim */
export function mvLivePlay(buf) {
  if (!MV.live || !mbPrefs().tts) return;
  const c = mvOutCtx(), a = new Int16Array(buf);
  if (!a.length) return;
  const ab = c.createBuffer(1, a.length, 24000), ch = ab.getChannelData(0);
  for (let i = 0; i < a.length; i++) ch[i] = a[i] / 32768;
  const s = c.createBufferSource();
  s.buffer = ab; s.connect(c.destination);
  const at = Math.max(c.currentTime + 0.04, MV.live.t || 0);
  s.start(at);
  MV.live.t = at + ab.duration;
  MV.live.src.push(s);
  if (MV.state !== 'speaking') mvStatus('speaking');
}

export function mvLiveStop() {
  if (!MV.live) return;
  MV.live.src.forEach((s) => { try { s.stop(); } catch (e) { /* juz skonczyl */ } });
  MV.live.src = []; MV.live.t = 0;
}

export function mvLiveDone(m) {
  if (!MV.live) return;
  clearTimeout(MV.hubT);
  const L = MV.live;
  L.done = true;
  const q = wakeStrip(m.q || '', MV.words);
  L.h.q = q || L.h.q; L.h.a = m.a || L.h.a || '';
  mvSaveChat(); mvRenderChat();
  const tok = MV.token;
  const left = L.t ? Math.max(0, (L.t - mvOutCtx().currentTime) * 1000) : 0;
  // bez glosu w telefonie (wylaczone czytanie) albo bez dzwieku: tekst czyta telefon jak zwykle
  if (!mbPrefs().tts || !L.src.length) {
    if (MV.why === 'follow' && MV_END.test(q)) { mvTone('end'); return mvIdle('Koniec rozmowy.'); }
    return mvSay(L.h.a, () => mvAfter(L.h.a, true));
  }
  setTimeout(() => {
    if (tok !== MV.token || MV.live !== L) return;
    MV.live = null;
    if (MV.why === 'follow' && MV_END.test(q)) { mvTone('end'); return mvIdle('Koniec rozmowy.'); }
    mvAfter(L.h.a, true);
  }, left + 150);
}
