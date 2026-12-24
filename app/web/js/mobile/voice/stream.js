/* Mikrofon telefonu i polaczenie /ws/wake. */
import {$} from '../../core/dom.js';
import {toast} from '../../core/toast.js';
import {mvSttHelp} from './index.js';
import {mvLiveDone, mvLivePlay, mvLiveStop} from './live.js';
import {wakeStrip} from './phrases.js';
import {mbPrefs, mbSet} from './prefs.js';
import {MV, mvFlash, mvRenderChat, mvStatus, mvWaitLabel, mvWakeLabel} from './state.js';
import {mvHubAnswer, mvHubListen, mvHubText, mvIdle, mvListen} from './talk.js';
import {mvOutCtx, mvTone} from './tones.js';

function mvAudio() {          // AudioContext tworzony od razu (jeszcze w dotknieciu), modul dzwieku doladowany potem
  if (MV.audioP) return MV.audioP;
  // 16 kHz od razu w przegladarce: jej resampler (filtr) jest lepszy niz usrednianie w module - czystszy dzwiek
  // dla rozpoznawania mowy. Gdy przegladarka nie pozwala (stary Firefox), zwykly kontekst i usrednianie.
  let ctx;
  try { ctx = MV.no16k ? new AudioContext() : new AudioContext({sampleRate: 16000}); } catch (e) { ctx = new AudioContext(); }
  MV.ctx = ctx;
  mvOutCtx();
  MV.audioP = (async () => {
    try {
      await ctx.audioWorklet.addModule(new URL('./wake-worklet.js', import.meta.url));
      MV.node = new AudioWorkletNode(ctx, 'domhub-pcm16');
      MV.node.port.onmessage = (e) => mvChunk(e.data);
    } catch (e) {                                      // starsza przegladarka: ScriptProcessor
      const sp = ctx.createScriptProcessor(4096, 1, 1), ratio = ctx.sampleRate / 16000;
      let pos = 0, acc = 0, n = 0, out = [];
      sp.onaudioprocess = (ev) => {
        const ch = ev.inputBuffer.getChannelData(0);
        for (let i = 0; i < ch.length; i++) {
          acc += ch[i]; n++; pos += 1;
          if (pos >= ratio) { pos -= ratio; const x = Math.max(-1, Math.min(1, acc / n)); out.push(x < 0 ? x * 32768 : x * 32767); acc = 0; n = 0; }
        }
        while (out.length >= 1600) { mvChunk(Int16Array.from(out.splice(0, 1600)).buffer); }
      };
      sp.connect(ctx.destination);                    // ScriptProcessor dziala tylko podlaczony (wyjscie to cisza)
      MV.node = sp;
    }
  })();
  return MV.audioP;
}

/* porcja 100 ms: poziom glosu (kolko przy "Mochi") i prog glosu - do DomHuba idzie dzwiek tylko, gdy ktos mowi
   (jak --vad w satelicie Wyoming), z 0,5 s zapasu przed i 1,2 s po, zeby Vosk uslyszal cale slowo i cisze za nim */
export function mvChunk(buf) {
  const a = new Int16Array(buf);
  let sum = 0;
  for (let i = 0; i < a.length; i += 4) sum += a[i] * a[i];
  const rms = Math.sqrt(sum / Math.ceil(a.length / 4)) / 32768, v = MV.vad;
  const orb = $('mb-orb');
  if (orb) orb.style.setProperty('--lv', Math.min(1, rms * 14).toFixed(2));
  v.floor = rms < v.floor ? v.floor * 0.8 + rms * 0.2 : v.floor * 0.997 + rms * 0.003;
  const speech = rms > Math.max(v.floor * 2.5, 0.004);
  if (speech) v.hang = 12; else if (v.hang > 0) v.hang--;
  if (!MV.ws || MV.ws.readyState !== 1 || MV.ws.bufferedAmount > 64000) return;
  if (MV.mode === 'cmd') { MV.ws.send(buf); return; }
  if (MV.mode !== 'wake') return;
  if (v.hang > 0) {
    while (v.pre.length) MV.ws.send(v.pre.shift());
    MV.ws.send(buf);
  } else {
    v.pre.push(buf);
    if (v.pre.length > 5) v.pre.shift();
  }
}

async function mvWakeLock() {
  try { if (navigator.wakeLock && !MV.lock && !document.hidden) { MV.lock = await navigator.wakeLock.request('screen'); MV.lock.onrelease = () => { MV.lock = null; }; } } catch (e) { /* bez blokady ekranu */ }
}

export function mvHold() {                 // nie wysylaj dzwieku (mikrofon zostaje)
  MV.mode = MV.mode === 'off' ? 'off' : 'hold';
  if (MV.ws && MV.ws.readyState === 1) MV.ws.send(JSON.stringify({op: 'pause'}));
}

