/* Gotowe strony ("+ Strona") i jednorazowe zmiany zapisanego ukladu. */
import {closeModal, showModal} from '../core/dialog.js';
import {$, clone, esc, uid} from '../core/dom.js';
import {F} from '../core/fields.js';
import {openForm} from '../core/form.js';
import {S} from '../core/state.js';
import {toast} from '../core/toast.js';
import {roomsNow} from '../home/devices.js';
import {syncCustomPresets} from '../home/lights.js';
import {MODULES} from '../modules/registry.js';
import {renderPage} from './render.js';

/* Stary przycisk "Zgaś światła" z domyslnego panelu staje sie przelacznikiem (raz, przy wczytaniu ukladu). */
function migrateButtons(p) {
  syncCustomPresets(p);
  let changed = false;
  for (const pg of (p && p.pages) || []) {
    for (const m of pg.modules || []) {
      const c = m.config || {};
      if (m.type === 'button' && c.action === 'lights_off' && (c.label || 'Zgaś światła') === 'Zgaś światła' && (c.target || 'bulbs') === 'bulbs') {
        m.config = Object.assign({}, c, {action: 'lights_toggle', label: 'Zgaś światła', icon: c.icon || '🌙', label_off: 'Zapal światła', icon_off: '💡'});
        changed = true;
      }
    }
  }
  return changed;
}

const place = (type, x, y, w, h, config) => ({id: uid(), type, x, y, w, h, config: Object.assign(clone((MODULES[type] || {}).def || {}), config || {})});

export const PAGE_TPL = [
  {k: 'centrum', e: '🏠', n: 'Centrum', d: 'sceny, włączniki, lista zakupów, automatyzacje', f: () => [place('greeting', 0, 0, 5, 2), place('presence', 5, 0, 3, 2), place('alerts', 8, 0, 4, 2), place('myscenes', 0, 2, 5, 3), place('switches', 5, 2, 4, 3), place('todo', 9, 2, 3, 6), place('autos', 0, 5, 5, 3), place('dates', 5, 5, 4, 3)]},
  {k: 'noc', e: '🌙', n: 'Sypialnia', d: 'duży zegar, ściemniacz, sceny na noc', f: () => [place('clock', 0, 0, 7, 3, {seconds: false}), place('weather', 7, 0, 5, 3), place('dimmer', 0, 3, 7, 2), place('switches', 7, 3, 5, 3, {style: 'power'}), place('myscenes', 0, 5, 7, 3), place('button', 7, 6, 5, 2)]},
  {k: 'kuchnia', e: '🍳', n: 'Kuchnia', d: 'minutniki, zakupy, wiadomości', f: () => [place('timer', 0, 0, 5, 5), place('todo', 5, 0, 3, 5), place('clock', 8, 0, 4, 2), place('news', 8, 2, 4, 3), place('light', 0, 5, 5, 3), place('stopwatch', 5, 5, 3, 3), place('voice', 8, 5, 4, 3)]},
  {k: 'prad', e: '⚡', n: 'Energia', d: 'wskaźniki, koszty, wykres, lista', f: () => [place('gauge', 0, 0, 3, 3), place('gauge', 3, 0, 3, 3, {src: 'today_kwh', max: 15}), place('cost', 6, 0, 6, 3), place('chart', 0, 3, 7, 5), place('energylist', 7, 3, 5, 5)]},
  {k: 'klimat', e: '🌡️', n: 'Klimat i pogoda', d: 'czujniki, powietrze, prognoza godzinowa', f: () => [place('sensors', 0, 0, 5, 4), place('weather', 5, 0, 4, 3), place('sun', 9, 0, 3, 3), place('hourly', 5, 3, 7, 3), place('air', 0, 4, 5, 4), place('dates', 5, 6, 7, 2)]},
  {k: 'wlaczniki', e: '🎛️', n: 'Włączniki', d: 'wielkie klawisze na całą stronę', f: () => [place('switches', 0, 0, 12, 6, {style: 'wall'}), place('dimmer', 0, 6, 8, 2), place('button', 8, 6, 4, 2)]},
];

export function openPageAdd() {
  const rooms = roomsNow().map((r) => ({k: 'r:' + r, e: '🛋️', n: r, d: 'wszystko z tego pokoju', f: () => [place('room', 0, 0, 6, 5, {room: r}), place('clock', 6, 0, 6, 2), place('myscenes', 6, 2, 6, 3), place('light', 0, 5, 6, 3), place('sensors', 6, 5, 6, 3)]}));
  const all = [{k: '', e: '📄', n: 'Pusta strona', d: 'sam dodasz moduły', f: () => []}].concat(PAGE_TPL, rooms);
  showModal('Nowa strona', '<div class="types">' + all.map((p, i) => '<button data-pg="' + i + '"><span class="e">' + p.e + '</span><span><b>' + esc(p.n) + '</b><span>' + esc(p.d) + '</span></span></button>').join('') + '</div>', '');
  $('modal-body').onclick = (ev) => {
    const b = ev.target.closest('[data-pg]');
    if (!b) return;
    const p = all[Number(b.dataset.pg)], l = S.draft;
    closeModal();
    if (l.pages.length >= 16) return toast('Panel może mieć najwyżej 16 stron', 'err');
    const push = (title) => { l.pages.push({id: uid(), title, modules: p.f().filter((m) => MODULES[m.type])}); S.page = l.pages.length - 1; renderPage(); };
    if (p.k) return push(p.n);
    openForm('Nowa strona', [F.text('title', 'Nazwa')], {title: 'Strona ' + (l.pages.length + 1)}, (v) => push(v.title || 'Strona'));
  };
}

/* Jednorazowe dodatki do zapisanego ukladu (panel.mig = ktore juz byly; usuniete nie wracaja). true = uklad sie zmienil. */
export function migratePages(p) {
  if (!p || !p.pages || (p.mig || 0) >= 2) return false;
  if ((p.mig || 0) < 1) {      // strona "Centrum" za pierwsza strona
    p.mig = 1;
    if (p.pages.length < 16 && !p.pages.some((x) => x.id === 'centrum')) p.pages.splice(1, 0, {id: 'centrum', title: 'Centrum', modules: PAGE_TPL[0].f()});
  }
  if ((p.mig || 0) < 2) {      // "Na teraz" na stronie Centrum w miejscu drugiej pogody (pogoda zostaje na pierwszej stronie i w powitaniu)
    p.mig = 2;
    const pg = p.pages.find((x) => x.id === 'centrum'), w = pg && pg.modules.find((m) => m.type === 'weather' && m.x === 8 && m.y === 0 && m.w === 4 && m.h === 2);
    if (w && !pg.modules.some((m) => m.type === 'alerts') && p.pages.some((x) => x !== pg && x.modules.some((m) => m.type === 'weather'))) {
      pg.modules[pg.modules.indexOf(w)] = Object.assign(place('alerts', 8, 0, 4, 2), {id: 'c-now'});
    }
  }
  return true;
}

export function migratePanel(p) {
  return [migrateButtons(p), migratePages(p)].some(Boolean);
}
