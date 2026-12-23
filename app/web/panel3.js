/* DomHub - czesc trzecia panelu: automatyzacje, sceny, szukanie urzadzen (siec, Bluetooth), czujniki, powitanie,
   nowe moduly, style wlacznikow i gotowe strony. Laduje sie po panel.js i panel2.js i uzywa ich funkcji.
   Dane: state.{sensors, auto, lists, banner, spoken, kiosk_cmd} (home.py), /api/automations, /api/scan. */
'use strict';

/* miary czujnikow: te same klucze co MEASURES w sensors.py */
const MEAS = {
  temperature: {n: 'Temperatura', u: '°C', d: 1, e: '🌡️'}, humidity: {n: 'Wilgotność', u: '%', d: 0, e: '💧'}, pressure: {n: 'Ciśnienie', u: 'hPa', d: 0, e: '🧭'},
  illuminance: {n: 'Jasność', u: 'lx', d: 0, e: '☀️'}, co2: {n: 'CO₂', u: 'ppm', d: 0, e: '🫧'}, pm25: {n: 'Pył PM2.5', u: 'µg/m³', d: 0, e: '🌫️'},
  moisture: {n: 'Wilgotność gleby', u: '%', d: 0, e: '🌱'}, battery: {n: 'Bateria', u: '%', d: 0, e: '🔋'}, voltage: {n: 'Napięcie', u: 'V', d: 2, e: '⚡'},
  power: {n: 'Moc', u: 'W', d: 0, e: '⚡'}, rotation: {n: 'Kąt', u: '°', d: 0, e: '📐'},
  contact: {n: 'Otwarcie', e: '🚪', yes: 'otwarte', no: 'zamknięte'}, motion: {n: 'Ruch', e: '🏃', yes: 'wykryto ruch', no: 'bez ruchu'},
  occupancy: {n: 'Obecność', e: '🧍', yes: 'ktoś jest', no: 'nikogo nie ma'}, smoke: {n: 'Dym', e: '🔥', yes: 'dym', no: 'brak dymu', al: 1},
  gas: {n: 'Gaz', e: '🔥', yes: 'gaz', no: 'brak gazu', al: 1}, co: {n: 'Czad', e: '☠️', yes: 'czad', no: 'brak czadu', al: 1},
  water: {n: 'Woda', e: '💦', yes: 'zalanie', no: 'sucho', al: 1}, vibration: {n: 'Wibracje', e: '📳', yes: 'wibracje', no: 'spokój'},
  battery_low: {n: 'Słaba bateria', e: '🪫', yes: 'słaba', no: 'dobra'}, button: {n: 'Przycisk', e: '🔘'},
};
const sensorsNow = () => (S.state && S.state.sensors) || [];
const autoNow = () => (S.state && S.state.auto) || {rules: [], scenes: []};
const listsNow = () => (S.state && S.state.lists) || {};
const roomsNow = () => [...new Set(ents().concat(sensorsNow()).map((x) => (x.room || '').trim()).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'pl'));
const sameRoom = (x, r) => (x.room || '').trim().toLowerCase() === String(r || '').trim().toLowerCase();
const hmOf = (ts) => ts ? new Date(ts * 1000).toLocaleTimeString('pl-PL', {hour: '2-digit', minute: '2-digit'}) : '';
function whenTxt(ts) {
  if (!ts) return 'jeszcze nie';
  const d = new Date(ts * 1000), t = new Date(), y = new Date(Date.now() - 86400000);
  return (d.toDateString() === t.toDateString() ? 'dziś' : d.toDateString() === y.toDateString() ? 'wczoraj' : d.toLocaleDateString('pl-PL', {day: 'numeric', month: 'short'})) + ' ' + hmOf(ts);
}
const plN = (n, a, b, c) => n === 1 ? a : (n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14)) ? b : c;

/* --- wlaczniki w stylach ---------------------------------------------------------------------- */
const SWITCH_STYLES = [['', 'Suwak (zwykły)'], ['wall', 'Klawisz ścienny'], ['power', 'Okrągły przycisk zasilania'], ['pill', 'Duża pigułka'],
  ['lever', 'Dźwignia'], ['neon', 'Neon'], ['tile', 'Kolorowy kafel'], ['led', 'Przycisk z diodą']];
const POWER_SVG = '<svg viewBox="0 0 24 24"><path d="M12 3v9"/><path d="M6.6 6.6a8 8 0 1 0 10.8 0"/></svg>';
function swkHtml(e, style, name) {
  const cls = 'swk swk-' + style + (e.on ? ' on' : '') + (e.kind === 'bulb' ? '' : ' plug') + (e.online ? '' : ' offline');
  const lab = '<span class="swk-l"><b>' + esc(name || e.name) + '</b><small>' + lockMark(e) + esc(devStatus(e)) + '</small></span>';
  const art = {wall: '<span class="swk-art"><i></i></span>', power: '<span class="swk-art">' + POWER_SVG + '</span>', pill: '<span class="swk-art"><i>' + (e.on ? 'WŁ' : 'WYŁ') + '</i></span>',
    lever: '<span class="swk-art"><i></i></span>', neon: '<span class="swk-art">' + (e.kind === 'bulb' ? I.bulb : I.plug) + '</span>',
    tile: '<span class="swk-art">' + (e.kind === 'bulb' ? I.bulb : I.plug) + '</span>', led: '<span class="swk-art"><i></i></span>'}[style] || '';
  return '<button class="' + cls + '" data-a="toggle" data-id="' + esc(e.id) + '" aria-pressed="' + !!e.on + '">' + art + lab + '</button>';
}
const oldSwitch = MODULES.switch.render;
MODULES.switch.fields = [F.sel('id', 'Urządzenie', () => deviceOptions('all')), F.text('name', 'Nazwa (opcjonalnie)'),
  F.sel('style', 'Wygląd włącznika', [['auto', 'Jak w całym panelu']].concat(SWITCH_STYLES), 'wspólny styl: ⚙ → Wygląd')];
MODULES.switch.def = {id: 'auto:switch:0', style: 'auto'};
MODULES.switch.render = (m, c) => {
  const st = m.config.style === undefined || m.config.style === 'auto' ? theme().sw || '' : m.config.style, e = resolve(m.config.id);
  if (!st || !e) return oldSwitch(m, c);
  return '<div class="swk-one">' + swkHtml(e, st, m.config.name) + '</div>';
};