export function mvMicOff() {               // zwolnij mikrofon (Android nie daje go dwom naraz; w tle i tak odciety)
  mvHold();
  if (MV.src) { try { MV.src.disconnect(); } catch (e) { /* juz odlaczone */ } MV.src = null; }
  if (MV.stream) { MV.stream.getTracks().forEach((t) => t.stop()); MV.stream = null; }
}

export function mvStreamDown() {
  mvMicOff();
  MV.mode = 'off'; MV.ready = false;
  if (MV.ws) { const ws = MV.ws; MV.ws = null; ws.close(); }
  if (MV.lock) { MV.lock.release().catch(() => {}); MV.lock = null; }
  const orb = $('mb-orb');
  if (orb) orb.style.setProperty('--lv', 0);
}

export async function mvStreamUp() {       // mikrofon + polaczenie; 'tap', gdy przegladarka chce dotkniecia
  if (!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia)) throw new Error('nomic');
  await mvAudio();
  if (MV.ctx.state === 'suspended') await MV.ctx.resume().catch(() => {});
  if (MV.ctx.state === 'suspended') return 'tap';
  if (!MV.stream) {
    const st = await navigator.mediaDevices.getUserMedia({audio: {channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true}});
    if (MV.stream) st.getTracks().forEach((t) => t.stop());
    else {
      try { MV.src = MV.ctx.createMediaStreamSource(st); } catch (e) {
        if (MV.no16k || MV.ctx.sampleRate === 48000 || MV.ctx.sampleRate === 44100) throw e;
        // przegladarka nie laczy mikrofonu z kontekstem 16 kHz -> zwykly kontekst (modul sam zmniejszy czestotliwosc)
        MV.no16k = true; MV.audioP = null; try { MV.ctx.close(); } catch (e2) { /* juz zamkniety */ }
        await mvAudio();
        if (MV.ctx.state === 'suspended') await MV.ctx.resume().catch(() => {});
        MV.src = MV.ctx.createMediaStreamSource(st);
      }
      MV.stream = st; MV.src.connect(MV.node);
    }
  }
  if (!MV.ws) mvConnect();
  return 'ok';
}

export function mvWsReady(ms) {
  return new Promise((res, rej) => {
    const t0 = Date.now();
    const tick = () => { if (MV.ready) res(); else if (Date.now() - t0 > (ms || 8000)) rej(new Error('Brak połączenia z DomHubem.')); else setTimeout(tick, 100); };
    tick();
  });
}

export function mvMicError(e) {
  const denied = e && (e.name === 'NotAllowedError' || e.name === 'SecurityError');
  const nomic = e && e.message === 'nomic';
  toast(denied ? 'Bez zgody na mikrofon to nie zadziała (kłódka obok adresu → Uprawnienia → Mikrofon).'
    : nomic ? 'Ta przeglądarka nie daje dostępu do mikrofonu (potrzebne połączenie https).' : 'Mikrofon: ' + (e && e.message || e), 'err', true);
}

export function mvReconnect() {            // nowa czulosc / sposob rozpoznawania -> nowe polaczenie z innymi ustawieniami
  if (!MV.ws) return;
  const ws = MV.ws; MV.ws = null; MV.ready = false; ws.close();
  if (MV.wanted && MV.state === 'idle') mvWakeResume();
}

