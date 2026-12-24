/* Powitanie po powrocie i jego karta na ekranie. */
import {api} from '../core/api.js';
import {$, esc} from '../core/dom.js';
import {S} from '../core/state.js';
import {mochiArt} from '../modules/mochi.js';

/* powitanie, ktore wlasnie ma byc widoczne: nie minal czas i nikt nie dotknal ekranu */
export function greetNow() {
  const b = S.state && S.state.banner;
  return b && b.ts !== S.greetOff && Date.now() / 1000 < b.until ? b : null;
}

export function greetDismiss() {
  const b = greetNow();
  if (!b) return;
  S.greetOff = b.ts;
  greetCard(null); $('sv-banner').hidden = true;
  api('/api/banner/clear', {});
}

let greetTimer = null;

export function greetCard(b) {
  let el = $('greet');
  clearTimeout(greetTimer);
  if (!b) { if (el) el.className = 'greet'; return; }
  if (!el) { el = document.createElement('div'); el.id = 'greet'; document.body.appendChild(el); el.addEventListener('click', greetDismiss); }
  el.innerHTML = '<div class="art">' + mochiArt() + '</div><div><b>' + esc(b.title) + '</b><span>' + esc(b.text || '') + '</span></div>';
  el.className = 'greet show';
  greetTimer = setTimeout(() => greetCard(null), Math.min(864e5, Math.max(0, b.until * 1000 - Date.now())));
}
