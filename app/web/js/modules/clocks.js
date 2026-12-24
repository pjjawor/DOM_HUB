/* Rysowanie zegarow i odliczania. */
import {esc} from '../core/dom.js';
import {pad} from '../core/format.js';

export const CLOCK_STYLES = [['digital', 'Jak motyw panelu'], ['bold', 'Pogrubiony (najczytelniejszy)'], ['thin', 'Cienki'],
  ['pixel', 'Pikselowy'], ['lcd', 'Wyświetlacz LCD'], ['round', 'Zaokrąglony'], ['analog', 'Wskazówkowy']];

export const CLOCK_COLORS = [['', 'Z motywu'], ['#ffffff', 'Biały'], ['#e8edf5', 'Jasnoszary'], ['#ffb547', 'Bursztyn'], ['#ffd25e', 'Żółty'],
  ['#34d3a6', 'Mięta'], ['#6aa8ff', 'Niebieski'], ['#ff8fb3', 'Róż'], ['#ff5a3c', 'Czerwony (noc)']];

export function analogSvg(sec, color) {
  const ticks = Array.from({length: 60}, (_, i) => {
    const big = i % 5 === 0;
    return '<line x1="100" y1="' + (big ? 10 : 12) + '" x2="100" y2="' + (big ? 24 : 17) + '" stroke-width="' + (big ? 5 : 2) +
      '" stroke-linecap="round" transform="rotate(' + i * 6 + ' 100 100)" opacity="' + (big ? 0.95 : 0.4) + '"/>';
  }).join('');
  return '<svg class="analog js-analog" data-sec="' + (sec ? 1 : 0) + '" viewBox="0 0 200 200" style="color:' + esc(color || 'currentColor') + '">' +
    '<circle cx="100" cy="100" r="96" fill="none" stroke="currentColor" stroke-width="3" opacity=".25"/>' +
    '<g stroke="currentColor">' + ticks + '</g>' +
    '<line class="hh" x1="100" y1="108" x2="100" y2="52" stroke="currentColor" stroke-width="9" stroke-linecap="round"/>' +
    '<line class="mm" x1="100" y1="112" x2="100" y2="28" stroke="currentColor" stroke-width="6" stroke-linecap="round"/>' +
    (sec ? '<line class="ss" x1="100" y1="118" x2="100" y2="22" stroke="var(--accent, #ffb547)" stroke-width="2.5" stroke-linecap="round"/>' : '') +
    '<circle cx="100" cy="100" r="6" fill="var(--accent, #ffb547)"/></svg>';
}

export function analogHtml(sec, color) {          // od razu z ustawionymi wskazowkami (bez mrugniecia na 12:00)
  const box = document.createElement('div');
  box.innerHTML = analogSvg(sec, color);
  analogUpdate(box.firstElementChild, new Date());
  return box.innerHTML;
}

export function analogUpdate(el, d) {
  const s = d.getSeconds(), m = d.getMinutes() + s / 60, h = (d.getHours() % 12) + m / 60;
  const set = (cls, deg) => { const l = el.querySelector('.' + cls); if (l) l.setAttribute('transform', 'rotate(' + deg.toFixed(2) + ' 100 100)'); };
  set('hh', h * 30); set('mm', m * 6); set('ss', s * 6);
}

export const WORLD_ZONES = [['Europe/London', 'Londyn'], ['Europe/Lisbon', 'Lizbona'], ['Europe/Kyiv', 'Kijów'], ['Europe/Istanbul', 'Stambuł'],
  ['Asia/Dubai', 'Dubaj'], ['Asia/Kolkata', 'Delhi'], ['Asia/Bangkok', 'Bangkok'], ['Asia/Shanghai', 'Pekin'], ['Asia/Tokyo', 'Tokio'],
  ['Australia/Sydney', 'Sydney'], ['Pacific/Auckland', 'Auckland'], ['America/Sao_Paulo', 'São Paulo'], ['America/New_York', 'Nowy Jork'],
  ['America/Chicago', 'Chicago'], ['America/Denver', 'Denver'], ['America/Los_Angeles', 'Los Angeles'], ['Pacific/Honolulu', 'Honolulu']];

export function zoneTime(tz, d) {
  try { return new Intl.DateTimeFormat('pl-PL', {timeZone: tz, hour: '2-digit', minute: '2-digit', hour12: false}).format(d); } catch (e) { return '–'; }
}

export function zoneOffsetH(tz, d) {
  try {
    const p = (z) => new Date(d.toLocaleString('en-US', {timeZone: z}));
    return Math.round((p(tz) - p(Intl.DateTimeFormat().resolvedOptions().timeZone)) / 360000) / 10;
  } catch (e) { return 0; }
}

export function zoneDay(tz, d) {
  try { return new Intl.DateTimeFormat('pl-PL', {timeZone: tz, weekday: 'short'}).format(d); } catch (e) { return ''; }
}

export function countdownParts(dateStr, timeStr) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(dateStr || '').trim());
  if (!m) return null;
  const [hh, mi] = /^\d{1,2}:\d{2}$/.test(timeStr || '') ? timeStr.split(':').map(Number) : [0, 0];
  const target = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), hh, mi);
  return {target, ms: target - new Date()};
}

export function countdownText(p) {
  if (!p) return {big: '?', small: 'Wpisz datę w ustawieniach (RRRR-MM-DD)'};
  if (p.ms <= 0) {
    const daysAgo = Math.floor(-p.ms / 86400000);
    return daysAgo === 0 ? {big: 'Dziś!', small: '🎉'} : {big: daysAgo, small: daysAgo === 1 ? 'dzień temu' : 'dni temu'};
  }
  const days = Math.floor(p.ms / 86400000), hours = Math.floor(p.ms / 3600000) % 24, mins = Math.floor(p.ms / 60000) % 60;
  if (days >= 2) return {big: days, small: 'dni · ' + hours + ' h'};
  if (days === 1) return {big: '1', small: 'dzień · ' + hours + ' h ' + mins + ' min'};
  return {big: hours + ':' + pad(mins), small: 'godzin do końca'};
}
