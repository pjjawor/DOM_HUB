/* DomHub - panel dotykowy z edytorem siatki.
   Uklad: /api/panel (plik /var/lib/domhub/panel.json, domyslny app/web/default_panel.json).
   Stan: WebSocket /ws (urzadzenia, pogoda, glos, minutniki), energia: /api/energy/summary. */
'use strict';

const COLS = 12, ROWS = 8;
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const clone = (o) => JSON.parse(JSON.stringify(o));
const uid = () => 'm' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
const fmt = (n, d = 0) => (n === null || n === undefined || Number.isNaN(n)) ? '–'
  : Number(n).toLocaleString('pl-PL', {minimumFractionDigits: d, maximumFractionDigits: d});
const pad = (n) => String(n).padStart(2, '0');

const S = {
  state: null, panel: null, draft: null, page: 0, edit: false, connected: false,
  summary: null, hold: null, holdUntil: 0, pending: new Map(), sw: {}, chart: {}, chartRange: {},
  mascotFiles: [], popup: null, longPress: false, version: '', lastRunner: '', happyUntil: 0, lastFlash: 0, stateAt: Date.now(), asleep: false, idleTimer: null, lastInput: Date.now(),
};

async function api(path, body, method) {
  try {
    const r = await fetch(path, {method: method || (body === undefined ? 'GET' : 'POST'), credentials: 'same-origin',
      headers: {'Content-Type': 'application/json'}, body: body === undefined ? undefined : JSON.stringify(body)});
    if (r.status === 401) { location.href = '/login'; return {ok: false, error: 'wymagane logowanie'}; }
    return await r.json();
  } catch (e) { return {ok: false, error: String(e)}; }
}

/* --- ikony ----------------------------------------------------------------- */
const I = {
  bulb: '<svg viewBox="0 0 24 24"><path d="M9 18h6"/><path d="M10 21h4"/><path d="M12 3a6 6 0 0 0-3.6 10.8c.6.5 1 1.2 1.1 2V17h5v-1.2c.1-.8.5-1.5 1.1-2A6 6 0 0 0 12 3z"/></svg>',
  plug: '<svg viewBox="0 0 24 24"><path d="M9 2v6"/><path d="M15 2v6"/><path d="M6 8h12v4a6 6 0 0 1-12 0z"/><path d="M12 18v4"/></svg>',
  mic: '<svg viewBox="0 0 24 24"><rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0"/><path d="M12 18v4"/></svg>',
  gear: '⚙', dup: '⧉', del: '✕',
};

/* --- wyglad ---------------------------------------------------------------- */
const THEMES = [
  ['grafit', 'Grafit', ['#0b0e13', '#161c25', '#ffb547']], ['oled', 'Czerń OLED', ['#000', '#0e0e11', '#ffb547']],
  ['jasny', 'Jasny', ['#eef1f6', '#ffffff', '#f29a1f']], ['pixel', 'Pixel art', ['#1a1c2c', '#333c57', '#ffcd75']],
  ['neon', 'Neon', ['#0b0618', '#1d1240', '#ff3df2']], ['pastel', 'Pastel', ['#fdf1f5', '#ffffff', '#ff8fb8']],
  ['terminal', 'Terminal', ['#020a02', '#062006', '#8dff8a']],
  ['las', 'Las', ['#0d1510', '#17241b', '#e8b04a']], ['ocean', 'Ocean', ['#061520', '#0d2636', '#3fd0e0']],
  ['zachod', 'Zachód słońca', ['#1d1024', '#33193a', '#ff8a5c']], ['polarny', 'Polarny', ['#e8eef2', '#fbfdfe', '#2f7fb5']],
  ['goth', 'Kawaii goth', ['#120c14', '#22151f', '#ff7eb6']], ['papier', 'Papier', ['#f3ecdf', '#fffaf0', '#b5482f']],
  ['cyber', 'Cyberpunk', ['#0a0a12', '#16161f', '#f7e018']], ['swieta', 'Święta', ['#0c1a14', '#14281e', '#e5484d']],
  ['kontrast', 'Wysoki kontrast', ['#000', '#000', '#ffe600']],
];
const LIGHT_THEMES = ['jasny', 'pastel', 'polarny', 'papier'];
const FONTS = [['', 'Z motywu'], ['Inter', 'Inter (czytelny)'], ['Nunito', 'Nunito (zaokrąglony)'], ['Space Grotesk', 'Space Grotesk'],
  ['Pixelify Sans', 'Pixelify Sans (pixel)'], ['VT323', 'VT323 (terminal)'], ['Press Start 2P', 'Press Start 2P (8-bit)'],
  ['DejaVu Sans', 'DejaVu Sans'], ['DejaVu Serif', 'DejaVu Serif (szeryfowy)'], ['DejaVu Sans Mono', 'DejaVu Mono']];
const ACCENTS = [['', 'Z motywu'], ['#ffb547', 'Bursztyn'], ['#34d3a6', 'Mięta'], ['#6aa8ff', 'Niebieski'], ['#b58cff', 'Fiolet'],
  ['#ff6b9a', 'Róż'], ['#ff6b6b', 'Czerwony'], ['#ffd84d', 'Żółty'], ['#8dff8a', 'Zielony'], ['#e8e8e8', 'Biały']];
function ink(hex) {
  const c = String(hex || '#000').replace('#', ''), n = c.length === 3 ? c.split('').map((x) => x + x).join('') : c;
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(n.slice(i, i + 2), 16) / 255);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.55 ? '#1b1405' : '#ffffff';
}
function theme() { return (S.panel && S.panel.theme) || {}; }
function applyTheme() {
  const t = theme(), b = document.body, root = document.documentElement.style;
  const night = !!(t.night && S.state && S.state.screen && S.state.screen.night), preset = night ? t.night : t.preset;
  S.themeNight = night;
  b.dataset.theme = preset && preset !== 'grafit' ? preset : '';
  b.dataset.bg = t.bg || '';
  b.dataset.sw = t.sw || '';
  ['--amber', '--amber-ink', '--font', '--r', '--uiz'].forEach((v) => b.style.removeProperty(v));
  if (t.accent && !night) { b.style.setProperty('--amber', t.accent); b.style.setProperty('--amber-ink', ink(t.accent)); }
  if (t.font) b.style.setProperty('--font', '"' + t.font + '", Inter, "DejaVu Sans", sans-serif');
  if (t.radius !== undefined && t.radius !== '') b.style.setProperty('--r', Number(t.radius) + 'px');
  b.style.setProperty('--uiz', (Number(t.scale) || 100) / 100);
  root.setProperty('color-scheme', LIGHT_THEMES.includes(preset) ? 'light' : 'dark');
}
function cssVar(n) { return getComputedStyle(document.body).getPropertyValue(n).trim(); }
function modZoom(m) { return ((Number(theme().scale) || 100) / 100) * ((Number(m.config && m.config.zoom) || 100) / 100); }
async function saveTheme(t) {
  S.panel.theme = Object.assign({}, S.panel.theme || {}, t);
  if (S.draft) S.draft.theme = clone(S.panel.theme);
  applyTheme(); renderPage();
  const res = await api('/api/panel', S.panel, 'PUT');
  if (!res.ok) toast('Nie zapisano wyglądu: ' + (res.error || ''), 'err');
}

/* --- urzadzenia ------------------------------------------------------------ */
function ents() {
  const list = (S.state && S.state.devices) || [];
  for (const d of list) {
    const p = S.pending.get(d.id);
    if (p) { if (p.until < Date.now() || p.on === d.on) S.pending.delete(d.id); else d.on = p.on; }
  }
  return list;
}
function byKind(kind) {
  return ents().filter((e) => kind === 'all' || e.kind === kind).sort((a, b) => a.name.localeCompare(b.name, 'pl'));
}
function resolve(id) {
  if (!id) return null;
  const m = /^auto:(bulb|switch):(\d+)$/.exec(id);
  if (m) return byKind(m[1])[Number(m[2])] || null;
  return ents().find((e) => e.id === id) || null;
}
function targetIds(target) {
  if (!target || target === 'bulbs') return null;   // null = wszystkie swiatla
  if (String(target).startsWith('room:')) {
    const r = target.slice(5).trim().toLowerCase();
    return byKind('bulb').filter((e) => (e.room || '').trim().toLowerCase() === r).map((e) => e.id);
  }
  const e = resolve(target);
  return e ? [e.id] : [];
}
function tempName(t) { return t === null || t === undefined ? '' : t < 30 ? 'ciepła' : t < 70 ? 'neutralna' : 'zimna'; }
function offText(e) { return e.key_error ? 'zły klucz' : 'brak prądu?'; }
function devStatus(e) {
  if (!e.online) return offText(e);
  if (!e.on) return 'wyłączone';
  if (e.kind === 'bulb') {
    const b = e.brightness ? e.brightness + '%' : 'włączone';
    return e.mode === 'colour' ? b + ' · kolor' : b + (e.temp !== null && e.temp !== undefined ? ' · ' + tempName(e.temp) : '');
  }
  return e.power_w !== null && e.power_w !== undefined ? fmt(e.power_w, e.power_w < 10 ? 1 : 0) + ' W' : 'włączone';
}
const lockMark = (e) => (e.protect === 'lock' ? '🔒 ' : '');

async function setDevice(id, body) {
  const res = await api('/api/device/' + encodeURIComponent(id), body);
  if (!res.ok) toast(res.error || 'Nie udało się', 'err');
  return res;
}
async function setLights(target, body) {
  const ids = targetIds(target);
  if (ids && !ids.length) { toast('Nie znaleziono urządzenia', 'err'); return; }
  const res = await api('/api/all', Object.assign({kind: 'bulb'}, ids ? {ids} : {}, body));
  if (!res.ok) toast('Nie wszystkie światła odpowiedziały', 'err');
}
const PROTECT = [['none', 'Bez ochrony'], ['confirm', 'Pytaj „Na pewno?”'], ['lock', 'Zablokowane']];
function toggle(id) {
  const e = resolve(id);
  if (!e) return;
  if (!e.online) return toast(e.name + ' nie odpowiada: ' + offText(e) + ' Sprawdź wtyczkę i Wi-Fi.', 'err');
  if (e.protect === 'lock') return toast('🔒 ' + e.name + ' jest zablokowane. Zmienisz to, przytrzymując kafel albo w ⚙ → Nazwy, pokoje i ochrona.', 'err');
  if (e.protect === 'confirm') {
    const verb = e.on ? 'Wyłączyć' : 'Włączyć';
    return confirmBox(verb + ' ' + e.name + '?', () => doToggle(e), e.on ? 'Wyłącz' : 'Włącz');
  }
  return doToggle(e);
}
async function doToggle(e) {
  const on = !e.on;
  S.pending.set(e.id, {on, until: Date.now() + 4000});
  e.on = on;
  renderBodies();
  const res = await setDevice(e.id, {on});
  if (!res.ok) { S.pending.delete(e.id); refresh(); }
}

const PRESETS = [
  {id: 'jasno', n: 'Jasno', e: '☀️', c: '#ffe9b8', v: {on: true, brightness: 100, temp: 60}},
  {id: 'dzien', n: 'Dzienne', e: '🌤️', c: '#d9e9ff', v: {on: true, brightness: 90, temp: 100}},
  {id: 'cieple', n: 'Ciepłe', e: '🕯️', c: '#ffb36b', v: {on: true, brightness: 70, temp: 0}},
  {id: 'czytanie', n: 'Czytanie', e: '📖', c: '#fff1d6', v: {on: true, brightness: 100, temp: 45}},
  {id: 'relaks', n: 'Relaks', e: '🛋️', c: '#ff9d4d', v: {on: true, brightness: 35, temp: 10}},
  {id: 'film', n: 'Film', e: '🎬', c: '#3a4dff', v: {on: true, brightness: 12, color: '#3a4dff'}},
  {id: 'noc', n: 'Noc', e: '🌙', c: '#ff5a00', v: {on: true, brightness: 3, color: '#ff5a00'}},
  {id: 'fiolet', n: 'Fiolet', e: '💜', c: '#b14dff', v: {on: true, brightness: 80, color: '#b14dff'}},
  {id: 'czerwone', n: 'Czerwone', e: '❤️', c: '#ff2d2d', v: {on: true, brightness: 80, color: '#ff2d2d'}},
  {id: 'zielone', n: 'Zielone', e: '🌿', c: '#2fd16b', v: {on: true, brightness: 80, color: '#2fd16b'}},
  {id: 'off', n: 'Zgaś', e: '⏻', c: '#3a4352', v: {on: false}},
];
const SWATCHES = ['#ff3b30', '#ff8a00', '#ffcc00', '#9be15d', '#2fd16b', '#00c7be', '#0a84ff', '#3a4dff', '#7a5cff',
  '#bf5af2', '#ff2d92', '#ffffff'];
const presetById = (id) => PRESETS.find((p) => p.id === id);
/* Tryby przy konkretnej zarowce: najpierw jej domyslne (⭐) i jej wlasne tryby, potem lista z modulu (bez trybow innych zarowek) */
function lightChips(e, ids) {
  const own = PRESETS.filter((p) => p.dev === e.id);
  const rest = ids.map(presetById).filter((p) => p && (!p.dev || p.dev === e.id) && !own.includes(p));
  const out = [];
  if (e.default) out.push({id: '__def', n: 'Domyślne', e: '⭐', c: e.default.color || (Number(e.default.temp) < 50 ? '#ffb547' : '#cfe3ff')});
  return out.concat(own, rest);
}
function defaultLight(e) {
  const d = Object.assign({}, e.default || {});
  delete d.name;
  Object.keys(d).forEach((k) => { if (d[k] === null || d[k] === undefined) delete d[k]; });
  return Object.assign(d, {on: true});
}

/* --- zrodla wartosci ------------------------------------------------------- */
const sumDev = (uid) => (S.summary && S.summary.devices || []).find((d) => d.id === uid);
const BASE_SOURCES = {
  power_now: {l: 'Moc teraz', u: 'W', d: 0, g: () => S.state && S.state.energy ? S.state.energy.power_w : null},
  today_kwh: {l: 'Energia dziś', u: 'kWh', d: 2, g: () => S.summary && S.summary.today_kwh},
  month_kwh: {l: 'Ten miesiąc', u: 'kWh', d: 1, g: () => S.summary && S.summary.month_kwh},
  baseline_w: {l: 'Stałe zużycie', u: 'W', d: 0, g: () => S.summary && S.summary.baseline_w},
  temp: {l: 'Temperatura', u: '°C', d: 0, g: () => S.state && S.state.weather && S.state.weather.temp},
  feels: {l: 'Odczuwalna', u: '°C', d: 0, g: () => S.state && S.state.weather && S.state.weather.feels},
  humidity: {l: 'Wilgotność', u: '%', d: 0, g: () => S.state && S.state.weather && S.state.weather.humidity},
  wind: {l: 'Wiatr', u: 'km/h', d: 0, g: () => S.state && S.state.weather && S.state.weather.wind},
  lights_on: {l: 'Włączone światła', u: '', d: 0, g: () => S.state ? byKind('bulb').filter((e) => e.on).length : null},
  devices_on: {l: 'Włączone urządzenia', u: '', d: 0, g: () => S.state ? ents().filter((e) => e.on).length : null},
  timers: {l: 'Minutniki', u: '', d: 0, g: () => S.state ? (S.state.timers || []).length : null},
};
function source(key) {
  if (BASE_SOURCES[key]) return BASE_SOURCES[key];
  let m = /^epw:(.+)$/.exec(key || '');
  if (m) { const k = m[1]; return {l: (sumDev(k) || {}).name || k, u: 'W', d: 0, g: () => (sumDev(k) || {}).power_w}; }
  m = /^ekwh:(.+)$/.exec(key || '');
  if (m) { const k = m[1]; return {l: ((sumDev(k) || {}).name || k) + ' dziś', u: 'kWh', d: 2, g: () => (sumDev(k) || {}).today_kwh}; }
  m = /^sens:(.+)\|(\w+)$/.exec(key || '');
  if (m && typeof MEAS === 'object') {
    const [, id, me] = m, q = MEAS[me] || {n: me, u: '', d: 0}, sn = () => ((S.state && S.state.sensors) || []).find((x) => x.id === id);
    return {l: ((sn() || {}).name || 'Czujnik') + ': ' + q.n.toLowerCase(), u: q.u || '', d: q.d || 0, g: () => { const x = sn(); return x && x.online !== false ? x.values[me] : null; }};
  }
  return {l: '?', u: '', d: 0, g: () => null};
}
function sourceOptions() {
  const out = Object.entries(BASE_SOURCES).map(([k, v]) => [k, v.l + (v.u ? ' [' + v.u + ']' : '')]);
  for (const d of (S.summary && S.summary.devices) || []) {
    out.push(['epw:' + d.id, d.name + ': moc teraz [W]']);
    out.push(['ekwh:' + d.id, d.name + ': dziś [kWh]']);
  }
  for (const x of (S.state && S.state.sensors) || []) {
    for (const [k, v] of Object.entries(x.values)) if (typeof v === 'number') out.push(['sens:' + x.id + '|' + k, x.name + ': ' + ((typeof MEAS === 'object' && MEAS[k]) || {n: k}).n.toLowerCase()]);
  }
  return out;
}
function valueHtml(key, label, big) {
  const s = source(key), v = s.g();
  const d = s.d && v !== null && v !== undefined && Math.abs(v) >= 100 ? 0 : s.d;
  return '<div class="n"' + (big ? '' : '') + '>' + fmt(v, d) + '<span class="u">' + esc(s.u) + '</span></div>' +
    '<div class="l">' + esc(label || s.l) + '</div>';
}

/* --- opcje formularzy ------------------------------------------------------ */
function deviceOptions(kind, withAll) {
  const out = [];
  if (withAll) out.push(['bulbs', 'Wszystkie światła']);
  const kinds = kind === 'all' ? ['bulb', 'switch'] : [kind];
  for (const k of kinds) {
    const label = k === 'bulb' ? 'żarówka' : 'gniazdko/przełącznik';
    for (let i = 0; i < 4; i++) out.push(['auto:' + k + ':' + i, 'Automatycznie: ' + (i + 1) + '. ' + label]);
  }
  for (const e of ents()) if (kind === 'all' || e.kind === kind) out.push([e.id, e.name + (e.room ? ' · ' + e.room : '')]);
  return out;
}
const F = {
  text: (k, l, help) => ({k, l, t: 'text', help}),
  area: (k, l) => ({k, l, t: 'area'}),
  num: (k, l, min, max, help) => ({k, l, t: 'num', min, max, help}),
  sel: (k, l, opts, help) => ({k, l, t: 'sel', opts, help}),
  check: (k, l) => ({k, l, t: 'check'}),
  multi: (k, l, opts) => ({k, l, t: 'multi', opts}),
  head: (l) => ({t: 'head', l}),
};
const RANGES = [['1h', '1 godzina'], ['6h', '6 godzin'], ['24h', 'Doba'], ['7d', '7 dni'], ['30d', '30 dni']];

