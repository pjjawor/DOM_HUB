/* Edytor ukladu: przeciaganie, rozmiar, ustawienia modulu. */
import {api} from '../core/api.js';
import {confirmBox} from '../core/dialog.js';
import {$, clone, uid} from '../core/dom.js';
import {F} from '../core/fields.js';
import {openForm} from '../core/form.js';
import {ACCENTS} from '../core/looks.js';
import {S} from '../core/state.js';
import {toast} from '../core/toast.js';
import {MODULES} from '../modules/registry.js';
import {openAdd} from './add_module.js';
import {cellPx, COLS, curPage, fits, freeSpot, ROWS} from './layout.js';
import {renderPage, renderTabs} from './render.js';
import {openPageAdd} from './templates.js';

function enterEdit() {
  if (!S.panel) return;
  S.draft = clone(S.panel); S.edit = true;
  document.body.classList.add('editing');
  renderPage();
}

export function exitEdit(save) {
  const done = () => { S.edit = false; S.draft = null; document.body.classList.remove('editing'); S.page = Math.min(S.page, S.panel.pages.length - 1); renderPage(); };
  if (!save) return done();
  api('/api/panel', S.draft, 'PUT').then((res) => {
    if (res.ok) { S.panel = res.panel; toast('Zapisano panel'); done(); } else toast('Nie zapisano: ' + (res.error || 'błąd'), 'err');
  });
}

const COMMON_FIELDS = [F.head('Wygląd modułu'), {k: 'zoom', l: 'Rozmiar tekstu', t: 'range', min: 60, max: 180, step: 5, unit: '%'},
  F.sel('acc', 'Kolor akcentu', ACCENTS), F.sel('tile', 'Tło kafla', [['', 'Zwykłe'], ['clear', 'Przezroczyste'], ['accent', 'W kolorze akcentu']])];

export function openModSettings(m) {
  const d = MODULES[m.type];
  if (!d) return;
  openForm(d.e + ' ' + d.n, d.fields.concat(COMMON_FIELDS), Object.assign({zoom: 100, acc: '', tile: ''}, clone(d.def || {}), m.config),
    (v) => { m.config = v; renderPage(); });
}

let drag = null;

export const endDrag = () => {
  if (!drag) return;
  if (drag.ok) Object.assign(drag.m, drag.r);
  drag = null;
  $('edithint').textContent = 'Przeciągnij moduł, róg zmienia rozmiar';
  renderPage();
};

export function initEditor() {
  const grid = $('grid');
  $('btn-edit').addEventListener('click', () => (S.edit ? exitEdit(true) : enterEdit()));
  $('editbar').addEventListener('click', (ev) => {
    const b = ev.target.closest('[data-edit]');
    if (!b) return;
    const l = S.draft, page = curPage(), act = b.dataset.edit;
    if (act === 'save') return exitEdit(true);
    if (act === 'cancel') return exitEdit(false);
    if (act === 'add') return openAdd();
    if (act === 'page-add') return openPageAdd();
    if (act === 'page-rename') return openForm('Nazwa strony', [F.text('title', 'Nazwa')], {title: page.title}, (v) => { page.title = v.title || page.title; renderTabs(); });
    if (act === 'page-del') {
      if (l.pages.length < 2) return toast('Panel musi mieć co najmniej jedną stronę', 'err');
      return confirmBox('Usunąć stronę „' + page.title + '” razem z modułami?', () => { l.pages.splice(S.page, 1); S.page = Math.max(0, S.page - 1); renderPage(); });
    }
    if (act === 'page-left' || act === 'page-right') {
      const j = S.page + (act === 'page-left' ? -1 : 1);
      if (j < 0 || j >= l.pages.length) return;
      [l.pages[S.page], l.pages[j]] = [l.pages[j], l.pages[S.page]]; S.page = j; renderTabs();
    }
  });
  grid.addEventListener('pointerdown', (ev) => {
    if (!S.edit) return;
    const modEl = ev.target.closest('.mod');
    if (!modEl) return;
    const tool = ev.target.closest('[data-tool]');
    const page = curPage(), m = page.modules.find((x) => x.id === modEl.dataset.mid);
    if (!m) return;
    if (tool && tool.dataset.tool !== 'resize') {
      ev.preventDefault();
      if (tool.dataset.tool === 'cfg') openModSettings(m);
      if (tool.dataset.tool === 'del') confirmBox('Usunąć moduł „' + (MODULES[m.type] || {n: m.type}).n + '”?', () => { page.modules = page.modules.filter((x) => x !== m); renderPage(); });
      if (tool.dataset.tool === 'dup') {
        const spot = freeSpot(page, m.w, m.h);
        if (!spot) return toast('Brak miejsca na kopię', 'err');
        page.modules.push(Object.assign(clone(m), {id: uid()}, spot)); renderPage();
      }
      return;
    }
    ev.preventDefault();
    const ghost = document.createElement('div');
    ghost.className = 'ghost';
    ghost.style.gridArea = modEl.style.gridArea;
    grid.appendChild(ghost);
    modEl.classList.add('dragging');
    drag = {m, modEl, ghost, page, resize: !!tool, sx: ev.clientX, sy: ev.clientY, r: {x: m.x, y: m.y, w: m.w, h: m.h}};
    grid.setPointerCapture(ev.pointerId);
  });
  grid.addEventListener('pointermove', (ev) => {
    if (!drag) return;
    const {cw, rh, gap} = cellPx(), m = drag.m, d = MODULES[m.type] || {min: [1, 1]};
    const dx = Math.round((ev.clientX - drag.sx) / (cw + gap)), dy = Math.round((ev.clientY - drag.sy) / (rh + gap));
    const r = drag.resize
      ? {x: m.x, y: m.y, w: Math.max(d.min[0], Math.min(COLS - m.x, m.w + dx)), h: Math.max(d.min[1], Math.min(ROWS - m.y, m.h + dy))}
      : {x: Math.max(0, Math.min(COLS - m.w, m.x + dx)), y: Math.max(0, Math.min(ROWS - m.h, m.y + dy)), w: m.w, h: m.h};
    drag.r = r;
    drag.ok = fits(drag.page, r, m.id);
    drag.ghost.style.gridArea = (r.y + 1) + '/' + (r.x + 1) + '/span ' + r.h + '/span ' + r.w;
    drag.ghost.classList.toggle('bad', !drag.ok);
    $('edithint').textContent = (MODULES[m.type] || {n: m.type}).n + ': ' + (r.x + 1) + ',' + (r.y + 1) + ' · ' + r.w + '×' + r.h + (drag.ok ? '' : ' · zajęte');
  });
  grid.addEventListener('pointercancel', endDrag);
}
