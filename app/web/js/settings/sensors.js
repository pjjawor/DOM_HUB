/* Czujniki: nazwy i pokoje. */
import {refresh} from '../app/connection.js';
import {postOk} from '../core/api.js';
import {closeModal, nav, showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {oskBind, oskHtml} from '../core/keyboard.js';
import {toast} from '../core/toast.js';
import {sensorsNow} from '../home/sensors.js';
import {sensorRow} from '../modules/home.js';
import {openScan} from './scan.js';

export async function openSensors() {
  const list = sensorsNow();
  showModal('Czujniki', (list.length ? list.map((x) => '<div class="sen"><div class="sen-h">' + sensorRow(x) + '</div><div class="sen-f"><input data-osk data-sn-n="' + esc(x.id) + '" value="' + esc(x.name) + '" aria-label="Nazwa"><input data-osk data-sn-r="' + esc(x.id) + '" value="' + esc(x.room || '') + '" placeholder="Pokój" aria-label="Pokój">' +
    '<span class="muted small">' + esc({ble: 'Bluetooth', tuya: 'Tuya', shelly: 'Shelly'}[x.source] || x.source) + '</span><button class="btn small danger" data-sn-d="' + esc(x.id) + '">' + (x.source === 'ble' ? 'Usuń' : 'Ukryj') + '</button></div></div>').join('') + oskHtml()
    : '<p class="muted">Nie ma jeszcze czujników. Termometry, czujniki otwarcia, ruchu i zalania z aplikacji Tuya pojawią się tu same po dodaniu; czujniki Bluetooth (Shelly BLU, Xiaomi ATC) dodasz w „Szukaj”.</p>'),
    '<button class="btn" id="sen-s">🔎 Szukaj w domu</button><span class="grow"></span>' + (list.length ? '<button class="btn primary" id="sen-ok">Zapisz</button>' : ''));
  oskBind($('modal-body'), true);
  $('sen-s').onclick = () => nav(openScan, 'bt');
  $('modal-body').onclick = async (ev) => { const b = ev.target.closest('[data-sn-d]'); if (b) { const x = list.find((q) => q.id === b.dataset.snD); await postOk('/api/sensors', x.source === 'ble' ? {id: x.id, remove: true} : {id: x.id, hidden: true}, 'Gotowe'); await refresh(); openSensors(); } };
  if ($('sen-ok')) $('sen-ok').onclick = async () => {
    for (const x of list) {
      const q = (a) => $('modal-body').querySelector('[' + a + '="' + CSS.escape(x.id) + '"]').value.trim(), n = q('data-sn-n'), rm = q('data-sn-r');
      if (n !== x.name || rm !== (x.room || '')) await postOk('/api/sensors', {id: x.id, name: n, room: rm});
    }
    toast('Zapisano czujniki'); closeModal(); refresh();
  };
}