/* --- moduly ---------------------------------------------------------------- */
const MODULES = {
  clock: {
    n: 'Zegar', e: '🕐', desc: 'Godzina i data', size: [4, 2], min: [2, 1],
    fields: [F.check('seconds', 'Sekundy'), F.check('date', 'Data')],
    def: {seconds: true, date: true}, flat: true,
    render: (m, c) => {
      const fs = Math.max(34, Math.min(c.ph * (m.config.date === false ? 0.85 : 0.62), c.pw / 3.4));
      return '<div class="clock" style="--fs:' + Math.round(fs) + 'px"><div class="t js-clock" data-sec="' +
        (m.config.seconds !== false ? 1 : 0) + '">' + clockHtml(m.config.seconds !== false) + '</div>' +
        (m.config.date !== false ? '<div class="d js-date">' + dateText() + '</div>' : '') + '</div>';
    },
  },
  weather: {
    n: 'Pogoda', e: '⛅', desc: 'Teraz i prognoza (Open-Meteo)', size: [4, 2], min: [2, 2],
    fields: [F.num('days', 'Dni prognozy', 0, 4)], def: {days: 4},
    render: (m, c) => {
      const w = S.state && S.state.weather;
      if (!w) return '<div class="empty">Brak danych pogody<br><small>(potrzebny internet)</small></div>';
      const days = c.ph > 150 ? (w.days || []).slice(1, 1 + Number(m.config.days ?? 4)) : [];
      return '<div class="wx-now"><div class="i">' + w.icon + '</div><div class="t">' + w.temp + '°</div>' +
        (c.pw > 260 ? '<div class="m">odczuwalna ' + w.feels + '°<br>wiatr ' + w.wind + ' km/h<br>wilgotność ' + w.humidity + '%</div>' : '') +
        '</div><p class="wx-desc">' + esc(w.city) + ' · ' + esc(w.desc) + '</p>' +
        (days.length ? '<div class="wx-days">' + days.map((d) => '<div>' + esc(d.day) + '<span class="ii">' + d.icon +
          '</span><b>' + d.max + '°</b> ' + d.min + '°</div>').join('') + '</div>' : '');
    },
  },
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
    fields: [F.sel('id', 'Urządzenie', () => deviceOptions('all')), F.text('name', 'Nazwa (opcjonalnie)')],
    def: {id: 'auto:switch:0'},
    render: (m) => {
      const e = resolve(m.config.id);
      if (!e) return '<div class="empty">Wybierz urządzenie w ustawieniach modułu</div>';
      const plug = e.kind !== 'bulb';
      return '<div class="dev-head' + (e.online ? '' : ' offline') + '" style="margin:auto 0"><div class="dev-ico' + (plug ? ' plug' : '') + (e.on ? ' on' : '') + '">' +
        (plug ? I.plug : I.bulb) + '</div><div class="dev-text"><div class="dev-name">' + esc(m.config.name || e.name) +
        '</div><div class="dev-st">' + lockMark(e) + esc(devStatus(e)) + '</div></div><button class="switch' + (plug ? ' teal' : '') + (e.on ? ' on' : '') +
        '" data-a="toggle" data-id="' + esc(e.id) + '" aria-label="Przełącz"></button></div>';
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
    n: 'Przycisk', e: '🔘', desc: 'Dowolna akcja: przełącz, tryb, strona, minutnik, mowa', size: [2, 2], min: [1, 1],
    fields: [F.text('label', 'Napis'), F.text('icon', 'Ikona (emoji)'),
      F.sel('action', 'Akcja', [['lights_off', 'Zgaś wszystkie światła'], ['lights_on', 'Zapal wszystkie światła'], ['toggle', 'Przełącz urządzenie'],
        ['preset', 'Tryb światła'], ['page', 'Przejdź do strony'], ['timer', 'Minutnik'], ['say', 'Powiedz tekst'], ['command', 'Polecenie głosowe (tekst)']]),
      F.sel('target', 'Urządzenie / cel', () => deviceOptions('all', true), 'dla: przełącz, tryb światła'),
      F.sel('preset', 'Tryb', () => PRESETS.map((p) => [p.id, p.e + ' ' + p.n])),
      F.num('page', 'Numer strony', 1, 12), F.num('minutes', 'Minuty', 1, 1440), F.text('text', 'Tekst', 'dla: powiedz, polecenie'),
      F.check('accent', 'Wyróżniony')],
    def: {label: 'Zgaś światła', icon: '🌙', action: 'lights_off', target: 'bulbs', preset: 'jasno', page: 1, minutes: 10, text: '', accent: false},
    render: (m) => '<button class="big-btn' + (m.config.accent ? ' accent' : '') + '" data-a="button" data-mid="' + m.id + '">' +
      (m.config.icon ? '<span class="e">' + esc(m.config.icon) + '</span>' : '') + esc(m.config.label || 'Przycisk') + '</button>',
    flat: true,
  },
  value: {
    n: 'Wartość', e: '🔢', desc: 'Jeden parametr: moc, energia, temperatura…', size: [3, 2], min: [2, 1],
    fields: [F.sel('source', 'Parametr', sourceOptions), F.text('label', 'Opis (opcjonalnie)')],
    def: {source: 'power_now', label: ''},
    render: (m, c) => '<div class="val" style="--fs:' + Math.round(Math.max(28, Math.min(c.ph * 0.55, c.pw / 4))) + 'px">' +
      valueHtml(m.config.source, m.config.label) + '</div>',
  },
  values: {
    n: 'Kilka wartości', e: '📊', desc: 'Kilka parametrów w jednym kaflu', size: [4, 2], min: [2, 2],
    fields: [F.text('title', 'Tytuł'), F.multi('items', 'Parametry', sourceOptions), F.num('cols', 'Kolumny (0 = auto)', 0, 6)],
    def: {title: '', items: ['power_now', 'today_kwh'], cols: 0},
    render: (m, c) => {
      const items = m.config.items || [];
      const cols = Number(m.config.cols) || Math.max(1, Math.min(items.length, Math.floor(c.pw / 150)));
      return (m.config.title ? '<h3>' + esc(m.config.title) + '</h3>' : '') + '<div class="vals" style="--vc:' + cols + '">' +
        items.map((k) => '<div>' + valueHtml(k) + '</div>').join('') + '</div>';
    },
  },
  energy: {
    n: 'Prąd teraz', e: '⚡', desc: 'Moc teraz, dziś, miesiąc, stałe zużycie', size: [4, 4], min: [3, 2],
    fields: [F.text('title', 'Tytuł')], def: {title: 'Prąd'},
    render: (m, c) => {
      const e = S.state && S.state.energy, s = S.summary;
      if (!e) return '<h3>' + esc(m.config.title) + '</h3><div class="empty">Kolektor prądu wyłączony</div>';
      let h = '<h3>' + esc(m.config.title || 'Prąd') + '<span class="r">' + e.devices + ' gniazdek</span></h3>' +
        '<div class="en-big"><span class="n">' + fmt(e.power_w) + '</span><span class="u">W teraz</span></div>';
      if (c.ph > 160) h += '<div class="en-grid"><div><b>' + fmt(s && s.today_kwh, 2) + '</b><span>kWh dziś</span></div>' +
        '<div><b>' + fmt(s && s.month_kwh, 1) + '</b><span>kWh w tym miesiącu</span></div>' +
        (c.ph > 230 ? '<div><b>' + fmt(s && s.baseline_w) + ' W</b><span>stałe zużycie (doba)</span></div>' +
          '<div><b class="' + (!e.sheet_set ? 'warn-t' : e.sheet_ok ? 'ok-t' : 'bad-t') + '">' + (!e.sheet_set ? 'brak' : e.sheet_ok ? 'OK' : 'błąd') +
          '</b><span>arkusz' + (!e.sheet_set ? ' nieustawiony' : e.pending ? ' · czeka ' + e.pending : '') + '</span></div>' : '') + '</div>';
      if (c.ph > 300) h += '<div class="en-note">Koszty w złotówkach liczy arkusz Google (cennik z datami).</div>';
      return h;
    },
  },
  energylist: {
    n: 'Prąd: urządzenia', e: '📶', desc: 'Ranking urządzeń: dziś, miesiąc albo moc teraz', size: [6, 4], min: [3, 2],
    fields: [F.text('title', 'Tytuł'), F.sel('metric', 'Pokaż', [['today', 'Energia dziś'], ['month', 'Energia w tym miesiącu'], ['now', 'Moc teraz i stałe zużycie']])],
    def: {title: 'Urządzenia', metric: 'today'},
    render: (m) => {
      const s = S.summary;
      const head = '<h3>' + esc(m.config.title || 'Urządzenia') + '<span class="r">' +
        ({today: 'kWh dziś', month: 'kWh w miesiącu', now: 'W teraz'}[m.config.metric] || '') + '</span></h3>';
      if (!s || !s.devices || !s.devices.length) return head + '<div class="empty">Brak danych o zużyciu</div>';
      const met = m.config.metric || 'today';
      const val = (d) => met === 'now' ? (d.power_w || 0) : met === 'month' ? d.month_kwh : d.today_kwh;
      const list = s.devices.slice().sort((a, b) => val(b) - val(a));
      const max = Math.max(...list.map(val), 0.001);
      return head + '<div class="bars">' + list.map((d) => {
        const v = val(d), pct = Math.max(1, v / max * 100);
        const base = met === 'now' && d.baseline_w ? Math.min(100, d.baseline_w / max * 100) : 0;
        return '<div class="row' + (d.online ? '' : ' offline') + '"><span class="nm">' + esc(d.name) + '</span><span class="tr"><i style="width:' + pct +
          '%"></i>' + (base ? '<i class="base" style="width:' + base + '%"></i>' : '') + '</span><span class="vv">' +
          (met === 'now' ? fmt(v) + ' W' : fmt(v, v >= 10 ? 1 : 2) + ' kWh') + '</span></div>';
      }).join('') + '</div>' + (met === 'now' ? '<div class="legend"><span><i style="background:var(--teal)"></i>teraz</span><span><i style="background:#6aa8ff66"></i>stałe zużycie</span></div>' : '');
    },
  },
  chart: {
    n: 'Wykres', e: '📈', desc: 'Moc w czasie: suma albo jedno urządzenie', size: [8, 4], min: [3, 2],
    fields: [F.text('title', 'Tytuł'), F.sel('source', 'Dane', () => [['total', 'Suma wszystkich gniazdek']].concat(
      ((S.summary && S.summary.devices) || []).map((d) => [d.id, d.name]))), F.sel('range', 'Zakres domyślny', RANGES)],
    def: {title: 'Moc', source: 'total', range: '24h'},
    render: (m) => {
      const r = S.chartRange[m.id] || m.config.range || '24h';
      const name = m.config.source === 'total' ? 'suma' : ((sumDev(m.config.source) || {}).name || '');
      return '<h3>' + esc(m.config.title || 'Moc') + (name ? ' · ' + esc(name) : '') + '<span class="r"><span class="seg">' +
        RANGES.map(([k]) => '<button data-a="range" data-mid="' + m.id + '" data-r="' + k + '"' + (k === r ? ' class="on"' : '') + '>' + k + '</button>').join('') +
        '</span></span></h3><div class="chart-wrap"><canvas data-chart="' + m.id + '"></canvas></div>';
    },
    after: (el, m) => drawChart(el, m),
  },
  news: {
    n: 'Wiadomości', e: '📰', desc: 'Nagłówki: Poznań i nowinki technologiczne; dotknij, żeby przeczytać', size: [5, 4], min: [3, 2],
    fields: [F.text('title', 'Tytuł'), F.check('images', 'Zdjęcia')], def: {title: 'Wiadomości', images: true},
    render: (m, c) => {
      const items = S.news || [];
      const head = '<h3>' + esc(m.config.title || 'Wiadomości') + '<span class="r">' + esc(items[0] ? items[0].source : '') + '</span></h3>';
      if (!items.length) return head + '<div class="empty">Brak wiadomości<br><small>(potrzebny internet)</small></div>';
      const rows = Math.max(1, Math.floor((c.ph - 26) / 76));
      return head + '<div class="nm-list">' + items.slice(0, rows).map((n) => '<div class="nm-item" data-a="news" data-url="' + esc(n.link) + '">' +
        (m.config.images !== false && n.image ? '<img src="' + esc(n.image) + '" alt="">' : '') +
        '<div style="min-width:0"><b>' + esc(n.title) + '</b><span>' + esc(n.source) + ' · ' + esc(ago(n.ts)) + '</span></div></div>').join('') + '</div>';
    },
  },
  timer: {
    n: 'Minutnik', e: '⏲️', desc: 'Szybkie minutniki, opcjonalnie wyłączają urządzenie', size: [4, 3], min: [2, 2],
    fields: [F.text('title', 'Tytuł'), F.text('quick', 'Szybkie minuty', 'np. 1, 5, 10, 15, 30'),
      F.sel('off', 'Na koniec wyłącz', () => [['', '— nic —']].concat(deviceOptions('all'))), F.text('label', 'Nazwa minutnika')],
    def: {title: 'Minutnik', quick: '1, 5, 10, 15, 30', off: '', label: ''},
    render: (m, c) => {
      const quick = String(m.config.quick || '').split(/[ ,;]+/).map(Number).filter((n) => n > 0).slice(0, 8);
      const list = (S.state && S.state.timers) || [];
      let h = '<h3>' + esc(m.config.title || 'Minutnik') + '</h3><div class="tm-quick">' + quick.map((q) =>
        '<button class="chip" data-a="timer" data-mid="' + m.id + '" data-min="' + q + '">' + (q >= 60 && q % 60 === 0 ? q / 60 + ' h' : q + ' min') + '</button>').join('') +
        '<button class="chip" data-a="timer-custom" data-mid="' + m.id + '">+ inny</button></div>';
      const perRow = Math.max(1, Math.floor((c.pw + 8) / 78)), chipRows = Math.ceil((quick.length + 1) / perRow);
      // aktywny minutnik widac zawsze (choc jeden), nawet gdy modul jest niski
      const rows = Math.max(list.length ? 1 : 0, Math.floor((c.ph - 26 - chipRows * 44 - 8) / 52));
      if (rows) h += '<div class="tm-list">' + (list.length ? list.slice(0, rows).map((t) =>
        '<div class="tm-item' + (t.paused ? ' paused' : '') + '"><span class="tt js-tm" data-rem="' + t.remaining + '" data-p="' + (t.paused ? 1 : 0) + '">' +
        mmss(t.remaining) + '</span><span class="lb">' + esc(t.label) + (t.action ? ' · potem wyłącz' : '') + '</span>' +
        '<button class="btn small" data-a="tm" data-op="' + (t.paused ? 'resume' : 'pause') + '" data-t="' + t.id + '">' + (t.paused ? '▶' : '❚❚') + '</button>' +
        '<button class="btn small danger" data-a="tm" data-op="cancel" data-t="' + t.id + '">✕</button></div>').join('')
        : '<div class="empty" style="margin:0;text-align:left">Brak aktywnych minutników</div>') + '</div>';
      return h;
    },
  },
  stopwatch: {
    n: 'Stoper', e: '⏱️', desc: 'Stoper z międzyczasami', size: [4, 3], min: [2, 2],
    fields: [F.text('title', 'Tytuł')], def: {title: 'Stoper'},
    render: (m, c) => {
      const s = S.sw[m.id] || {acc: 0, start: 0, run: false, laps: []};
      return '<h3>' + esc(m.config.title || 'Stoper') + '</h3><div class="sw-time js-sw" data-mid="' + m.id + '" style="--fs:' +
        Math.round(Math.max(30, Math.min(c.ph * 0.4, c.pw / 5))) + 'px">' + swText(s) + '</div>' +
        (c.ph > 200 && s.laps.length ? '<div class="sw-laps">' + s.laps.slice(-3).map((l, i) => (s.laps.length - Math.min(3, s.laps.length) + i + 1) + '. ' + swFmt(l)).join(' · ') + '</div>' : '') +
        '<div class="row-btns"><button class="btn ' + (s.run ? '' : 'primary') + '" data-a="sw" data-op="toggle" data-mid="' + m.id + '">' + (s.run ? 'Stop' : 'Start') + '</button>' +
        '<button class="btn" data-a="sw" data-op="' + (s.run ? 'lap' : 'reset') + '" data-mid="' + m.id + '">' + (s.run ? 'Międzyczas' : 'Zeruj') + '</button></div>';
    },
  },
  mascot: {
    n: 'Mochi', e: '🍡', desc: 'Maskotka reagująca na głos, sen i dotyk', size: [2, 2], min: [1, 1],
    fields: [F.check('caption', 'Podpis pod maskotką')], def: {caption: true}, flat: true,
    render: (m, c) => mascotHtml(m, c),
  },
  voice: {
    n: 'Głos', e: '🎙️', desc: 'Mikrofon i ostatnie polecenie', size: [6, 2], min: [3, 1],
    fields: [], def: {},
    render: () => {
      const s = S.state || {};
      const v = s.voice || {state: 'off'};
      const hint = (s.wake_words || []).length ? 'Powiedz „' + s.wake_words[0] + '” albo dotknij mikrofonu' : 'Dotknij mikrofonu i powiedz polecenie';
      let l1 = {off: 'Mikrofon DomHuba wyłączony', idle: hint, listening: 'Słucham…', thinking: 'Myślę…', speaking: v.said || ''}[v.state] || '';
      let l2 = '';
      if (v.state === 'off' && !v.error) l2 = 'Mów do Mochi przez telefon (widok prosty) albo wpisz polecenie';
      if (v.state === 'idle' && v.mic_silent) { l1 = 'Mikrofon DomHuba nic nie słyszy'; l2 = 'Mów przez telefon albo podłącz mikrofon USB (⚙ → Słowa budzące i mikrofon)'; }
      else if (v.state === 'off' && v.error) l2 = v.error;
      else if (v.state === 'idle' && v.said) l2 = (v.heard ? '„' + v.heard + '” → ' : '') + v.said;
      else if (v.heard && v.state !== 'idle') l2 = '„' + v.heard + '”';
      return '<div class="voice" data-state="' + esc(v.state) + '"><button class="mic" data-a="mic" aria-label="Mów">' + I.mic +
        '</button><div style="min-width:0"><div class="l1">' + esc(l1) + '</div><div class="l2">' + esc(l2) + '</div></div></div>';
    },
  },
  note: {
    n: 'Notatka', e: '📝', desc: 'Własny tekst, np. lista zakupów', size: [3, 2], min: [1, 1],
    fields: [F.text('title', 'Tytuł'), F.area('text', 'Tekst'), F.num('size', 'Rozmiar tekstu (px)', 12, 80)],
    def: {title: 'Notatka', text: 'Dotknij ✎ i wpisz tekst w ustawieniach modułu.', size: 18},
    render: (m) => (m.config.title ? '<h3>' + esc(m.config.title) + '</h3>' : '') +
      '<div class="note" style="--fs:' + (Number(m.config.size) || 18) + 'px">' + esc(m.config.text) + '</div>',
  },
  alerts: {
    n: 'Na teraz', e: '🔔', desc: 'Co wymaga uwagi: offline, arkusz, dysk, minutniki', size: [4, 2], min: [2, 1],
    fields: [F.text('title', 'Tytuł')], def: {title: 'Na teraz'},
    render: (m) => {
      const a = alerts();
      return '<h3>' + esc(m.config.title || 'Na teraz') + '</h3>' + (a.length ? '<div class="stat">' + a.map(([cls, t, r]) =>
        '<div><b class="' + cls + '">' + esc(t) + '</b><span>' + esc(r || '') + '</span></div>').join('') + '</div>'
        : '<div class="empty" style="margin:0;text-align:left"><span class="ok-t">✓</span> Wszystko w porządku</div>');
    },
  },
  status: {
    n: 'Stan systemu', e: 'ℹ️', desc: 'Internet, urządzenia, Mochi, nasłuch, arkusz', size: [4, 3], min: [2, 2],
    fields: [], def: {},
    render: () => {
      const items = typeof statusItems === 'function' ? statusItems() : [];
      return '<h3>Stan systemu</h3><div class="stat st-mod">' + items.map((x) =>
        '<div data-st="' + esc(x.id) + '"><span><i class="st-dot lv-' + x.level + '"></i>' + esc(x.label) + '</span><b class="' +
        ({ok: 'ok-t', warn: 'warn-t', bad: 'bad-t'}[x.level] || '') + '">' + esc(x.value) + '</b></div>').join('') + '</div>';
    },
    after: (el) => { el.querySelector('.st-mod').onclick = () => navRoot(openStatus); },
  },
};

