/* Zapis liczb, kwot, czasu i odmiany slow po polsku. */

export const fmt = (n, d = 0) => (n === null || n === undefined || Number.isNaN(n)) ? '–'
  : Number(n).toLocaleString('pl-PL', {minimumFractionDigits: d, maximumFractionDigits: d});

export const pad = (n) => String(n).padStart(2, '0');

export function clockHtml(sec) {
  const d = new Date();
  return pad(d.getHours()) + ':' + pad(d.getMinutes()) + (sec ? '<span>' + pad(d.getSeconds()) + '</span>' : '');
}

export function dateText() { return new Date().toLocaleDateString('pl-PL', {weekday: 'long', day: 'numeric', month: 'long'}); }

export function mmss(s) {
  s = Math.max(0, Math.round(s));
  const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60);
  return (h ? h + ':' + pad(m) : m) + ':' + pad(s % 60);
}

export function fmtWhen(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  return isNaN(d) ? iso : d.toLocaleString('pl-PL', {day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit'});
}

export function ago(ts) {
  if (!ts) return '';
  const m = Math.max(0, Math.round((Date.now() / 1000 - ts) / 60));
  if (m < 1) return 'przed chwilą';
  if (m < 60) return m + ' min temu';
  const h = Math.round(m / 60);
  return h < 24 ? h + ' godz. temu' : new Date(ts * 1000).toLocaleDateString('pl-PL', {day: 'numeric', month: 'short'});
}

export const zl = (v, d = 2) => v === null || v === undefined ? '–' : fmt(v, Math.abs(v) >= 100 ? 0 : d) + ' zł';
export const DAYS_PL = ['pn', 'wt', 'śr', 'cz', 'pt', 'sb', 'nd'];
export const hmOf = (ts) => ts ? new Date(ts * 1000).toLocaleTimeString('pl-PL', {hour: '2-digit', minute: '2-digit'}) : '';

export function whenTxt(ts) {
  if (!ts) return 'jeszcze nie';
  const d = new Date(ts * 1000), t = new Date(), y = new Date(Date.now() - 86400000);
  return (d.toDateString() === t.toDateString() ? 'dziś' : d.toDateString() === y.toDateString() ? 'wczoraj' : d.toLocaleDateString('pl-PL', {day: 'numeric', month: 'short'})) + ' ' + hmOf(ts);
}

export const plN = (n, a, b, c) => n === 1 ? a : (n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14)) ? b : c;
export const kwhPl = (x, d = 1) => Number(x || 0).toFixed(d).replace('.', ',') + ' kWh';
export const zlPl = (x) => Number(x || 0).toFixed(2).replace('.', ',') + ' zł';
export const dayHm = (ts) => new Date(ts * 1000).toLocaleString('pl-PL', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'});
