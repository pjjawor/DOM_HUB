/* Lista "Na teraz": sprawy z uslugi i te, ktore widzi tylko panel. */
import {mmss} from '../core/format.js';
import {S} from '../core/state.js';

/* Lista z uslugi + to, co wie tylko panel (brak polaczenia, tryb demo, minutniki). */
export function nowItems() {
  const s = S.state, out = [];
  if (!s || !S.connected) out.push({id: 'conn', level: 'bad', icon: '📡', title: 'Brak połączenia z DomHubem', text: 'Lista może być nieaktualna.'});
  if (!s) return out;
  if (s.demo) out.push({id: 'demo', level: 'warn', icon: '🧪', title: 'Tryb demo', text: 'hubctl import-devices'});
  return out.concat((s.now || {}).items || []);
}

export function nowTimers() {
  return ((S.state || {}).timers || []).map((t) => ({id: 'timer:' + t.id, level: 'info', icon: '⏱️', title: t.label,
    text: 'Zostało ' + mmss(t.remaining - (t.paused ? 0 : (Date.now() - S.stateAt) / 1000)), timer: true}));
}
