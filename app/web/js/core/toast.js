/* Krotkie powiadomienia na dole ekranu. */
import {$, esc} from './dom.js';

let toastTimer = null;

export function toast(text, kind, sticky, action) {
  const t = $('toast');
  t.className = 'toast show' + (kind ? ' ' + kind : '');
  t.innerHTML = '<span>' + esc(text) + '</span>' + (action ? '<button class="btn" id="toast-act">' + esc(action[0]) + '</button>' : '') +
    (sticky ? '<button class="btn primary" id="toast-ok">OK</button>' : '');
  clearTimeout(toastTimer);
  const hide = () => { t.className = 'toast'; };
  if (sticky) $('toast-ok').onclick = hide;
  if (action) $('toast-act').onclick = () => { hide(); action[1](); };
  toastTimer = setTimeout(hide, sticky ? 60000 : 3200);
}
