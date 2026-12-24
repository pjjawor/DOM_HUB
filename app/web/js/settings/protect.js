/* Nazwy, pokoje i ochrona urzadzen. */
import {refresh} from '../app/connection.js';
import {api} from '../core/api.js';
import {closeModal, nav, showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {oskBind, oskHtml} from '../core/keyboard.js';
import {toast} from '../core/toast.js';
import {PROTECT} from '../home/devices.js';
import {openTuya} from './tuya.js';

export async function openProtect() {
  const res = await api('/api/devices/prefs');
  if (!res.ok) return toast('Nie można wczytać urządzeń', 'err');
  const h = '<div class="dev-prefs"><span class="h">Urządzenie</span><span class="h">Nazwa w panelu i dla głosu</span><span class="h">Pokój</span><span class="h">Ochrona</span>' +
    res.devices.map((d) => '<span>' + (d.kind === 'bulb' ? '💡 ' : '🔌 ') + esc(d.name) + '</span>' +
      '<input data-osk data-pn="' + esc(d.id) + '" value="' + esc(d.name) + '">' + '<input data-osk data-pr="' + esc(d.id) + '" value="' + esc(d.room || '') + '" placeholder="np. Pokój">' +
      '<select data-pp="' + esc(d.id) + '">' + PROTECT.map(([k, l]) => '<option value="' + k + '"' + (k === d.protect ? ' selected' : '') + '>' + esc(l) + '</option>').join('') + '</select>').join('') +
    '</div><div class="info-box"><b>Nazwa</b> i <b>pokój</b> są też dla głosu: „zgaś lodówkę”, „zgaś światło w pokoju”. ' +
    '<b>Pytaj</b> = przed włączeniem lub wyłączeniem panel pokazuje „Na pewno?”, a Mochi głosem pyta i przełącza dopiero po „tak” (domyślne dla gniazdek). ' +
    '<b>Zablokowane</b> = nie da się przełączyć ani z panelu, ani głosem (np. lodówka). Jedno urządzenie ustawisz też, przytrzymując jego kafel.</div>' + oskHtml();
  showModal('Nazwy, pokoje i ochrona', h, '<button class="btn" id="dp-add">➕ Dodaj urządzenia</button><button class="btn" id="dp-reload" title="Ponownie wczytaj /etc/domhub/devices.json">🔄 Wczytaj ponownie</button><span style="flex:1"></span>' +
    '<button class="btn" data-close>Anuluj</button><button class="btn primary" id="dp-save">Zapisz</button>');
  oskBind($('modal-body'), true);
  $('dp-add').onclick = () => nav(openTuya);
  $('dp-reload').onclick = async () => { await api('/api/reload', {}); toast('Wczytano urządzenia ponownie'); nav(openProtect); };
  $('dp-save').onclick = async () => {
    const body = {};
    res.devices.forEach((d) => {
      const q = (a) => $('modal-body').querySelector('[' + a + '="' + CSS.escape(d.id) + '"]');
      body[d.id] = {name: q('data-pn').value, room: q('data-pr').value, protect: q('data-pp').value};
    });
    const r = await api('/api/devices/prefs', body, 'PUT');
    toast(r.ok ? 'Zapisano urządzenia' : 'Błąd zapisu', r.ok ? '' : 'err');
    if (r.ok) { closeModal(); refresh(); }
  };
}
