/* Zmiana stron i przesuwanie palcem. */
import {$} from '../core/dom.js';
import {S} from '../core/state.js';
import {layout} from './layout.js';
import {renderPage} from './render.js';

export function goPage(i) {
  const l = layout();
  if (!l) return;
  i = Math.max(0, Math.min(l.pages.length - 1, i));
  if (i === S.page) return;
  const dir = i > S.page ? 'slide-l' : 'slide-r';
  S.page = i;
  try { localStorage.setItem('domhub.page', String(i)); } catch (e) { /* brak pamieci przegladarki */ }
  renderPage(dir);
}

let swipe = null;

export function initPages() {
  $('pages').addEventListener('click', (ev) => { const b = ev.target.closest('[data-page]'); if (b) goPage(Number(b.dataset.page)); });
  $('stage').addEventListener('pointerdown', (ev) => {
    if (S.edit || ev.target.closest('input,button,.switch,[data-a]')) { swipe = null; return; }
    swipe = {x: ev.clientX, y: ev.clientY, t: Date.now()};
  });
  $('stage').addEventListener('pointerup', (ev) => {
    if (!swipe) return;
    const dx = ev.clientX - swipe.x, dy = ev.clientY - swipe.y;
    if (Math.abs(dx) > 90 && Math.abs(dy) < 70 && Date.now() - swipe.t < 800) goPage(S.page + (dx < 0 ? 1 : -1));
    swipe = null;
  });
}
