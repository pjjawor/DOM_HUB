/* Kalendarz: swieta w Polsce i wazne daty z powtarzaniem. */
import {S} from '../core/state.js';

function easter(y) {          // algorytm Gaussa (anonimowy gregorianski)
  const a = y % 19, b = Math.floor(y / 100), c = y % 100, d = Math.floor(b / 4), e = b % 4, f = Math.floor((b + 8) / 25);
  const g = Math.floor((b - f + 1) / 3), h = (19 * a + b - d - g + 15) % 30, i = Math.floor(c / 4), k = c % 4;
  const l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451);
  const month = Math.floor((h + l - 7 * m + 114) / 31), day = ((h + l - 7 * m + 114) % 31) + 1;
  return new Date(y, month - 1, day);
}

export function holidaysPL(y) {
  const out = {}, add = (d, n) => { out[d.getMonth() + 1 + '-' + d.getDate()] = n; };
  [[1, 1, 'Nowy Rok'], [1, 6, 'Trzech Króli'], [5, 1, 'Święto Pracy'], [5, 3, 'Święto Konstytucji 3 Maja'],
    [8, 15, 'Wniebowzięcie NMP'], [11, 1, 'Wszystkich Świętych'], [11, 11, 'Święto Niepodległości'],
    [12, 25, 'Boże Narodzenie'], [12, 26, 'Drugi dzień świąt']].forEach(([mo, d, n]) => add(new Date(y, mo - 1, d), n));
  if (y >= 2025) add(new Date(y, 11, 24), 'Wigilia');
  const e = easter(y), shift = (n) => new Date(e.getFullYear(), e.getMonth(), e.getDate() + n);
  add(e, 'Wielkanoc'); add(shift(1), 'Poniedziałek Wielkanocny'); add(shift(49), 'Zielone Świątki'); add(shift(60), 'Boże Ciało');
  return out;
}

export const DATE_REP = [['none', 'raz'], ['week', 'co tydzień'], ['2week', 'co 2 tygodnie'], ['month', 'co miesiąc'], ['year', 'co rok']];

/* najblizszy termin (Date o polnocy) albo null, gdy jednorazowy juz minal */
export function nextDate(x, today) {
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

export const leftTxt = (n) => n === 0 ? 'dziś' : n === 1 ? 'jutro' : n === 2 ? 'pojutrze' : 'za ' + n + ' dni';

export function partOfDay() { const h = new Date().getHours(); return h < 5 ? 'Dobranoc' : h < 18 ? 'Dzień dobry' : 'Dobry wieczór'; }

export function datesOf(m) {
  return ((m.config && m.config.items) || []).map((x) => { const at = nextDate(x); return at && Object.assign({}, x, {at, left: daysLeft(at)}); }).filter(Boolean).sort((a, b) => a.at - b.at);
}

export function allDates() { const l = S.panel ? S.panel.pages : []; return l.flatMap((p) => p.modules.filter((m) => m.type === 'dates').flatMap(datesOf)).sort((a, b) => a.at - b.at); }