/* --- pomocnicze renderery -------------------------------------------------- */
function clockHtml(sec) {
  const d = new Date();
  return pad(d.getHours()) + ':' + pad(d.getMinutes()) + (sec ? '<span>' + pad(d.getSeconds()) + '</span>' : '');
}
function dateText() { return new Date().toLocaleDateString('pl-PL', {weekday: 'long', day: 'numeric', month: 'long'}); }
function mmss(s) {
  s = Math.max(0, Math.round(s));
  const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60);
  return (h ? h + ':' + pad(m) : m) + ':' + pad(s % 60);
}
function swNow(s) { return s.acc + (s.run ? Date.now() - s.start : 0); }
function swFmt(ms) {
  const t = Math.floor(ms / 10), cs = t % 100, s = Math.floor(t / 100) % 60, m = Math.floor(t / 6000);
  return pad(m) + ':' + pad(s) + ',' + pad(cs);
}
function swText(s) { const t = swFmt(swNow(s)); return t.slice(0, 5) + '<span>' + t.slice(5) + '</span>'; }
function sliderHtml(kind, label, val, m, id) {
  const cls = kind === 'bri' ? 'bri' : 'tmp';
  return '<div class="slider-row"><label>' + label + '</label><input type="range" class="' + cls + '" min="' + (kind === 'bri' ? 1 : 0) +
    '" max="100" value="' + val + '" style="--v:' + val + '%" data-a="' + kind + '" data-mid="' + m.id + '"' + (id ? ' data-id="' + esc(id) + '"' : '') +
    '><output>' + val + (kind === 'bri' ? '%' : '') + '</output></div>';
}
function lightHtml(m, c) {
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

function mascotState() {
  const s = S.state || {};
  if (Date.now() < S.happyUntil) return 'happy';
  const v = s.voice && s.voice.state;
  if (v === 'listening' || v === 'thinking' || v === 'speaking') return v;
  const h = new Date().getHours();
  if (h >= 23 || h < 6) return 'sleep';
  return 'idle';
}
const MOCHI_LINES = {
  idle: ['Jestem tu!', 'Mochi czuwa', 'Wszystko gra', 'Dotknij mnie!'], happy: ['Hej!', 'Hihi!', 'Miło cię widzieć', 'Mochi!'],
  listening: ['Słucham…'], thinking: ['Hmm…'], speaking: [''], sleep: ['Zzz…'],
};
let mochiLine = '';
function mascotHtml(m, c) {
  const st = mascotState();
  const file = ['png', 'gif', 'webp', 'svg'].map((x) => st + '.' + x).find((f) => S.mascotFiles.includes(f)) ||
    ['png', 'gif', 'webp', 'svg'].map((x) => 'idle.' + x).find((f) => S.mascotFiles.includes(f));
  const cap = m.config.caption !== false && c.ph > 110;
  const v = (S.state && S.state.voice) || {};
  const line = st === 'speaking' ? (v.said || '') : (mochiLine || MOCHI_LINES[st][0]);
  const svg = theme().preset === 'pixel' || theme().preset === 'terminal' ? MOCHI_PIXEL : MOCHI_SVG;
  const art = file ? '<img class="mochi-img" src="/mascot/' + encodeURIComponent(file) + '" alt="Mochi">' : svg.replace('data-s=""', 'data-s="' + st + '"');
  return '<div class="mochi-wrap" data-a="mochi">' + art + (cap ? '<div class="mochi-say">' + esc(line) + '</div>' : '') + '</div>';
}
/* Mrugniecie co 20 s zamiast ciaglej animacji; spiaca, zajeta i zaslonieta Mochi nie mruga. */
function mochiBlink() {
  if (document.hidden || document.body.classList.contains('screen-off')) return;
  document.querySelectorAll('.mochi[data-s=idle]').forEach((el) => { el.classList.add('blinks'); setTimeout(() => el.classList.remove('blinks'), 320); });
}
setInterval(mochiBlink, 20000);

/* Zastepcza Mochi (wlasny rysunek). Prawdziwa grafike wgraj do /var/lib/domhub/mascot:
   idle.png, happy.png, listening.png, thinking.png, speaking.png, sleep.png (albo .gif/.webp/.svg). */
const MOCHI_SVG = '<svg class="mochi" data-s="" viewBox="0 0 200 190" aria-label="Mochi">' +
  '<defs><radialGradient id="mg" cx="40%" cy="35%" r="75%"><stop offset="0" stop-color="#ffffff"/><stop offset=".7" stop-color="#ffe9f1"/>' +
  '<stop offset="1" stop-color="#ffc9dc"/></radialGradient></defs>' +
  '<ellipse cx="100" cy="172" rx="58" ry="9" fill="#000" opacity=".28"/>' +
  '<g class="body"><path d="M100 40c46 0 74 34 74 74 0 34-26 52-74 52s-74-18-74-52c0-40 28-74 74-74z" fill="url(#mg)"/>' +
  '<path d="M82 42c6-14 16-20 24-18-4 6-6 12-5 17" fill="#7fd6a4"/><path d="M104 41c8-12 20-15 28-11-8 3-14 8-17 13" fill="#5cc48b"/>' +
  '<ellipse class="blush" cx="62" cy="122" rx="12" ry="7" fill="#ff8fb3"/><ellipse class="blush" cx="138" cy="122" rx="12" ry="7" fill="#ff8fb3"/>' +
  '<g class="eye"><ellipse cx="74" cy="104" rx="9" ry="12" fill="#2a2233"/><circle class="pupil" cx="77" cy="99" r="3.4" fill="#fff"/></g>' +
  '<g class="eye"><ellipse cx="126" cy="104" rx="9" ry="12" fill="#2a2233"/><circle class="pupil" cx="129" cy="99" r="3.4" fill="#fff"/></g>' +
  '<path class="mouth" d="M90 124q10 9 20 0" stroke="#2a2233" stroke-width="4" fill="none" stroke-linecap="round"/>' +
  '<ellipse class="mouth-o" cx="100" cy="127" rx="8" ry="7" fill="#6b2740"/></g>' +
  '<g class="zz" fill="#9fb0c8" font-weight="700" font-family="sans-serif"><text x="150" y="52" font-size="20">z</text><text x="166" y="34" font-size="14">z</text></g>' +
  '<g class="dots" fill="#ffb547"><circle cx="150" cy="44" r="5"/><circle cx="166" cy="36" r="5"/><circle cx="182" cy="28" r="5"/></g>' +
  '<g class="waves" stroke="#ffb547" stroke-width="4" fill="none" stroke-linecap="round"><path d="M18 90q-8 22 0 44"/><path d="M182 90q8 22 0 44"/></g></svg>';

/* Mochi w pixel arcie (motywy Pixel i Terminal): siatka 16x14, kazdy znak = piksel. */
const MOCHI_PIX = [
  '......gG........', '.....gGG.gg.....', '......GGgGg.....', '....wwwwwwww....', '..wwwwwwwwwwww..', '.wwwwwwwwwwwwwww',
  'wwwwkwwwwwwkwwww', 'wwwwkwwwwwwkwwww', 'wwppwwwwwwwwppww', 'wwwwwwkwwkwwwwww', 'wwwwwwwkkwwwwwww', '.wwwwwwwwwwwwww.',
  '..wwwwwwwwwwww..', '....ssssssss....'];
const MOCHI_PIXEL = (() => {
  const col = {g: '#5cc48b', G: '#3fa36c', w: '#fff1f5', k: '#2a2233', p: '#ff8fb3', s: '#0000004d'};
  let r = '';
  MOCHI_PIX.forEach((row, y) => [...row].forEach((ch, x) => {
    if (col[ch]) r += '<rect x="' + x + '" y="' + y + '" width="1.08" height="1.08" fill="' + col[ch] + '"' +
      (ch === 'k' && y < 9 ? ' class="eye-px"' : '') + (ch === 'k' && y >= 9 ? ' class="mouth"' : '') + '/>';
  }));
  return '<svg class="mochi px" data-s="" viewBox="-1 -2 18 17" aria-label="Mochi"><g class="body">' + r +
    '</g><g class="zz" fill="#9fb0c8"><rect x="15" y="0" width="1" height="1"/><rect x="16" y="-1" width="1" height="1"/></g></svg>';
})();

function alerts() {
  const s = S.state;
  if (!s) return [['bad-t', 'Brak połączenia', 'z usługą DomHub']];
  const out = [];
  if (!S.connected) out.push(['bad-t', 'Brak połączenia', 'z usługą']);
  if (s.demo) out.push(['warn-t', 'Tryb demo', 'hubctl import-devices']);
  for (const e of ents()) if (!e.online) out.push(['bad-t', e.name, 'nie odpowiada']);
  const e = s.energy;
  if (e && e.sheet_set === false) out.push(['warn-t', 'Arkusz Google', 'nieustawiony: hubctl sheet-setup']);
  if (e && e.sheet_set && !e.sheet_ok) out.push(['bad-t', 'Arkusz Google', 'błąd wysyłki']);
  if (e && e.disk_low) out.push(['bad-t', 'Dysk', 'mało miejsca']);
  const u = s.update || {};
  if (u.runner === 'running' || u.runner === 'queued') out.push(['warn-t', 'Aktualizacja', 'trwa…']);
  else if (u.runner === 'error') out.push(['bad-t', 'Aktualizacja', 'nieudana: ⚙ → Aktualizacje']);
  else if (u.available) out.push(['warn-t', 'Aktualizacja', 'dostępna: ' + u.latest]);
  for (const t of s.timers || []) out.push(['warn-t', t.label, 'zostało ' + mmss(t.remaining - (t.paused ? 0 : (Date.now() - S.stateAt) / 1000))]);
  const h = new Date().getHours(), lit = byKind('bulb').filter((x) => x.on);
  if ((h >= 1 && h < 6) && lit.length) out.push(['warn-t', 'Światło w nocy', lit.map((x) => x.name).join(', ')]);
  return out;
}

/* --- wykres ---------------------------------------------------------------- */
function rangeSpec(r) {
  const now = Math.floor(Date.now() / 1000);
  const sec = {'1h': 3600, '6h': 21600, '24h': 86400, '7d': 604800, '30d': 2592000}[r] || 86400;
  return {from: now - sec, to: now + 1, kind: sec > 86400 ? 'h' : 'm', sec};
}
async function loadChart(m) {
  const r = S.chartRange[m.id] || m.config.range || '24h';
  const src = m.config.source || 'total', sp = rangeSpec(r);
  const key = src + '|' + r;
  const cur = S.chart[m.id];
  if (cur && cur.key === key && (Date.now() - cur.at < 60000 || cur.loading)) return;
  S.chart[m.id] = {key, at: Date.now(), pts: cur && cur.key === key ? cur.pts : null, loading: true};
  let pts = [];
  if (src === 'total') {
    const res = await api('/api/energy/total?kind=' + sp.kind + '&from=' + sp.from + '&to=' + sp.to);
    if (res.ok) pts = res.rows.map((x) => [x[0], x[1]]);
  } else if (sp.sec <= 21600) {
    const res = await api('/api/energy/samples?id=' + encodeURIComponent(src) + '&from=' + sp.from + '&to=' + sp.to);
    if (res.ok) pts = res.rows.filter((x) => x[1]).map((x) => [x[0], x[2]]);
  } else {
    const res = await api('/api/energy/buckets?id=' + encodeURIComponent(src) + '&kind=' + sp.kind + '&from=' + sp.from + '&to=' + sp.to);
    if (res.ok) { const ci = (res.columns || []).indexOf('avg_w'); pts = res.rows.map((x) => [x[0], x[ci >= 0 ? ci : 2]]); }
  }
  S.chart[m.id] = {key, at: Date.now(), pts, from: sp.from, to: sp.to - 1};
  const el = document.querySelector('canvas[data-chart="' + m.id + '"]');
  if (el) drawChart(el.closest('.mod'), m);
}
function drawChart(modEl, m) {
  const cv = modEl && modEl.querySelector('canvas');
  if (!cv) return;
  const d = S.chart[m.id];
  loadChart(m);  // sam sprawdza, czy dane sa swieze (60 s)
  const dpr = window.devicePixelRatio || 1, W = cv.clientWidth, H = cv.clientHeight;
  if (!W || !H) return;
  cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext('2d');
  g.scale(dpr, dpr);
  g.font = '12px Inter, "Noto Sans", sans-serif';
  const cDim = cssVar('--dim') || '#5d6a7e', cLine = cssVar('--line') || '#263041', cAcc = (modElAcc(modEl) || cssVar('--teal') || '#34d3a6');
  if (!d || !d.pts) { g.fillStyle = cDim; g.fillText('Wczytywanie…', 8, 20); return; }
  if (!d.pts.length) { g.fillStyle = cDim; g.textAlign = 'center'; g.fillText('Brak danych w tym zakresie', W / 2, H / 2); return; }
  const maxV = Math.max(...d.pts.map((p) => p[1] || 0), 1);
  const step = niceStep(maxV / 4), top = Math.ceil(maxV / step) * step;
  const L = Math.ceil(g.measureText(fmt(top, step < 1 ? 1 : 0) + ' W').width) + 12, R = 8, T = 8, B = 22, pw = W - L - R, ph = H - T - B;
  const x = (t) => L + (t - d.from) / (d.to - d.from) * pw, y = (v) => T + ph - (v / top) * ph;
  g.strokeStyle = cLine; g.fillStyle = cDim; g.lineWidth = 1; g.textAlign = 'right'; g.textBaseline = 'middle';
  for (let v = 0; v <= top + 1e-9; v += step) {
    g.beginPath(); g.moveTo(L, Math.round(y(v)) + .5); g.lineTo(W - R, Math.round(y(v)) + .5); g.stroke();
    g.fillText(fmt(v, step < 1 ? 1 : 0) + ' W', L - 6, y(v));
  }
  g.textAlign = 'center'; g.textBaseline = 'alphabetic';
  const span = d.to - d.from, ticks = 6;
  for (let i = 0; i <= ticks; i++) {
    const t = d.from + span * i / ticks, dt = new Date(t * 1000);
    const lab = span > 172800 ? dt.toLocaleDateString('pl-PL', {day: 'numeric', month: 'numeric'}) : pad(dt.getHours()) + ':' + pad(dt.getMinutes());
    g.fillText(lab, Math.min(W - R - 14, Math.max(L + 14, x(t))), H - 5);
  }
  const grad = g.createLinearGradient(0, T, 0, T + ph);
  grad.addColorStop(0, hexA(cAcc, 0.33)); grad.addColorStop(1, hexA(cAcc, 0));
  const gapLim = span / Math.max(d.pts.length, 1) * 6 + 600;
  let seg = [];
  const flush = () => {
    if (!seg.length) return;
    g.beginPath(); g.moveTo(x(seg[0][0]), y(0));
    for (const p of seg) g.lineTo(x(p[0]), y(p[1] || 0));
    g.lineTo(x(seg[seg.length - 1][0]), y(0)); g.closePath(); g.fillStyle = grad; g.fill();
    g.beginPath();
    seg.forEach((p, i) => (i ? g.lineTo(x(p[0]), y(p[1] || 0)) : g.moveTo(x(p[0]), y(p[1] || 0))));
    g.strokeStyle = cAcc; g.lineWidth = 2; g.stroke();
    seg = [];
  };
  let prev = null;
  for (const p of d.pts) { if (prev && p[0] - prev > gapLim) flush(); seg.push(p); prev = p[0]; }
  flush();
}
function modElAcc(el) { return el ? getComputedStyle(el).getPropertyValue('--teal').trim() : ''; }
function hexA(c, a) {
  const m = /^#([0-9a-f]{6})$/i.exec(c.trim());
  if (!m) return c;
  const n = parseInt(m[1], 16);
  return 'rgba(' + (n >> 16) + ',' + ((n >> 8) & 255) + ',' + (n & 255) + ',' + a + ')';
}
function niceStep(v) {
  const p = Math.pow(10, Math.floor(Math.log10(Math.max(v, 1e-6)))), n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
}

/* --- uklad i renderowanie -------------------------------------------------- */
function layout() { return S.edit ? S.draft : S.panel; }
function curPage() { const l = layout(); return l && l.pages[Math.min(S.page, l.pages.length - 1)]; }
function cellPx() {
  const g = $('grid').getBoundingClientRect(), gap = 10;
  return {cw: (g.width - gap * (COLS - 1)) / COLS, rh: (g.height - gap * (ROWS - 1)) / ROWS, gap, g};
}
function modCtx(m) {
  const {cw, rh, gap} = cellPx(), z = modZoom(m);
  return {pw: (m.w * cw + (m.w - 1) * gap) / z - 32, ph: (m.h * rh + (m.h - 1) * gap) / z - 28};
}
function renderTabs() {
  const l = layout();
  if (!l) return;
  $('pages').innerHTML = l.pages.map((p, i) => '<button data-page="' + i + '"' + (i === S.page ? ' class="on"' : '') + '>' + esc(p.title) + '</button>').join('');
  const on = $('pages').querySelector('.on');           // duzo stron: aktywna zakladka zawsze widoczna
  if (on) { const box = $('pages'); if (on.offsetLeft < box.scrollLeft || on.offsetLeft + on.offsetWidth > box.scrollLeft + box.clientWidth) box.scrollLeft = on.offsetLeft - 40; }
}
function renderPage(anim) {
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
function renderBodies(force) {
  if (S.mobile && typeof renderMobile === 'function') { renderMobile(); return; }   // telefon: widok prosty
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
function tick() {
  const d = new Date(), hm = pad(d.getHours()) + ':' + pad(d.getMinutes());
  $('barclock').textContent = hm;
  if (S.asleep && typeof svApplyClock === 'function') svApplyClock(); else $('sv-clock').textContent = hm;
  $('sv-date').textContent = dateText();
  document.querySelectorAll('.js-clock').forEach((el) => { el.innerHTML = clockHtml(el.dataset.sec === '1'); });
  document.querySelectorAll('.js-date').forEach((el) => { el.textContent = dateText(); });
  const el0 = (Date.now() - S.stateAt) / 1000;
  document.querySelectorAll('.js-tm').forEach((el) => { el.textContent = mmss(Number(el.dataset.rem) - (el.dataset.p === '1' ? 0 : el0)); });
}
function fastTick() {
  document.querySelectorAll('.js-sw').forEach((el) => {
    const s = S.sw[el.dataset.mid];
    if (s && s.run) el.innerHTML = swText(s);
  });
}

/* --- akcje ----------------------------------------------------------------- */
function findMod(mid) { for (const p of layout().pages) { const m = p.modules.find((x) => x.id === mid); if (m) return m; } return null; }
async function startTimer(minutes, m) {
  const body = {seconds: Math.round(minutes * 60), label: (m && m.config.label) || (minutes >= 1 ? minutes + ' min' : 'Minutnik')};
  const off = m && m.config.off ? resolve(m.config.off) : null;
  if (off) body.action = {type: 'device', id: off.id, on: false};
  const res = await api('/api/timers', body);
  if (!res.ok) toast('Nie udało się uruchomić minutnika', 'err');
}
async function runButton(m) {
  const c = m.config;
  switch (c.action) {
    case 'lights_toggle': {
      const tg = c.target || 'bulbs';
      return tg === 'bulbs' ? setLights('bulbs', {on: !byKind('bulb').some((e) => e.on)}) : toggle(tg);
    }
    case 'lights_off': return setLights('bulbs', {on: false});
    case 'lights_on': return setLights('bulbs', {on: true});
    case 'toggle': return c.target === 'bulbs' ? setLights('bulbs', {on: !byKind('bulb').some((e) => e.on)}) : toggle(c.target);
    case 'preset': { const p = presetById(c.preset); return p && setLights(c.target || 'bulbs', p.v); }
    case 'page': return goPage(Number(c.page || 1) - 1);
    case 'timer': return startTimer(Number(c.minutes) || 10, m);
    case 'say': return api('/api/say', {text: c.text || ''});
    case 'command': { const r = await api('/api/command', {text: c.text || '', speak: true}); return r.reply && toast(r.reply); }
  }
}
function sliderTarget(el) {
  const m = findMod(el.dataset.mid);
  if (el.dataset.id) return el.dataset.id;
  if (m && m.type === 'color') return m.config.target || 'bulbs';
  return m && m.config.id;
}
async function onSlider(el) {
  const target = sliderTarget(el), v = Number(el.value);
  const body = el.dataset.a === 'bri' ? {brightness: v} : {temp: v};
  if (target === 'bulbs' || String(target).startsWith('room:')) await setLights(target, body);
  else { const e = resolve(target); if (e) await setDevice(e.id, body); }
  S.holdUntil = Date.now() + 1200;
}

const grid = $('grid');
async function onAction(ev) {
  if (S.edit) return;
  if (S.longPress) { S.longPress = false; ev.preventDefault(); return; }
  const t = ev.target.closest('[data-a]');
  if (!t || t.tagName === 'INPUT') return;
  const a = t.dataset.a;
  if (a === 'toggle') return toggle(t.dataset.id);
  if (a === 'add-dev') return navRoot(openTuya);
  if (a === 'est-open') return navRoot(openEstimates);
  if (a === 'est-run') return estRun(t.dataset.id, t.dataset.op);
  if (a === 'preset') {
    if (t.dataset.p === '__def') { const e = resolve(t.dataset.t); if (e && e.default) { t.classList.add('on'); await setDevice(e.id, defaultLight(e)); } return; }
    const p = presetById(t.dataset.p); if (p) { t.classList.add('on'); await setLights(t.dataset.t, p.v); } return;
  }
  if (a === 'dev-open') return navRoot(openDevice, t.dataset.id);
  if (a === 'color') {
    const target = t.dataset.id || (findMod(t.dataset.mid) || {config: {}}).config.target || 'bulbs';
    if (target === 'bulbs') return setLights('bulbs', {color: t.dataset.c, on: true});
    const e = resolve(target); return e && setDevice(e.id, {color: t.dataset.c, on: true});
  }
  if (a === 'button') { const m = findMod(t.dataset.mid); return m && runButton(m); }
  if (a === 'timer') return startTimer(Number(t.dataset.min), findMod(t.dataset.mid));
  if (a === 'timer-custom') {
    const m = findMod(t.dataset.mid);
    return openForm('Własny minutnik', [F.num('min', 'Minuty', 1, 1440), F.text('label', 'Nazwa')], {min: 20, label: ''}, (v) => {
      startTimer(Number(v.min) || 1, {config: Object.assign({}, m ? m.config : {}, v.label ? {label: v.label} : {})});
    });
  }
  if (a === 'tm') { await api('/api/timers/' + t.dataset.t + '/' + t.dataset.op, {}); return; }
  if (a === 'sw') {
    const s = S.sw[t.dataset.mid] || (S.sw[t.dataset.mid] = {acc: 0, start: 0, run: false, laps: []});
    if (t.dataset.op === 'toggle') { if (s.run) { s.acc += Date.now() - s.start; s.run = false; } else { s.start = Date.now(); s.run = true; } }
    else if (t.dataset.op === 'lap') s.laps.push(swNow(s));
    else Object.assign(s, {acc: 0, start: 0, run: false, laps: []});
    return renderBodies(true);
  }
  if (a === 'range') { S.chartRange[t.dataset.mid] = t.dataset.r; return renderBodies(true); }
  if (a === 'news') return openReader(t.dataset.url);
  if (a === 'mic') { const r = await api('/api/voice/listen', {}); if (!r.ok && r.error) toast(r.error, 'err'); return; }
  if (a === 'mochi') {
    S.happyUntil = Date.now() + 2200;
    const lines = MOCHI_LINES.happy; mochiLine = lines[Math.floor(Math.random() * lines.length)];
    renderBodies(true);
    setTimeout(() => { mochiLine = ''; renderBodies(); }, 2400);
    return;
  }
  if (typeof onAction2 === 'function') return onAction2(a, t, ev);   // panel2.js
}
function onInput(ev) {
  const el = ev.target;
  if (el.type !== 'range') return;
  const mod = el.closest('.mod');
  S.hold = mod ? mod.dataset.mid : 'popup'; S.holdUntil = Date.now() + 10000;
  el.style.setProperty('--v', el.value + '%');
  const out = el.nextElementSibling;
  if (out) out.textContent = el.value + (el.dataset.a === 'bri' ? '%' : '');
}
async function onChange(ev) {
  const el = ev.target;
  if (el.type === 'range') return onSlider(el);
  if (el.dataset.a === 'protect') {
    const res = await api('/api/devices/prefs', {[el.dataset.id]: {protect: el.value}}, 'PUT');
    toast(res.ok ? 'Zapisano ochronę' : 'Błąd zapisu', res.ok ? '' : 'err');
    refresh();
  }
}
grid.addEventListener('click', onAction);
grid.addEventListener('input', onInput);
grid.addEventListener('change', onChange);
$('modal-body').addEventListener('click', onAction);
$('modal-body').addEventListener('input', onInput);
$('modal-body').addEventListener('change', onChange);

/* --- przytrzymanie kafla: szybkie ustawienia urzadzenia --------------------- */
let lpTimer = null, lpPos = null;
grid.addEventListener('pointerdown', (ev) => {
  if (S.edit) return;
  const tile = ev.target.closest('.dev-tile, .dev-head');
  if (!tile) return;
  const idEl = tile.dataset.id ? tile : tile.querySelector('[data-id]');
  if (!idEl) return;
  lpPos = [ev.clientX, ev.clientY];
  clearTimeout(lpTimer);
  lpTimer = setTimeout(() => { S.longPress = true; navRoot(openDevice, idEl.dataset.id); }, 550);
});
grid.addEventListener('pointermove', (ev) => {
  if (lpTimer && lpPos && Math.hypot(ev.clientX - lpPos[0], ev.clientY - lpPos[1]) > 12) { clearTimeout(lpTimer); lpTimer = null; }
});
['pointerup', 'pointercancel'].forEach((n) => document.addEventListener(n, () => {
  clearTimeout(lpTimer); lpTimer = null;
  if (S.longPress) setTimeout(() => { S.longPress = false; }, 60);  // klik po przytrzymaniu nie przelacza
}));
grid.addEventListener('contextmenu', (ev) => ev.preventDefault());

function deviceLiveHtml(e) {
  let h = '';
  if (e.kind === 'bulb') {
    h += lightHtml({id: 'popup', config: {id: e.id, temp: true, presets: true, colors: true, list: PRESETS.map((p) => p.id)}}, {pw: 760, ph: 330});
  } else {
    const d = (S.summary && S.summary.devices || []).find((x) => x.id === (e.uid || 'tuya:' + e.device));
    h += '<div class="dev-head"><div class="dev-ico plug' + (e.on ? ' on' : '') + '">' + I.plug + '</div><div class="dev-text"><div class="dev-name">' +
      esc(e.name) + '</div><div class="dev-st">' + lockMark(e) + esc(e.online ? (e.on ? 'włączone' : 'wyłączone') : offText(e)) +
      '</div></div><button class="switch teal' + (e.on ? ' on' : '') + '" data-a="toggle" data-id="' + esc(e.id) + '" aria-label="Przełącz"></button></div>';
    h += '<div class="vals" style="--vc:3;margin-top:14px"><div><div class="n">' + fmt(e.power_w, e.power_w < 10 ? 1 : 0) + '<span class="u">W</span></div><div class="l">moc teraz</div></div>' +
      '<div><div class="n">' + fmt(d && d.today_kwh, 2) + '<span class="u">kWh</span></div><div class="l">dziś</div></div>' +
      '<div><div class="n">' + fmt(d && d.baseline_w, 1) + '<span class="u">W</span></div><div class="l">stałe zużycie</div></div></div>';
  }
  return h;
}
function deviceHtml(id) {
  const e = resolve(id);
  if (!e) return '<div class="empty">Urządzenie zniknęło</div>';
  return '<div id="dev-live">' + deviceLiveHtml(e) + '</div>' + (typeof deviceProfileHtml === 'function' ? deviceProfileHtml(e) : '');
}
function openDevice(id) {
  const e = resolve(id);
  if (!e) return;
  S.popup = e.id;
  showModal(e.name + (e.room ? ' · ' + e.room : ''), deviceHtml(e.id), typeof deviceProfileFoot === 'function' ? deviceProfileFoot(e) : '');
  if (typeof deviceProfileBind === 'function') deviceProfileBind(e);
}

/* --- strony i przesuwanie palcem ------------------------------------------- */
function goPage(i) {
  const l = layout();
  if (!l) return;
  i = Math.max(0, Math.min(l.pages.length - 1, i));
  if (i === S.page) return;
  const dir = i > S.page ? 'slide-l' : 'slide-r';
  S.page = i;
  try { localStorage.setItem('domhub.page', String(i)); } catch (e) { /* brak pamieci przegladarki */ }
  renderPage(dir);
}
$('pages').addEventListener('click', (ev) => { const b = ev.target.closest('[data-page]'); if (b) goPage(Number(b.dataset.page)); });
let swipe = null;
$('stage').addEventListener('pointerdown', (ev) => {
  if (S.edit || ev.target.closest('input,button,.switch,[data-a]')) { swipe = null; return; }
  swipe = {x: ev.clientX, y: ev.clientY, t: Date.now()};
});
$('stage').addEventListener('pointerup', (ev) => {
  if (!swipe) return;
  const dx = ev.clientX - swipe.x, dy = ev.clientY - swipe.y;
  if (Math.abs(dx) > 90 && Math.abs(dy) < 70 && Date.now() - swipe.t < 800) goPage(S.page + (dx < 0 ? 1 : -1));
  swipe = null;
});

/* --- edytor ---------------------------------------------------------------- */
function enterEdit() {
  if (!S.panel) return;
  S.draft = clone(S.panel); S.edit = true;
  document.body.classList.add('editing');
  renderPage();
}
function exitEdit(save) {
  const done = () => { S.edit = false; S.draft = null; document.body.classList.remove('editing'); S.page = Math.min(S.page, S.panel.pages.length - 1); renderPage(); };
  if (!save) return done();
  api('/api/panel', S.draft, 'PUT').then((res) => {
    if (res.ok) { S.panel = res.panel; toast('Zapisano panel'); done(); } else toast('Nie zapisano: ' + (res.error || 'błąd'), 'err');
  });
}
$('btn-edit').addEventListener('click', () => (S.edit ? exitEdit(true) : enterEdit()));
function overlaps(a, b) { return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h; }
function fits(page, r, skipId) {
  if (r.x < 0 || r.y < 0 || r.x + r.w > COLS || r.y + r.h > ROWS) return false;
  return !page.modules.some((m) => m.id !== skipId && overlaps(r, m));
}
function freeSpot(page, w, h) {
  for (let y = 0; y <= ROWS - h; y++) for (let x = 0; x <= COLS - w; x++) if (fits(page, {x, y, w, h})) return {x, y};
  return null;
}
$('editbar').addEventListener('click', (ev) => {
  const b = ev.target.closest('[data-edit]');
  if (!b) return;
  const l = S.draft, page = curPage(), act = b.dataset.edit;
  if (act === 'save') return exitEdit(true);
  if (act === 'cancel') return exitEdit(false);
  if (act === 'add') return openAdd();
  if (act === 'page-add') {
    if (typeof openPageAdd === 'function') return openPageAdd();           // panel3.js: gotowe strony
    return openForm('Nowa strona', [F.text('title', 'Nazwa')], {title: 'Strona ' + (l.pages.length + 1)}, (v) => {
      l.pages.push({id: uid(), title: v.title || 'Strona', modules: []}); S.page = l.pages.length - 1; renderPage();
    });
  }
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
function openAdd() {
  const body = '<div class="types">' + Object.entries(MODULES).map(([k, d]) => '<button data-type="' + k + '"><span class="e">' + d.e +
    '</span><span><b>' + esc(d.n) + '</b><span>' + esc(d.desc) + '</span></span></button>').join('') + '</div>';
  showModal('Dodaj moduł', body, '');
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
const COMMON_FIELDS = [F.head('Wygląd modułu'), {k: 'zoom', l: 'Rozmiar tekstu', t: 'range', min: 60, max: 180, step: 5, unit: '%'},
  F.sel('acc', 'Kolor akcentu', ACCENTS), F.sel('tile', 'Tło kafla', [['', 'Zwykłe'], ['clear', 'Przezroczyste'], ['accent', 'W kolorze akcentu']])];
function openModSettings(m) {
  const d = MODULES[m.type];
  if (!d) return;
  openForm(d.e + ' ' + d.n, d.fields.concat(COMMON_FIELDS), Object.assign({zoom: 100, acc: '', tile: ''}, clone(d.def || {}), m.config),
    (v) => { m.config = v; renderPage(); });
}

let drag = null;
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
const endDrag = () => {
  if (!drag) return;
  if (drag.ok) Object.assign(drag.m, drag.r);
  drag = null;
  $('edithint').textContent = 'Przeciągnij moduł, róg zmienia rozmiar';
  renderPage();
};
grid.addEventListener('pointerup', endDrag);
grid.addEventListener('pointercancel', endDrag);

/* --- okna dialogowe -------------------------------------------------------- */
/* Nawigacja "← Wstecz" miedzy oknami ustawien: S.nav to stos ekranow otwartych przez nav() (ustawienia -> asystent
   -> mikrofon...). Okno pokazane bez nav() (potwierdzenie, formularz, log) jest "chwilowe": Wstecz wraca do ekranu
   pod nim. Ten sam tytul = odswiezenie tego samego ekranu (np. po zapisie), stos sie nie zmienia. */
S.nav = []; S.navShown = null; S.navPending = false;
function nav(fn, ...args) {
  S.nav.push({fn, args, title: null});
  S.navPending = true;
  return fn(...args);
}
function navRoot(fn, ...args) { S.nav = []; return nav(fn, ...args); }
function navBack() {
  if (!S.nav.length) return closeModal();
  if (S.navShown !== 'top') S.navShown = null;        // chwilowe okno -> ekran pod nim
  else S.nav.pop();
  const top = S.nav[S.nav.length - 1];
  if (!top) return closeModal();
  S.popup = null;
  S.navPending = true;
  top.fn(...top.args);
}
function navUpdate(title) {
  const top = S.nav[S.nav.length - 1];
  if (S.navPending && top) { S.navPending = false; top.title = title; S.navShown = 'top'; }
  else if (top && top.title === title) S.navShown = 'top';
  else S.navShown = top ? 'transient' : null;
  $('modal-back').hidden = !(S.nav.length > 1 || (S.nav.length && S.navShown === 'transient'));
}
function showModal(title, body, foot) {
  navUpdate(title);
  $('modal-title').textContent = title;
  $('modal-body').innerHTML = body;
  $('modal-foot').innerHTML = foot || '';
  $('modal-body').onclick = null;
  $('modal').hidden = false;
  $('modal-body').scrollTop = 0;
}
function closeModal() { $('modal').hidden = true; $('modal-body').onclick = null; S.popup = null; S.nav = []; S.navShown = null; S.navPending = false; }
$('modal-back').addEventListener('click', () => navBack());
$('modal').addEventListener('click', (ev) => { if (ev.target.id === 'modal' || ev.target.closest('[data-close]')) closeModal(); });
function confirmBox(text, yes, yesLabel) {
  S.popup = null;
  showModal('Potwierdź', '<p style="font-size:22px;margin:8px 0 4px">' + esc(text) + '</p>',
    '<button class="btn big" data-close>Anuluj</button><button class="btn primary big" id="cf-yes">' + esc(yesLabel || 'Tak') + '</button>');
  $('cf-yes').onclick = () => { closeModal(); yes(); };
}
/* Pola liczb i godzin pod dotyk: duze przyciski -/+ (przytrzymanie = szybciej) i gotowe wartosci. */
function numStep(f) {
  if (f.step) return f.step;
  const span = (f.max ?? 100) - (f.min ?? 0);
  return span > 1000 ? 10 : span > 200 ? 5 : 1;
}
function numStepHtml(f, id, v) {
  const lim = (f.min !== undefined ? ' min="' + f.min + '"' : '') + (f.max !== undefined ? ' max="' + f.max + '"' : '');
  let h = '<div class="step"><button type="button" class="st-b" data-st="-' + numStep(f) + '" data-for="' + id + '" aria-label="Mniej">−</button>' +
    '<input type="number" inputmode="numeric" id="' + id + '" value="' + esc(v ?? '') + '"' + lim + '>' +
    '<button type="button" class="st-b" data-st="' + numStep(f) + '" data-for="' + id + '" aria-label="Więcej">+</button>' + (f.unit ? '<span class="st-u">' + esc(f.unit) + '</span>' : '') + '</div>';
  if (f.presets) h += '<div class="presets">' + f.presets.map(([val, l]) => '<button type="button" class="chip pv' + (Number(v) === val ? ' on' : '') +
    '" data-pv="' + val + '" data-for="' + id + '">' + esc(l) + '</button>').join('') + '</div>';
  return h;
}
function timeStepHtml(id, v) {
  const [hh, mm] = /^\d{1,2}:\d{2}$/.test(v || '') ? v.split(':').map(Number) : [22, 0];
  const p2 = (n) => String(n).padStart(2, '0');
  return '<div class="tstep" data-time="' + id + '"><input type="hidden" id="' + id + '" value="' + p2(hh) + ':' + p2(mm) + '">' +
    '<button type="button" class="st-b" data-th="-1" aria-label="Godzina wcześniej">−</button><b class="hh">' + p2(hh) + '</b><button type="button" class="st-b" data-th="1" aria-label="Godzina później">+</button>' +
    '<span class="colon">:</span>' +
    '<button type="button" class="st-b" data-tm="-5" aria-label="5 minut wcześniej">−</button><b class="mm">' + p2(mm) + '</b><button type="button" class="st-b" data-tm="5" aria-label="5 minut później">+</button></div>';
}
function stepOnce(b) {
  if (b.dataset.for) {
    const el = $(b.dataset.for), d = Number(b.dataset.st);
    const min = el.min === '' ? -1e9 : Number(el.min), max = el.max === '' ? 1e9 : Number(el.max);
    const cur = el.value === '' ? (min > -1e9 ? min : 0) : Number(el.value);
    const next = Math.max(min, Math.min(max, d > 0 ? Math.floor(cur / d) * d + d : Math.ceil(cur / -d) * -d + d));
    el.value = next;
    el.dispatchEvent(new Event('input'));
    return;
  }
  const box = b.closest('.tstep'), inp = box.querySelector('input');
  let [hh, mm] = inp.value.split(':').map(Number);
  if (b.dataset.th) hh = (hh + Number(b.dataset.th) + 24) % 24;
  if (b.dataset.tm) {
    const d = Number(b.dataset.tm);
    let tot = hh * 60 + (d > 0 ? Math.floor(mm / d) * d + d : Math.ceil(mm / -d) * -d + d);
    tot = (tot + 1440) % 1440; hh = Math.floor(tot / 60); mm = tot % 60;
  }
  const p2 = (n) => String(n).padStart(2, '0');
  inp.value = p2(hh) + ':' + p2(mm);
  box.querySelector('.hh').textContent = p2(hh); box.querySelector('.mm').textContent = p2(mm);
}
function bindSteppers(root) {
  root.querySelectorAll('.st-b').forEach((b) => {
    let t1 = null, t2 = null;
    const stop = () => { clearTimeout(t1); clearInterval(t2); t1 = t2 = null; };
    b.addEventListener('pointerdown', (ev) => {
      ev.preventDefault(); stepOnce(b);
      t1 = setTimeout(() => { t2 = setInterval(() => stepOnce(b), 90); }, 450);
    });
    ['pointerup', 'pointerleave', 'pointercancel'].forEach((n) => b.addEventListener(n, stop));
    b.addEventListener('click', (ev) => ev.preventDefault());
  });
  root.querySelectorAll('.pv').forEach((b) => b.addEventListener('click', () => {
    $(b.dataset.for).value = b.dataset.pv;
    b.parentElement.querySelectorAll('.pv').forEach((x) => x.classList.toggle('on', x === b));
  }));
  root.querySelectorAll('.step input').forEach((el) => el.addEventListener('input', () => {
    const pv = el.closest('.step').nextElementSibling;
    if (pv && pv.classList.contains('presets')) pv.querySelectorAll('.pv').forEach((x) => x.classList.toggle('on', x.dataset.pv === el.value));
  }));
}
function openForm(title, fields, values, onOk, extraFoot) {
  let h = '<div class="form">';
  for (const f of fields) {
    if (f.t === 'head') { h += '<h4>' + esc(f.l) + '</h4>'; continue; }
    const v = values[f.k], id = 'f_' + f.k;
    h += '<label for="' + id + '">' + esc(f.l) + '</label>';
    if (f.t === 'text') h += '<input type="text" data-osk id="' + id + '" value="' + esc(v ?? '') + '">';
    else if (f.t === 'area') h += '<textarea data-osk id="' + id + '">' + esc(v ?? '') + '</textarea>';
    else if (f.t === 'num') h += numStepHtml(f, id, v);
    else if (f.t === 'time') h += timeStepHtml(id, v);
    else if (f.t === 'range') h += '<div class="rng"><input type="range" id="' + id + '" min="' + f.min + '" max="' + f.max + '" step="' + (f.step || 1) +
      '" value="' + esc(v ?? f.min) + '" oninput="this.nextElementSibling.textContent=this.value+\'' + (f.unit || '') + '\'"><output>' + esc(v ?? f.min) + (f.unit || '') + '</output></div>';
    else if (f.t === 'color') h += '<input type="color" id="' + id + '" value="' + esc(v || '#ffb547') + '">';
    else if (f.t === 'check') h += '<input type="checkbox" id="' + id + '"' + (v !== false && v !== undefined && v !== '' ? ' checked' : '') + '>';
    else if (f.t === 'sel') {
      const opts = typeof f.opts === 'function' ? f.opts() : f.opts;
      if (v && !opts.some((o) => o[0] === v)) opts.push([v, v + ' (niedostępne)']);
      h += '<select id="' + id + '">' + opts.map(([k, l]) => '<option value="' + esc(k) + '"' + (k === v ? ' selected' : '') + '>' + esc(l) + '</option>').join('') + '</select>';
    } else if (f.t === 'multi') {
      const opts = typeof f.opts === 'function' ? f.opts() : f.opts, cur = Array.isArray(v) ? v : [];
      h += '<div class="checks" id="' + id + '">' + opts.map(([k, l]) => '<label><input type="checkbox" value="' + esc(k) + '"' + (cur.includes(k) ? ' checked' : '') + '>' + esc(l) + '</label>').join('') + '</div>';
    }
    if (f.help) h += '<div class="help">' + esc(f.help) + '</div>';
  }
  h += '</div>' + (fields.some((f) => f.t === 'text' || f.t === 'area') ? oskHtml() : '');
  showModal(title, h, (extraFoot || '') + '<button class="btn" data-close>Anuluj</button><button class="btn primary" id="form-ok">Zastosuj</button>');
  bindSteppers($('modal-body'));
  oskBind($('modal-body'), true);             // sam Chromebook: klawiatura ekranowa po dotknieciu pola
  $('form-ok').onclick = () => {
    const out = Object.assign({}, values);
    for (const f of fields) {
      if (f.t === 'head') continue;
      const el = $('f_' + f.k);
      if (f.t === 'check') out[f.k] = el.checked;
      else if (f.t === 'num' || f.t === 'range') out[f.k] = el.value === '' ? '' : Math.max(f.min ?? -1e9, Math.min(f.max ?? 1e9, Number(el.value)));
      else if (f.t === 'multi') {
        // zachowaj kolejnosc zaznaczonych zgodnie z poprzednia lista, nowe na koncu
        const sel = [...el.querySelectorAll('input:checked')].map((i) => i.value), prev = Array.isArray(values[f.k]) ? values[f.k] : [];
        out[f.k] = prev.filter((k) => sel.includes(k)).concat(sel.filter((k) => !prev.includes(k)));
      } else out[f.k] = el.value;
    }
    if (S.nav.length > 1 && S.navShown === 'top') { onOk(out); return navBack(); }   // ekran ustawien -> z powrotem do listy
    closeModal();
    onOk(out);
  };
}

/* --- ustawienia ------------------------------------------------------------ */
const ENGINE_NAMES = {transcribe: 'przepisanie + asystent', audio: 'jedno zapytanie', live: 'rozmowa na żywo', local: 'tylko lokalnie'};
function openSettingsMenu() {
  const st = S.state || {}, u = st.update || {}, eng = (st.voice || {}).engine || {};
  const item = (m, e, t, d) => '<button data-m="' + m + '"><span class="e">' + e + '</span><b>' + esc(t) + '</b><span>' + esc(d) + '</span></button>';
  const grp = (t, items) => '<h4 class="sub menu-h">' + esc(t) + '</h4><div class="menu">' + items.join('') + '</div>';
  const engLine = (ENGINE_NAMES[eng.engine] || 'przepisanie + asystent') + (eng.engine && eng.now_phone && eng.now_phone !== eng.engine ? ' · teraz: ' + ENGINE_NAMES[eng.now_phone] : '');
  showModal('Ustawienia',
    grp('Urządzenia', [
      item('tuya', '➕', 'Dodaj urządzenia', (st.key_errors || []).length ? '⚠️ ' + st.key_errors.join(', ') + ': zły klucz' : (st.tuya_auto ? 'automatycznie po sparowaniu ✓' : 'nowe z aplikacji Tuya / Smart Life')),
      item('devices', '🔌', 'Nazwy, pokoje i ochrona', 'nazwy dla głosu, co pyta przed przełączeniem, co zablokowane'),
      item('modes', '💡', 'Tryby i domyślne światła', 'tryby dla wszystkich; jedną żarówkę ustawisz też ⚙ na jej module'),
      item('scan', '🔎', 'Szukaj w domu', 'Shelly, WLED, Tasmota, WiZ i Bluetooth: czujniki, głośnik, telefon'),
      item('sensors', '🌡️', 'Czujniki', (st.sensors || []).length ? (st.sensors || []).length + ' — temperatura, okna, ruch' : 'temperatura, okna, ruch, przyciski'),
      item('est', '≈', 'Szacowanie zużycia', 'żarówki i urządzenia bez czujnika (pralka, router…)')]) +
    grp('Dom działa sam', [
      item('autos', '⚡', 'Automatyzacje', typeof autoLine === 'function' ? autoLine() : 'gdy… jeśli… zrób…'),
      item('myscenes', '🎭', 'Sceny', 'kilka akcji na jeden przycisk albo hasło: Dobranoc, Film, Wychodzę')]) +
    grp('Mochi — głos i asystent', [
      item('assistant', '🎙️', 'Asystent i mowa', 'jak Mochi rozumie: ' + engLine),
      item('voice', '🎤', 'Słowa budzące i mikrofon', (st.wake_words || []).length ? '„' + st.wake_words.join('”, „') + '”, mikrofon, głośnik' : 'słowo budzące, mikrofon USB'),
      item('sound', '🔊', 'Dźwięk i cisza nocna', 'głośność, dźwięki, godziny ciszy')]) +
    grp('Ekran', [
      item('screen', '🖥️', 'Ekran i wygaszacz', 'jasność, noc, wygaszacz, potem wyłączenie'),
      item('look', '🎨', 'Wygląd', 'motyw, czcionka, kolory, rozmiar'),
      item('rotate', '🔄', 'Obracanie ekranu', typeof rotLine === 'function' ? rotLine() : 'po obróceniu DomHuba'),
      item('news', '📰', 'Wiadomości', 'źródła na wygaszaczu: Poznań, technologie, nauka, własne RSS'),
      item('presence', '🏠', 'Obecność w domu', presenceLine()),
      item('input', '⌨️', 'Klawiatura i touchpad', 'wyłącz, żeby obsługiwać tylko dotykiem')]) +
    grp('System', [
      item('status', '🩺', 'Stan systemu', typeof statusItems === 'function' ? statusSummary(statusItems()).txt + ' — internet, urządzenia, Mochi, arkusz' : 'co działa, a co nie'),
      item('update', '⬆️', 'Aktualizacje', u.available ? 'dostępna nowa wersja' : 'wersja ' + (st.version || '?')),
      item('cmds', '🛠️', 'Komendy', 'stan, logi, diagnostyka, restart — bez SSH'),
      item('remote', '🌐', 'Dostęp zdalny', S.who && !S.who.local ? 'jesteś połączony zdalnie' : 'komputer i telefon w sieci domowej, VPN'),
      item('reset', '↩️', 'Przywróć domyślny układ panelu', 'usuwa Twój układ modułów (ustawienia zostają)')].concat(
      S.who && !S.who.local ? [item('logout', '🚪', 'Wyloguj', 'to urządzenie')] : [])), '');
  $('modal-body').onclick = async (ev) => {
    const b = ev.target.closest('[data-m]');
    if (!b) return;
    const m = b.dataset.m;
    const go = {screen: openScreen, presence: openPresence, cmds: openCommands, news: openNewsSources, modes: openLightModes, look: openLook,
      remote: openRemote, sound: openSound, input: openInputs, assistant: openAssistant, voice: openVoice, devices: openProtect, tuya: openTuya,
      est: openEstimates, update: openUpdates, rotate: openRotation, status: openStatus, scan: openScan, sensors: openSensors, autos: openAutos, myscenes: openScenes}[m];
    if (go) return nav(go);
    if (m === 'logout') { await api('/api/logout', {}); location.href = '/login'; return; }
    if (m === 'reset') return confirmBox('Przywrócić domyślny układ panelu? Twoje moduły i strony zostaną zastąpione domyślnymi (ustawienia, tryby i urządzenia zostają).', async () => {
      const res = await api('/api/panel/reset', {});
      if (res.ok) { S.panel = res.panel; S.page = 0; applyTheme(); if (S.edit) exitEdit(false); else renderPage(); toast('Przywrócono domyślny panel'); }
    }, 'Przywróć');
  };
}
$('btn-settings').addEventListener('click', () => navRoot(openSettingsMenu));
async function openProtect() {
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
async function openUpdates(fresh) {
  const st = fresh || await api('/api/update');
  if (!st.ok && !st.runner) return toast('Nie można wczytać stanu aktualizacji', 'err');
  const L = st.latest, r = st.runner || {};
  const ci = {success: ['ok-t', 'testy na GitHubie przeszły'], failure: ['bad-t', 'testy na GitHubie NIE przeszły'],
    pending: ['warn-t', 'testy na GitHubie jeszcze trwają'], none: ['warn-t', 'brak wyniku testów']}[L && L.ci] || ['', ''];
  const when = (iso) => iso ? new Date(iso).toLocaleString('pl-PL', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'}) : '';
  const runTxt = {running: 'Trwa: ' + (r.msg || ''), queued: 'Zlecono, za chwilę start…', ok: (r.msg || 'Zaktualizowano') + (r.version ? ' (' + r.version + ')' : ''),
    error: 'Błąd: ' + (r.msg || ''), stuck: 'Zlecenie czeka, ale usługa aktualizacji nie działa. Uruchom raz w konsoli: hubctl update'}[r.state] || '';
  let h = '<div class="stat">' +
    '<div><span>Zainstalowana wersja</span><b>' + esc(st.current_text || st.current || 'nieznana') + '</b></div>' +
    (L ? '<div><span>Najnowsza na GitHubie</span><b class="' + (st.available ? 'warn-t' : 'ok-t') + '">' + esc(L.short + ' · ' + when(L.date)) + (st.available ? '' : ' · masz ją') + '</b></div>' +
      '<div><span>Testy</span><b class="' + ci[0] + '">' + ci[1] + '</b></div>' : '') +
    (st.checked_at ? '<div><span>Sprawdzono</span><b>' + new Date(st.checked_at * 1000).toLocaleString('pl-PL') + '</b></div>' : '') +
    (runTxt ? '<div><span>Ostatnia aktualizacja</span><b class="' + (r.state === 'error' || r.state === 'stuck' ? 'bad-t' : r.state === 'ok' ? 'ok-t' : 'warn-t') + '">' + esc(runTxt) + '</b></div>' : '') +
    (st.error ? '<div><span>Problem</span><b class="bad-t">' + esc(st.error) + '</b></div>' : '') + '</div>';
  if (st.available && L) {
    h += '<h4 class="sub">Co nowego (' + (L.ahead || L.commits.length || 1) + ')</h4><ul class="changes">' +
      (L.commits.length ? L.commits : [{short: L.short, title: L.title, date: L.date}]).map((c) => '<li><b>' + esc(c.title) + '</b><span>' + esc(c.short + ' · ' + when(c.date)) + '</span></li>').join('') + '</ul>';
  }
  h += '<div class="form" style="margin-top:16px"><label for="up-auto">Aktualizuj automatycznie</label><input type="checkbox" id="up-auto"' + (st.auto ? ' checked' : '') + '>' +
    '<label>O godzinie</label>' + timeStepHtml('up-time', st.auto_time || '03:30') +
    '<div class="help">Tylko wersje z zielonymi testami na GitHubie; przed instalacją testy jeszcze raz na Chromebooku, a gdy usługa nie wstanie, powrót do poprzedniej wersji.</div></div>';
  const busy = r.state === 'running' || r.state === 'queued';
  showModal('Aktualizacje', h, '<button class="btn" id="up-log">Log</button><button class="btn" id="up-check">Sprawdź teraz</button><span style="flex:1"></span>' +
    '<button class="btn" id="up-save">Zapisz ustawienia</button><button class="btn primary" id="up-go"' + (st.available && !busy ? '' : ' disabled') + '>' + (busy ? 'Aktualizuję…' : 'Aktualizuj teraz') + '</button>');
  bindSteppers($('modal-body'));
  $('up-check').onclick = async () => { $('up-check').textContent = 'Sprawdzam…'; openUpdates(await api('/api/update/check', {})); };
  $('up-save').onclick = async () => {
    const res = await api('/api/update/settings', {auto: $('up-auto').checked, auto_time: $('up-time').value}, 'PUT');
    toast(res.ok ? (res.auto ? 'Automatyczne aktualizacje o ' + res.auto_time : 'Aktualizacje tylko na klik') : 'Błąd: ' + (res.error || ''), res.ok ? '' : 'err');
  };
  $('up-log').onclick = async () => {
    const res = await api('/api/update/log');
    showModal('Log aktualizacji', '<pre class="log">' + esc((res.lines || []).join('\n') || 'Brak wpisów') + '</pre>', '<button class="btn" id="up-back">Wróć</button>');
    $('up-back').onclick = () => openUpdates();
  };
  $('up-go').onclick = () => {
    const go = async () => {
      const res = await api('/api/update/install', {sha: L.sha});
      if (!res.ok) return toast(res.error || 'Nie udało się zlecić aktualizacji', 'err');
      toast('Aktualizacja rozpoczęta. Panel odświeży się sam po instalacji (kilka minut).', 'update', true);
      openUpdates();
    };
    if (L.ci !== 'success') return confirmBox('Testy tej wersji na GitHubie nie przeszły albo jeszcze trwają. Zainstalować mimo to? (Chromebook i tak uruchomi testy przed instalacją.)', go, 'Instaluj');
    go();
  };
}
function openLook() {
  const t = theme();
  const cur = t.preset || 'grafit';
  const html = '<div class="themes">' + THEMES.map(([k, n, c]) => '<button data-theme="' + k + '"' + (k === cur ? ' class="on"' : '') +
    '><div class="pv" style="background:' + c[0] + '"><i style="background:' + c[1] + '"></i><i style="background:' + c[2] + '"></i></div><b>' + esc(n) + '</b></button>').join('') + '</div>';
  openForm('Wygląd', [F.sel('accent', 'Kolor akcentu', ACCENTS), F.sel('font', 'Czcionka', FONTS),
    {k: 'scale', l: 'Rozmiar całego panelu', t: 'range', min: 70, max: 150, step: 5, unit: '%'},
    {k: 'radius', l: 'Zaokrąglenie rogów', t: 'range', min: 0, max: 30, step: 1, unit: ' px',
      help: 'Motyw zmienia się od razu po dotknięciu. Rozmiar tekstu jednego modułu: ✎ u góry → ✎ na module → Wygląd modułu.'}],
  {accent: t.accent || '', font: t.font || '', scale: t.scale || 100, radius: t.radius === undefined || t.radius === '' ? (cur === 'pixel' ? 0 : cur === 'pastel' ? 26 : cur === 'terminal' ? 2 : 18) : t.radius},
  (v) => saveTheme(v));
  $('modal-body').insertAdjacentHTML('afterbegin', html);
  $('modal-body').querySelectorAll('[data-theme]').forEach((b) => b.addEventListener('click', () => {
    const p = b.dataset.theme;
    saveTheme({preset: p, radius: ''});
    $('modal-body').querySelectorAll('[data-theme]').forEach((x) => x.classList.toggle('on', x === b));
  }));
}
async function openSound() {
  const st = await api('/api/settings');
  if (!st.sound) return toast('Nie można wczytać ustawień', 'err');
  openForm('Dźwięk i powiadomienia', [
    {k: 'volume', l: 'Głośność', t: 'range', min: 0, max: 100, step: 5, unit: '%'},
    F.check('voice', 'Asystent odpowiada głosem'), F.check('timer', 'Dźwięk końca minutnika'),
    F.check('notify', 'Dźwięk powiadomień (aktualizacje, alarmy)'),
    F.head('Ciche godziny: bez dźwięków minutnika i powiadomień (rozmowa z asystentem działa)'),
    {k: 'quiet_start', l: 'Cisza od', t: 'time'}, {k: 'quiet_end', l: 'Cisza do', t: 'time'}], st.sound, async (v) => {
    const r = await api('/api/settings', {sound: v}, 'PUT');
    toast(r.ok ? 'Zapisano dźwięk' : 'Błąd: ' + (r.error || ''), r.ok ? '' : 'err');
  }, '<button class="btn" id="snd-test">▶ Test</button><span style="flex:1"></span>');
  $('snd-test').onclick = async () => {
    await api('/api/settings', {sound: {volume: Number($('f_volume').value)}}, 'PUT');
    await api('/api/sound/test', {});
  };
}
async function openInputs() {
  const st = await api('/api/inputs');
  const label = {keyboard: 'Klawiatura', touchpad: 'Touchpad', mouse: 'Mysz', touchscreen: 'Ekran dotykowy'};
  const off = new Set(st.disabled || []);
  const rows = (st.devices || []).map((d) => '<div class="inp-row"><div class="nm"><b>' + esc(label[d.type] || d.type) + '</b><span>' + esc(d.name) + '</span></div>' +
    (d.type === 'touchscreen' ? '<span style="color:var(--dim)">zawsze włączony</span>'
      : '<button class="switch' + (off.has(d.name) ? '' : ' on') + '" data-inp="' + esc(d.name) + '" aria-label="Przełącz"></button>') + '</div>').join('');
  const h = '<div class="form"><label>Tryb</label><select id="inp-mode">' + [['manual', 'Ręcznie: wyłączone urządzenia z listy poniżej'],
    ['auto', 'Automatycznie po obróceniu ekranu (jeśli jest czujnik kąta)'], ['off', 'Nic nie wyłączaj']].map(([k, l]) =>
    '<option value="' + k + '"' + (k === st.mode ? ' selected' : '') + '>' + l + '</option>').join('') + '</select></div>' +
    '<h4 class="sub">Urządzenia (włączone = świeci)</h4><div class="inp-list">' + (rows || '<div class="empty">' + esc(st.error || 'Brak urządzeń wejścia') + '</div>') + '</div>' +
    '<div class="info-box">Czujnik kąta zawiasu: <b>' + (st.lid_angle === null || st.lid_angle === undefined ? 'nie wykryto' : st.lid_angle + '°') + '</b>' +
    (st.mode === 'auto' ? ' · tryb tabletu: <b>' + (st.tablet ? 'tak' : 'nie') + '</b>' : '') +
    '. Ekranu dotykowego nie da się wyłączyć z panelu. Awaryjnie przez SSH: <b>hubctl edit</b>, sekcja [input].</div>';
  showModal('Klawiatura i touchpad', h, '<button class="btn" data-close>Zamknij</button><button class="btn primary" id="inp-save">Zapisz</button>');
  $('modal-body').querySelectorAll('[data-inp]').forEach((b) => b.addEventListener('click', () => b.classList.toggle('on')));
  $('inp-save').onclick = async () => {
    const disabled = [...$('modal-body').querySelectorAll('[data-inp]')].filter((b) => !b.classList.contains('on')).map((b) => b.dataset.inp);
    const r = await api('/api/inputs', {mode: $('inp-mode').value, disabled}, 'PUT');
    toast(r.ok ? 'Zapisano: ' + (disabled.length ? 'wyłączone ' + disabled.length : 'wszystko włączone') : 'Błąd zapisu', r.ok ? '' : 'err');
    if (r.ok) closeModal();
  };
}
const PROVIDERS = [
  ['auto', '✨', 'Automatycznie', 'Claude, gdy jest klucz; inaczej Gemini, gdy jest klucz; inaczej tylko lokalnie.'],
  ['gemini', '🔷', 'Gemini (Google)', 'Darmowy limit dzienny. Rozmowy, porady i te same narzędzia (światła, prąd, minutnik).'],
  ['claude', '🟠', 'Claude (Anthropic)', 'Płatne osobno za użycie (ok. 1–3 zł/mies.). Bardzo dobry polski. Nie przyjmuje nagrań — mowę przepisuje wtedy Gemini.'],
  ['local', '🏠', 'Bez asystenta', 'Tylko polecenia lokalne: światła, minutnik, prąd, koszty. Bez rozmów.'],
];
function engineCard(e, cur, st) {
  const list = (a) => '<ul>' + a.map((x) => '<li>' + esc(x) + '</li>').join('') + '</ul>';
  return '<div class="eng' + (e.id === cur ? ' sel' : '') + '" data-eng="' + e.id + '"><button type="button" class="eng-h" data-eng-pick="' + e.id + '">' +
    '<span class="e">' + e.icon + '</span><span class="eng-t"><b>' + esc(e.name) + (e.badge ? ' <i class="badge">' + esc(e.badge) + '</i>' : '') + '</b>' +
    '<small>' + esc(e.speed) + ' · ' + esc(e.where) + '</small></span><span class="radio" aria-hidden="true"></span></button>' +
    '<details class="eng-d"' + (e.id === cur ? ' open' : '') + '><summary>Jak to działa, zalety i wady</summary><p>' + esc(e.how) + '</p>' +
    '<div class="eng-pc"><div><b class="ok-t">Zalety</b>' + list(e.pros) + '</div><div><b class="warn-t">Wady</b>' + list(e.cons) + '</div></div>' +
    '<p class="eng-meta"><b>Szybkość:</b> ' + esc(e.speed) + '<br><b>Koszt:</b> ' + esc(e.cost) + '<br><b>Gdzie:</b> ' + esc(e.where) + '</p></details></div>';
}
async function openAssistant(msg) {
  const st = await api('/api/settings');
  if (!st.voice) return toast('Nie można wczytać ustawień', 'err');
  const a = st.assistant || {}, v = st.voice, vs = v.status || {}, stt = v.stt || {};
  let eng = v.engine, prov = a.provider, route = a.route || 'local_first';
  const opt = (list, cur) => list.map((x) => '<option value="' + esc(x.id) + '"' + (x.id === cur ? ' selected' : '') + '>' + esc(x.name + ' — ' + x.note) + '</option>').join('') +
    (list.some((x) => x.id === cur) ? '' : '<option value="' + esc(cur) + '" selected>' + esc(cur) + '</option>');
  const warn = [];
  if (!a.gemini_key && eng !== 'local') warn.push('Brak klucza Gemini — dopóki go nie wpiszesz (przez SSH: <b>hubctl gemini-key</b>, klucz z aistudio.google.com), Mochi działa tylko lokalnie.');
  if (vs.now_phone && vs.now_phone !== eng && a.gemini_key) warn.push('Teraz działa: <b>' + esc(ENGINE_NAMES[vs.now_phone]) + '</b>' +
    (vs.live_error ? ' — Gemini Live: ' + esc(vs.live_error) : stt.paused_s ? ' — Gemini chwilowo niedostępne (' + esc(stt.last_error || 'brak internetu albo limit') + '), wraca samo' : '') + '.');
  let h = (msg || '') + (warn.length ? '<div class="err-box">' + warn.join('<br>') + '</div>' : '') +
    '<h4 class="sub">Jak Mochi słucha i rozumie</h4><div class="engs">' + v.engines.map((e) => engineCard(e, eng, st)).join('') + '</div>' +
    '<div class="info-box">Bez internetu, po wyczerpaniu limitu albo przy błędzie Mochi sam przechodzi niżej (na żywo → jedno zapytanie → przepisanie → lokalnie) i wraca, gdy znowu się da. ' +
    'Nagranie bez mowy (sam szum) nie jest nigdzie wysyłane. Urządzenia z ochroną „Pytaj” Mochi przełącza dopiero po Twoim „tak”.</div>';
  h += '<h4 class="sub">Kto odpowiada na pytania</h4><div class="checks route-ch" id="as-routes">' + v.routes.map((r) =>
    '<label class="route-opt"><input type="radio" name="as-route" value="' + r.id + '"' + (route === r.id ? ' checked' : '') + '><span><b>' + esc(r.name) + '</b><small>' + esc(r.note) + '</small></span></label>').join('') +
    '</div><div class="help" id="as-route-h"></div>';
  h += '<h4 class="sub">Asystent (model)</h4><div class="types prov">' + PROVIDERS.map(([k, e, t, d]) => {
    const miss = (k === 'gemini' && !a.gemini_key) || (k === 'claude' && !a.claude_key);
    return '<button data-prov="' + k + '" class="' + (k === prov ? 'sel' : '') + '"><span class="e">' + e + '</span><span><b>' + esc(t) + '</b><span>' + esc(d) +
      (miss ? ' <i class="bad-t">Brak klucza.</i>' : '') + '</span></span></button>';
  }).join('') + '</div>';
  h += '<div class="form" style="margin-top:12px"><label for="as-gm">Model Gemini</label><select id="as-gm">' + opt(v.assistant_models, a.gemini_model) + '</select></div>';
  h += '<details class="adv"><summary>Zaawansowane: modele mowy i głos rozmowy na żywo</summary><div class="form">' +
    '<label for="as-stt">Przepisywanie mowy</label><select id="as-stt">' + opt(v.stt_models, v.stt_model) + '</select>' +
    '<label for="as-lm">Rozmowa na żywo</label><select id="as-lm">' + opt(v.live_models, v.live_model) + '</select>' +
    '<label for="as-lv">Głos na żywo</label><select id="as-lv">' + v.voices.map((x) => '<option' + (x === v.live_voice ? ' selected' : '') + '>' + esc(x) + '</option>').join('') + '</select>' +
    '<span></span><div class="help">Statystyka przepisywania: ' + (stt.gemini || 0) + ' przez Gemini, ' + (stt.vosk || 0) + ' zapasowo Vosk, ' + (stt.silence || 0) + ' bez mowy (nie wysłane)' +
    (stt.last_ms ? '; ostatnio ' + (stt.last_ms / 1000).toFixed(1) + ' s (' + esc(stt.last_model || '') + ')' : '') + (stt.last_error ? '; ostatni problem: ' + esc(stt.last_error) : '') + '.</div></div></details>';
  h += '<details class="adv"><summary>Przykłady poleceń</summary><h4 class="sub">Działa też bez internetu</h4><ul class="examples">' +
    ['zgaś światło w pokoju', 'ustaw ciepłe światło na 40 procent', 'włącz tryb film', 'wyłącz komputer', 'ile prądu zużyłem dzisiaj',
      'ile teraz pobiera lodówka', 'ile w tym miesiącu kosztowała lodówka', 'ustaw minutnik na 10 minut', 'co jest włączone', 'jaka jest pogoda']
      .map((x) => '<li>„' + x + '”</li>').join('') + '</ul>' +
    '<h4 class="sub">Z asystentem dodatkowo</h4><ul class="examples">' +
    ['co mogę zrobić na obiad z ziemniaków i jajek', 'czy lodówka w tym miesiącu zużyła więcej niż w zeszłym', 'które urządzenie najwięcej mnie kosztuje',
      'przygaś światło i nastaw minutnik na makaron', 'co ubrać przy tej pogodzie'].map((x) => '<li>„' + x + '”</li>').join('') + '</ul></details>' +
    '<div class="info-box">Gemini za darmo: Google może wykorzystać treść rozmów do ulepszania modeli — nie podawaj asystentowi haseł ani danych prywatnych. ' +
    'Klucze wpisujesz raz przez SSH: <b>hubctl gemini-key</b> albo <b>hubctl assistant-key</b> (Claude).</div>';
  showModal('Asystent i mowa', h, '<button class="btn" id="as-voice">🎤 Słowa budzące i mikrofon</button><span style="flex:1"></span>' +
    '<button class="btn" data-close>Zamknij</button><button class="btn primary" id="as-save">Zapisz</button>');
  const body = $('modal-body');
  const routeHelp = () => {
    $('as-route-h').textContent = eng === 'audio' || eng === 'live' ? 'Przy silniku „' + ENGINE_NAMES[eng] + '” zawsze odpowiada asystent; lokalnie tylko bez internetu.'
      : eng === 'local' ? 'Przy „Tylko lokalnie” odpowiada zawsze Chromebook.' : '';
    body.querySelectorAll('#as-routes input').forEach((x) => { x.disabled = eng !== 'transcribe'; });
  };
  routeHelp();
  body.querySelectorAll('[data-eng-pick]').forEach((b) => b.addEventListener('click', () => {
    eng = b.dataset.engPick;
    body.querySelectorAll('.eng').forEach((x) => { x.classList.toggle('sel', x.dataset.eng === eng); x.querySelector('details').open = x.dataset.eng === eng; });
    routeHelp();
  }));
  body.querySelectorAll('[data-prov]').forEach((b) => b.addEventListener('click', () => {
    prov = b.dataset.prov;
    body.querySelectorAll('[data-prov]').forEach((x) => x.classList.toggle('sel', x === b));
  }));
  $('as-voice').onclick = () => nav(openVoice);
  $('as-save').onclick = async () => {
    const rt = body.querySelector('[name=as-route]:checked');
    const r = await api('/api/settings', {assistant: {provider: prov, route: rt ? rt.value : route, gemini_model: $('as-gm').value},
      voice: {engine: eng, stt_model: $('as-stt').value, live_model: $('as-lm').value, live_voice: $('as-lv').value}}, 'PUT');
    if (!r.ok) return toast('Błąd: ' + (r.error || ''), 'err');
    refresh();
    openAssistant('<div class="ok-box">✅ Zapisano. ' + esc('Mochi rozumie teraz przez: „' + ENGINE_NAMES[r.voice.engine] + '”.') +
      (r.voice.engine === 'live' ? ' Rozmowa na żywo działa w widoku telefonu (nasłuch „Hej Mochi” albo 🎤).' : '') + '</div>');
  };
}
async function openRemote() {
  const st = await api('/api/remote');
  if (!st.ok) return toast('Nie można wczytać ustawień dostępu', 'err');
  const fmtT = (t) => t ? new Date(t * 1000).toLocaleString('pl-PL', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'}) : '—';
  const url = (st.tls ? 'https' : 'http') + '://' + (st.addresses[0] || 'IP-Chromebooka') + ':' + st.port;
  let h = '<div class="stat">' +
    '<div><span>Dostęp zdalny</span><b class="' + (st.enabled ? 'ok-t' : 'warn-t') + '">' + (st.enabled ? 'włączony' : 'wyłączony') + '</b></div>' +
    '<div><span>Adres w sieci domowej</span><b>' + esc(url) + '</b></div>' +
    '<div><span>Hasło</span><b class="' + (st.password_set ? 'ok-t' : 'bad-t') + '">' + (st.password_set ? 'ustawione' : 'brak') + '</b></div>' +
    '<div><span>Szyfrowanie</span><b>' + (st.tls ? 'HTTPS (własny certyfikat)' : 'brak — tylko przez VPN!') + '</b></div>' +
    '<div><span>Dozwolone sieci</span><b>' + esc(st.allow.join(', ')) + '</b></div></div>';
  h += '<h4 class="sub">Zalogowane urządzenia i tokeny</h4>' + (st.sessions.length ? '<div class="inp-list">' + st.sessions.map((x) =>
    '<div class="inp-row"><div class="nm"><b>' + esc(x.name || '?') + '</b><span>' + (x.kind === 'token' ? 'token API · ' : '') + esc(x.ip || '') +
    ' · ostatnio ' + fmtT(x.last) + (x.expires ? ' · do ' + fmtT(x.expires) : '') + '</span></div><button class="btn small danger" data-rv="' + esc(x.id) + '">Wyloguj</button></div>').join('') +
    '</div>' : '<div class="empty" style="margin:0;text-align:left">Brak</div>');
  h += '<div class="info-box">Włączasz w konsoli Chromebooka (przez SSH): <b>hubctl remote-password</b>, potem <b>hubctl remote-on</b>. ' +
    'Z komputera w domu otwórz adres powyżej i zaloguj się hasłem. Spoza domu: tylko przez VPN (np. Tailscale), bez przekierowania portów na routerze. ' +
    'Szczegóły: docs/ZDALNY-DOSTEP.md w repozytorium.</div>';
  showModal('Dostęp zdalny', h, (st.sessions.length ? '<button class="btn danger" data-rv="*">Wyloguj wszystkie przeglądarki</button><span style="flex:1"></span>' : '') +
    '<button class="btn" data-close>Zamknij</button>');
  document.querySelectorAll('#modal [data-rv]').forEach((b) => b.addEventListener('click', async () => {
    await api('/api/remote/revoke', {id: b.dataset.rv});
    toast('Wylogowano'); openRemote();
  }));
}
async function openScreen() {
  const st = await api('/api/settings');
  if (!st.screen) return toast('Nie można wczytać ustawień', 'err');
  const fields = [F.head('Ekran'), Object.assign(F.num('brightness_day', 'Jasność w dzień', 5, 100), {step: 5, unit: '%'}),
    Object.assign(F.num('brightness_night', 'Jasność w nocy', 0, 100, '0 = w nocy ekran zgaszony także po dotknięciu — lepiej 5–15%'), {step: 5, unit: '%'}),
    {k: 'night_start', l: 'Noc od', t: 'time'}, {k: 'night_end', l: 'Noc do', t: 'time'},
    Object.assign(F.num('idle_seconds', 'Wygaszacz po', 0, 3600, 'Bez dotyku przez tyle sekund włącza się wygaszacz (w nocy: zgaszony ekran). Dotyk albo „Hej Mochi” budzi.'),
      {step: 10, unit: 's', presets: [[0, 'nigdy'], [30, '30 s'], [60, '1 min'], [120, '2 min'], [300, '5 min'], [900, '15 min']]}),
    F.head('Wygaszacz'), F.sel('saver', 'Na wygaszaczu', [['news', 'Zegar i wiadomości'], ['clock', 'Duży zegar'], ['mochi', 'Zegar i Mochi'], ['off', 'Wyłącz ekran']]),
    Object.assign(F.num('saver_minutes', 'Wygaszacz działa przez', 0, 240, 'Potem ekran wyłącza się całkowicie i czeka na dotyk (albo „Hej Mochi”). 0 = wygaszacz do dotknięcia, jak dawniej.'),
      {step: 1, unit: ' min', presets: [[0, 'do dotyku'], [2, '2 min'], [5, '5 min'], [10, '10 min'], [30, '30 min'], [60, '1 h']]}),
    {k: 'saver_brightness', l: 'Jasność wygaszacza', t: 'range', min: 5, max: 100, step: 5, unit: '%'},
    F.check('saver_night_off', 'W nocy wyłączaj ekran zamiast wygaszacza'),
    F.sel('off_method', 'Wyłączony ekran to', [['backlight', 'podświetlenie na 0 (sprawdzone)'], ['display_off', 'wyłączony wyświetlacz – eksperymentalnie']],
      'Wyłączony wyświetlacz bierze trochę mniej prądu, ale na Yoga 11e obraz potrafi nie wrócić po dotknięciu. Ratunek przez SSH: hubctl screen-on.'),
    F.head('Zegar na wygaszaczu'),
    F.sel('saver_clock_style', 'Styl zegara', [['bold', 'Pogrubiony (najczytelniejszy)'], ['pixel', 'Pikselowy'], ['thin', 'Cienki'],
      ['digital', 'Wyświetlacz LCD'], ['analog', 'Wskazówkowy']]),
    Object.assign(F.num('saver_clock_size', 'Wielkość cyfr', 60, 320), {step: 10, unit: 'px', presets: [[110, 'mały'], [150, 'średni'], [200, 'duży'], [260, 'bardzo duży']]}),
    F.sel('saver_clock_color', 'Kolor zegara', [['#ffffff', 'Biały'], ['#e8edf5', 'Jasnoszary'], ['#ffb547', 'Bursztyn'], ['#ffd25e', 'Żółty'],
      ['#34d3a6', 'Mięta'], ['#6aa8ff', 'Niebieski'], ['#ff8fb3', 'Róż'], ['#ff5a3c', 'Czerwony (nie razi w nocy)']]),
    F.check('saver_clock_seconds', 'Sekundy'), F.check('saver_date', 'Data pod zegarem'), F.check('saver_weather', 'Pogoda pod zegarem'),
    F.head('Mochi na wygaszaczu'),
    F.num('saver_mochi_every', 'Mochi przychodzi co ile slajdów', 0, 30, '0 = nigdy. Mochi przeskakuje przez ekran i mówi coś przez jeden slajd.'),
    F.multi('saver_mochi_topics', 'O czym mówi', MOCHI_TOPICS),
    F.head('Slajdy wygaszacza (tryb „Zegar i wiadomości”)'),
    {k: 'saver_seconds', l: 'Czas jednego slajdu', t: 'range', min: 5, max: 60, step: 1, unit: ' s',
      help: 'Tyle sekund widać każdy slajd (wiadomość, pogodę, prąd, wizytę Mochi).'},
    F.check('saver_news', 'Wiadomości (źródła: ⚙ → Wiadomości)'),
    F.num('saver_weather_every', 'Pogoda z animacją co ile slajdów', 0, 30, '0 = nigdy; bez wiadomości slajdy pogody i prądu idą na zmianę'),
    F.num('saver_energy_every', 'Zużycie prądu co ile slajdów', 0, 30, '0 = nigdy')];
  openForm('Ekran i wygaszacz', fields, st.screen, async (v) => {
    const res = await api('/api/settings', {screen: v}, 'PUT');
    toast(res.ok ? 'Zapisano ustawienia' : 'Błąd: ' + (res.error || ''), res.ok ? '' : 'err');
    refresh();
  }, '<button class="btn" id="sv-preview">▶ Podgląd wygaszacza</button><button class="btn" id="sv-presence">🏠 Obecność w domu</button><span style="flex:1"></span>');
  $('sv-preview').onclick = () => { closeModal(); sleep(); };
  $('sv-presence').onclick = () => nav(openPresence);
}
$('btn-update').addEventListener('click', () => openUpdates());

/* --- glos: slowa budzace, mikrofon, glosnik -------------------------------- */
const prettyWake = (w) => w.split(' ').map((x) => x.charAt(0).toUpperCase() + x.slice(1)).join(' ');
async function openVoice(msg) {
  const v = await api('/api/voice');
  if (!v.ok) return toast('Nie można wczytać ustawień głosu', 'err');
  const words = v.wake_words.slice();
  const custom = words.filter((w) => !v.presets.includes(w));
  const wakeRow = (w) => {
    const on = words.includes(w), act = v.wake_active[w], miss = v.wake_missing.includes(w);
    const st = !v.running || !on ? '' : act ? '<span class="ok-t">✓ słyszę' + (act.length && act[0] !== w ? ' (rozpoznawane jako „' + esc(act.join('”, „')) + '”)' : '') + '</span>'
      : miss ? '<span class="bad-t">✗ tego słowa nie ma w słowniku rozpoznawania — wybierz inne</span>' : '';
    return '<label class="wake-row"><input type="checkbox" data-wake="' + esc(w) + '"' + (on ? ' checked' : '') + '><b>„' + esc(prettyWake(w)) + '”</b>' + st + '</label>';
  };
  const opt = (val, label, cur) => '<option value="' + esc(val) + '"' + (val === cur ? ' selected' : '') + '>' + esc(label) + '</option>';
  const micOpts = opt('auto', 'Automatycznie — USB, gdy podłączony', v.input_device) + opt('', 'Domyślny systemowy', v.input_device) +
    v.inputs.map((i) => opt(i.name, (i.usb ? '🎧 ' : '🎙 ') + i.name, v.input_device)).join('') +
    (v.input_device && v.input_device !== 'auto' && !v.inputs.some((i) => i.name === v.input_device) ? opt(v.input_device, v.input_device + ' (niepodłączony)', v.input_device) : '');
  const outOpts = opt('auto', 'Automatycznie — Bluetooth lub USB, gdy podłączony', v.output_device) +
    v.outputs.map((o) => opt(o.node, (o.usb ? '🔊 ' : '🔈 ') + o.name + (o.default ? ' (teraz gra)' : ''), v.output_device)).join('') +
    (v.output_device && v.output_device !== 'auto' && !v.outputs.some((o) => o.node === v.output_device) ? opt(v.output_device, v.output_device + ' (niepodłączony)', v.output_device) : '');
  let h = (msg || '') + '<div class="stat small" style="margin-top:0"><div><span>Mikrofon DomHuba</span><b class="' + (v.running ? 'ok-t">słucha' + (v.mic_in_use ? ' · ' + esc(v.mic_in_use) : '') : 'warn-t">' + (v.enabled ? 'nie działa: ' + esc(v.problem || '?') : 'wyłączony')) + '</b></div>' +
    '<div><span>Telefony z nasłuchem</span><b>' + (v.phones || 0) + '</b></div></div>';
  h += '<div class="form"><label for="vo-en">Mikrofon DomHuba słucha</label><input type="checkbox" id="vo-en"' + (v.enabled ? ' checked' : '') + '>' +
    '<div class="help">Wyłącz, gdy mikrofon Chromebooka nie działa albo nie jest potrzebny — oszczędza procesor. „Hej Mochi” z telefonu działa dalej (dźwięk z telefonu rozpoznaje DomHub).</div></div>';
  h += '<h4 class="sub">Słowa budzące (zaznacz 1–4)</h4><div class="wake-list">' + v.presets.map(wakeRow).join('') + custom.map(wakeRow).join('') + '</div>' +
    '<div class="form"><label for="vo-own">Własne</label><input type="text" id="vo-own" placeholder="np. hej panelu" data-osk></div>' + oskHtml();
  h += '<h4 class="sub">Sprzęt</h4><div class="form">' +
    '<label for="vo-mic">Mikrofon DomHuba</label><select id="vo-mic">' + micOpts + '</select>' +
    '<label for="vo-out">Głośnik DomHuba</label><select id="vo-out">' + outOpts + '</select>' +
    '<label for="vo-sec">Czas na polecenie</label><div class="rng"><input type="range" id="vo-sec" min="3" max="15" value="' + esc(v.listen_seconds) +
    '" oninput="this.nextElementSibling.textContent=this.value+\' s\'"><output>' + esc(v.listen_seconds) + ' s</output></div>' +
    '<label for="vo-sens">Czułość słowa budzącego</label><select id="vo-sens">' +
    [['high', 'Wysoka — reaguje najszybciej'], ['normal', 'Średnia — mniej fałszywych pobudek'], ['low', 'Niska — po słowie budzącym zrób krótką pauzę']]
      .map(([k, t]) => '<option value="' + k + '"' + ((v.wake_sensitivity || 'high') === k ? ' selected' : '') + '>' + t + '</option>').join('') + '</select>' +
    '<span></span><div class="help">Czas na polecenie: ile sekund Mochi czeka na pytanie po „Hej Mochi”, gdy nic nie mówisz (dłuższe pytanie nie jest ucinane). ' +
    'Czułość dotyczy mikrofonu DomHuba; czułość telefonu ustawiasz na telefonie (⚙️ Głos i rozmowa).</div></div>';
  h += '<div class="info-box">Jak Mochi rozumie pytania (Gemini Transcribe, jedno zapytanie, rozmowa na żywo, lokalnie) wybierasz w ' +
    '<button class="btn small" id="vo-asst">🎙️ Asystent i mowa</button></div>';
  h += '<div id="vo-test"></div><div class="info-box">Jak mówić: naturalnie, także jednym tchem — <b>„' + esc(prettyWake(words[0] || 'hej mochi')) + ', jakie jest teraz zużycie”</b>. ' +
    'Pytanie słychać od chwili przed słowem budzącym, krótka pauza w zdaniu go nie ucina. ' +
    'Bez słowa budzącego: dotknij Mochi albo przycisku mikrofonu. Mikrofon i głośnik USB działają od razu po podłączeniu, gdy wybrane jest „Automatycznie”.</div>';
  showModal('Słowa budzące i mikrofon', h, '<button class="btn" id="vo-mtest">🎙 Test mikrofonu</button><button class="btn" id="vo-stest">🔊 Test głośnika</button>' +
    '<span style="flex:1"></span><button class="btn" data-close>Zamknij</button><button class="btn primary" id="vo-save">Zapisz</button>');
  oskBind($('modal-body'), true);
  $('vo-asst').onclick = () => nav(openAssistant);
  $('vo-stest').onclick = async () => { await api('/api/sound/test', {}); await api('/api/say', {text: 'Cześć, tu Mochi. Słyszysz mnie dobrze?'}); };
  $('vo-mtest').onclick = async () => {
    const b = $('vo-mtest'); b.disabled = true; b.textContent = '🎙 Mów teraz… (3 s)';
    const r = await api('/api/voice/test-mic', {});
    b.disabled = false; b.textContent = '🎙 Test mikrofonu';
    $('vo-test').innerHTML = r.ok ? '<div class="' + (r.verdict.startsWith('Słychać dobrze') ? 'ok-box' : 'err-box') + '">' + esc(r.verdict) +
      ' <span class="dim">(' + esc(r.device) + ', szczyt ' + r.peak_db + ' dB) — nagranie zostało odtworzone.</span></div>' : tuyaError(r);
  };
  $('vo-save').onclick = async () => {
    const sel = [...document.querySelectorAll('#modal [data-wake]:checked')].map((x) => x.dataset.wake);
    const own = $('vo-own').value.trim();
    if (own) sel.push(own);
    if (!sel.length) { $('vo-test').innerHTML = tuyaError({error: 'Zaznacz przynajmniej jedno słowo budzące.'}); return; }
    const b = $('vo-save'); b.disabled = true; b.textContent = 'Zapisuję…';
    const r = await api('/api/voice', {enabled: $('vo-en').checked, wake_words: sel, input_device: $('vo-mic').value,
      output_device: $('vo-out').value, listen_seconds: Number($('vo-sec').value), wake_sensitivity: $('vo-sens').value}, 'PUT');
    if (!r.ok) { b.disabled = false; b.textContent = 'Zapisz'; $('vo-test').innerHTML = tuyaError(r); return; }
    refresh();
    openVoice('<div class="ok-box">✅ Zapisano.' + (r.running ? ' Nasłuch uruchomiony ponownie.' : '') + '</div>');
  };
}

/* --- klawiatura ekranowa (hasla na dotyku, bez klawiatury Chromebooka) ------- */
const OSK_LAYERS = {
  abc: ['1234567890', 'qwertyuiop', 'asdfghjkl', 'zxcvbnm'],
  sym: ['1234567890', '!@#$%&*-_+', '=?/\\:;.,()', 'ąćęłńóśźż'],
};
function oskWanted() { return !S.who || S.who.local !== false; }
function oskHtml() { return oskWanted() ? '<div class="osk" id="osk"></div>' : ''; }
function oskBind(root, lazy) {
  // lazy: klawiatura schowana, dopoki nie dotkniesz pola tekstowego (okna, w ktorych pisanie jest opcjonalne)
  const inputs = [...root.querySelectorAll('[data-osk]')];
  const box = root.querySelector('#osk');
  if (!inputs.length) return;
  const mark = (el) => { S.oskTarget = el; inputs.forEach((i) => i.classList.toggle('osk-on', i === el)); if (box && lazy) { box.hidden = false; el.scrollIntoView({block: 'start'}); } };
  inputs.forEach((i) => { i.addEventListener('focus', () => mark(i)); i.addEventListener('pointerdown', () => mark(i)); });
  if (lazy && box) box.hidden = true; else mark(inputs[0]);
  if (!box) return;
  let shift = false, layer = 'abc';
  const key = (k, label, cls) => '<button type="button" class="' + (cls || '') + '" data-k="' + esc(k) + '">' + esc(label || k) + '</button>';
  const draw = () => {
    const rows = OSK_LAYERS[layer].map((r, i) => {
      let h = [...r].map((c) => key(shift ? c.toUpperCase() : c)).join('');
      if (i === 3) h = key('shift', '⇧', 'wide' + (shift ? ' on' : '')) + h + key('back', '⌫', 'wide');
      return '<div class="osk-row">' + h + '</div>';
    });
    rows.push('<div class="osk-row">' + key('layer', layer === 'abc' ? '!#ą' : 'abc', 'wide') + key(' ', 'spacja', 'space') +
      key('clear', 'wyczyść', 'wide') + key('next', 'dalej ↵', 'wide') + '</div>');
    box.innerHTML = rows.join('');
  };
  box.onpointerdown = (ev) => {              // przypisanie, nie addEventListener: ponowne podpiecie nie podwaja liter
    const b = ev.target.closest('[data-k]');
    if (!b) return;
    ev.preventDefault();
    const t = S.oskTarget, k = b.dataset.k;
    if (k === 'shift') { shift = !shift; return draw(); }
    if (k === 'layer') { layer = layer === 'abc' ? 'sym' : 'abc'; return draw(); }
    if (!t) return;
    if (k === 'back') t.value = t.value.slice(0, -1);
    else if (k === 'clear') t.value = '';
    else if (k === 'next') {
      const i = inputs.indexOf(t);
      if (i < inputs.length - 1) mark(inputs[i + 1]);
      else if (lazy) { box.hidden = true; inputs.forEach((x) => x.classList.remove('osk-on')); S.oskTarget = null; }
      else document.querySelector('#modal .osk-enter')?.click();
      return;
    } else { t.value += b.textContent === 'spacja' ? ' ' : b.textContent; if (shift) { shift = false; draw(); } }
    t.dispatchEvent(new Event('input'));
  };
  draw();
}
function pwField(id, label, help) {
  return '<label for="' + id + '">' + esc(label) + '</label><div class="pw"><input type="password" id="' + id +
    '" data-osk autocomplete="off" autocapitalize="off" spellcheck="false"><button type="button" class="btn small" data-eye="' + id +
    '" title="Pokaż hasło">👁</button></div>' + (help ? '<div class="help">' + esc(help) + '</div>' : '');
}
function bindEyes(root) {
  root.querySelectorAll('[data-eye]').forEach((b) => b.addEventListener('click', () => {
    const el = $(b.dataset.eye); el.type = el.type === 'password' ? 'text' : 'password';
  }));
}

/* --- nowe urzadzenia Tuya: sejf z danymi chmury i szukanie ------------------ */
const TUYA_SOURCES = [
  ['drive', '📄', 'Plik na Dysku Google', 'Plik .txt z Access ID i Secret w folderze DOMHUB → KLUCZE.'],
  ['sheet', '🗄️', 'Kopia sejfu z Dysku', 'Po ponownej instalacji: plik sejf.json z folderu KLUCZE i hasło, które ustawiłeś wcześniej.'],
  ['manual', '⌨️', 'Wpiszę ręcznie', 'Access ID, Access Secret i region z iot.tuya.com (wygodniej z komputera).'],
];
function fmtWhen(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  return isNaN(d) ? iso : d.toLocaleString('pl-PL', {day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit'});
}
function tuyaError(res) {
  return '<div class="err-box">' + (res.code === 'blocked' ? '⏳ ' : '⚠️ ') + esc(res.error || 'Nieznany błąd') + '</div>';
}
async function openTuya() {
  const st = await api('/api/tuya/cloud');
  if (!st.ok) return toast('Nie można wczytać ustawień: ' + (st.error || ''), 'err');
  if (!st.configured) return tuyaChooseSource(st);
  tuyaSearchView(st);
}
function tuyaChooseSource(st, again) {
  let h = '<p class="lead">' + (again
    ? 'Zapiszesz nowe dane chmury Tuya. Nowe hasło zastąpi poprzednie.'
    : 'Najpierw jednorazowo zapiszę dane Twojego projektu Tuya w <b>sejfie zaszyfrowanym Twoim hasłem</b>. ' +
      'Potem nowe urządzenie wystarczy sparować w aplikacji Tuya Smart — przy włączonym <b>automatycznym dodawaniu</b> kafelek pojawi się sam.') + '</p>';
  h += '<div class="types tuya-src">' + TUYA_SOURCES.map(([k, e, t, d]) => {
    const off = (k === 'drive' || k === 'sheet') && !st.keys_sheet;
    return '<button data-src="' + k + '"' + (off ? ' disabled' : '') + '><span class="e">' + e + '</span><span><b>' + esc(t) + '</b><span>' +
      esc(off ? 'Wymaga połączenia z Dyskiem (skrypt „DomHub – klucze”, hubctl sheet-setup).' : d) + '</span></span></button>';
  }).join('') + '</div>';
  h += '<div class="info-box">Dane chmury pozwalają sterować urządzeniami przez internet, dlatego DomHub trzyma je tylko zaszyfrowane ' +
    '(na Chromebooku i jako plik sejf.json w folderze KLUCZE). <b>Hasła nie zapisuję nigdzie.</b> Jeśli wybierzesz automatyczne dodawanie, ' +
    'dane chmury zostaną też na tym Chromebooku, chronione tak samo jak klucze urządzeń.</div>';
  showModal('Dodawanie urządzeń — sejf', h, '<button class="btn" data-close>Anuluj</button>');
  document.querySelectorAll('#modal [data-src]').forEach((b) => b.addEventListener('click', () => tuyaSetupForm(st, b.dataset.src)));
}
function tuyaSetupForm(st, src) {
  const [, , title] = TUYA_SOURCES.find((x) => x[0] === src);
  let h = '<div id="tuya-msg"></div><div class="form">';
  if (src === 'manual') {
    h += '<label for="tc_key">Access ID</label><input type="text" id="tc_key" data-osk autocomplete="off" spellcheck="false">' +
      '<label for="tc_secret">Access Secret</label><input type="text" id="tc_secret" data-osk autocomplete="off" spellcheck="false">' +
      '<label for="tc_region">Region</label><select id="tc_region">' + Object.entries(st.regions).map(([k, v]) =>
        '<option value="' + k + '"' + (k === 'eu' ? ' selected' : '') + '>' + esc(v + ' (' + k + ')') + '</option>').join('') + '</select>';
  }
  if (src === 'drive') h += '<div class="span2 help-lg">DomHub pobierze najnowszy plik .txt z folderu KLUCZE, wyciągnie z niego Access ID, Access Secret i region (inne linie pominie), zaszyfruje i zapisze.</div>';
  if (src === 'sheet') {
    h += '<div class="span2 help-lg">Wpisz hasło, którym zabezpieczyłeś sejf przy pierwszej konfiguracji.</div>' + pwField('tc_pw', 'Hasło');
  } else {
    h += pwField('tc_pw', 'Nowe hasło', 'Co najmniej ' + st.min_password + ' znaków. Potrzebne po ponownej instalacji i do zmian sejfu.') +
      pwField('tc_pw2', 'Powtórz hasło');
  }
  h += autoChoiceHtml(true);
  h += '</div>' + oskHtml();
  showModal('Sejf: ' + title, h, '<button class="btn" id="tc-back">← Wstecz</button><span style="flex:1"></span>' +
    '<button class="btn" data-close>Anuluj</button><button class="btn primary osk-enter" id="tc-save">Zapisz sejf</button>');
  const body = $('modal-body');
  oskBind(body); bindEyes(body);
  $('tc-back').onclick = () => tuyaChooseSource(st);
  $('tc-save').onclick = async () => {
    const req = {source: src, password: $('tc_pw').value, auto: $('tc_auto').checked};
    if ($('tc_pw2')) req.password2 = $('tc_pw2').value;
    if (src === 'manual') Object.assign(req, {api_key: $('tc_key').value.trim(), api_secret: $('tc_secret').value.trim(), region: $('tc_region').value});
    const btn = $('tc-save');
    btn.disabled = true; btn.textContent = 'Zapisuję…';
    const res = await api('/api/tuya/cloud/setup', req);
    if (!res.ok) { btn.disabled = false; btn.textContent = 'Zapisz sejf'; $('tuya-msg').innerHTML = tuyaError(res); return; }
    const fresh = await api('/api/tuya/cloud');
    tuyaSearchView(fresh, '<div class="ok-box">✅ Sejf zapisany' + (res.file ? ' (dane z pliku ' + esc(res.file) + ')' : '') + '.' +
      (res.sheet_saved ? ' Zaszyfrowana kopia (sejf.json) jest też w folderze KLUCZE.' : res.sheet_error ? ' Kopii na Dysku nie udało się zapisać: ' + esc(res.sheet_error) : '') +
      (src === 'drive' ? '<br>Jawny plik .txt możesz teraz usunąć z Dysku — DomHub już go nie potrzebuje.' : '') +
      (res.auto ? '<br><b>Automatyczne dodawanie włączone</b> — od teraz wystarczy sparować urządzenie w aplikacji.' : '') + '</div>');
  };
}
function autoChoiceHtml(checked) {
  return '<label class="span2 auto-choice"><input type="checkbox" id="tc_auto"' + (checked ? ' checked' : '') + '><span><b>Dodawaj nowe urządzenia automatycznie</b>' +
    '<small>Po sparowaniu w aplikacji Tuya Smart DomHub sam zauważy urządzenie w sieci, pobierze jego klucz i doda kafelek — bez hasła. ' +
    'Sam też naprawi urządzenie sparowane ponownie. Dane chmury zostają wtedy na tym Chromebooku.</small></span></label>';
}
function tuyaAutoView(st, banner) {
  const ls = st.last_sync || {};
  let h = (banner || '') + '<div id="tuya-msg"></div>';
  h += '<div class="auto-on">✨ <b>Automatyczne dodawanie jest włączone</b></div>';
  h += '<ol class="steps big"><li><b>Sparuj</b> urządzenie w aplikacji <b>Tuya Smart</b> na telefonie (jak zwykle).</li>' +
    '<li><b>To wszystko.</b> W ciągu ok. minuty DomHub sam je znajdzie, doda kafelek i pokaże powiadomienie „Dodano: …”.</li></ol>';
  h += '<div class="info-box">Nie pojawia się po kilku minutach? Dotknij <b>Szukaj teraz</b>. Urządzenie musi być włączone i w tej samej sieci Wi-Fi.</div>';
  h += '<div class="stat small"><div><span>Ostatnie szukanie</span><b>' + (ls.at ? esc(fmtWhen(ls.at)) + ' · ' + (ls.added && ls.added.length ? 'dodano: ' + esc(ls.added.join(', ')) : 'bez nowych') : 'jeszcze nie') + '</b></div>' +
    '<div><span>Sejf</span><b>' + esc(st.region_name || st.region) + ' · ' + esc(fmtWhen(st.saved_at)) + '</b></div></div>';
  showModal('Dodawanie urządzeń', h, '<button class="btn" id="tc-auto-off">Wyłącz automatyczne</button><button class="btn" id="tc-change">Zmień dane chmury</button><span style="flex:1"></span>' +
    '<button class="btn" data-close>Zamknij</button><button class="btn primary" id="tc-sync">🔍 Szukaj teraz</button>');
  $('tc-change').onclick = () => tuyaChooseSource(st, true);
  $('tc-auto-off').onclick = async () => {
    await api('/api/tuya/auto', {on: false});
    tuyaSearchView(await api('/api/tuya/cloud'), '<div class="info-box">Automatyczne dodawanie wyłączone. Dane chmury zostały tylko w sejfie (z hasłem).</div>');
  };
  $('tc-sync').onclick = async () => {
    const btn = $('tc-sync');
    btn.disabled = true; btn.textContent = 'Szukam…';
    $('tuya-msg').innerHTML = '<div class="info-box busy">⏳ Pytam chmurę Tuya o urządzenia i szukam ich w sieci domowej. To trwa do ok. 30 s…</div>';
    const res = await api('/api/tuya/sync', {password: ''});
    if (!res.ok) { btn.disabled = false; btn.textContent = '🔍 Szukaj teraz'; $('tuya-msg').innerHTML = tuyaError(res); return; }
    tuyaResult(res);
  };
}
function tuyaSearchView(st, banner) {
  if (st.auto) return tuyaAutoView(st, banner);
  const ls = st.last_sync || {};
  let h = (banner || '') + '<div id="tuya-msg"></div>';
  if (st.key_errors && st.key_errors.length) {
    h += '<div class="err-box">🔑 Nie przyjmują klucza: <b>' + esc(st.key_errors.join(', ')) + '</b>. ' +
      'Pewnie zostały sparowane ponownie — „Szukaj nowych” pobierze aktualne klucze.</div>';
  }
  h += '<ol class="steps"><li><b>Sparuj</b> nowe urządzenie w aplikacji <b>Tuya Smart</b> na telefonie (jak zwykle).</li>' +
    '<li><b>Wpisz hasło</b> sejfu i dotknij <b>Szukaj nowych</b>.</li>' +
    '<li>Gotowe — kafelek pojawi się sam, a prąd zacznie się liczyć.</li></ol>';
  h += '<div class="form">' + pwField('tc_pw', 'Hasło sejfu') + autoChoiceHtml(false) + '</div>' + oskHtml();
  h += '<div class="stat small"><div><span>Sejf</span><b>' + esc(st.region_name || st.region) + ' · ' + esc(fmtWhen(st.saved_at)) + '</b></div>' +
    '<div><span>Ostatnie szukanie</span><b>' + (ls.at ? esc(fmtWhen(ls.at)) + ' · ' + (ls.added && ls.added.length ? 'dodano: ' + esc(ls.added.join(', ')) : 'bez nowych') : 'jeszcze nie') + '</b></div></div>';
  showModal('Dodawanie urządzeń', h, '<button class="btn" id="tc-change">Zmień dane chmury</button><span style="flex:1"></span>' +
    '<button class="btn" data-close>Zamknij</button><button class="btn primary osk-enter" id="tc-sync">🔍 Szukaj nowych</button>');
  const body = $('modal-body');
  oskBind(body); bindEyes(body);
  $('tc-change').onclick = () => tuyaChooseSource(st, true);
  $('tc-sync').onclick = async () => {
    const pw = $('tc_pw').value;
    if (!pw) { $('tuya-msg').innerHTML = tuyaError({error: 'Wpisz hasło sejfu.'}); return; }
    const btn = $('tc-sync');
    btn.disabled = true; $('tc-change').disabled = true;
    btn.textContent = 'Szukam…';
    $('tuya-msg').innerHTML = '<div class="info-box busy">⏳ Pytam chmurę Tuya o urządzenia i szukam ich w sieci domowej. To trwa do ok. 30 s…</div>';
    if ($('tc_auto').checked) {        // wlaczenie automatycznego dodawania tym samym haslem
      const a = await api('/api/tuya/auto', {on: true, password: pw});
      if (!a.ok) { btn.disabled = false; $('tc-change').disabled = false; btn.textContent = '🔍 Szukaj nowych'; $('tuya-msg').innerHTML = tuyaError(a); return; }
    }
    const res = await api('/api/tuya/sync', {password: pw});
    if (!res.ok) { btn.disabled = false; $('tc-change').disabled = false; btn.textContent = '🔍 Szukaj nowych'; $('tuya-msg').innerHTML = tuyaError(res); return; }
    tuyaResult(res);
  };
}
function tuyaResult(res) {
  const li = (items) => '<ul>' + items.map((x) => '<li>' + x + '</li>').join('') + '</ul>';
  let h = '';
  if (res.added.length) {
    h += '<div class="ok-box"><b>✅ Dodano ' + res.added.length + '</b>' + li(res.added.map((a) =>
      ({dj: '💡 ', dd: '💡 ', cz: '🔌 ', pc: '🔌 '}[a.category] || '• ') + esc(a.name) + (a.ip ? ' <span class="dim">(' + esc(a.ip) + ')</span>' : ''))) + '</div>';
  } else h += '<div class="info-box">Nie ma nowych urządzeń. Jeśli dopiero je sparowałeś, odczekaj minutę i spróbuj ponownie.</div>';
  if (res.updated.length) h += '<div class="info-box">🔑 Odświeżone klucze: <b>' + esc(res.updated.join(', ')) + '</b></div>';
  if (res.no_ip.length) h += '<div class="info-box">📡 Nie odpowiedziały w skanie (DomHub poszuka ich sam przy połączeniu; jeśli nie zadziałają, sprawdź czy są włączone): <b>' + esc(res.no_ip.join(', ')) + '</b></div>';
  if (res.missing.length) h += '<div class="info-box">ℹ️ Nie ma ich już w aplikacji Tuya (zostawiłem w DomHub): <b>' + esc(res.missing.join(', ')) + '</b></div>';
  h += '<div class="stat small"><div><span>Urządzeń razem</span><b>' + res.total + '</b></div><div><span>Kopia kluczy na Dysku</span><b>' +
    (res.backup ? 'zapisana' : res.backup_error ? '<span class="bad-t">błąd: ' + esc(res.backup_error) + '</span>' : res.changed ? 'Dysk niepodłączony' : 'bez zmian') + '</b></div></div>';
  if (res.added.length) h += '<div class="info-box">' + (res.added.some((a) => a.category === 'cz' || a.category === 'pc') ? 'Nowe gniazdka mają ochronę <b>„pytaj”</b>. ' : '') +
    'Nazwę, pokój (do poleceń głosowych) i ochronę zmienisz w <b>Nazwy, pokoje i ochrona</b>.</div>';
  showModal('Dodawanie urządzeń — wynik', h, (res.added.length ? '<button class="btn" id="tc-prefs">Nazwy, pokoje i ochrona</button><span style="flex:1"></span>' : '') +
    '<button class="btn primary" data-close>Gotowe</button>');
  if ($('tc-prefs')) $('tc-prefs').onclick = () => openProtect();
  refresh();
}

/* --- powiadomienia --------------------------------------------------------- */
let toastTimer = null;
function toast(text, kind, sticky, action) {
  const t = $('toast');
  t.className = 'toast show' + (kind ? ' ' + kind : '');
  t.innerHTML = '<span>' + esc(text) + '</span>' + (action ? '<button class="btn" id="toast-act">' + esc(action[0]) + '</button>' : '') +
    (sticky ? '<button class="btn primary" id="toast-ok">OK</button>' : '');
  clearTimeout(toastTimer);
  const hide = () => { t.className = 'toast'; };
  if (sticky) $('toast-ok').onclick = hide;
  if (action) $('toast-act').onclick = () => { hide(); action[1](); };
  toastTimer = setTimeout(hide, sticky ? 60000 : 3200);
}

/* --- wygaszanie ekranu ----------------------------------------------------- */
/* Wygaszacz liczy czas od ostatniego DOTYKU (S.lastInput). Stan z uslugi przychodzi co ~20 s i nie moze
   odkladac wygaszania - wczesniej kazda aktualizacja zaczynala odliczanie od nowa i wygaszacz nigdy nie ruszal. */
function touched() { S.lastInput = Date.now(); }
function armIdle() {
  clearTimeout(S.idleTimer);
  const secs = Number(S.state && S.state.screen ? S.state.screen.idle_seconds : 0);
  // wygaszanie tylko na samym Chromebooku, nie w podgladzie z innego komputera
  if (!(secs > 0) || S.asleep || S.edit || !isKiosk()) return;
  const left = secs * 1000 - (Date.now() - (S.lastInput || Date.now()));
  S.idleTimer = setTimeout(() => {
    if (S.asleep || S.edit) return;
    if (anyModalOpen()) closeModal();       // zostawione okno ustawien nie moze trzymac ekranu cala noc
    sleep();
  }, Math.max(250, left));
}
function isKiosk() { return location.hostname === '127.0.0.1' || location.hostname === 'localhost'; }
function anyModalOpen() { return !$('modal').hidden; }
function saverMode() {
  const sc = (S.state && S.state.screen) || {};
  if (sc.night && sc.saver_night_off !== false) return 'off';   // w nocy zgaszony ekran zamiast wygaszacza
  if (isAway() && sc.away_off !== false) return 'off';          // nikogo nie ma w domu: ekran wylaczony
  return sc.saver || 'news';
}
/* Obecnosc w domu (usluga: presence.py): "poza domem" tylko, gdy wykrywanie jest ustawione. */
function isAway() { const p = S.state && S.state.presence; return !!(p && p.configured && p.home === false); }
/* Wygaszacz -> po saver_minutes ekran calkowicie wylaczony (usluga: podswietlenie 0 + DPMS off). */
/* Zasloniety panel nie moze pracowac w tle: animacje pod wygaszaczem stoja, przy zgaszonym ekranie stoi wszystko
   (Chromebook, 2026-12-22: przy zgaszonym ekranie Chromium i X bralo razem ok. pol rdzenia). */
function coverSync() {
  const c = $('saver').classList, show = c.contains('show');
  document.body.classList.toggle('covered', show);
  document.body.classList.toggle('screen-off', show && c.contains('dark'));
}
new MutationObserver(coverSync).observe($('saver'), {attributes: true, attributeFilter: ['class']});
function goDark() {
  if (S.reader || S.edit) return;
  clearInterval(S.saverTimer); clearTimeout(S.saverOffTimer); clearTimeout(S.idleTimer);
  if (typeof mochiVisit === 'function') mochiVisit(false);
  S.asleep = true; S.dark = true; S.sleepMode = 'off';
  $('saver').className = 'saver show dark only-clock blank';
  api('/api/screen', {action: 'sleep'});
}
function sleep() {
  if (S.reader) return armIdle();                 // czytanie artykulu nie wygasza ekranu
  clearTimeout(S.saverOffTimer);
  S.dark = false;
  S.asleep = true;
  const mode = saverMode(), sv = $('saver');
  sv.className = 'saver show' + (mode === 'clock' ? ' only-clock' : mode === 'mochi' ? ' only-mochi' : mode === 'off' ? ' dark only-clock' : '');
  if (typeof svApplyClock === 'function') svApplyClock();
  renderSaver(true);
  if (mode === 'news' && !(S.news || []).length) loadNews();
  // usluga sama gasi ekran w nocy albo przy wygaszaczu "Wyłącz ekran" i pilnuje przejscia noc/dzien
  api('/api/screen', {action: 'dim'});
  S.sleepMode = mode;
  clearInterval(S.saverTimer);
  if (mode === 'off') return;                     // zgaszony ekran: bez przewijania slajdow (mniej pracy procesora)
  const mins = Number(slidesCfg().saver_minutes ?? 10);
  if (mins > 0) S.saverOffTimer = setTimeout(goDark, mins * 60000);
  const secs = Math.max(5, Number(slidesCfg().saver_seconds) || 12);
  S.saverTimer = setInterval(() => {
    if (typeof saverStep === 'function' && saverStep()) return;     // wizyta Mochi: slajd stoi
    S.slideIdx = (S.slideIdx || 0) + 1; renderSaver(true);
  }, secs * 1000);
}
function wake(tell = true) {
  touched();
  S.asleep = false; S.dark = false; $('saver').className = 'saver';
  clearInterval(S.saverTimer); clearTimeout(S.saverOffTimer);
  if (typeof mochiVisit === 'function') mochiVisit(false);
  if (tell) api('/api/screen', {action: 'wake'});
  armIdle();
}
function slidesCfg() { return (S.state && S.state.screen && S.state.screen.slides) || {}; }
/* Kolejnosc slajdow: wiadomosci, co N slajdow pogoda, co M slajdow prad (ustawienia: Ekran i wygaszacz). */
function slideKind(i) {
  const c = slidesCfg(), news = c.saver_news !== false && (S.news || []).length > 0;
  const we = Number(c.saver_weather_every ?? 4), ee = Number(c.saver_energy_every ?? 6);
  const wOk = we > 0 && S.state && S.state.weather, eOk = ee > 0 && S.state && S.state.energy;
  if (!news) {
    const ks = [wOk && 'weather', eOk && 'energy'].filter(Boolean);
    return ks.length ? ks[i % ks.length] : 'none';
  }
  const p = i + 1;
  if (wOk && p % (we + 1) === 0) return 'weather';
  if (eOk && p % (ee + 1) === 0) return 'energy';
  return 'news';
}
/* enter=true tylko przy prawdziwej zmianie slajdu: odswiezenie danych (wiadomosci, wykres) nie odtwarza
   animacji wejscia - wczesniej wygladalo to jak kolejny slajd, wiec slajdy zdawaly sie leciec szybciej. */
function renderSaver(enter) {
  const w = S.state && S.state.weather;
  $('sv-wx').textContent = w ? w.icon + ' ' + w.temp + '° · ' + w.desc : '';
  $('sv-mochi').innerHTML = saverMode() === 'mochi' ? mascotHtml({config: {caption: false}}, {pw: 300, ph: 280}) : '';
  if (saverMode() !== 'news') { $('sv-news').innerHTML = ''; return; }
  const i = S.slideIdx || 0, kind = S.forceSlide || slideKind(i);
  let html = '';
  if (kind === 'weather') html = weatherSlide(w);
  else if (kind === 'energy') html = energySlide();
  else if (kind === 'news') {
    let n = 0;
    for (let j = 0; j < i; j++) if (slideKind(j) === 'news') n++;
    html = newsSlide(n);
  }
  $('sv-news').innerHTML = html ? '<div class="slide slide-' + kind + (enter ? ' enter' : '') + '">' + html + '</div>' : '';
  $('sv-news').dataset.kind = kind;
}
function newsSlide(n) {
  const items = (S.news || []).filter((x) => x.image).concat((S.news || []).filter((x) => !x.image));
  if (!items.length) return '';
  const cnt = Math.min(items.length, 8), i = n % cnt, hero = items[i];
  const rest = items.filter((x) => x !== hero).slice(0, 3);
  return '<div class="news-hero" data-news="' + esc(hero.link) + '">' + (hero.image ? '<img src="' + esc(hero.image) + '" alt="">' : '') +
    '<div class="cap"><div class="src">' + esc(hero.source) + ' · ' + esc(ago(hero.ts)) + '</div><h2>' + esc(hero.title) + '</h2>' +
    (hero.summary ? '<p>' + esc(hero.summary) + '</p>' : '') + '</div></div>' +
    '<div class="news-dots">' + items.slice(0, cnt).map((_, k) => '<i' + (k === i ? ' class="on"' : '') + '></i>').join('') + '</div>' +
    '<div class="news-list">' + rest.map((x) => '<div class="news-card" data-news="' + esc(x.link) + '">' + (x.image ? '<img src="' + esc(x.image) + '" alt="">' : '<img alt="">') +
      '<b>' + esc(x.title) + '</b><span>' + esc(x.source) + ' · ' + esc(ago(x.ts)) + '</span></div>').join('') + '</div>';
}

/* --- slajd pogody: rysunkowa scena z delikatna animacja ------------------- */
function wxKind(code) {
  if ([0, 1].includes(code)) return 'clear';
  if (code === 2) return 'partly';
  if (code === 3) return 'cloudy';
  if ([45, 48].includes(code)) return 'fog';
  if (code >= 95) return 'storm';
  if ((code >= 71 && code <= 77) || code === 85 || code === 86) return 'snow';
  if ((code >= 51 && code <= 67) || (code >= 80 && code <= 82)) return [51, 53, 61, 80].includes(code) ? 'drizzle' : 'rain';
  return 'cloudy';
}
const CLOUD = (x, y, sc, cls, fill) => '<g class="' + cls + '" transform="translate(' + x + ' ' + y + ') scale(' + sc + ')"><path fill="' + fill +
  '" d="M20 70 Q0 70 0 52 Q0 34 20 33 Q24 10 50 10 Q72 10 80 28 Q90 18 104 24 Q120 30 118 46 Q136 48 136 60 Q136 70 122 70 Z"/></g>';
function weatherScene(code, isDay) {
  const k = wxKind(code ?? 3);
  let g = '';
  const sun = '<g class="wx-sun"><g class="wx-rays">' + Array.from({length: 12}, (_, i) =>
    '<rect x="-4" y="-72" width="8" height="22" rx="4" fill="#ffd25e" transform="rotate(' + i * 30 + ')"/>').join('') + '</g>' +
    '<circle r="44" fill="#ffd25e"/><circle r="44" fill="#ffb938" opacity=".35" transform="translate(6 6)"/>' +
    '<path d="M-14 4 q14 14 28 0" stroke="#7a4a12" stroke-width="4" fill="none" stroke-linecap="round"/>' +
    '<circle cx="-14" cy="-8" r="4" fill="#7a4a12"/><circle cx="14" cy="-8" r="4" fill="#7a4a12"/>' +
    '<circle cx="-26" cy="6" r="6" fill="#ff9e7a" opacity=".55"/><circle cx="26" cy="6" r="6" fill="#ff9e7a" opacity=".55"/></g>';
  const moon = '<g class="wx-moon"><path d="M20 -46 A50 50 0 1 0 46 30 A40 40 0 1 1 20 -46 Z" fill="#f1e6b8"/></g>' +
    [[-80, -40], [70, -60], [90, 20], [-60, 50], [40, 70]].map(([x, y], i) => '<circle class="wx-star" style="animation-delay:' + i * .7 + 's" cx="' + x +
      '" cy="' + y + '" r="3" fill="#fff6c8"/>').join('');
  const sky = isDay === false ? moon : sun;
  const drops = (n, cls) => Array.from({length: n}, (_, i) => '<path class="' + cls + '" style="animation-delay:' + ((i * 0.37) % 1.6).toFixed(2) +
    's;animation-duration:' + (1.2 + (i % 3) * 0.25).toFixed(2) + 's" d="M' + (70 + ((i * 37) % 150)) + ' 130 q-4 9 0 13 q4 -4 0 -13 z" fill="#7cc4ff"/>').join('');
  const flakes = (n) => Array.from({length: n}, (_, i) => '<circle class="wx-flake" style="animation-delay:' + ((i * 0.53) % 4).toFixed(2) +
    's;animation-duration:' + (3.5 + (i % 4) * 0.6).toFixed(1) + 's" cx="' + (60 + ((i * 41) % 170)) + '" cy="130" r="' + (3 + (i % 3)) + '" fill="#fff"/>').join('');
  if (k === 'clear') g = '<g transform="translate(150 110)">' + sky + '</g>';
  else if (k === 'partly') g = '<g transform="translate(115 85)">' + sky + '</g>' + CLOUD(120, 95, 1.1, 'wx-cloud', '#eef2f8');
  else if (k === 'cloudy') g = CLOUD(30, 50, 1, 'wx-cloud wx-c2', '#aab5c6') + CLOUD(100, 85, 1.2, 'wx-cloud', '#e6ebf2');
  else if (k === 'fog') g = CLOUD(80, 40, 1.1, 'wx-cloud', '#c7cfdb') + [120, 150, 180].map((y, i) => '<rect class="wx-fog" style="animation-delay:' + i * 1.3 +
    's" x="40" y="' + y + '" width="220" height="12" rx="6" fill="#c7cfdb" opacity=".55"/>').join('');
  else if (k === 'drizzle' || k === 'rain') g = drops(k === 'rain' ? 14 : 7, 'wx-drop') + CLOUD(80, 40, 1.15, 'wx-cloud', '#b9c4d4');
  else if (k === 'snow') g = flakes(14) + CLOUD(80, 40, 1.15, 'wx-cloud', '#dfe6ef');
  else if (k === 'storm') g = drops(12, 'wx-drop') + '<path class="wx-bolt" d="M160 120 L140 160 L158 160 L144 200 L184 148 L164 148 L178 120 Z" fill="#ffe14d"/>' +
    CLOUD(80, 40, 1.15, 'wx-cloud', '#7f8a9c');
  return '<svg class="wx-scene" viewBox="30 22 240 192" aria-hidden="true">' + g + '</svg>';
}
function weatherSlide(w) {
  if (!w) return '';
  const today = (w.days || [])[0] || {};
  const next = (w.days || []).slice(1, 4);
  return '<div class="wx-card' + (w.is_day === false ? ' night' : '') + '">' + weatherScene(w.code, w.is_day) +
    '<div class="wx-info"><div class="wx-t">' + w.temp + '°</div><div class="wx-d">' + esc(w.desc) + '</div>' +
    '<div class="wx-m">' + esc(w.city || '') + ' · odczuwalna ' + w.feels + '° · wiatr ' + w.wind + ' km/h</div>' +
    '<div class="wx-today">Dziś <b>' + (today.max ?? '–') + '°</b> / ' + (today.min ?? '–') + '°' +
    (today.rain !== undefined && today.rain !== null ? ' · opady ' + today.rain + '%' : '') + '</div>' +
    '<div class="wx-next">' + next.map((d) => '<div><span>' + esc(d.day) + '</span><i>' + d.icon + '</i><b>' + d.max + '°</b> ' + d.min + '°</div>').join('') + '</div></div></div>';
}

/* --- slajd pradu ---------------------------------------------------------- */
function energySlide() {
  const e = S.state && S.state.energy, s = S.summary;
  if (!e) return '';
  loadSpark();
  const top = s && s.devices ? s.devices.slice().sort((a, b) => b.today_kwh - a.today_kwh).slice(0, 4) : [];
  const max = Math.max(...top.map((d) => d.today_kwh), 0.001);
  const sp = S.spark && S.spark.pts && S.spark.pts.length > 2 ? sparkSvg(S.spark.pts) : '';
  return '<div class="en-card"><div class="en-head">⚡ Prąd w domu</div>' +
    '<div class="en-row"><div><b class="big">' + fmt(e.power_w) + '</b><span>W teraz</span></div>' +
    '<div><b>' + fmt(s && s.today_kwh, 2) + '</b><span>kWh dziś</span></div>' +
    '<div><b>' + fmt(s && s.month_kwh, 1) + '</b><span>kWh w tym miesiącu</span></div>' +
    '<div><b>' + fmt(s && s.baseline_w) + '</b><span>W stałego zużycia</span></div></div>' +
    (typeof zl === 'function' && S.state.costs && S.state.costs.today ? '<div class="en-row en-zl"><div><b>' + zl(S.state.costs.today.zl) + '</b><span>dziś</span></div>' +
      '<div><b>' + zl(S.state.costs.month.zl) + '</b><span>w tym miesiącu</span></div>' +
      (S.state.costs.forecast ? '<div><b>≈ ' + zl(S.state.costs.forecast, 0) + '</b><span>prognoza na miesiąc</span></div>' : '') + '</div>' : '') +
    (sp ? '<div class="en-spark">' + sp + '<span>ostatnie 24 h</span></div>' : '') +
    (top.length ? '<div class="en-top">' + top.map((d) => '<div><span>' + esc(d.name) + '</span><i><u style="width:' + Math.max(2, d.today_kwh / max * 100) +
      '%"></u></i><b>' + fmt(d.today_kwh, 2) + ' kWh</b></div>').join('') + '</div>' : '') + '</div>';
}
async function loadSpark() {
  if (S.spark && (Date.now() - S.spark.at < 300000 || S.spark.loading)) return;
  S.spark = Object.assign(S.spark || {}, {loading: true, at: Date.now()});
  const now = Math.floor(Date.now() / 1000);
  const r = await api('/api/energy/total?kind=m&from=' + (now - 86400) + '&to=' + (now + 1));
  S.spark = {at: Date.now(), pts: r.ok ? r.rows.map((x) => [x[0], x[1] || 0]) : []};
  if (S.asleep && $('sv-news').dataset.kind === 'energy') renderSaver();
}
function sparkSvg(pts) {
  const W = 600, H = 110, t0 = pts[0][0], t1 = pts[pts.length - 1][0] || t0 + 1, mx = Math.max(...pts.map((p) => p[1]), 1);
  const xy = pts.map((p) => ((p[0] - t0) / (t1 - t0 || 1) * W).toFixed(1) + ',' + (H - p[1] / mx * (H - 8) - 2).toFixed(1));
  return '<svg viewBox="0 0 ' + W + ' ' + H + '" preserveAspectRatio="none"><polygon points="0,' + H + ' ' + xy.join(' ') + ' ' + W + ',' + H +
    '" fill="#34d3a622"/><polyline points="' + xy.join(' ') + '" fill="none" stroke="#34d3a6" stroke-width="2.5" vector-effect="non-scaling-stroke"/></svg>';
}

function ago(ts) {
  if (!ts) return '';
  const m = Math.max(0, Math.round((Date.now() / 1000 - ts) / 60));
  if (m < 1) return 'przed chwilą';
  if (m < 60) return m + ' min temu';
  const h = Math.round(m / 60);
  return h < 24 ? h + ' godz. temu' : new Date(ts * 1000).toLocaleDateString('pl-PL', {day: 'numeric', month: 'short'});
}
$('saver').addEventListener('pointerdown', (ev) => {
  ev.preventDefault(); ev.stopPropagation();
  const n = ev.target.closest('[data-news]');
  if (n) { openReader(n.dataset.news); return; }
  setTimeout(wake, 150);
});
document.addEventListener('pointerdown', () => { touched(); presenceTouch(); if (!S.asleep) armIdle(); }, true);
/* dotyk = ktos jest w domu (najwyzej raz na minute do uslugi; tylko ekran DomHuba, nie telefon zdalnie) */
function presenceTouch() {
  if (!isKiosk() || Date.now() - (S.presTouch || 0) < 60000) return;
  S.presTouch = Date.now();
  api('/api/presence/touch', {});
}
document.addEventListener('keydown', () => { touched(); if (!S.asleep) armIdle(); }, true);

async function openReader(url) {
  const r = $('reader');
  S.reader = url;
  r.classList.add('show');
  if (S.asleep) { S.asleep = false; S.dark = false; $('saver').className = 'saver'; clearInterval(S.saverTimer); clearTimeout(S.saverOffTimer); api('/api/screen', {action: 'wake'}); }
  const it = (S.news || []).find((n) => n.link === url) || {};
  $('reader-src').textContent = (it.source || '') + (it.ts ? ' · ' + ago(it.ts) : '');
  $('reader-inner').innerHTML = '<h1>' + esc(it.title || '') + '</h1>' + (it.image ? '<img class="lead-img" src="' + esc(it.image) + '" alt="">' : '') +
    '<p style="color:var(--dim)">Wczytuję artykuł…</p>';
  $('reader-body').scrollTop = 0;
  const a = await api('/api/news/article?url=' + encodeURIComponent(url));
  if (S.reader !== url) return;
  if (!a.ok) { $('reader-inner').innerHTML += '<p class="note">' + esc(a.error || 'Nie udało się wczytać artykułu.') + '</p>'; return; }
  const img = a.image || it.image;
  $('reader-inner').innerHTML = '<h1>' + esc(a.title || it.title || '') + '</h1>' + (img ? '<img class="lead-img" src="' + esc(img) + '" alt="">' : '') +
    (a.blocks || []).map((b) => b.t === 'img' ? '<img class="in" src="' + esc(b.v) + '" alt="" loading="lazy">' : b.t === 'h' ? '<h3>' + esc(b.v) + '</h3>' : '<p>' + esc(b.v) + '</p>').join('') +
    (a.blocks && a.blocks.length ? '' : '<p class="note">Ta strona nie udostępnia treści do czytania poza przeglądarką.</p>') +
    '<p class="note">Źródło: ' + esc(a.site || it.source || '') + ' — ' + esc(url.replace(/\?.*$/, '')) + '</p>';
}
function closeReader() { S.reader = null; $('reader').classList.remove('show'); armIdle(); }
$('reader-close').addEventListener('click', closeReader);
$('reader-bigger').addEventListener('click', () => { S.readerZoom = Math.min(1.6, (S.readerZoom || 1) + 0.1); $('reader-inner').style.zoom = S.readerZoom; });
$('reader-smaller').addEventListener('click', () => { S.readerZoom = Math.max(0.8, (S.readerZoom || 1) - 0.1); $('reader-inner').style.zoom = S.readerZoom; });
async function loadNews() {
  const r = await api('/api/news');
  if (r.ok) { S.news = r.items || []; S.newsErrors = r.errors || {}; if (S.asleep) renderSaver(); renderBodies(); }
}

/* --- polaczenie ------------------------------------------------------------ */
function onState(s) {
  if (typeof kioskQr === 'function') kioskQr(s);
  S.state = s; S.stateAt = Date.now();
  $('conn').classList.toggle('ok', S.connected);
  if (s.flash && s.flash.ts > S.lastFlash) {
    const fresh = Date.now() / 1000 - s.flash.ts < 90;
    S.lastFlash = s.flash.ts;
    if (fresh) {
      if (S.asleep && s.flash.kind === 'timer') wake();
      if (s.flash.kind === 'update') { if (!S.mobile) toast(s.flash.text, 'update', true, ['Zobacz', () => openUpdates()]); }   // telefon: aktualizacje z ekranu DomHuba
      else toast(s.flash.text, s.flash.kind, s.flash.kind === 'timer');
    }
  }
  if (s.version) {
    if (S.version && S.version !== s.version) { toast('Zaktualizowano do ' + s.version + ', odświeżam panel…', 'update'); setTimeout(() => location.reload(), 1500); }
    S.version = s.version;
  }
  const u = s.update || {};
  const ub = $('btn-update');
  ub.hidden = !(u.available || u.runner === 'running' || u.runner === 'queued' || u.runner === 'error');
  ub.textContent = u.runner === 'running' || u.runner === 'queued' ? 'Aktualizuję…' : u.runner === 'error' ? 'Aktualizacja: błąd' : 'Aktualizacja';
  ub.classList.toggle('bad', u.runner === 'error');
  if (S.lastRunner === 'running' && u.runner === 'error') toast('Aktualizacja nieudana, działa poprzednia wersja', 'err', true, ['Szczegóły', () => openUpdates()]);
  S.lastRunner = u.runner || '';
  const ke = (s.key_errors || []).join(', ');
  if (ke && ke !== S.keyErrors) toast('🔑 ' + ke + ': urządzenie nie przyjmuje klucza (sparowane ponownie?)', 'err', false, ['Napraw', () => openTuya()]);
  S.keyErrors = ke;
  if (S.popup && !$('modal').hidden && Date.now() > S.holdUntil) {     // tylko czesc zywa - pola profilu zostaja pod palcem
    const live = $('dev-live'), e = resolve(S.popup);
    if (live && e) live.innerHTML = deviceLiveHtml(e); else if (!live) $('modal-body').innerHTML = deviceHtml(S.popup);
  }
  const v = s.voice && s.voice.state;
  if (S.asleep && (v === 'listening' || v === 'speaking')) wake(false);
  renderBodies();
  if (typeof renderStatusBar === 'function') renderStatusBar();
  if (typeof homeState === 'function') homeState(s);          // panel3.js: powitanie, polecenia dla ekranu, mowa na telefonie
  presenceScreen(s);
  // poczatek albo koniec nocy w trakcie wygaszacza: przejdz miedzy wygaszaczem a zgaszonym ekranem
  // (ekran wylaczony po czasie wygaszacza zostaje wylaczony do dotyku)
  if (S.asleep && !S.dark && saverMode() !== S.sleepMode) sleep();
  armIdle();
}
/* Wyjscie z domu: ekran wylaczony. Powrot: wygaszacz, panel albo dalej ciemno (⚙ → Obecność w domu). */
function presenceScreen(s) {
  const p = s.presence || {}, sc = s.screen || {};
  const home = !(p.configured && p.home === false);
  const was = S.wasHome;
  S.wasHome = home;
  if (was === undefined || was === home || !isKiosk() || sc.away_off === false) return;
  if (!home) {
    if (S.edit || S.reader) return;
    if (anyModalOpen()) closeModal();
    goDark();
  } else if (S.dark || (S.asleep && S.sleepMode === 'off')) {
    if (sc.arrive === 'panel') wake(false);
    else if (sc.arrive !== 'dark') sleep();
  }
}
async function refresh() {
  try { onState(await (await fetch('/api/state')).json()); } catch (e) { /* usluga niedostepna */ }
}
async function loadSummary() {
  if (!S.state || !S.state.energy) return;
  const r = await api('/api/energy/summary');
  if (r.ok) { S.summary = r; renderBodies(); }
}
function connect() {
  const ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws');
  ws.onopen = () => { S.connected = true; if (typeof renderStatusBar === 'function') renderStatusBar(); };
  ws.onmessage = (msg) => onState(JSON.parse(msg.data));
  ws.onclose = () => {
    S.connected = false; $('conn').classList.remove('ok');
    if (typeof renderStatusBar === 'function' && S.state) renderStatusBar();
    setTimeout(connect, 3000);
  };
  ws.onerror = () => ws.close();
}
async function init() {
  if (document.readyState === 'loading') await new Promise((r) => document.addEventListener('DOMContentLoaded', r));   // panel2.js i panel3.js juz wczytane
  S.who = await api('/api/whoami');
  if (S.who && S.who.local === false) { $('remote-badge').hidden = false; $('remote-badge').textContent = 'zdalnie'; document.body.classList.add('remote'); }
  const p = await api('/api/panel');
  S.panel = p && p.pages ? p : {version: 1, pages: [{id: 'dom', title: 'Dom', modules: []}]};
  if ([migratePanel(S.panel), migratePanel3(S.panel)].some(Boolean)) api('/api/panel', S.panel, 'PUT');
  if (typeof mobileInit === 'function') mobileInit();
  try { S.page = Math.min(Number(localStorage.getItem('domhub.page') || 0), S.panel.pages.length - 1); } catch (e) { S.page = 0; }
  const mf = await api('/api/mascot');
  S.mascotFiles = (mf && mf.files) || [];
  applyTheme();
  renderPage();
  loadNews();
  setInterval(loadNews, 300000);
  await refresh();
  await loadSummary();
  connect();
  tick();
  setInterval(tick, 1000);
  setInterval(fastTick, 100);
  setInterval(loadSummary, 30000);
  setInterval(() => { if (!S.connected) refresh(); }, 10000);
  setInterval(() => { for (const id in S.chart) S.chart[id].at = 0; renderBodies(); }, 300000);
  let rz = null;
  window.addEventListener('resize', () => { clearTimeout(rz); rz = setTimeout(() => renderBodies(true), 150); });
}
init();
