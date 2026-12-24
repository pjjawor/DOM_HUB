/* Rysowanie zakladek, stron i modulow oraz to, co zmienia sie co sekunde. */
import {$, esc} from '../core/dom.js';
import {clockHtml, dateText, mmss, pad} from '../core/format.js';
import {S} from '../core/state.js';
import {ink, modZoom} from '../core/theme.js';
import {renderMobile} from '../mobile/render.js';
import {analogUpdate, countdownParts, countdownText, zoneTime} from '../modules/clocks.js';
import {MODULES} from '../modules/registry.js';
import {swText} from '../modules/time.js';
import {COLS, curPage, layout, modCtx, ROWS} from './layout.js';
import {svApplyClock} from '../saver/mochi.js';

export function renderTabs() {
  const l = layout();
  if (!l) return;
  $('pages').innerHTML = l.pages.map((p, i) => '<button data-page="' + i + '"' + (i === S.page ? ' class="on"' : '') + '>' + esc(p.title) + '</button>').join('');
  const on = $('pages').querySelector('.on');           // duzo stron: aktywna zakladka zawsze widoczna
  if (on) { const box = $('pages'); if (on.offsetLeft < box.scrollLeft || on.offsetLeft + on.offsetWidth > box.scrollLeft + box.clientWidth) box.scrollLeft = on.offsetLeft - 40; }
}

export function renderPage(anim) {
  const page = curPage(), grid = $('grid');
  renderTabs();
  if (!page) { grid.innerHTML = ''; return; }
  let h = S.edit ? '<div class="cell-bg">' + '<i></i>'.repeat(COLS * ROWS) + '</div>' : '';
  for (const m of page.modules) {
    const def = MODULES[m.type];
    const cf = m.config || {};
    const tile = cf.tile === 'clear' ? ' tile-clear' : cf.tile === 'accent' ? ' tile-accent' : '';
    const acc = typeof cf.acc === 'string' && cf.acc ? ';--amber:' + cf.acc + ';--amber-ink:' + ink(cf.acc) + ';--teal:' + cf.acc : '';
    h += '<div class="mod' + (def && def.flat && !S.edit ? ' flat' : '') + tile + '" data-mid="' + esc(m.id) + '" style="grid-area:' + (m.y + 1) + '/' + (m.x + 1) +
      '/span ' + m.h + '/span ' + m.w + ';--z:' + modZoom(m) + acc + '"><div class="mod-body"></div>' +
      '<div class="mod-tools"><button data-tool="cfg" title="Ustawienia">✎</button><button data-tool="dup" title="Duplikuj">⧉</button>' +
      '<button class="del" data-tool="del" title="Usuń">✕</button></div><div class="mod-resize" data-tool="resize"></div>' +
      '<div class="mod-type">' + esc(def ? def.n : m.type) + ' · ' + m.w + '×' + m.h + '</div></div>';
  }
  if (!page.modules.length && !S.edit) h += '<div class="empty" style="grid-area:3/1/span 2/span 12">Pusta strona. Dotknij ✎ u góry, żeby dodać moduły.</div>';
  grid.innerHTML = h;
  if (anim) { grid.classList.remove('slide-l', 'slide-r'); void grid.offsetWidth; grid.classList.add(anim); }
  renderBodies(true);
}

export function renderBodies(force) {
  if (S.mobile) { renderMobile(); return; }   // telefon: widok prosty
  const page = curPage();
  if (!page) return;
  for (const m of page.modules) {
    if (!force && S.hold === m.id && Date.now() < S.holdUntil) continue;
    const el = document.querySelector('.mod[data-mid="' + CSS.escape(m.id) + '"]');
    if (!el) continue;
    const def = MODULES[m.type], body = el.firstElementChild;
    try {
      body.innerHTML = def ? def.render(m, modCtx(m)) : '<div class="empty">Nieznany moduł: ' + esc(m.type) + '</div>';
      if (def && def.after) def.after(el, m);
    } catch (err) {
      body.innerHTML = '<div class="empty">Błąd modułu</div>';
      console.error(m.type, err);
    }
  }
}

export function tick() {
  const d = new Date(), hm = pad(d.getHours()) + ':' + pad(d.getMinutes());
  $('barclock').textContent = hm;
  if (S.asleep) svApplyClock(); else $('sv-clock').textContent = hm;
  $('sv-date').textContent = dateText();
  document.querySelectorAll('.js-clock').forEach((el) => { el.innerHTML = clockHtml(el.dataset.sec === '1'); });
  document.querySelectorAll('.js-date').forEach((el) => { el.textContent = dateText(); });
  const el0 = (Date.now() - S.stateAt) / 1000;
  document.querySelectorAll('.js-tm').forEach((el) => { el.textContent = mmss(Number(el.dataset.rem) - (el.dataset.p === '1' ? 0 : el0)); });
}

export function fastTick() {
  document.querySelectorAll('.js-sw').forEach((el) => {
    const s = S.sw[el.dataset.mid];
    if (s && s.run) el.innerHTML = swText(s);
  });
}

export function p2tick() {
  const d = new Date();
  document.querySelectorAll('.js-analog').forEach((el) => analogUpdate(el, d));
  if (d.getSeconds() === 0 || !S.p2ticked) {
    document.querySelectorAll('.js-wc').forEach((el) => { el.textContent = zoneTime(el.dataset.tz, d); });
    document.querySelectorAll('.js-cdown').forEach((el) => {
      const t = countdownText(countdownParts(el.dataset.date, el.dataset.time));
      el.querySelector('.n').textContent = String(t.big); el.querySelector('.s').textContent = t.small;
    });
  }
  S.p2ticked = true;
}
