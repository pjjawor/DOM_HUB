/* Moduly swiatel i przelacznikow. */
import {esc} from '../core/dom.js';
import {F} from '../core/fields.js';
import {fmt} from '../core/format.js';
import {I} from '../core/icons.js';
import {SWITCH_STYLES} from '../core/looks.js';
import {theme} from '../core/theme.js';
import {byKind, deviceOptions, devStatus, ents, lightTargets, lockMark, offText, resolve, targetIds} from '../home/devices.js';
import {lightChips, presetById, PRESETS, SWATCHES} from '../home/lights.js';
import {listTitle} from './common.js';
import {swkHtml} from './switches.js';

function sliderHtml(kind, label, val, m, id) {
  const cls = kind === 'bri' ? 'bri' : 'tmp';
  return '<div class="slider-row"><label>' + label + '</label><input type="range" class="' + cls + '" min="' + (kind === 'bri' ? 1 : 0) +
    '" max="100" value="' + val + '" style="--v:' + val + '%" data-a="' + kind + '" data-mid="' + m.id + '"' + (id ? ' data-id="' + esc(id) + '"' : '') +
    '><output>' + val + (kind === 'bri' ? '%' : '') + '</output></div>';
}

export function lightHtml(m, c) {
  const e = resolve(m.config.id);
  if (!e) return '<div class="empty">Brak żarówki.<br>Wybierz urządzenie w ustawieniach modułu.</div>';
  const caps = e.caps || ['brightness'];
  let h = '<div class="dev-head' + (e.online ? '' : ' offline') + '"><div class="dev-ico' + (e.on ? ' on' : '') + '">' + I.bulb +
    '</div><div class="dev-text"><div class="dev-name">' + esc(m.config.name || e.name) + '</div><div class="dev-st">' + esc(devStatus(e)) +
    '</div></div>' + (m.id === 'popup' ? '' : '<button class="icon-btn dev-gear" data-a="dev-open" data-id="' + esc(e.id) + '" aria-label="Ustawienia żarówki" title="Ustawienia i tryby tej żarówki">⚙</button>') +
    '<button class="switch' + (e.on ? ' on' : '') + '" data-a="toggle" data-id="' + esc(e.id) + '" aria-label="Przełącz"></button></div>';
  let room = c.ph - 62;
  const parts = [];
  if (room >= 46) { parts.push(sliderHtml('bri', 'Jasność', e.brightness || 50, m, e.id)); room -= 46; }
  if (m.config.temp !== false && caps.includes('temp') && room >= 46) { parts.push(sliderHtml('tmp', 'Barwa', e.temp ?? 50, m, e.id)); room -= 46; }
  const list = lightChips(e, m.config.list || []);
  if (m.config.presets !== false && list.length && room >= 50) {
    const rows = room >= 104 ? 2 : 1, per = Math.max(2, Math.floor(c.pw / 112));
    parts.push('<div class="presets">' + list.slice(0, rows * per).map((p) => '<button class="chip" data-a="preset" data-p="' + p.id + '" data-t="' + esc(e.id) +
      '">' + (p.id === '__def' ? '⭐ ' : '<span class="sw" style="background:' + p.c + '"></span>') + esc(p.n) + '</button>').join('') + '</div>');
    room -= rows * 50;
  }
  if (m.config.colors !== false && caps.includes('color') && room >= 52) {
    const per = Math.max(4, Math.floor((c.pw + 8) / 52)), rows = Math.max(1, Math.floor((room + 8) / 52));
    parts.push('<div class="swatches" style="--sw:' + per + '">' + SWATCHES.slice(0, per * rows).map((s) => '<button data-a="color" data-id="' + esc(e.id) +
      '" data-c="' + s + '" style="background:' + s + '"' + (e.mode === 'colour' && e.color === s ? ' class="cur"' : '') + '></button>').join('') + '</div>');
  }
  return h + (parts.length ? '<div class="light-ctl">' + parts.join('') + '</div>' : '');
}

