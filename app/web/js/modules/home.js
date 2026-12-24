/* Moduly domu: pokoj, sceny, automatyzacje, czujniki, obecnosc. */
import {autoNow} from '../automations/list.js';
import {esc} from '../core/dom.js';
import {F} from '../core/fields.js';
import {hmOf, whenTxt} from '../core/format.js';
import {SWITCH_STYLES} from '../core/looks.js';
import {S} from '../core/state.js';
import {theme} from '../core/theme.js';
import {ents, roomsNow, sameRoom} from '../home/devices.js';
import {MEAS, sensorsNow} from '../home/sensors.js';
import {listTitle} from './common.js';
import {swkHtml} from './switches.js';

export function sensorRow(x) {
  const vals = Object.entries(x.text || {}).filter(([k]) => k !== 'button' && !(k === 'battery' && x.values.battery > 25) && k !== 'voltage' && k !== 'rotation');
  return '<div class="p3-sens' + (x.online === false ? ' offline' : '') + '"><span class="nm">' + esc(x.name) + '<small>' + esc(x.online === false ? 'brak sygnału od ' + whenTxt(x.ts) : x.room || '') + '</small></span><span class="vv">' +
    (vals.length ? vals.map(([k, t]) => '<span class="' + (MEAS[k] && MEAS[k].al && x.values[k] ? 'alarm' : MEAS[k] && MEAS[k].yes && x.values[k] ? 'yes' : '') + '">' + ((MEAS[k] || {}).e || '') + ' ' + esc(t) + '</span>').join('') : '<span class="muted">czekam na odczyt</span>') + '</span></div>';
}

