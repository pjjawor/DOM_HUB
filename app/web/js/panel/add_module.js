/* Okno "Dodaj modul" z kategoriami. */
import {closeModal, showModal} from '../core/dialog.js';
import {$, clone, esc, uid} from '../core/dom.js';
import {toast} from '../core/toast.js';
import {MODULE_CATS, MODULES} from '../modules/registry.js';
import {openModSettings} from './editor.js';
import {curPage, freeSpot} from './layout.js';
import {renderPage} from './render.js';

export function openAdd() {
  const used = new Set();
  let body = '<div class="add-cats">';
  for (const [, title, types] of MODULE_CATS) {
    const list = types.filter((k) => MODULES[k]);
    list.forEach((k) => used.add(k));
    body += '<h4>' + esc(title) + '</h4><div class="types">' + list.map((k) => typeBtn(k)).join('') + '</div>';
  }
  const rest = Object.keys(MODULES).filter((k) => !used.has(k));
  if (rest.length) body += '<h4>Inne</h4><div class="types">' + rest.map((k) => typeBtn(k)).join('') + '</div>';
  showModal('Dodaj moduł', body + '</div>', '');
  $('modal-body').onclick = (ev) => {
    const b = ev.target.closest('[data-type]');
    if (!b) return;
    const d = MODULES[b.dataset.type], page = curPage();
    let [w, h] = d.size, spot = freeSpot(page, w, h);
    if (!spot) { [w, h] = d.min; spot = freeSpot(page, w, h); }
    closeModal();
    if (!spot) return toast('Brak miejsca na tej stronie: zmniejsz albo usuń moduł', 'err');
    const m = {id: uid(), type: b.dataset.type, x: spot.x, y: spot.y, w, h, config: clone(d.def || {})};
    page.modules.push(m);
    renderPage();
    if (d.fields.length) openModSettings(m);
  };
}

function typeBtn(k) {
  const d = MODULES[k];
  return '<button data-type="' + k + '"><span class="e">' + d.e + '</span><span><b>' + esc(d.n) + '</b><span>' + esc(d.desc) + '</span></span></button>';
}
