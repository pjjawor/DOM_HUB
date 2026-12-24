/* Wazne daty. */
import {api} from '../core/api.js';
import {closeModal, showModal} from '../core/dialog.js';
import {$, clone, esc} from '../core/dom.js';
import {oskBind, oskHtml} from '../core/keyboard.js';
import {S} from '../core/state.js';
import {toast} from '../core/toast.js';
import {DATE_REP} from '../home/dates.js';
import {findMod} from '../panel/layout.js';
import {renderBodies} from '../panel/render.js';

export function openDates(mid) {
  const m = findMod(mid);
  if (!m) return;
  const items = clone((m.config && m.config.items) || []), today = new Date().toLocaleDateString('sv');
  const draw = () => {
    $('dt-list').innerHTML = items.map((x, i) => '<div class="inp-row"><div class="nm"><b>' + esc((x.e || '📅') + ' ' + x.t) + '</b><span>' + esc(x.d) + ' · ' + esc((DATE_REP.find((r) => r[0] === (x.r || 'none')) || [0, ''])[1]) + '</span></div><button class="btn small danger" type="button" data-dd="' + i + '">Usuń</button></div>').join('') || '<p class="muted">Jeszcze nic tu nie ma.</p>';
  };
  showModal('Ważne daty', '<div id="dt-list"></div><h4 class="sub">Dodaj</h4><div class="form"><label for="dt-t">Co</label><input type="text" id="dt-t" data-osk maxlength="40" placeholder="np. Śmieci: szkło">' +
    '<label for="dt-e">Ikona</label><select id="dt-e">' + ['📅', '🗑️', '♻️', '🎂', '💸', '🏆', '✈️', '🩺', '🚗', '🎄'].map((e) => '<option>' + e + '</option>').join('') + '</select>' +
    '<label for="dt-d">Pierwszy termin</label><input type="date" id="dt-d" value="' + today + '"><label for="dt-r">Powtarza się</label><select id="dt-r">' + DATE_REP.map(([k, l]) => '<option value="' + k + '">' + l + '</option>').join('') + '</select>' +
    '<span></span><button class="btn" id="dt-add" type="button">＋ Dodaj do listy</button></div>' + oskHtml(), '<button class="btn" data-close>Anuluj</button><button class="btn primary" id="dt-save">Zapisz</button>');
  oskBind($('modal-body'), true); draw();
  $('modal-body').onclick = (ev) => { const b = ev.target.closest('[data-dd]'); if (b) { items.splice(Number(b.dataset.dd), 1); draw(); } };
  $('dt-add').onclick = () => {
    const t = $('dt-t').value.trim();
    if (!t || !$('dt-d').value) return toast('Wpisz nazwę i datę', 'err');
    items.push({t, e: $('dt-e').value, d: $('dt-d').value, r: $('dt-r').value}); $('dt-t').value = ''; draw();
  };
  $('dt-save').onclick = async () => {
    const live = findMod(mid);
    if (!live) return closeModal();
    live.config = Object.assign({}, live.config, {items});
    const r = S.edit ? {ok: true} : await api('/api/panel', S.panel, 'PUT');
    toast(r.ok ? 'Zapisano daty' : 'Nie zapisano: ' + (r.error || ''), r.ok ? '' : 'err');
    closeModal(); renderBodies(true);
  };
}
