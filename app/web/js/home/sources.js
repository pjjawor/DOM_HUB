/* Zrodla wartosci do modulow "Wartosc", "Wskaznik" i wykresow. */
import {esc} from '../core/dom.js';
import {fmt} from '../core/format.js';
import {S} from '../core/state.js';
import {byKind, ents} from './devices.js';
import {MEAS} from './sensors.js';

export const sumDev = (uid) => (S.summary && S.summary.devices || []).find((d) => d.id === uid);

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
  cost_today: {l: 'Koszt prądu dziś', u: 'zł', d: 2, g: () => (costOf('today') || {}).zl},
  cost_month: {l: 'Koszt w tym miesiącu', u: 'zł', d: 2, g: () => (costOf('month') || {}).zl},
  cost_prev: {l: 'Koszt w poprzednim miesiącu', u: 'zł', d: 2, g: () => (costOf('prev') || {}).zl},
  cost_forecast: {l: 'Prognoza na ten miesiąc', u: 'zł', d: 0, g: () => costOf('forecast')},
  aqi: {l: 'Jakość powietrza (AQI)', u: '', d: 0, g: () => airNow().aqi},
  pm25: {l: 'Pył PM2.5', u: 'µg/m³', d: 0, g: () => airNow().pm25},
};

export function source(key) {
  if (BASE_SOURCES[key]) return BASE_SOURCES[key];
  let m = /^epw:(.+)$/.exec(key || '');
  if (m) { const k = m[1]; return {l: (sumDev(k) || {}).name || k, u: 'W', d: 0, g: () => (sumDev(k) || {}).power_w}; }
  m = /^ekwh:(.+)$/.exec(key || '');
  if (m) { const k = m[1]; return {l: ((sumDev(k) || {}).name || k) + ' dziś', u: 'kWh', d: 2, g: () => (sumDev(k) || {}).today_kwh}; }
  m = /^sens:(.+)\|(\w+)$/.exec(key || '');
  if (m) {
    const [, id, me] = m, q = MEAS[me] || {n: me, u: '', d: 0}, sn = () => ((S.state && S.state.sensors) || []).find((x) => x.id === id);
    return {l: ((sn() || {}).name || 'Czujnik') + ': ' + q.n.toLowerCase(), u: q.u || '', d: q.d || 0, g: () => { const x = sn(); return x && x.online !== false ? x.values[me] : null; }};
  }
  return {l: '?', u: '', d: 0, g: () => null};
}

export function sourceOptions() {
  const out = Object.entries(BASE_SOURCES).map(([k, v]) => [k, v.l + (v.u ? ' [' + v.u + ']' : '')]);
  for (const d of (S.summary && S.summary.devices) || []) {
    out.push(['epw:' + d.id, d.name + ': moc teraz [W]']);
    out.push(['ekwh:' + d.id, d.name + ': dziś [kWh]']);
  }
  for (const x of (S.state && S.state.sensors) || []) {
    for (const [k, v] of Object.entries(x.values)) if (typeof v === 'number') out.push(['sens:' + x.id + '|' + k, x.name + ': ' + (MEAS[k] || {n: k}).n.toLowerCase()]);
  }
  return out;
}

export function valueHtml(key, label, big) {
  const s = source(key), v = s.g();
  const d = s.d && v !== null && v !== undefined && Math.abs(v) >= 100 ? 0 : s.d;
  return '<div class="n"' + (big ? '' : '') + '>' + fmt(v, d) + '<span class="u">' + esc(s.u) + '</span></div>' +
    '<div class="l">' + esc(label || s.l) + '</div>';
}

const costOf = (k) => S.state && S.state.costs ? S.state.costs[k] : null;
export const airNow = () => (S.state && S.state.weather && S.state.weather.air) || {};
