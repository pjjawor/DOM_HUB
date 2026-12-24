/* Tryby swiatla: wbudowane i wlasne, swiatlo domyslne zarowki. */

export function tempName(t) { return t === null || t === undefined ? '' : t < 30 ? 'ciepła' : t < 70 ? 'neutralna' : 'zimna'; }

export const PRESETS = [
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

export const SWATCHES = ['#ff3b30', '#ff8a00', '#ffcc00', '#9be15d', '#2fd16b', '#00c7be', '#0a84ff', '#3a4dff', '#7a5cff',
  '#bf5af2', '#ff2d92', '#ffffff'];

export const presetById = (id) => PRESETS.find((p) => p.id === id);

/* Tryby przy konkretnej zarowce: najpierw jej domyslne (⭐) i jej wlasne tryby, potem lista z modulu (bez trybow innych zarowek) */
export function lightChips(e, ids) {
  const own = PRESETS.filter((p) => p.dev === e.id);
  const rest = ids.map(presetById).filter((p) => p && (!p.dev || p.dev === e.id) && !own.includes(p));
  const out = [];
  if (e.default) out.push({id: '__def', n: 'Domyślne', e: '⭐', c: e.default.color || (Number(e.default.temp) < 50 ? '#ffb547' : '#cfe3ff')});
  return out.concat(own, rest);
}

export function defaultLight(e) {
  const d = Object.assign({}, e.default || {});
  delete d.name;
  Object.keys(d).forEach((k) => { if (d[k] === null || d[k] === undefined) delete d[k]; });
  return Object.assign(d, {on: true});
}

/* Wlasne tryby (panel.json -> presets, id "u_...") dopisujemy do tablicy PRESETS, wiec od razu dzialaja
   wszedzie: szybkie tryby w module swiatla, "Szybkie tryby", przycisk "Tryb swiatla", widok na telefon. */
export function syncCustomPresets(p) {
  for (let i = PRESETS.length - 1; i >= 0; i--) if (String(PRESETS[i].id).startsWith('u_')) PRESETS.splice(i, 1);
  const off = PRESETS.findIndex((x) => x.id === 'off');
  const add = ((p && p.presets) || []).filter((x) => x && x.v);
  PRESETS.splice(off >= 0 ? off : PRESETS.length, 0, ...add);
}

export function tempLabel(t) { return t <= 12 ? 'najcieplejsza' : t < 40 ? 'ciepła' : t < 60 ? 'neutralna' : t < 88 ? 'chłodna' : 'najzimniejsza'; }

export function lightSummary(v) {
  if (!v) return 'jak ostatnio świeciła';
  return (v.brightness ? v.brightness + '% · ' : '') + (v.color ? 'kolor' : v.temp !== undefined && v.temp !== null ? 'barwa ' + tempLabel(v.temp) : '');
}

export function sameLight(a, b) {
  return a && b && Number(a.brightness || 0) === Number(b.brightness || 0) &&
    String(a.color || '') === String(b.color || '') && (a.color ? true : Number(a.temp ?? -1) === Number(b.temp ?? -1));
}

export const lightPresets = () => PRESETS.filter((p) => p.v && p.v.on !== false && (p.v.brightness || p.v.temp !== undefined || p.v.color));