/* --- moduly ----------------------------------------------------------------------------------- */
function listTitle(m, dflt, right) { return '<h3>' + esc(m.config.title || dflt) + '<span class="r">' + (right || '') + '</span></h3>'; }
function sensorRow(x) {
  const vals = Object.entries(x.text || {}).filter(([k]) => k !== 'button' && !(k === 'battery' && x.values.battery > 25) && k !== 'voltage' && k !== 'rotation');
  return '<div class="p3-sens' + (x.online === false ? ' offline' : '') + '"><span class="nm">' + esc(x.name) + '<small>' + esc(x.online === false ? 'brak sygnału od ' + whenTxt(x.ts) : x.room || '') + '</small></span><span class="vv">' +
    (vals.length ? vals.map(([k, t]) => '<span class="' + (MEAS[k] && MEAS[k].al && x.values[k] ? 'alarm' : MEAS[k] && MEAS[k].yes && x.values[k] ? 'yes' : '') + '">' + ((MEAS[k] || {}).e || '') + ' ' + esc(t) + '</span>').join('') : '<span class="muted">czekam na odczyt</span>') + '</span></div>';
}
const DATE_REP = [['none', 'raz'], ['week', 'co tydzień'], ['2week', 'co 2 tygodnie'], ['month', 'co miesiąc'], ['year', 'co rok']];
/* najblizszy termin (Date o polnocy) albo null, gdy jednorazowy juz minal */
function nextDate(x, today) {
  const p = /^(\d{4})-(\d\d)-(\d\d)$/.exec(x.d || '');
  if (!p) return null;
  const t = new Date(today || Date.now()); t.setHours(0, 0, 0, 0);
  const base = new Date(Number(p[1]), Number(p[2]) - 1, Number(p[3]));
  if (base >= t || x.r === 'none' || !x.r) return base >= t ? base : null;
  if (x.r === 'week' || x.r === '2week') {
    const step = x.r === 'week' ? 7 : 14, days = Math.round((t - base) / 86400000);
    return new Date(base.getFullYear(), base.getMonth(), base.getDate() + Math.ceil(days / step) * step);
  }
  const day = Number(p[3]), at = (y, m) => { const last = new Date(y, m + 1, 0).getDate(); return new Date(y, m, Math.min(day, last)); };   // 31. -> ostatni dzien miesiaca
  if (x.r === 'month') { const d = at(t.getFullYear(), t.getMonth()); return d >= t ? d : at(t.getFullYear(), t.getMonth() + 1); }
  const d = at(t.getFullYear(), Number(p[2]) - 1); return d >= t ? d : at(t.getFullYear() + 1, Number(p[2]) - 1);
}
function daysLeft(d, today) { const t = new Date(today || Date.now()); t.setHours(0, 0, 0, 0); return Math.round((d - t) / 86400000); }
const leftTxt = (n) => n === 0 ? 'dziś' : n === 1 ? 'jutro' : n === 2 ? 'pojutrze' : 'za ' + n + ' dni';
function partOfDay() { const h = new Date().getHours(); return h < 5 ? 'Dobranoc' : h < 18 ? 'Dzień dobry' : 'Dobry wieczór'; }
function wifiQr(ssid, pass) { const q = (s) => String(s || '').replace(/([\\;,:"])/g, '\\$1'); return 'WIFI:T:' + (pass ? 'WPA' : 'nopass') + ';S:' + q(ssid) + ';' + (pass ? 'P:' + q(pass) + ';' : '') + ';'; }
function gaugeSvg(v, min, max, warn, txt, unit) {
  const f = v === null || v === undefined ? 0 : Math.max(0, Math.min(1, (v - min) / ((max - min) || 1))), len = 2 * Math.PI * 80 * 0.75;
  const hot = warn !== '' && warn !== undefined && warn !== null && v !== null && v !== undefined && v >= Number(warn);
  return '<svg class="gauge" viewBox="0 0 200 172"><path class="g-bg" d="M43.4 156.6A80 80 0 1 1 156.6 156.6"/><path class="g-fg' + (hot ? ' hot' : '') + '" d="M43.4 156.6A80 80 0 1 1 156.6 156.6" stroke-dasharray="' +
    (f * len).toFixed(1) + ' 1000"' + (f ? '' : ' style="opacity:0"') + '/><text x="100" y="108" class="g-n">' + esc(txt) + '</text><text x="100" y="134" class="g-u">' + esc(unit) + '</text></svg>';
}

Object.assign(MODULES, {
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
  todo: {
    n: 'Lista zakupów / zadań', e: '🛒', desc: 'Wspólna lista: panel, telefon i głos („dopisz mleko do listy zakupów”)', size: [3, 4], min: [2, 2],
    fields: [F.sel('list', 'Lista', [['zakupy', 'Zakupy'], ['zadania', 'Zadania']]), F.text('title', 'Tytuł (opcjonalnie)')], def: {list: 'zakupy', title: ''},
    render: (m, c) => {
      const k = m.config.list === 'zadania' ? 'zadania' : 'zakupy', rows = Math.max(1, Math.floor((c.ph - 74) / 42));
      const items = (listsNow()[k] || []).slice().sort((a, b) => a.done - b.done), left = items.filter((x) => !x.done).length;
      return listTitle(m, k === 'zakupy' ? 'Zakupy' : 'Zadania', left ? String(left) : '✓') + '<div class="p3-todo">' + (items.length ? items.slice(0, rows).map((x) => todoRow(k, x)).join('') : '<div class="empty">Pusto</div>') + '</div>' +
        '<div class="row-btns"><button class="btn small" data-a="todo-add" data-l="' + k + '">＋ Dopisz</button>' + (items.some((x) => x.done) ? '<button class="btn small" data-a="todo-clean" data-l="' + k + '">Usuń skreślone</button>' : '') + '</div>';
    },
  },
  gauge: {
    n: 'Wskaźnik', e: '🧭', desc: 'Okrągły zegar: moc, temperatura, wilgotność…', size: [2, 2], min: [2, 2],
    fields: [F.sel('src', 'Co pokazać', () => sourceOptions()), F.text('label', 'Podpis (opcjonalnie)'), F.num('min', 'Od', -50, 10000), F.num('max', 'Do', 1, 20000), F.text('warn', 'Czerwony od (puste = nigdy)')],
    def: {src: 'power_now', label: '', min: 0, max: 2000, warn: ''},
    render: (m) => {
      const s = source(m.config.src), v = s.g();
      return '<div class="p3-gauge">' + gaugeSvg(v, Number(m.config.min) || 0, Number(m.config.max) || 100, m.config.warn, fmt(v, v !== null && Math.abs(v) >= 100 ? 0 : s.d), s.u) + '<div class="l">' + esc(m.config.label || s.l) + '</div></div>';
    },
  },
  greeting: {
    n: 'Powitanie', e: '👋', desc: 'Pora dnia, imię i krótko o pogodzie, terminach i liście', size: [4, 2], min: [3, 1],
    fields: [F.text('name', 'Imię (opcjonalnie)')], def: {name: ''}, flat: true,
    render: (m, c) => {
      const s = S.state || {}, w = s.weather, b = s.banner, bits = [];
      if (w) { const r = ((w.days || [])[0] || {}).rain || 0; bits.push(w.icon + ' ' + w.temp + '°, ' + w.desc.toLowerCase() + (r >= 60 ? ' — weź parasol' : '')); }
      const near = allDates().filter((x) => x.left <= 1)[0]; if (near) bits.push((near.e || '📅') + ' ' + leftTxt(near.left) + ': ' + near.t);
      const z = (listsNow().zakupy || []).filter((x) => !x.done).length; if (z) bits.push('🛒 ' + z + ' ' + plN(z, 'rzecz', 'rzeczy', 'rzeczy') + ' na liście');
      if ((s.timers || []).length) bits.push('⏲️ ' + s.timers.length + ' ' + plN(s.timers.length, 'minutnik', 'minutniki', 'minutników'));
      const un = nowItems().filter((x) => x.level !== 'info')[0]; if (un) bits.unshift(un.icon + ' ' + un.title);
      const rows = Math.max(1, Math.floor((c.ph - 50) / 28));
      return '<div class="p3-greet"><b>' + esc(b ? b.title : partOfDay() + (m.config.name ? ', ' + m.config.name : '') + '!') + '</b>' + (b && b.text ? [b.text] : []).concat(bits).slice(0, rows).map((x) => '<span>' + esc(x) + '</span>').join('') + '</div>';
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
  qr: {
    n: 'Kod QR', e: '🔳', desc: 'Wi-Fi dla gości albo dowolny link', size: [2, 3], min: [2, 2],
    fields: [F.sel('kind', 'Rodzaj', [['wifi', 'Wi-Fi dla gości'], ['text', 'Link lub tekst']]), F.text('ssid', 'Nazwa sieci'), F.text('pass', 'Hasło sieci', 'zapisane tylko na Chromebooku; kod zobaczy każdy, kto widzi ekran — najlepiej sieć dla gości'),
      F.text('text', 'Link lub tekst'), F.text('label', 'Podpis')], def: {kind: 'wifi', ssid: '', pass: '', text: '', label: ''},
    render: (m) => {
      const c = m.config, t = c.kind === 'text' ? c.text : c.ssid ? wifiQr(c.ssid, c.pass) : '';
      if (!t) return '<div class="empty">Wpisz dane w ustawieniach modułu<br><small>(✎ u góry → ✎ na module)</small></div>';
      const svg = (S.qr = S.qr || {})[t];
      if (svg === undefined) { S.qr[t] = ''; api('/api/qr', {text: t}).then((r) => { S.qr[t] = r.ok ? r.svg : '<p>Za długi tekst</p>'; renderBodies(true); }); }
      return '<div class="p3-qr"><div class="q">' + (svg || '') + '</div><div class="l">' + esc(c.label || (c.kind === 'text' ? '' : '📶 ' + c.ssid)) + '</div></div>';
    },
  },
  dates: {
    n: 'Ważne daty', e: '🗓️', desc: 'Śmieci, rachunki, urodziny: ile dni zostało (też co tydzień, miesiąc, rok)', size: [3, 3], min: [2, 2],
    fields: [F.text('title', 'Tytuł')], def: {title: 'Ważne daty', items: []},
    render: (m, c) => {
      const list = datesOf(m), rows = Math.max(1, Math.floor((c.ph - 28) / 44));
      return listTitle(m, 'Ważne daty', '<button class="h-add" data-a="dates-open" data-mid="' + m.id + '">✎ Zmień</button>') + (list.length ? '<div class="p3-list">' + list.slice(0, rows).map((x) =>
        '<div class="p3-row' + (x.left <= 1 ? ' hot' : '') + '"><span class="e">' + esc(x.e || '📅') + '</span><span class="nm">' + esc(x.t) + '<small>' + x.at.toLocaleDateString('pl-PL', {weekday: 'short', day: 'numeric', month: 'short'}) + '</small></span><b>' + leftTxt(x.left) + '</b></div>').join('') + '</div>'
        : '<div class="empty">Brak dat<br><button class="btn small" data-a="dates-open" data-mid="' + m.id + '">＋ Dodaj</button></div>');
    },
  },
});
function todoRow(k, x) { return '<button class="p3-t' + (x.done ? ' done' : '') + '" data-a="todo-tick" data-l="' + k + '" data-id="' + esc(x.id) + '"><i>' + (x.done ? '✓' : '') + '</i>' + esc(x.text) + '</button>'; }
function datesOf(m) {
  return ((m.config && m.config.items) || []).map((x) => { const at = nextDate(x); return at && Object.assign({}, x, {at, left: daysLeft(at)}); }).filter(Boolean).sort((a, b) => a.at - b.at);
}
function allDates() { const l = S.panel ? S.panel.pages : []; return l.flatMap((p) => p.modules.filter((m) => m.type === 'dates').flatMap(datesOf)).sort((a, b) => a.at - b.at); }
function lightTargets() { return [['bulbs', 'Wszystkie światła']].concat(roomsNow().filter((r) => byKind('bulb').some((e) => sameRoom(e, r))).map((r) => ['room:' + r.toLowerCase(), 'Pokój: ' + r]), byKind('bulb').map((e) => [e.id, e.name])); }

for (const [cat, ids] of Object.entries({time: ['dates'], home: ['room', 'switches', 'myscenes', 'autos', 'dimmer', 'sensors', 'presence'], energy: ['gauge'], info: ['greeting', 'todo', 'qr']})) {
  const c = MODULE_CATS.find((x) => x[0] === cat); if (c) c[2].push(...ids);
}

/* --- akcje dotyku (onAction2 w panel2.js) ------------------------------------------------------- */
async function postOk(path, body, okTxt) {
  const r = await api(path, body);
  if (!r.ok) toast(r.error || 'Nie udało się', 'err'); else if (okTxt) toast(okTxt);
  return r;
}
const ACT3 = {
  'scene-run': async (t) => { t.classList.add('run'); const r = await postOk('/api/automations/' + t.dataset.id + '/run', {}); if (r.ok) toast('🎭 ' + (r.name || 'Scena')); },
  'auto-toggle': (t) => postOk('/api/automations/' + t.dataset.id + '/enable', {on: t.dataset.on === '1'}),
  'autos-open': () => navRoot(openAutos), 'scenes-open': () => navRoot(openScenes), 'scan-open': () => navRoot(openScan), 'sensors-open': () => navRoot(openSensors),
  'presence-open': () => navRoot(openPresence), 'p3-rooms': () => navRoot(openProtect),
  'room-lights': (t) => setLights('room:' + t.dataset.r, {on: !byKind('bulb').some((e) => sameRoom(e, t.dataset.r) && e.on)}),
  'dim-toggle': (t) => { const ids = targetIds(t.dataset.t); return setLights(t.dataset.t, {on: !byKind('bulb').some((e) => (!ids || ids.includes(e.id)) && e.on)}); },
  'todo-tick': (t) => postOk('/api/lists/' + t.dataset.l, {op: 'toggle', id: t.dataset.id}),
  'todo-clean': (t) => postOk('/api/lists/' + t.dataset.l, {op: 'clear_done'}),
  'todo-add': (t) => openForm(t.dataset.l === 'zakupy' ? 'Dopisz do zakupów' : 'Dopisz zadanie', [F.text('text', 'Co?', 'kilka rzeczy oddziel przecinkami')], {text: ''}, (v) => v.text.trim() && postOk('/api/lists/' + t.dataset.l, {text: v.text})),
  'dates-open': (t) => navRoot(openDates, t.dataset.mid),
  'banner-clear': () => api('/api/banner/clear', {}),
};

/* --- ważne daty: edycja bez wchodzenia w edytor panelu -------------------------------------------- */
function openDates(mid) {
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

/* ===== automatyzacje: opis pol edytora ============================================================ */
const GREET_TIMES = [[1, '1 min'], [5, '5 min'], [15, '15 min'], [30, '30 min'], [0, 'do dotknięcia']];
const DAYS_ALL = [1, 2, 3, 4, 5, 6, 7];
const forF = (l) => ({k: 'for', l: l || 'Od ilu minut (0 = od razu)', t: 'num', min: 0, max: 1440, step: 1, unit: ' min', presets: [[0, 'od razu'], [3, '3'], [10, '10'], [30, '30']]});
const A_DEV = () => [['bulbs', 'Dowolne światło']].concat(lightTargets().slice(1).filter((x) => x[0].startsWith('room:')), byKind('all').map((e) => [e.id, e.name]));
const A_METER = () => ents().filter((e) => e.kind !== 'bulb' || (e.power_w !== null && e.power_w !== undefined)).map((e) => [e.id, e.name + (e.power_w !== null && e.power_w !== undefined ? ' (teraz ' + fmt(e.power_w) + ' W)' : ' (bez pomiaru)')]);
const A_SENS = (btn) => () => sensorsNow().filter((x) => btn ? x.values.button !== undefined || !Object.keys(x.values).length : Object.keys(x.values).some((k) => k !== 'button')).map((x) => [x.id, x.name]);
const OPS = [['above', 'powyżej'], ['below', 'poniżej']], ONOFF = [['on', 'włączone'], ['off', 'wyłączone']];
const WX = [['temp', 'Temperatura na dworze (°C)'], ['rain', 'Szansa deszczu dziś (%)'], ['wind', 'Wiatr (km/h)'], ['aqi', 'Zanieczyszczenie (AQI)']];
const SENS_F = [{k: 'id', l: 'Czujnik', t: 'sel', opts: A_SENS(false), re: 1}, {k: 'measure', t: 'measure', l: 'Co mierzy', re: 1}, {t: 'sval'}];
const MIN_F = (k, l, presets, max) => ({k, l, t: 'num', min: 1, max: max || 10080, step: 5, unit: ' min', presets});
const SPEC = {
  when: {
    arrive: {e: '🏠', n: 'Ktoś wraca do domu', d: {min_away: 0, window: '', gap: true}, need: 'presence', f: [{k: 'gap', l: 'Tylko po przerwie ustawionej przy telefonie (⚙ → Obecność w domu)', t: 'check'}, {k: 'min_away', l: 'Tylko gdy nikogo nie było co najmniej', t: 'num', min: 0, max: 10080, step: 5, unit: ' min', presets: [[0, 'zawsze'], [20, '20 min'], [60, '1 h'], [180, '3 h']]},
      {k: 'window', l: 'Powrót z', t: 'sel', opts: () => [['', 'dowolnego wyjścia']].concat((ED.windows || []).map((w) => [w, w]))}]},
    leave: {e: '🚪', n: 'Wszyscy wyszli', d: {}, need: 'presence', f: []},
    time: {e: '⏰', n: 'O godzinie', d: {at: '18:00', days: DAYS_ALL}, f: [{k: 'at', l: 'Godzina', t: 'time'}, {k: 'days', l: 'Dni', t: 'days'}]},
    sun: {e: '🌇', n: 'Wschód lub zachód słońca', d: {event: 'sunset', offset: 0, days: DAYS_ALL}, f: [{k: 'event', l: 'Kiedy', t: 'sel', opts: [['sunset', 'zachód słońca'], ['sunrise', 'wschód słońca']]},
      {k: 'offset', l: 'Przesunięcie (minus = wcześniej)', t: 'num', min: -240, max: 240, step: 5, unit: ' min', presets: [[-30, '−30'], [0, '0'], [30, '+30'], [60, '+60']]}, {k: 'days', l: 'Dni', t: 'days'}]},
    touch: {e: '👆', n: 'Pierwszy dotyk ekranu', d: {idle: 180}, f: [MIN_F('idle', 'Po przerwie dłuższej niż', [[30, '30 min'], [60, '1 h'], [180, '3 h'], [360, '6 h']], 1440)]},
    voice: {e: '🎙️', n: 'Hasło do Mochi', d: {phrase: ''}, f: [{k: 'phrase', l: 'Gdy powiesz', t: 'text', ph: 'np. idę spać'}]},
    device: {e: '💡', n: 'Urządzenie włączone / wyłączone', d: {id: '', to: 'on', for: 0}, f: [{k: 'id', l: 'Urządzenie', t: 'sel', opts: A_DEV}, {k: 'to', l: 'Stan', t: 'sel', opts: ONOFF}, forF()]},
    finished: {e: '🧺', n: 'Urządzenie skończyło pracę', d: {id: '', watts: 10, for: 3}, f: [{k: 'id', l: 'Gniazdko', t: 'sel', opts: A_METER}, {k: 'watts', l: 'Skończyło, gdy pobiera mniej niż', t: 'num', min: 1, max: 5000, step: 1, unit: ' W', presets: [[5, '5 W'], [10, '10 W'], [30, '30 W']]}, Object.assign(forF('Przez co najmniej'), {min: 1, presets: [[2, '2'], [3, '3'], [5, '5'], [10, '10']]})]},
    power: {e: '⚡', n: 'Pobór prądu', d: {id: '', op: 'above', watts: 100, for: 5}, f: [{k: 'id', l: 'Gniazdko', t: 'sel', opts: A_METER}, {k: 'op', l: 'Pobiera', t: 'sel', opts: OPS}, {k: 'watts', l: 'Moc', t: 'num', min: 0, max: 20000, step: 5, unit: ' W'}, forF('Od ilu minut')]},
    offline: {e: '📵', n: 'Urządzenie nie odpowiada', d: {id: '', for: 10}, f: [{k: 'id', l: 'Urządzenie', t: 'sel', opts: () => byKind('all').map((e) => [e.id, e.name])}, Object.assign(forF('Od ilu minut'), {min: 1, presets: [[5, '5'], [10, '10'], [30, '30']]})]},
    sensor: {e: '🌡️', n: 'Czujnik', d: {id: '', measure: '', op: 'above', value: 0, for: 0}, need: 'sensor', f: SENS_F.concat([forF()])},
    button: {e: '🔘', n: 'Przycisk Bluetooth', d: {id: '', event: 'press'}, need: 'sensor', f: [{k: 'id', l: 'Przycisk', t: 'sel', opts: A_SENS(true)}, {k: 'event', l: 'Naciśnięcie', t: 'sel', opts: [['press', 'pojedyncze'], ['double', 'podwójne'], ['triple', 'potrójne'], ['long', 'długie']]}]},
    weather: {e: '⛅', n: 'Pogoda', d: {key: 'temp', op: 'below', value: 0}, f: [{k: 'key', l: 'Co', t: 'sel', opts: WX}, {k: 'op', l: 'Gdy', t: 'sel', opts: OPS}, {k: 'value', l: 'Wartość', t: 'num', min: -50, max: 500, step: 1}]},
    interval: {e: '🔁', n: 'Co jakiś czas', d: {minutes: 60}, f: [MIN_F('minutes', 'Co ile', [[15, '15 min'], [30, '30 min'], [60, '1 h'], [120, '2 h']], 1440)]},
    start: {e: '🖥️', n: 'Start DomHuba', d: {}, f: []},
  },
  if: {
    hours: {e: '🕐', n: 'Godziny', d: {from: '07:00', to: '22:30'}, f: [{k: 'from', l: 'Od', t: 'time'}, {k: 'to', l: 'Do', t: 'time'}]},
    days: {e: '📅', n: 'Dni tygodnia', d: {days: [1, 2, 3, 4, 5]}, f: [{k: 'days', l: 'Dni', t: 'days'}]},
    elapsed: {e: '⏳', n: 'Minęło trochę czasu', d: {of: 'run', op: 'more', minutes: 120}, f: [{k: 'of', l: 'Od', t: 'sel', opts: [['run', 'ostatniego uruchomienia tej reguły'], ['touch', 'ostatniego dotyku ekranu'], ['arrive', 'ostatniego powrotu do domu'], ['leave', 'ostatniego wyjścia'], ['start', 'startu DomHuba']]},
      {k: 'op', l: 'Minęło', t: 'sel', opts: [['more', 'więcej niż'], ['less', 'mniej niż']]}, MIN_F('minutes', 'Ile', [[30, '30 min'], [60, '1 h'], [180, '3 h'], [720, '12 h']], 43200)]},
    away_for: {e: '🚶', n: 'Jak długo nikogo nie było', d: {op: 'more', minutes: 180}, need: 'presence', f: [{k: 'op', l: 'Nieobecność', t: 'sel', opts: [['more', 'dłuższa niż'], ['less', 'krótsza niż']]}, MIN_F('minutes', 'Ile', [[30, '30 min'], [60, '1 h'], [180, '3 h'], [480, '8 h']], 43200)]},
    dark: {e: '🌙', n: 'Jest ciemno (po zachodzie)', d: {}, f: []},
    presence: {e: '🏠', n: 'Ktoś jest / nikogo nie ma', d: {is: 'home'}, need: 'presence', f: [{k: 'is', l: 'W domu', t: 'sel', opts: [['home', 'ktoś jest'], ['away', 'nikogo nie ma']]}]},
    device: {e: '💡', n: 'Stan urządzenia', d: {id: '', is: 'on'}, f: [{k: 'id', l: 'Urządzenie', t: 'sel', opts: A_DEV}, {k: 'is', l: 'Jest', t: 'sel', opts: ONOFF}]},
    power: {e: '⚡', n: 'Pobór prądu', d: {id: '', op: 'above', watts: 20}, f: [{k: 'id', l: 'Gniazdko', t: 'sel', opts: A_METER}, {k: 'op', l: 'Pobiera', t: 'sel', opts: OPS}, {k: 'watts', l: 'Moc', t: 'num', min: 0, max: 20000, step: 5, unit: ' W'}]},
    sensor: {e: '🌡️', n: 'Czujnik', d: {id: '', measure: '', op: 'above', value: 0}, need: 'sensor', f: SENS_F},
    weather: {e: '⛅', n: 'Pogoda', d: {key: 'rain', op: 'above', value: 60}, f: [{k: 'key', l: 'Co', t: 'sel', opts: WX}, {k: 'op', l: 'Gdy', t: 'sel', opts: OPS}, {k: 'value', l: 'Wartość', t: 'num', min: -50, max: 500, step: 1}]},
  },
  do: {
    light: {e: '💡', n: 'Światło', d: {target: 'bulbs', op: 'on', brightness: 70, temp: 10}, f: [{k: 'target', l: 'Które', t: 'sel', opts: () => lightTargets()}, {k: 'op', l: 'Co zrobić', t: 'sel', re: 1, opts: [['on', 'zapal / ustaw'], ['off', 'zgaś'], ['toggle', 'przełącz']]},
      {k: 'brightness', l: 'Jasność', t: 'num', min: 1, max: 100, step: 5, unit: '%', opt: 1, presets: [[5, '5%'], [30, '30%'], [70, '70%'], [100, '100%']], show: (x) => x.op === 'on'}, {t: 'look', l: 'Barwa', show: (x) => x.op === 'on'}]},
    say: {e: '🗣️', n: 'Mochi mówi', d: {text: '', where: 'home'}, f: [{k: 'text', l: 'Co powiedzieć', t: 'text', ph: 'np. Witaj w domu!', vars: 1}, {k: 'where', l: 'Gdzie', t: 'sel', opts: [['home', 'w domu (głośnik DomHuba)'], ['phone', 'na telefonie (otwarty panel)'], ['both', 'w domu i na telefonie']]}, {k: 'loud', l: 'Mów także w ciszy nocnej', t: 'check'}]},
    banner: {e: '👋', n: 'Napis pod zegarem', d: {title: 'Witaj w domu!', text: '', minutes: 5}, f: [{k: 'title', l: 'Duży napis', t: 'text', vars: 1}, {k: 'text', l: 'Pod spodem', t: 'text', vars: 1},
      {k: 'minutes', l: 'Jak długo (dotknięcie zawsze zamyka)', t: 'num', min: 0, max: 360, step: 1, unit: ' min', presets: GREET_TIMES}]},
    scene: {e: '🎭', n: 'Uruchom scenę', d: {id: ''}, f: [{k: 'id', l: 'Scena', t: 'sel', opts: () => autoNow().scenes.map((x) => [x.id, x.icon + ' ' + x.name])}]},
    device: {e: '🔌', n: 'Gniazdko / urządzenie', d: {id: '', op: 'off'}, f: [{k: 'id', l: 'Urządzenie', t: 'sel', opts: () => byKind('all').filter((e) => e.protect !== 'lock').map((e) => [e.id, e.name])}, {k: 'op', l: 'Co zrobić', t: 'sel', opts: [['on', 'włącz'], ['off', 'wyłącz'], ['toggle', 'przełącz']]}]},
    notify: {e: '🔔', n: 'Powiadomienie w panelu', d: {text: ''}, f: [{k: 'text', l: 'Treść', t: 'text', vars: 1}]},
    screen: {e: '🖥️', n: 'Ekran DomHuba', d: {op: 'wake'}, f: [{k: 'op', l: 'Co zrobić', t: 'sel', opts: [['wake', 'włącz i pokaż panel'], ['saver', 'pokaż wygaszacz'], ['off', 'wyłącz ekran']]}]},
    page: {e: '📄', n: 'Otwórz stronę panelu', d: {page: 1}, f: [{k: 'page', l: 'Strona', t: 'sel', num: 1, opts: () => S.panel.pages.map((p, i) => [String(i + 1), p.title])}]},
    wait: {e: '⏸️', n: 'Odczekaj', d: {seconds: 60}, f: [{k: 'seconds', l: 'Ile', t: 'num', min: 1, max: 7200, step: 5, unit: ' s', presets: [[10, '10 s'], [60, '1 min'], [300, '5 min'], [1800, '30 min']]}]},
    timer: {e: '⏲️', n: 'Uruchom minutnik', d: {minutes: 10, label: ''}, f: [MIN_F('minutes', 'Na ile', [[5, '5'], [10, '10'], [30, '30'], [60, '60']], 1440), {k: 'label', l: 'Nazwa', t: 'text'}]},
    command: {e: '💬', n: 'Polecenie jak do Mochi', d: {text: ''}, f: [{k: 'text', l: 'Polecenie', t: 'text', ph: 'np. ustaw światło na 30 procent'}]},
  },
};
const LOOKS = [['', 'bez zmian'], ['t:0', 'bardzo ciepła'], ['t:10', 'ciepła'], ['t:50', 'neutralna'], ['t:90', 'zimna'], ['c:#ff5a00', '🟠 pomarańczowy'], ['c:#ff2d2d', '🔴 czerwony'], ['c:#ff2d92', '🩷 różowy'], ['c:#b14dff', '🟣 fioletowy'],
  ['c:#3a4dff', '🔵 niebieski'], ['c:#00c7be', '🩵 turkusowy'], ['c:#2fd16b', '🟢 zielony']];
const lookOf = (x) => x.color ? 'c:' + x.color : x.temp !== undefined && x.temp !== null ? 't:' + (x.temp <= 4 ? 0 : x.temp <= 30 ? 10 : x.temp <= 74 ? 50 : 90) : '';
const RULE_ICONS = ['⚙️', '🏠', '👋', '💡', '🌙', '☀️', '⏰', '🌇', '🧺', '🔥', '🧊', '🖥️', '🚪', '🪟', '🔘', '☂️', '🎬', '🎮', '💪', '☕', '🛏️', '🎵', '❤️', '🎄'];
let ED = {};           // {kind, d (szkic), windows, vars}

/* --- edytor --------------------------------------------------------------------------------------- */
function edField(sec, i, x, f) {
  const id = 'e-' + sec + '-' + i + '-' + (f.k || f.t), lab = (l) => '<label for="' + id + '">' + esc(l) + '</label>';
  if (f.show && !f.show(x)) return '';
  const sel = (opts, v, re, l) => {
    opts = (typeof opts === 'function' ? opts() : opts).slice(); v = String(v ?? '');
    if (!opts.some((o) => o[0] === v)) opts.unshift([v, v ? '⚠️ nie ma już: ' + v.slice(-14) : opts.length ? '— wybierz —' : '— brak do wyboru —']);
    return lab(l) + '<select id="' + id + '"' + (re ? ' data-re="1"' : '') + '>' + opts.map(([k, t]) => '<option value="' + esc(k) + '"' + (k === v ? ' selected' : '') + '>' + esc(t) + '</option>').join('') + '</select>';
  };
  if (f.t === 'sel') return sel(f.opts, x[f.k], f.re, f.l);
  if (f.t === 'num') return lab(f.l) + numStepHtml(f, id, x[f.k]);
  if (f.t === 'time') return '<label>' + esc(f.l) + '</label>' + timeStepHtml(id, x[f.k]);
  if (f.t === 'days') return '<label>' + esc(f.l) + '</label><div class="checks" id="' + id + '">' + DAYS_PL.map((d, j) => '<label><input type="checkbox" value="' + (j + 1) + '"' + ((x[f.k] || []).includes(j + 1) ? ' checked' : '') + '>' + d + '</label>').join('') + '</div>';
  if (f.t === 'check') return lab(f.l) + '<input type="checkbox" id="' + id + '"' + (x[f.k] ? ' checked' : '') + '>';
  if (f.t === 'text') return lab(f.l) + '<div><input type="text" data-osk id="' + id + '" value="' + esc(x[f.k] ?? '') + '" placeholder="' + esc(f.ph || '') + '">' + (f.vars ? '<div class="ed-vars">wstaw: ' + (ED.vars || []).map(([v, d]) =>
    '<button type="button" data-ed="var" data-v="' + esc(v) + '" data-for="' + id + '">' + esc(d) + '</button>').join('') + '</div>' : '') + '</div>';
  if (f.t === 'look') return sel(LOOKS, lookOf(x), 0, f.l);
  if (f.t === 'measure') {
    const s = sensorsNow().find((q) => q.id === x.id), ks = s ? Object.keys(s.values).filter((k) => k !== 'button' && MEAS[k]) : x.measure ? [x.measure] : [];
    if (s && !ks.includes(x.measure)) x.measure = ks[0] || '';
    return sel(ks.map((k) => [k, MEAS[k].e + ' ' + MEAS[k].n]), x.measure, 1, f.l);
  }
  if (f.t === 'sval') {
    const q = MEAS[x.measure];
    if (!q) return '';
    if (q.yes) { if (typeof x.value !== 'boolean') x.value = true; x.op = 'is'; return sel([['true', q.yes], ['false', q.no]], String(x.value), 0, 'Stan'); }
    if (x.op === 'is' || typeof x.value === 'boolean') { x.op = 'above'; x.value = 0; }
    return '<label>Gdy</label><div class="ed-cmp"><select id="' + id + '-op">' + OPS.map(([k, t]) => '<option value="' + k + '"' + (k === x.op ? ' selected' : '') + '>' + t + '</option>').join('') + '</select>' +
      numStepHtml({min: -50, max: 100000, step: 1, unit: ' ' + (q.u || '')}, id, x.value) + '</div>';
  }
  return '';
}
function edRead() {
  for (const sec of ['when', 'if', 'do']) (ED.d[sec] || []).forEach((x, i) => {
    for (const f of (SPEC[sec][x.type] || {f: []}).f) {
      const id = 'e-' + sec + '-' + i + '-' + (f.k || f.t), el = $(id);
      if (!el) { if (f.t === 'look') { delete x.temp; delete x.color; } else if (f.show && !f.show(x)) delete x[f.k]; continue; }
      if (f.t === 'num') { if (el.value === '' && f.opt) delete x[f.k]; else x[f.k] = el.value === '' ? (f.min > 0 ? f.min : 0) : Number(el.value); }
      else if (f.t === 'days') x[f.k] = [...el.querySelectorAll('input:checked')].map((c) => Number(c.value));
      else if (f.t === 'check') { if (el.checked) x[f.k] = true; else delete x[f.k]; }
      else if (f.t === 'look') { if (el.value === lookOf(x)) continue; delete x.temp; delete x.color; if (el.value.startsWith('t:')) x.temp = Number(el.value.slice(2)); else if (el.value) x.color = el.value.slice(2); }
      else if (f.t === 'sval') { const q = MEAS[x.measure]; if (q && q.yes) { x.op = 'is'; x.value = el.value === 'true'; } else { x.op = $(id + '-op') ? $(id + '-op').value : 'above'; x.value = Number(el.value) || 0; } }
      else x[f.k] = f.num ? Number(el.value) : el.value;
    }
    const n = $('e-' + sec + '-' + i + '-not');
    if (n) { if (n.checked) x.not = true; else delete x.not; }
  });
  if ($('ed-name')) ED.d.name = $('ed-name').value;
  if ($('ed-phrase')) ED.d.phrase = $('ed-phrase').value;
  if ($('ed-cool')) ED.d.cooldown = Number($('ed-cool').value) || 0;
  if ($('ed-match')) ED.d.match = $('ed-match').value;
  if ($('ed-color')) ED.d.color = $('ed-color').value;
}
function edSection(sec, title, hint, addTxt) {
  const list = ED.d[sec] || [], open = ED.add === sec, conf = (S.state.presence || {}).configured;
  let h = '<div class="ed-sec ed-' + sec + '"><h4>' + title + '<small>' + hint + '</small></h4>' + list.map((x, i) => {
    const sp = SPEC[sec][x.type];
    if (!sp) return '';
    return '<div class="ed-card"><div class="ed-h"><span class="e">' + sp.e + '</span><b>' + esc(sp.n) + '</b>' +
      (sec === 'if' ? '<label class="ed-not"><input type="checkbox" id="e-if-' + i + '-not"' + (x.not ? ' checked' : '') + '> odwrotnie (NIE)</label>' : '') +
      (sec === 'do' && i ? '<button type="button" class="btn small" data-ed="up" data-s="do" data-i="' + i + '" aria-label="Wyżej">▲</button>' : '') +
      '<button type="button" class="btn small danger" data-ed="rm" data-s="' + sec + '" data-i="' + i + '" aria-label="Usuń">✕</button></div>' +
      (sp.need === 'presence' && !conf ? '<div class="info-box small">⚠️ DomHub jeszcze nie wie, kiedy ktoś jest w domu. <button type="button" class="btn small" data-ed="presence">Ustaw obecność</button></div>' : '') +
      (sp.need === 'sensor' && !sensorsNow().length ? '<div class="info-box small">⚠️ Nie ma jeszcze czujników. <button type="button" class="btn small" data-ed="scan">Szukaj czujników</button></div>' : '') +
      (sp.f.length ? '<div class="form">' + sp.f.map((f) => edField(sec, i, x, f)).join('') + '</div>' : '') + '</div>';
  }).join('');
  if (sec === 'if' && list.length > 1) h += '<div class="form"><label for="ed-match">Muszą być spełnione</label><select id="ed-match"><option value="all">wszystkie warunki</option><option value="any"' + (ED.d.match === 'any' ? ' selected' : '') + '>co najmniej jeden</option></select></div>';
  h += open ? '<div class="ed-types">' + Object.entries(SPEC[sec]).filter(([k]) => !(ED.kind === 'scene' && k === 'scene')).map(([k, v]) => '<button type="button" data-ed="type" data-s="' + sec + '" data-t="' + k + '"><span>' + v.e + '</span>' + esc(v.n) + '</button>').join('') + '</div>'
    : '<button type="button" class="btn ed-add" data-ed="add" data-s="' + sec + '">' + addTxt + '</button>';
  return h + '</div>';
}
function edDraw() {
  const d = ED.d, box = $('ed-body'), top = $('modal-body').scrollTop;
  box.innerHTML = '<div id="ed-msg"></div><div class="form"><label for="ed-name">Nazwa</label><div class="ed-name"><button type="button" class="ed-ic" data-ed="icons" aria-label="Ikona">' + esc(d.icon) + '</button><input type="text" data-osk id="ed-name" maxlength="50" value="' + esc(d.name) + '" placeholder="' +
      (ED.kind === 'scene' ? 'np. Dobranoc' : 'np. Witaj w domu') + '"></div>' +
    (ED.icons ? '<span></span><div class="ed-icons">' + RULE_ICONS.map((e) => '<button type="button" data-ed="icon" data-v="' + e + '">' + e + '</button>').join('') + '</div>' : '') +
    (ED.kind === 'scene' ? '<label for="ed-phrase">Hasło do Mochi (opcjonalnie)</label><input type="text" data-osk id="ed-phrase" maxlength="60" value="' + esc(d.phrase || '') + '" placeholder="np. dobranoc"><label for="ed-color">Kolor przycisku</label><input type="color" id="ed-color" value="' + esc(d.color || '#ffb547') + '">' : '') + '</div>' +
    (ED.kind === 'rule' ? edSection('when', 'Kiedy', 'wystarczy jedno z tych zdarzeń', '＋ Dodaj „kiedy”') + edSection('if', 'Tylko jeśli', 'opcjonalne warunki, np. godziny', '＋ Dodaj warunek') : '') +
    edSection('do', 'Zrób', 'po kolei, od góry', '＋ Dodaj akcję') +
    (ED.kind === 'rule' ? '<div class="form"><label for="ed-cool">Nie częściej niż co</label>' + numStepHtml({min: 0, max: 1440, step: 5, unit: ' min', presets: [[0, 'bez limitu'], [10, '10 min'], [30, '30 min'], [360, '6 h']]}, 'ed-cool', d.cooldown || 0) + '</div>' : '') + oskHtml();
  bindSteppers(box); oskBind(box, true);
  $('modal-body').scrollTop = top;
}
function openEditor(kind, item) {
  if (item) ED = Object.assign({}, ED, {kind, d: clone(item), add: '', icons: false, back: true});
  const d = ED.d;
  if (kind === 'rule') { d.when = d.when || []; d.if = d.if || []; }
  d.do = d.do || [];
  // przyklady i starsze reguly bez wszystkich pol: uzupelnij domyslne (dni, "gdzie mowic"), pol opcjonalnych nie ruszaj
  for (const s of ['when', 'if', 'do']) for (const x of d[s] || []) for (const f of (SPEC[s][x.type] || {f: []}).f) if (f.k && !f.opt && f.t !== 'measure' && x[f.k] === undefined && SPEC[s][x.type].d[f.k] !== undefined) x[f.k] = clone(SPEC[s][x.type].d[f.k]);
  const what = kind === 'scene' ? 'scena' : 'automatyzacja';
  showModal(d.id ? (kind === 'scene' ? 'Zmień scenę' : 'Zmień automatyzację') : 'Nowa ' + what, '<div id="ed-body"></div>', (d.id ? '<button class="btn danger" id="ed-del">Usuń</button>' : '') +
    '<button class="btn" id="ed-try">▶ Wypróbuj akcje</button><span class="grow"></span><button class="btn" data-close>Anuluj</button><button class="btn primary" id="ed-save">Zapisz</button>');
  edDraw();
  const msg = (cls, t) => { $('ed-msg').innerHTML = '<div class="' + cls + '">' + esc(t) + '</div>'; if (cls === 'err-box') $('modal-body').scrollTop = 0; };
  $('modal-body').onclick = (ev) => {
    const b = ev.target.closest('[data-ed]');
    if (!b) return;
    const op = b.dataset.ed, s = b.dataset.s, i = Number(b.dataset.i);
    if (op === 'var') { const t = $(b.dataset.for); t.value = (t.value + (t.value && !/\s$/.test(t.value) ? ' ' : '') + b.dataset.v).trimStart(); return; }
    edRead();
    if (op === 'presence') return nav(openPresence);
    if (op === 'scan') return nav(openScan, 'bt');
    if (op === 'add') ED.add = s;
    else if (op === 'type') { ED.d[s].push(Object.assign({type: b.dataset.t}, clone(SPEC[s][b.dataset.t].d))); ED.add = ''; }
    else if (op === 'rm') ED.d[s].splice(i, 1);
    else if (op === 'up') ED.d[s].splice(i - 1, 0, ED.d[s].splice(i, 1)[0]);
    else if (op === 'icons') ED.icons = !ED.icons;
    else if (op === 'icon') { ED.d.icon = b.dataset.v; ED.icons = false; }
    edDraw();
  };
  $('ed-body').onchange = (ev) => { if (ev.target.dataset.re) { edRead(); edDraw(); } };
  $('ed-try').onclick = async () => {
    edRead(); msg('info-box busy', '▶ Uruchamiam akcje (czekanie skrócone do 2 s)…');
    const r = await api('/api/automations/try', {do: ED.d.do});
    msg(r.ok ? 'ok-box' : 'err-box', r.ok ? 'Akcje wykonane. Jeśli nic nie usłyszałeś, sprawdź głośność i ciszę nocną.' : r.error || 'Nie udało się');
  };
  $('ed-save').onclick = async () => {
    edRead();
    const r = await api('/api/automations/save', Object.assign({}, ED.d, {kind}));
    if (!r.ok) return msg('err-box', r.error || 'Błąd zapisu');
    toast('Zapisano: ' + r.item.name);
    navBack();
  };
  if (d.id) $('ed-del').onclick = () => confirmBox('Usunąć „' + d.name + '”?', async () => { await postOk('/api/automations/' + d.id + '/delete', {}, 'Usunięto'); navRoot(kind === 'scene' ? openScenes : openAutos); }, 'Usuń');
}
/* Wstecz z "Obecnosci" albo "Szukaj" wraca do niezapisanego szkicu */
function editItem(kind, item) { ED.fresh = item; return nav(editScreen, kind); }
function editScreen(kind) { const it = ED.fresh; ED.fresh = null; return openEditor(kind, it); }

/* --- lista automatyzacji ------------------------------------------------------------------------------ */
function autoLine() {
  const a = autoNow(), on = a.rules.filter((r) => r.enabled).length;
  return a.rules.length ? on + ' ' + plN(on, 'włączona', 'włączone', 'włączonych') + ' z ' + a.rules.length + ' — np. „' + a.rules[0].name + '”' : 'powitanie, światło po zmroku, koniec prania…';
}
async function loadAuto() {
  const [a, p] = await Promise.all([api('/api/automations'), api('/api/presence')]);
  if (!a.ok) { toast('Nie można wczytać automatyzacji', 'err'); return null; }
  ED.vars = a.placeholders; ED.windows = [...new Set(((p && p.schedule) || []).map((x) => x.name).filter(Boolean))];
  return a;
}
async function openAutos() {
  const a = await loadAuto();
  if (!a) return;
  const line = (r, k, w) => r.text[k].length ? '<p><i>' + w + '</i> ' + r.text[k].map((t, i) => k === 'if' ? '<span class="' + (r.now[i] ? 'yes' : 'no') + '" title="' + (r.now[i] ? 'teraz spełnione' : 'teraz niespełnione') + '">' + (r.now[i] ? '✓ ' : '✗ ') + esc(t) + '</span>' : esc(t)).join(k === 'do' ? ' → ' : k === 'if' ? (r.match === 'any' ? ' lub ' : ' ') : ' lub ') + '</p>' : '';
  const needs = a.rules.some((r) => r.enabled && [...r.when, ...r.if].some((x) => ['arrive', 'leave', 'presence', 'away_for'].includes(x.type)));
  showModal('Automatyzacje', (needs && !a.presence ? '<div class="info-box">⚠️ Część reguł czeka na wykrywanie obecności (telefon w Wi-Fi albo Bluetooth). <button class="btn small" id="au-pres">Ustaw obecność</button></div>' : '') +
    (a.voice ? '' : '<div class="info-box">🔇 Mowa Mochi jest wyłączona (⚙ → Dźwięk i cisza nocna), więc akcja „Mochi mówi” nic nie powie.</div>') +
    '<div class="au-list">' + (a.rules.map((r) => '<div class="au' + (r.enabled ? '' : ' dim') + '"><button class="au-m" data-au="edit" data-id="' + esc(r.id) + '"><span class="e">' + esc(r.icon) + '</span><span class="au-t"><b>' + esc(r.name) + '</b>' + line(r, 'when', 'Kiedy') + line(r, 'if', 'Jeśli') + line(r, 'do', 'Zrób') +
      '<small>ostatnio: ' + esc(whenTxt(r.last)) + (r.cooldown ? ' · nie częściej niż co ' + r.cooldown + ' min' : '') + '</small></span></button><span class="au-b"><button class="switch teal' + (r.enabled ? ' on' : '') + '" data-au="on" data-id="' + esc(r.id) + '" data-on="' + (r.enabled ? 0 : 1) +
      '" aria-label="Włącz lub wyłącz"></button><button class="btn small" data-au="run" data-id="' + esc(r.id) + '">▶ Próba</button></span></div>').join('') || '<p class="muted">Nie masz jeszcze żadnej reguły. Zacznij od gotowego przykładu.</p>') + '</div>',
    '<button class="btn" id="au-log">📜 Dziennik</button><button class="btn" id="au-sc">🎭 Sceny</button><span class="grow"></span><button class="btn" id="au-tpl">✨ Gotowe przykłady</button><button class="btn primary" id="au-new">＋ Nowa</button>');
  if ($('au-pres')) $('au-pres').onclick = () => nav(openPresence);
  $('au-log').onclick = () => nav(openAutoLog); $('au-sc').onclick = () => nav(openScenes); $('au-tpl').onclick = () => nav(openTemplates);
  $('au-new').onclick = () => editItem('rule', {name: '', icon: '⚙️', when: [], if: [], do: [], cooldown: 0, enabled: true});
  $('modal-body').onclick = async (ev) => {
    const b = ev.target.closest('[data-au]');
    if (!b) return;
    const id = b.dataset.id;
    if (b.dataset.au === 'edit') { const r = clone(a.rules.find((x) => x.id === id)); ['text', 'now', 'last', 'runs'].forEach((k) => delete r[k]); return editItem('rule', r); }
    if (b.dataset.au === 'on') { await postOk('/api/automations/' + id + '/enable', {on: b.dataset.on === '1'}); return openAutos(); }
    const r = await postOk('/api/automations/' + id + '/run', {}); if (r.ok) toast('▶ ' + r.name + ' (próba bez warunków)');
  };
}
async function openTemplates() {
  const a = await loadAuto();
  if (!a) return;
  showModal('Gotowe przykłady', '<p class="muted">Dotknij przykładu, sprawdź godziny i urządzenia, zapisz. Wszystko możesz potem zmienić.</p><div class="types">' + a.templates.map((t, i) => '<button data-tp="' + i + '"><span class="e">' + t.icon + '</span><span><b>' + esc(t.name) + '</b><span>' + esc(t.desc) +
    (t.need === 'presence' && !a.presence ? ' <i class="need">wymaga obecności</i>' : t.need === 'meter' ? ' <i class="need">wybierzesz gniazdko</i>' : t.need === 'sensor' && !sensorsNow().length ? ' <i class="need">wymaga czujnika</i>' : '') + '</span></span></button>').join('') + '</div>', '');
  $('modal-body').onclick = (ev) => { const b = ev.target.closest('[data-tp]'); if (b) { const t = a.templates[Number(b.dataset.tp)]; S.nav.pop(); editItem('rule', Object.assign({enabled: true, cooldown: 0}, clone(t.rule))); } };
}
async function openAutoLog() {
  const a = await api('/api/automations');
  const ic = {run: '✅', ok: '✅', skip: '⏭️', error: '⚠️'};
  showModal('Dziennik automatyzacji', '<p class="muted">Kiedy reguła ruszyła, a kiedy nie i dlaczego (od ostatniego startu DomHuba).</p>' + ((a.log || []).map((x) => '<div class="inp-row"><div class="nm"><b>' + (ic[x.result] || '•') + ' ' + esc((x.icon || '') + ' ' + x.name) + '</b><span>' + esc(whenTxt(x.ts)) + ' · ' + esc(x.why) +
    (x.detail ? ' · ' + (x.result === 'skip' ? 'pominięta: ' : '') + esc(x.detail) : '') + '</span></div></div>').join('') || '<p class="muted">Jeszcze nic się nie wydarzyło.</p>'), '<button class="btn" id="al-r">↻ Odśwież</button>');
  $('al-r').onclick = () => openAutoLog();
}
async function openScenes() {
  const a = await loadAuto();
  if (!a) return;
  showModal('Sceny', '<p class="muted">Scena to kilka akcji naraz. Uruchomisz ją modułem „Sceny”, z telefonu, automatyzacją albo głosem.</p><div class="au-list">' + (a.scenes.map((s) => '<div class="au"><button class="au-m" data-sc="edit" data-id="' + esc(s.id) + '"><span class="e" style="background:' + esc(s.color) + '55">' + esc(s.icon) +
    '</span><span class="au-t"><b>' + esc(s.name) + '</b><p>' + s.text.map(esc).join(' → ') + '</p>' + (s.phrase ? '<small>🎙️ „' + esc(s.phrase) + '”</small>' : '') + '</span></button><span class="au-b"><button class="btn small" data-sc="run" data-id="' + esc(s.id) + '">▶ Uruchom</button></span></div>').join('') || '<p class="muted">Brak scen.</p>') + '</div>',
    '<button class="btn primary" id="sc-new">＋ Nowa scena</button>');
  $('sc-new').onclick = () => editItem('scene', {name: '', icon: '✨', color: '#ffb547', phrase: '', do: []});
  $('modal-body').onclick = async (ev) => {
    const b = ev.target.closest('[data-sc]');
    if (!b) return;
    if (b.dataset.sc === 'run') { const r = await postOk('/api/automations/' + b.dataset.id + '/run', {}); if (r.ok) toast('🎭 ' + (r.name || 'Scena uruchomiona')); return; }
    const s = clone(a.scenes.find((x) => x.id === b.dataset.id)); delete s.text; editItem('scene', s);
  };
}

/* ===== szukaj w domu ==================================================================================== */
async function openScan(only) {
  let r = await api('/api/scan');
  if (!r.ok) return toast(r.error || 'Nie można szukać', 'err');
  showModal('Szukaj w domu', '<div id="sn-msg"></div><div id="sn-body"></div>', '<button class="btn" id="sn-ip">Dodaj po adresie IP</button><span class="grow"></span><button class="btn" data-sn="bt" id="sn-bt">🔵 Bluetooth</button><button class="btn primary" id="sn-net">📶 Sieć</button>');
  const msg = (cls, t) => { if ($('sn-msg')) $('sn-msg').innerHTML = t ? '<div class="' + cls + '">' + esc(t) + '</div>' : ''; };
  const btn = (a, l, c, x) => '<button type="button" class="btn small ' + (c || '') + '" data-s-a="' + a + '" ' + x + '>' + l + '</button>';
  const row = (icon, name, desc, b) => '<div class="inp-row"><div class="nm"><b>' + icon + ' ' + esc(name) + '</b><span>' + desc + '</span></div>' + b + '</div>';
  const sig = (v) => v === null || v === undefined ? '' : ' · sygnał ' + (v > -60 ? 'mocny' : v > -80 ? 'średni' : 'słaby');
  const draw = () => {
    if (!$('sn-body')) return;
    const net = r.net, bt = r.bt, news = net.rows.filter((x) => x.state === 'new'), tuya = net.rows.filter((x) => x.state === 'tuya_new'), other = net.rows.filter((x) => x.state === 'info');
    let h = '';
    if (r.lan.length) h += '<h4 class="sub">Dodane urządzenia sieciowe</h4>' + r.lan.map((x) => row(x.online ? '🟢' : '⚪', x.name, esc(x.driver + ' ' + (x.model || '') + ' · ' + x.host + (x.online ? '' : ' · ' + (x.error || 'nie odpowiada'))), btn('lan-rm', 'Usuń', 'danger', 'data-id="' + esc(x.id) + '" data-n="' + esc(x.name) + '"'))).join('');
    if (only !== 'bt') {
      h += '<h4 class="sub">📶 Sieć domowa' + (net.at ? ' — ' + esc(whenTxt(net.at)) : '') + '</h4>' + (net.problem ? '<div class="err-box">' + esc(net.problem) + '</div>' : '');
      h += news.map((x) => row('💡', x.name, esc(x.desc + ' · ' + x.ip), btn('lan-add', '＋ Dodaj', 'primary', 'data-ip="' + esc(x.ip) + '" data-auth="' + (x.auth ? 1 : 0) + '" data-n="' + esc(x.name) + '"'))).join('') +
        tuya.map((x) => row('🔗', x.name, esc(x.desc + ' · ' + x.ip), btn('tuya', 'Dodaj Tuya', '', ''))).join('');
      if (net.at && !news.length && !tuya.length) h += '<p class="muted">Nic nowego do dodania. Shelly, WLED, Tasmota i WiZ muszą być włączone i w tej samej sieci Wi-Fi (WiZ: w aplikacji włącz „Allow local communication”).</p>';
      if (other.length) h += '<details class="sn-more"><summary>Pozostałe w sieci (' + other.length + ')</summary>' + other.map((x) => row(x.icon, x.name || x.ip, esc(x.desc + ' · ' + x.ip), '')).join('') + '</details>';
    }
    h += '<h4 class="sub">🔵 Bluetooth</h4>' + (bt.problem ? '<div class="info-box">' + esc(bt.problem) + '</div>' : '');
    const unnamed = bt.rows.filter((x) => !x.name && x.kind === 'other');
    h += bt.rows.filter((x) => !unnamed.includes(x)).map((x) => {
      const mine = r.phones[x.mac], d = 'data-mac="' + esc(x.mac) + '" data-n="' + esc(x.name) + '"', txt = Object.entries(x.values || {}).filter(([k]) => MEAS[k]).map(([k, v]) => MEAS[k].e + ' ' + (MEAS[k].yes ? (v ? MEAS[k].yes : MEAS[k].no) : k === 'button' ? 'przycisk' : fmt(v, MEAS[k].d) + ' ' + MEAS[k].u)).join(', ');
      let b = '';
      if (x.kind === 'sensor') b = x.encrypted ? '' : x.added ? '<span class="ok-t">dodany ✓</span>' : btn('ble-add', '＋ Dodaj czujnik', 'primary', d);
      else if (x.kind === 'audio') b = btn('audio', x.connected ? 'Rozłącz' : 'Połącz', x.connected ? '' : 'primary', d + ' data-op="' + (x.connected ? 'disconnect' : 'connect') + '"') + (x.paired ? btn('audio', 'Zapomnij', 'danger', d + ' data-op="forget"') : '');
      else if (x.kind === 'phone' || x.kind === 'watch' || (x.kind === 'other' && !x.random)) b = mine ? '<span class="ok-t">obecność ✓</span>' : btn('mine', x.kind === 'watch' ? 'To mój zegarek' : 'To mój telefon', '', d + ' data-k="' + (x.kind === 'watch' ? 'watch' : 'phone') + '"' + (x.random ? ' data-rnd="1"' : ''));
      return row(x.icon, mine || x.name || x.mac, esc(x.desc + sig(x.rssi) + (txt ? ' · ' + txt : '') + (x.encrypted ? ' · szyfrowany (nieobsługiwany)' : '')), b);
    }).join('');
    if (unnamed.length) h += '<p class="muted small">i ' + unnamed.length + ' ' + plN(unnamed.length, 'urządzenie', 'urządzenia', 'urządzeń') + ' bez nazwy (zwykle telefony i słuchawki sąsiadów).</p>';
    if (!bt.rows.length) h += '<p class="muted">Czujniki BTHome (Shelly BLU, Xiaomi z oprogramowaniem ATC/pvvx), głośniki i telefony. Telefon pokaże się, gdy otworzysz na nim ustawienia Bluetooth; głośnik — w trybie parowania.</p>';
    $('sn-body').innerHTML = h;
  };
  const scan = async (what) => {
    msg('info-box busy', what === 'net' ? '⏳ Szukam w sieci (ok. 10 s)…' : what === 'bt' ? '⏳ Szukam przez Bluetooth (ok. 12 s)…' : '⏳ Szukam w sieci i przez Bluetooth (ok. 12 s)…');
    const n = await api('/api/scan', {what});
    if (n.ok) r = n;
    msg('', ''); draw();
  };
  const add = async (ip, name, pw) => {
    msg('info-box busy', '⏳ Łączę z ' + ip + '…');
    const x = await api('/api/lan/add', {host: ip, password: pw || ''});
    if (x.need_password) return openForm('Hasło urządzenia', [F.text('pw', name || ip, 'hasło ustawione w Shelly; zapisane tylko na Chromebooku')], {pw: ''}, (v) => { navRoot(openScan); add(ip, name, v.pw); });
    if (!x.ok) return msg('err-box', x.error || 'Nie udało się dodać');
    toast('Dodano: ' + x.name); await refresh();
    r = await api('/api/scan'); msg('ok-box', 'Dodano „' + x.name + '”. Nazwę i pokój zmienisz, przytrzymując kafel.'); draw();
  };
  draw();
  $('sn-net').onclick = () => { only = ''; scan('net'); }; $('sn-bt').onclick = () => scan('bt');
  $('sn-ip').onclick = () => openForm('Adres urządzenia', [F.text('ip', 'Adres IP', 'np. 192.168.1.40 — znajdziesz go w aplikacji urządzenia albo w routerze')], {ip: ''}, (v) => { navRoot(openScan); setTimeout(() => add(v.ip.trim(), ''), 400); });
  $('modal-body').onclick = async (ev) => {
    const b = ev.target.closest('[data-s-a]');
    if (!b) return;
    const d = b.dataset, a = d.sA;
    if (a === 'tuya') return nav(openTuya);
    if (a === 'lan-add') return add(d.ip, d.n);
    if (a === 'lan-rm') return confirmBox('Usunąć „' + d.n + '” z DomHuba?', async () => { await postOk('/api/lan/remove', {id: d.id}, 'Usunięto'); navRoot(openScan); }, 'Usuń');
    if (a === 'ble-add') { await postOk('/api/sensors', {id: 'ble:' + d.mac, added: true, name: d.n || ''}, 'Dodano czujnik'); r = await api('/api/scan'); return draw(); }
    if (a === 'audio') {
      msg('info-box busy', d.op === 'connect' ? '⏳ Łączę z głośnikiem (do 30 s)…' : '⏳…');
      const x = await api('/api/bluetooth/audio', {mac: d.mac, op: d.op});
      r = await api('/api/scan'); draw();
      return msg(x.ok === false ? 'err-box' : 'ok-box', x.ok === false ? x.error : d.op === 'connect' ? 'Połączono. Jeśli Mochi mówi dalej z laptopa, wybierz głośnik w ⚙ → Dźwięk i cisza nocna.' : 'Gotowe.');
    }
    if (a === 'mine') {
      if (d.rnd) return msg('err-box', 'Ten adres jest losowy i zmieni się po kilkunastu minutach. Weź stały adres Bluetooth z ustawień telefonu (Informacje o telefonie) i wpisz go w ⚙ → Obecność w domu.');
      const p = await api('/api/presence'), k = d.k === 'watch' ? 'bt_watches' : 'bt_phones';
      const list = (p.bt || []).filter((x) => x.role === d.k).map((x) => ({name: x.name, mac: x.mac})).concat([{name: d.n || (d.k === 'watch' ? 'Zegarek' : 'Telefon'), mac: d.mac}]);
      msg('info-box busy', '⏳ Sprawdzam, czy odpowiada bez parowania…');
      const t = await api('/api/bluetooth/test', {mac: d.mac}), s = await api('/api/presence', {[k]: list}, 'PUT');
      r = await api('/api/scan'); draw();
      return msg(s.ok && t.ok ? 'ok-box' : 'err-box', s.ok ? 'Dodano do wykrywania obecności. ' + (t.text || t.error || '') : s.error);
    }
  };
  if (!r.net.busy && Date.now() / 1000 - (r.net.at || 0) > 300) scan(only === 'bt' ? 'bt' : 'all');
}

/* --- czujniki: nazwy, pokoje --------------------------------------------------------------------------------- */
async function openSensors() {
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

/* ===== powitanie, polecenia dla ekranu, mowa na telefonie =================================================== */
/* powitanie, ktore wlasnie ma byc widoczne: nie minal czas i nikt nie dotknal ekranu */
function greetNow() {
  const b = S.state && S.state.banner;
  return b && b.ts !== S.greetOff && Date.now() / 1000 < b.until ? b : null;
}
function greetDismiss() {
  const b = greetNow();
  if (!b) return;
  S.greetOff = b.ts;
  greetCard(null); $('sv-banner').hidden = true;
  api('/api/banner/clear', {});
}
function homeState(s) {
  const b = greetNow(), sv = $('sv-banner'), now = Date.now() / 1000, first = !S.homeSeen;
  S.homeSeen = true;                  // pierwszy stan po wczytaniu strony: stare polecenia nie wykonuja sie drugi raz
  sv.hidden = !b;
  if (b) sv.innerHTML = '<b>' + esc(b.title) + '</b>' + (b.text ? '<span>' + esc(b.text) + '</span>' : '');
  if (!b) greetCard(null);
  else if (b.ts !== S.greetTs) {
    const fresh = now - b.ts < 120;
    S.greetTs = b.ts;
    if (fresh && S.dark && isKiosk() && saverMode() !== 'off' && (s.screen || {}).arrive !== 'dark') sleep();       // ciemny ekran -> wygaszacz z napisem
    if (fresh && !S.asleep && !S.mobile && !S.edit) greetCard(b);
  }
  const night = !!(theme().night && s.screen && s.screen.night);
  if (theme().night && night !== !!S.themeNight) { applyTheme(); S.themeNight = night; }
  const k = s.kiosk_cmd;
  if (k && k.ts !== S.kcmdTs) {
    S.kcmdTs = k.ts;
    if (!first && now - k.ts < 15 && isKiosk() && !S.edit) {
      if (k.op === 'saver') { if (anyModalOpen()) closeModal(); sleep(); }
      else if (k.op === 'off') { if (anyModalOpen()) closeModal(); goDark(); }
      else { if (S.asleep) wake(false); touched(); if (k.op === 'page') goPage(Number(k.page) - 1); }
    }
  }
  const sp = s.spoken;
  if (sp && sp.ts !== S.spokenTs) { S.spokenTs = sp.ts; if (!first && S.mobile && now - sp.ts < 15 && MV.state === 'idle') mvSay(sp.text); }
}
let greetTimer = null;
function greetCard(b) {
  let el = $('greet');
  clearTimeout(greetTimer);
  if (!b) { if (el) el.className = 'greet'; return; }
  if (!el) { el = document.createElement('div'); el.id = 'greet'; document.body.appendChild(el); el.addEventListener('click', greetDismiss); }
  el.innerHTML = '<div class="art">' + mochiArt() + '</div><div><b>' + esc(b.title) + '</b><span>' + esc(b.text || '') + '</span></div>';
  el.className = 'greet show';
  greetTimer = setTimeout(() => greetCard(null), Math.min(864e5, Math.max(0, b.until * 1000 - Date.now())));
}

/* ===== telefon: sceny, automatyzacje, czujniki, lista ======================================================= */
function mobileTop3(s) {
  const sc = autoNow().scenes;
  return (s.banner ? '<button class="mb-card mb-greet" data-a="banner-clear"><b>' + esc(s.banner.title) + '</b><span>' + esc(s.banner.text || '') + '</span></button>' : '') +
    (sc.length ? '<section class="mb-card"><h3>🎭 Sceny<span class="r"><button class="btn small" data-a="scenes-open">✎ Zmień</button></span></h3><div class="p3-scenes" style="--k:2">' + sc.map((x) => '<button data-a="scene-run" data-id="' + esc(x.id) + '" class="' + (x.running ? 'run' : '') + '" style="--sc-c:' + esc(x.color) + '"><span class="e">' + esc(x.icon) + '</span>' + esc(x.name) + '</button>').join('') + '</div></section>' : '');
}
function mobileCards3(s) {
  const l = listsNow(), se = sensorsNow(), au = autoNow().rules, todo = (k, t) => {
    const it = (l[k] || []).slice().sort((a, b) => a.done - b.done);
    return '<section class="mb-card"><h3>' + t + '<span class="r"><button class="btn small" data-a="todo-add" data-l="' + k + '">＋ Dopisz</button></span></h3><div class="p3-todo">' + (it.map((x) => todoRow(k, x)).join('') || '<p class="muted small">Pusto. Możesz też powiedzieć: „dopisz mleko do listy zakupów”.</p>') + '</div>' +
      (it.some((x) => x.done) ? '<button class="btn small" data-a="todo-clean" data-l="' + k + '">Usuń skreślone</button>' : '') + '</section>';
  };
  return (se.length ? '<section class="mb-card"><h3>🌡️ Czujniki<span class="r"><button class="btn small" data-a="sensors-open">✎ Zmień</button></span></h3>' + se.map(sensorRow).join('') + '</section>' : '') + todo('zakupy', '🛒 Zakupy') + todo('zadania', '✅ Zadania') +
    '<section class="mb-card"><h3>⚡ Automatyzacje<span class="r"><button class="btn small" data-a="autos-open">✎ Zmień</button></span></h3>' + (au.map((r) => '<div class="p3-row' + (r.enabled ? '' : ' dim') + '"><span class="e">' + esc(r.icon) + '</span><span class="nm">' + esc(r.name) + '<small>' + esc(r.when) + '</small></span><button class="switch teal' +
      (r.enabled ? ' on' : '') + '" data-a="auto-toggle" data-id="' + esc(r.id) + '" data-on="' + (r.enabled ? 0 : 1) + '" aria-label="Włącz lub wyłącz"></button></div>').join('') || '<p class="muted small">Brak reguł.</p>') +
    '<button class="btn mb-add" data-a="scan-open">🔎 Szukaj urządzeń w domu</button></section>';
}

/* ===== wyglad: motyw nocny, tlo, styl wlacznikow ============================================================ */
const BACKGROUNDS = [['', 'Z motywu'], ['zorza', 'Zorza'], ['fale', 'Fale'], ['gwiazdy', 'Gwiazdy'], ['kropki', 'Kropki'], ['siatka', 'Siatka'], ['serca', 'Serduszka']];
const oldLook = openLook;
openLook = function () {               // eslint-disable-line no-func-assign
  oldLook();
  const t = theme(), box = $('modal-body').querySelector('.form');
  const sel = (id, l, opts, v, help) => '<label for="' + id + '">' + l + '</label><select id="' + id + '">' + opts.map(([k, n]) => '<option value="' + k + '"' + (k === (v || '') ? ' selected' : '') + '>' + esc(n) + '</option>').join('') + '</select>' + (help ? '<div class="help">' + help + '</div>' : '');
  box.insertAdjacentHTML('afterbegin', sel('lk-bg', 'Tło', BACKGROUNDS, t.bg) + sel('lk-sw', 'Włączniki w całym panelu', SWITCH_STYLES, t.sw) + sel('lk-night', 'Motyw nocny', [['', 'taki sam jak w dzień']].concat(THEMES.map((x) => [x[0], x[1]])), t.night, 'zmienia się sam w godzinach nocy z „Ekran i wygaszacz”'));
  for (const [id, k] of [['lk-bg', 'bg'], ['lk-sw', 'sw'], ['lk-night', 'night']]) $(id).onchange = () => saveTheme({[k]: $(id).value});
};

/* ===== gotowe strony ("+ Strona") ============================================================================= */
const M3 = (type, x, y, w, h, config) => ({id: uid(), type, x, y, w, h, config: Object.assign(clone((MODULES[type] || {}).def || {}), config || {})});
const PAGE_TPL = [
  {k: 'centrum', e: '🏠', n: 'Centrum', d: 'sceny, włączniki, lista zakupów, automatyzacje', f: () => [M3('greeting', 0, 0, 5, 2), M3('presence', 5, 0, 3, 2), M3('alerts', 8, 0, 4, 2), M3('myscenes', 0, 2, 5, 3), M3('switches', 5, 2, 4, 3), M3('todo', 9, 2, 3, 6), M3('autos', 0, 5, 5, 3), M3('dates', 5, 5, 4, 3)]},
  {k: 'noc', e: '🌙', n: 'Sypialnia', d: 'duży zegar, ściemniacz, sceny na noc', f: () => [M3('clock', 0, 0, 7, 3, {seconds: false}), M3('weather', 7, 0, 5, 3), M3('dimmer', 0, 3, 7, 2), M3('switches', 7, 3, 5, 3, {style: 'power'}), M3('myscenes', 0, 5, 7, 3), M3('button', 7, 6, 5, 2)]},
  {k: 'kuchnia', e: '🍳', n: 'Kuchnia', d: 'minutniki, zakupy, wiadomości', f: () => [M3('timer', 0, 0, 5, 5), M3('todo', 5, 0, 3, 5), M3('clock', 8, 0, 4, 2), M3('news', 8, 2, 4, 3), M3('light', 0, 5, 5, 3), M3('stopwatch', 5, 5, 3, 3), M3('voice', 8, 5, 4, 3)]},
  {k: 'prad', e: '⚡', n: 'Energia', d: 'wskaźniki, koszty, wykres, lista', f: () => [M3('gauge', 0, 0, 3, 3), M3('gauge', 3, 0, 3, 3, {src: 'today_kwh', max: 15}), M3('cost', 6, 0, 6, 3), M3('chart', 0, 3, 7, 5), M3('energylist', 7, 3, 5, 5)]},
  {k: 'klimat', e: '🌡️', n: 'Klimat i pogoda', d: 'czujniki, powietrze, prognoza godzinowa', f: () => [M3('sensors', 0, 0, 5, 4), M3('weather', 5, 0, 4, 3), M3('sun', 9, 0, 3, 3), M3('hourly', 5, 3, 7, 3), M3('air', 0, 4, 5, 4), M3('dates', 5, 6, 7, 2)]},
  {k: 'wlaczniki', e: '🎛️', n: 'Włączniki', d: 'wielkie klawisze na całą stronę', f: () => [M3('switches', 0, 0, 12, 6, {style: 'wall'}), M3('dimmer', 0, 6, 8, 2), M3('button', 8, 6, 4, 2)]},
];
function openPageAdd() {
  const rooms = roomsNow().map((r) => ({k: 'r:' + r, e: '🛋️', n: r, d: 'wszystko z tego pokoju', f: () => [M3('room', 0, 0, 6, 5, {room: r}), M3('clock', 6, 0, 6, 2), M3('myscenes', 6, 2, 6, 3), M3('light', 0, 5, 6, 3), M3('sensors', 6, 5, 6, 3)]}));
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
/* Jednorazowo: strona "Centrum" z nowymi modulami za pierwsza strona (usunieta nie wraca - panel.mig). */
function migratePanel3(p) {
  if (!p || !p.pages || (p.mig || 0) >= 1) return false;
  p.mig = 1;
  if (p.pages.length < 16 && !p.pages.some((x) => x.id === 'centrum')) p.pages.splice(1, 0, {id: 'centrum', title: 'Centrum', modules: PAGE_TPL[0].f()});
  return true;
}
