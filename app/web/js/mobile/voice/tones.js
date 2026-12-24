/* Sygnaly dzwiekowe i wibracje. */
import {mbPrefs} from './prefs.js';
import {MV} from './state.js';

const MV_TONES = {wake: [[660, 0, 0.09], [990, 0.09, 0.12]], done: [[880, 0, 0.07], [620, 0.07, 0.1]], end: [[700, 0, 0.08], [470, 0.1, 0.14]],
  error: [[320, 0, 0.14], [240, 0.18, 0.2]], timer: [[1047, 0, 0.16], [1319, 0.18, 0.16], [1568, 0.36, 0.28], [1047, 1.0, 0.16], [1319, 1.18, 0.16], [1568, 1.36, 0.28]]};

const MV_VIB = {wake: 50, error: [80, 60, 80], timer: [300, 150, 300, 150, 300]};

export function mvTone(kind) {
  const p = mbPrefs();
  if (kind === 'timer' ? !p.timers : !p.sounds) return;
  try {
    const c = mvOutCtx();
    if (c.state === 'suspended') c.resume().catch(() => {});
    const t0 = c.currentTime + 0.01;
    for (const [f, at, d] of MV_TONES[kind]) {
      const o = c.createOscillator(), g = c.createGain();
      o.type = 'sine'; o.frequency.value = f;
      g.gain.setValueAtTime(0.0001, t0 + at); g.gain.exponentialRampToValueAtTime(0.22, t0 + at + 0.015);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + at + d);
      o.connect(g); g.connect(c.destination); o.start(t0 + at); o.stop(t0 + at + d + 0.02);
    }
  } catch (e) { /* bez dzwieku */ }
  if (navigator.vibrate && MV_VIB[kind]) navigator.vibrate(MV_VIB[kind]);
}

export function mvOutCtx() {          // dzwieki i glos Gemini Live: zwykla czestotliwosc urzadzenia (mikrofon ma osobny 16 kHz)
  if (!MV.toneCtx) MV.toneCtx = new AudioContext();
  if (MV.toneCtx.state === 'suspended') MV.toneCtx.resume().catch(() => {});
  return MV.toneCtx;
}