export const lightsModules = {
  light: {
    n: 'Światło', e: '💡', desc: 'Żarówka: włącz, jasność, barwa, kolory, szybkie tryby', size: [4, 4], min: [3, 1],
    fields: [F.sel('id', 'Urządzenie', () => deviceOptions('bulb')), F.text('name', 'Nazwa (opcjonalnie)'),
      F.check('temp', 'Suwak barwy'), F.check('presets', 'Szybkie tryby'), F.check('colors', 'Kolory'),
      F.multi('list', 'Tryby', () => PRESETS.map((p) => [p.id, p.e + ' ' + p.n]))],
    def: {id: 'auto:bulb:0', temp: true, presets: true, colors: true, list: ['jasno', 'cieple', 'czytanie', 'relaks', 'film', 'noc']},
    render: (m, c) => lightHtml(m, c, true),
  },
  color: {
    n: 'Kolory', e: '🎨', desc: 'Kolor, barwa i jasność dla jednej lampy albo wszystkich', size: [5, 3], min: [3, 2],
    fields: [F.sel('target', 'Cel', () => deviceOptions('bulb', true)), F.text('title', 'Tytuł')],
    def: {target: 'bulbs', title: 'Kolory'},
    render: (m, c) => {
      const e = m.config.target === 'bulbs' ? byKind('bulb').find((x) => x.on) || byKind('bulb')[0] : resolve(m.config.target);
      const bri = e && e.brightness ? e.brightness : 70;
      let h = '<h3>' + esc(m.config.title || 'Kolory') + '<span class="r">' + esc(m.config.target === 'bulbs' ? 'wszystkie światła' : (e ? e.name : '')) + '</span></h3>';
      h += '<div class="light-ctl" style="margin-top:4px">' + sliderHtml('bri', 'Jasność', bri, m) +
        sliderHtml('tmp', 'Barwa', e && e.temp !== null && e.temp !== undefined ? e.temp : 50, m);
      const per = Math.max(4, Math.floor((c.pw + 8) / 52)), rows = Math.max(0, Math.floor((c.ph - 130) / 52));
      if (rows) h += '<div class="swatches" style="--sw:' + per + '">' + SWATCHES.slice(0, per * rows).map((s) => '<button data-a="color" data-mid="' + m.id +
        '" data-c="' + s + '" style="background:' + s + '"' + (e && e.mode === 'colour' && e.color === s ? ' class="cur"' : '') + '></button>').join('') + '</div>';
      return h + '</div>';
    },
  },
  devices: {
    n: 'Urządzenia', e: '🏠', desc: 'Lista urządzeń z przełącznikami i mocą', size: [5, 4], min: [3, 2],
    fields: [F.text('title', 'Tytuł'),
      F.multi('ids', 'Wybrane urządzenia', () => ents().map((e) => [e.id, e.name])),
      F.sel('kind', 'Gdy nic nie wybrano, pokaż', [['all', 'Wszystkie'], ['bulb', 'Światła'], ['switch', 'Gniazdka i przełączniki']]),
      F.text('room', 'Tylko pokój (opcjonalnie)'), F.check('power', 'Pokaż moc gniazdek'), F.num('cols', 'Kolumny (0 = auto)', 0, 4),
      F.head('Dotknięcie przełącza, przytrzymanie otwiera szybkie ustawienia urządzenia. Ochronę przed przypadkowym wyłączeniem ustawisz tam albo w ⚙ → Nazwy, pokoje i ochrona.')],
    def: {title: 'Urządzenia', ids: [], kind: 'all', room: '', power: true, cols: 0},
    render: (m, c) => {
      const picked = Array.isArray(m.config.ids) ? m.config.ids : [];
      let list = picked.length ? picked.map((id) => ents().find((e) => e.id === id)).filter(Boolean) : byKind(m.config.kind || 'all');
      if (m.config.room && !picked.length) list = list.filter((e) => (e.room || '').toLowerCase() === m.config.room.toLowerCase());
      const on = list.filter((e) => e.on).length;
      let h = '<h3>' + esc(m.config.title || 'Urządzenia') + '<span class="r">' + (list.length ? on + ' z ' + list.length + ' włączonych' : '') +
        '<button class="h-add" data-a="add-dev" aria-label="Dodaj urządzenie">＋ Dodaj</button></span></h3>';
      if (!list.length) return h + '<div class="empty">Brak urządzeń.<br><button class="btn primary" data-a="add-dev">➕ Dodaj urządzenie</button></div>';
      const cols = Number(m.config.cols) || (c.pw > 640 ? 3 : c.pw > 300 ? 2 : 1);
      return h + '<div class="dev-list" style="--dc:' + cols + '">' + list.map((e) => {
        const plug = e.kind !== 'bulb';
        const long = e.name.length > 11, wt = plug && m.config.power !== false && e.power_w !== null && e.power_w !== undefined ? fmt(e.power_w, e.power_w < 10 ? 1 : 0) + ' W' : '';
        const pw = wt && !long ? '<span class="pw">' + wt + '</span>' : '';      // dluga nazwa: moc w drugiej linii, nazwa w calosci
        return '<div class="dev-tile' + (e.on ? ' on' : '') + (plug ? ' plug' : '') + (e.online ? '' : ' offline') +
          '" data-a="toggle" data-id="' + esc(e.id) + '"><div class="dev-ico' + (plug ? ' plug' : '') + (e.on ? ' on' : '') + '">' +
          (plug ? I.plug : I.bulb) + '</div><div class="dev-text"><div class="dev-name' + (e.name.length > 18 ? ' xlong' : long ? ' long' : '') + '">' + esc(e.name) + '</div><div class="dev-st">' +
          lockMark(e) + esc(plug ? (e.online ? (e.on ? 'włączone' : 'wyłączone') : offText(e)) : devStatus(e)) + (wt && long ? ' · <b class="pw-in">' + wt + '</b>' : '') + '</div></div>' + pw + '</div>';
      }).join('') + '</div>';
    },
  },
  switch: {
    n: 'Przełącznik', e: '🔌', desc: 'Jedno urządzenie: włącz/wyłącz, moc teraz', size: [3, 2], min: [2, 1],
    fields: [F.sel('id', 'Urządzenie', () => deviceOptions('all')), F.text('name', 'Nazwa (opcjonalnie)'),
      F.sel('style', 'Wygląd włącznika', [['auto', 'Jak w całym panelu']].concat(SWITCH_STYLES), 'wspólny styl: ⚙ → Wygląd')],
    def: {id: 'auto:switch:0', style: 'auto'},
    render: (m) => {
      const e = resolve(m.config.id), st = m.config.style === undefined || m.config.style === 'auto' ? theme().sw || '' : m.config.style;
      if (st && e) return '<div class="swk-one">' + swkHtml(e, st, m.config.name) + '</div>';
      if (!e) return '<div class="empty">Wybierz urządzenie w ustawieniach modułu</div>';
      const plug = e.kind !== 'bulb';
      return '<div class="dev-head' + (e.online ? '' : ' offline') + '" style="margin:auto 0"><div class="dev-ico' + (plug ? ' plug' : '') + (e.on ? ' on' : '') + '">' +
        (plug ? I.plug : I.bulb) + '</div><div class="dev-text"><div class="dev-name">' + esc(m.config.name || e.name) +
        '</div><div class="dev-st">' + lockMark(e) + esc(devStatus(e)) + '</div></div><button class="switch' + (plug ? ' teal' : '') + (e.on ? ' on' : '') +
        '" data-a="toggle" data-id="' + esc(e.id) + '" aria-label="Przełącz"></button></div>';
    },
  },
  switches: {
    n: 'Tablica włączników', e: '🎛️', desc: 'Kilka włączników obok siebie w wybranym stylu', size: [4, 3], min: [2, 1],
    fields: [F.text('title', 'Tytuł (opcjonalnie)'), F.multi('ids', 'Urządzenia (nic = wszystkie)', () => ents().map((e) => [e.id, e.name])),
      F.sel('style', 'Wygląd włączników', [['auto', 'Jak w całym panelu']].concat(SWITCH_STYLES.slice(1))), F.num('cols', 'Kolumny (0 = auto)', 0, 6)],
    def: {title: '', ids: [], style: 'wall', cols: 0},
    render: (m, c) => {
      const ids = m.config.ids || [], list = ids.length ? ids.map((i) => ents().find((e) => e.id === i)).filter(Boolean) : byKind('all');
      if (!list.length) return '<div class="empty">Brak urządzeń</div>';
      const st = (m.config.style === 'auto' || !m.config.style ? theme().sw : m.config.style) || 'wall', tall = st === 'wall' || st === 'lever' || st === 'power';
      const ph = c.ph - (m.config.title ? 28 : 0), mw = tall ? 92 : 150, mh = tall ? 100 : 56, rows = Math.max(1, Math.floor((ph + 8) / (mh + 8)));
      const want = Math.max(Math.ceil(list.length / rows), Math.round(Math.sqrt(list.length * c.pw / ph / (tall ? 0.95 : 3))));      // kafle zblizone do kwadratu
      const cols = Number(m.config.cols) || Math.max(1, Math.min(want, list.length, Math.floor((c.pw + 8) / (mw + 8))));
      const show = list.slice(0, cols * rows);
      return (m.config.title ? listTitle(m, '', list.filter((e) => e.on).length + ' z ' + list.length) : '') +
        '<div class="swk-grid" style="--k:' + cols + ';--kr:' + Math.ceil(show.length / cols) + '">' + show.map((e) => swkHtml(e, st)).join('') + '</div>';
    },
  },
  scenes: {
    n: 'Szybkie tryby', e: '✨', desc: 'Przyciski trybów światła dla lampy albo wszystkich', size: [3, 4], min: [2, 2],
    fields: [F.text('title', 'Tytuł'), F.sel('target', 'Cel', () => deviceOptions('bulb', true)),
      F.multi('list', 'Tryby', () => PRESETS.map((p) => [p.id, p.e + ' ' + p.n]))],
    def: {title: 'Tryby światła', target: 'bulbs', list: ['jasno', 'cieple', 'relaks', 'film', 'noc', 'off']},
    render: (m, c) => {
      const list = (m.config.list || []).map(presetById).filter(Boolean);
      const cols = c.pw > 420 ? 3 : c.pw > 200 ? 2 : 1;
      return '<h3>' + esc(m.config.title || 'Tryby') + '</h3><div class="scene-grid" style="--sc:' + cols + '">' +
        list.map((p) => '<button data-a="preset" data-p="' + p.id + '" data-t="' + esc(m.config.target || 'bulbs') + '"><span class="e" style="background:' +
          p.c + '33">' + p.e + '</span>' + esc(p.n) + '</button>').join('') + '</div>';
    },
  },
  button: {
    n: 'Przycisk', e: '🔘', size: [2, 2], min: [1, 1], flat: true,
    desc: 'Przełącznik świateł albo dowolna akcja: tryb, strona, minutnik, mowa',
    fields: [F.sel('action', 'Akcja', [['lights_toggle', 'Światła: zgaś / zapal (przełącznik)'], ['toggle', 'Przełącz urządzenie'],
      ['lights_off', 'Tylko zgaś wszystkie światła'], ['lights_on', 'Tylko zapal wszystkie światła'], ['preset', 'Tryb światła'],
      ['page', 'Przejdź do strony'], ['timer', 'Minutnik'], ['say', 'Powiedz tekst'], ['command', 'Polecenie głosowe (tekst)']]),
      F.head('Przełącznik: napis i kolor zależą od tego, czy światło świeci'),
      F.text('label', 'Napis, gdy świeci (dotyk zgasi)'), F.text('icon', 'Ikona, gdy świeci'),
      F.text('label_off', 'Napis, gdy zgaszone (dotyk zapali)'), F.text('icon_off', 'Ikona, gdy zgaszone'),
      F.sel('target', 'Urządzenie / cel', () => deviceOptions('all', true), 'dla: przełącznik, przełącz, tryb światła'),
      F.head('Pozostałe akcje'),
      F.sel('preset', 'Tryb', () => PRESETS.map((p) => [p.id, p.e + ' ' + p.n])),
      F.num('page', 'Numer strony', 1, 12), F.num('minutes', 'Minuty', 1, 1440), F.text('text', 'Tekst', 'dla: powiedz, polecenie'),
      F.check('accent', 'Wyróżniony')],
    def: {action: 'lights_toggle', label: 'Zgaś światła', icon: '🌙', label_off: 'Zapal światła', icon_off: '💡', target: 'bulbs',
      preset: 'jasno', page: 1, minutes: 10, text: '', accent: false},
    render: (m) => {
      const c = m.config;
      if (c.action === 'lights_toggle' || c.action === 'toggle') {
        const tg = c.target || 'bulbs';
        const on = tg === 'bulbs' ? byKind('bulb').some((e) => e.on) : !!(resolve(tg) || {}).on;
        const lab = on ? (c.label || (c.action === 'toggle' ? 'Wyłącz' : 'Zgaś światła')) : (c.label_off || (c.action === 'toggle' ? 'Włącz' : 'Zapal światła'));
        const ico = on ? (c.icon ?? '🌙') : (c.icon_off ?? '💡');
        return '<button class="big-btn sw-btn ' + (on ? 'is-on' : 'is-off') + '" data-a="button" data-mid="' + m.id + '" aria-pressed="' + on + '">' +
          (ico ? '<span class="e">' + esc(ico) + '</span>' : '') + esc(lab) + '</button>';
      }
      return '<button class="big-btn' + (c.accent ? ' accent' : '') + '" data-a="button" data-mid="' + m.id + '">' +
        (c.icon ? '<span class="e">' + esc(c.icon) + '</span>' : '') + esc(c.label || 'Przycisk') + '</button>';
    },
  },
  dimmer: {
    n: 'Ściemniacz', e: '🔆', desc: 'Jeden duży suwak jasności: lampa, pokój albo wszystkie światła', size: [4, 2], min: [3, 1],
    fields: [F.sel('target', 'Cel', () => lightTargets()), F.text('title', 'Tytuł (opcjonalnie)')], def: {target: 'bulbs', title: ''},
    render: (m, c) => {
      const tg = m.config.target || 'bulbs', ids = targetIds(tg), list = byKind('bulb').filter((e) => !ids || ids.includes(e.id)), on = list.filter((e) => e.on);
      const bri = on.length ? Math.round(on.reduce((a, e) => a + (e.brightness || 100), 0) / on.length) : 0, lab = m.config.title || (lightTargets().find((x) => x[0] === tg) || [0, 'Światło'])[1];
      return (c.ph > 80 ? listTitle(m, lab, on.length ? bri + '%' : 'zgaszone') : '') + '<div class="p3-dim"><button class="dev-ico' + (on.length ? ' on' : '') + '" data-a="dim-toggle" data-t="' + esc(tg) + '" aria-label="Włącz lub wyłącz">' + I.bulb + '</button>' +
        '<input type="range" class="bri" min="1" max="100" value="' + (bri || 1) + '" data-a="bri" data-mid="' + m.id + '" data-id="' + esc(ids && ids.length === 1 ? ids[0] : tg) + '" style="--v:' + bri + '%" aria-label="Jasność"></div>';
    },
  },
};