export const homeModules = {
  room: {
    n: 'Pokój', e: '🛋️', desc: 'Wszystko z jednego pokoju: światła, gniazdka, temperatura', size: [4, 4], min: [3, 2],
    fields: [F.sel('room', 'Pokój', () => roomsNow().map((r) => [r, r]), 'pokoje ustawisz w ⚙ → Nazwy, pokoje i ochrona'), F.text('title', 'Tytuł (opcjonalnie)'),
      F.sel('style', 'Wygląd włączników', [['auto', 'Jak w całym panelu']].concat(SWITCH_STYLES))],
    def: {room: '', title: '', style: 'auto'},
    render: (m, c) => {
      const room = m.config.room || roomsNow()[0] || '';
      if (!room) return '<div class="empty">Nie ma jeszcze pokoi.<br><button class="btn small" data-a="p3-rooms">Przypisz urządzenia do pokoi</button></div>';
      const list = ents().filter((e) => sameRoom(e, room)), bulbs = list.filter((e) => e.kind === 'bulb'), on = bulbs.filter((e) => e.on);
      const cl = {}; sensorsNow().filter((x) => sameRoom(x, room) && x.online !== false).forEach((x) => Object.entries(x.text).forEach(([k, t]) => { if (['temperature', 'humidity', 'co2', 'contact'].includes(k) && !cl[k]) cl[k] = MEAS[k].e + ' ' + t; }));
      let h = listTitle(m, room, Object.values(cl).map(esc).join('&nbsp; ')), used = 30;
      if (bulbs.length) {
        const bri = on.length ? Math.round(on.reduce((a, e) => a + (e.brightness || 100), 0) / on.length) : 0;
        h += '<div class="p3-rl"><button class="big-btn sw-btn ' + (on.length ? 'is-on' : 'is-off') + '" data-a="room-lights" data-r="' + esc(room) + '">' + (on.length ? '🌙 Zgaś' : '💡 Zapal') + '</button>' +
          (c.pw > 250 && on.length ? '<input type="range" class="bri" min="1" max="100" value="' + bri + '" data-a="bri" data-mid="' + m.id + '" data-id="' + esc(bulbs.length === 1 ? bulbs[0].id : 'room:' + room) +
            '" style="--v:' + bri + '%" aria-label="Jasność"><output>' + bri + '%</output>' : '') + '</div>';
        used += 62;
      }
      const st = m.config.style === 'auto' || m.config.style === undefined ? theme().sw || 'tile' : m.config.style || 'tile';
      const cols = c.pw > 420 ? 3 : c.pw > 230 ? 2 : 1, rows = Math.max(1, Math.floor((c.ph - used) / 74));
      const show = list.slice(0, cols * rows);
      return h + (show.length ? '<div class="swk-grid" style="--k:' + cols + ';--kr:' + Math.ceil(show.length / cols) + '">' + show.map((e) => swkHtml(e, st)).join('') + '</div>' : '<div class="empty">Brak urządzeń w tym pokoju</div>');
    },
  },
  myscenes: {
    n: 'Sceny', e: '🎭', desc: 'Kilka akcji na jeden przycisk: Dobranoc, Film, Wychodzę', size: [4, 3], min: [2, 1],
    fields: [F.text('title', 'Tytuł'), F.multi('ids', 'Sceny (nic = wszystkie)', () => autoNow().scenes.map((x) => [x.id, x.icon + ' ' + x.name])), F.num('cols', 'Kolumny (0 = auto)', 0, 6)],
    def: {title: 'Sceny', ids: [], cols: 0},
    render: (m, c) => {
      const ids = m.config.ids || [], all = autoNow().scenes, list = ids.length ? ids.map((i) => all.find((x) => x.id === i)).filter(Boolean) : all;
      const cols = Number(m.config.cols) || (c.pw > 640 ? 4 : c.pw > 330 ? 3 : c.pw > 170 ? 2 : 1), low = c.ph < 90, rows = Math.max(1, Math.floor((c.ph - (low ? 0 : 28) + 8) / 66));
      return (low ? '' : listTitle(m, 'Sceny', '<button class="h-add" data-a="scenes-open">✎ Zmień</button>')) + (list.length ? '<div class="p3-scenes" style="--k:' + cols + '">' +
        list.slice(0, cols * rows).map((x) => '<button data-a="scene-run" data-id="' + esc(x.id) + '" class="' + (x.running ? 'run' : '') + '" style="--sc-c:' + esc(x.color) + '"><span class="e">' + esc(x.icon) + '</span>' + esc(x.name) + '</button>').join('') + '</div>'
        : '<div class="empty">Brak scen<br><button class="btn small" data-a="scenes-open">＋ Dodaj</button></div>');
    },
  },
  autos: {
    n: 'Automatyzacje', e: '⚡', desc: 'Lista reguł „gdy… zrób…” z włącznikami', size: [4, 4], min: [3, 2],
    fields: [F.text('title', 'Tytuł')], def: {title: 'Automatyzacje'},
    render: (m, c) => {
      const list = autoNow().rules, rows = Math.max(1, Math.floor((c.ph - 28) / 58));
      return listTitle(m, 'Automatyzacje', '<button class="h-add" data-a="autos-open">✎ Zmień</button>') + (list.length ? '<div class="p3-list">' + list.slice(0, rows).map((r) =>
        '<div class="p3-row' + (r.enabled ? '' : ' dim') + '"><span class="e">' + esc(r.icon) + '</span><span class="nm">' + esc(r.name) + '<small>' + esc(r.last ? 'ostatnio ' + whenTxt(r.last) : r.when) + '</small></span><button class="switch teal' +
        (r.enabled ? ' on' : '') + '" data-a="auto-toggle" data-id="' + esc(r.id) + '" data-on="' + (r.enabled ? 0 : 1) + '" aria-label="Włącz lub wyłącz regułę"></button></div>').join('') + '</div>' +
        (list.length > rows ? '<div class="en-note">i jeszcze ' + (list.length - rows) + '</div>' : '') : '<div class="empty">Brak reguł<br><button class="btn small" data-a="autos-open">＋ Dodaj pierwszą</button></div>');
    },
  },
  sensors: {
    n: 'Czujniki', e: '🌡️', desc: 'Temperatura, wilgotność, okna, ruch (Tuya, Shelly, Bluetooth)', size: [4, 3], min: [2, 2],
    fields: [F.text('title', 'Tytuł'), F.multi('ids', 'Czujniki (nic = wszystkie)', () => sensorsNow().map((x) => [x.id, x.name]))], def: {title: 'Czujniki', ids: []},
    render: (m, c) => {
      const ids = m.config.ids || [], list = sensorsNow().filter((x) => !ids.length || ids.includes(x.id)), rows = Math.max(1, Math.floor((c.ph - 28) / 50));
      return listTitle(m, 'Czujniki', '<button class="h-add" data-a="scan-open">🔎 Szukaj</button>') + (list.length ? '<div class="p3-list">' + list.slice(0, rows).map(sensorRow).join('') + '</div>' :
        '<div class="empty">Brak czujników.<br><small>Termometr lub czujnik okna Tuya pojawi się tu sam; Bluetooth dodasz w „Szukaj”.</small></div>');
    },
  },
  presence: {
    n: 'Kto w domu', e: '🏠', desc: 'Czy ktoś jest w domu i skąd to wiadomo', size: [3, 2], min: [2, 1],
    fields: [F.text('title', 'Tytuł')], def: {title: ''},
    render: (m, c) => {
      const p = (S.state && S.state.presence) || {};
      if (!p.configured) return '<div class="empty">Nie wiem, czy ktoś jest w domu<br><button class="btn small" data-a="presence-open">Ustaw wykrywanie</button></div>';
      const why = (p.home ? p.reasons : p.away_reasons) || [];
      return '<button class="p3-pres ' + (p.home ? 'home' : 'away') + '" data-a="presence-open"><span class="e">' + (p.home ? '🏠' : '🚪') + '</span><span class="nm">' + esc(p.home ? (m.config.title || 'Ktoś jest w domu') : 'Nikogo nie ma') +
        (c.ph > 60 ? '<small>' + (p.since ? 'od ' + hmOf(p.since) : '') + (why.length ? ' · ' + esc(why[0]) : '') + '</small>' : '') + '</span></button>';
    },
  },
};