function mvConnect() {
  const p = mbPrefs();
  const ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws/wake?level=' +
    encodeURIComponent(p.level) + '&stt=' + (p.stt === 'hub' || p.stt === 'gemini' ? p.stt : 'browser') + (p.home ? '&home=1' : ''));
  ws.binaryType = 'arraybuffer';
  MV.ws = ws; MV.ready = false;
  ws.onmessage = (ev) => {
    if (MV.ws !== ws) return;
    if (ev.data instanceof ArrayBuffer) return mvLivePlay(ev.data);      // glos odpowiedzi Gemini Live (PCM 24 kHz)
    let m = {};
    try { m = JSON.parse(ev.data); } catch (e) { return; }
    if (m.ev === 'ready') {
      MV.retry = 0; MV.ready = true; MV.words = m.words || [];
      if ((typeof m.gemini === 'boolean' && MV.gemini !== m.gemini) || MV.engine !== m.engine) { MV.gemini = m.gemini; MV.engine = m.engine; mvSttHelp(); }
      if (MV.mode !== 'cmd') ws.send(JSON.stringify({op: 'pause'}));
      if (MV.state === 'idle' && MV.wanted && !document.hidden) mvWakeResume();
    } else if (m.ev === 'wake') {
      if (MV.state !== 'idle') { ws.send(JSON.stringify({op: 'pause'})); return; }
      mvTone('wake');
      MV.tries = 0; MV.why = 'wake';
      if (m.listen) return mvHubListen('wake');      // DomHub rozpoznaje juz pytanie z tego samego strumienia
      mvHold();
      mvStatus('listening');
      setTimeout(() => { if (MV.state === 'listening' && !MV.rec) mvListen('wake'); }, 230);   // po sygnale, zeby go nie nagrac
    } else if (m.ev === 'dup') {
      mvFlash('„Hej Mochi” usłyszał też głośnik w domu — odpowiada on.', 4000);
    } else if (m.ev === 'partial') {
      if ((MV.mode === 'cmd' && MV.state === 'listening') || (MV.live && !MV.live.done)) {
        MV.partial = wakeStrip(m.text, MV.words);
        if (MV.live && !MV.live.done) { MV.live.h.q = MV.partial || '…'; mvRenderChat(); return; }
        $('mb-q').value = MV.partial; mvStatus('listening', MV.partial ? '„' + MV.partial + '”' : '');
      }
    } else if (m.ev === 'text') {
      if (MV.mode === 'cmd' || MV.state === 'listening') mvHubText(m.text || '');
    } else if (m.ev === 'answer') {
      if (MV.mode === 'cmd' || MV.state === 'listening') mvHubAnswer(m);
    } else if (m.ev === 'live_start') {              // Gemini Live: pytanie skonczone, odpowiedz zaraz poplynie
      clearTimeout(MV.hubT);
      MV.mode = 'hold';
      mvTone('done');
      mvStatus('thinking');
      const h = {q: MV.partial || '…', a: null};
      MV.live = {t: 0, src: [], h, done: false};
      MV.hist.push(h); MV.hist = MV.hist.slice(-6); mvRenderChat();
      MV.hubT = setTimeout(() => { if (MV.live && !MV.live.done && MV.state !== 'idle') { mvLiveStop(); mvTone('error'); mvIdle('Gemini nie odpowiedziało.'); } }, 25000);
    } else if (m.ev === 'live_out') {
      if (MV.live) { MV.live.h.a = m.text; mvRenderChat(); }
    } else if (m.ev === 'live_done') {
      mvLiveDone(m);
    } else if (m.ev === 'live_end') {
      if (MV.live && !MV.live.done && MV.state === 'thinking') { mvLiveStop(); mvIdle(m.why ? 'Rozmowa przerwana: ' + m.why : ''); }
    } else if (m.ev === 'error') {
      toast('Nasłuch: ' + m.error, 'err', true);
      if (MV.state === 'listening') { MV.mode = 'off'; mvIdle(); }
      mvWakeToggle(false);
      mvWakeLabel('niedostępny: ' + m.error);
    }
  };
  ws.onclose = () => {
    if (MV.ws !== ws) return;
    MV.ws = null; MV.ready = false;
    if (MV.mode === 'cmd' && MV.state === 'listening') { MV.mode = 'hold'; mvIdle('Przerwane połączenie z DomHubem.'); }
    if (!MV.wanted) return;
    MV.retry = Math.min((MV.retry || 0) + 1, 6);
    mvWakeLabel('brak połączenia z DomHubem — ponawiam…');
    setTimeout(() => { if (MV.wanted && !MV.ws) { mvConnect(); } }, 1000 * Math.pow(2, MV.retry - 1));
  };
}

export async function mvWakeResume() {
  if (!MV.wanted || document.hidden || MV.state !== 'idle') return;
  mvWakeLock();
  try {
    const r = await mvStreamUp();
    if (r === 'tap') {                               // przegladarka chce dotkniecia przed wlaczeniem dzwieku
      mvWakeLabel('dotknij ekranu, aby wznowić nasłuch');
      document.addEventListener('pointerdown', () => mvWakeResume(), {once: true});
      return;
    }
    if (!MV.ready || !MV.wanted || MV.state !== 'idle') return;          // po "ready" wroci tutaj
    MV.vad.hang = 0; MV.vad.pre = [];
    MV.mode = 'wake';
    MV.ws.send(JSON.stringify({op: 'resume'}));
    mvWakeLabel(mvWaitLabel());
  } catch (e) {
    mvMicError(e);
    mvWakeToggle(false);
  }
}

export function mvWakeToggle(on, auto) {
  if (on && !(navigator.mediaDevices && navigator.mediaDevices.getUserMedia)) { mvMicError(new Error('nomic')); on = false; }
  MV.wanted = !!on;
  if (!auto) mbSet('wake', MV.wanted);
  const b = $('mb-wake');
  if (b) { b.setAttribute('aria-pressed', String(MV.wanted)); b.querySelector('.switch').classList.toggle('on', MV.wanted); }
  if (MV.wanted) {
    if (!auto) {                      // dotkniecie odblokowuje dzwiek i mowe (pozniej bez dotkniecia)
      mvAudio();
      if (window.speechSynthesis) speechSynthesis.speak(new SpeechSynthesisUtterance(''));
    }
    mvWakeLabel('włączam…');
    mvWakeResume();
  } else {
    if (MV.state === 'idle' || MV.mode !== 'cmd') { MV.keep = false; mvStreamDown(); }
    if (MV.state === 'idle') mvStatus('idle');
  }
}
