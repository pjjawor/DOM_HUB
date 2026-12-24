/* Moduly czasu. */
import {esc} from '../core/dom.js';
import {F} from '../core/fields.js';
import {clockHtml, dateText, mmss, pad} from '../core/format.js';
import {S} from '../core/state.js';
import {datesOf, holidaysPL, leftTxt} from '../home/dates.js';
import {deviceOptions} from '../home/devices.js';
import {analogHtml, CLOCK_COLORS, CLOCK_STYLES, countdownParts, countdownText, WORLD_ZONES, zoneDay, zoneOffsetH, zoneTime} from './clocks.js';
import {listTitle} from './common.js';

export function swNow(s) { return s.acc + (s.run ? Date.now() - s.start : 0); }

function swFmt(ms) {
  const t = Math.floor(ms / 10), cs = t % 100, s = Math.floor(t / 100) % 60, m = Math.floor(t / 6000);
  return pad(m) + ':' + pad(s) + ',' + pad(cs);
}

export function swText(s) { const t = swFmt(swNow(s)); return t.slice(0, 5) + '<span>' + t.slice(5) + '</span>'; }

export const timeModules = {
  clock: {
    n: 'Zegar', e: '🕐', desc: 'Godzina i data: kilka stylów, także wskazówkowy', size: [4, 2], min: [2, 1], flat: true,
    fields: [F.sel('style', 'Styl', CLOCK_STYLES), F.check('seconds', 'Sekundy'), F.check('date', 'Data'), F.sel('color', 'Kolor cyfr', CLOCK_COLORS)],
    def: {style: 'digital', seconds: true, date: true, color: ''},
    render: (m, c) => {
      const st = m.config.style || 'digital', sec = m.config.seconds !== false, date = m.config.date !== false;
      if (st === 'analog') {
        const size = Math.max(60, Math.min(c.ph - (date ? 34 : 6), c.pw - 8));
        return '<div class="clock clk-analog"><div style="width:' + size + 'px;height:' + size + 'px">' + analogHtml(sec, m.config.color) + '</div>' +
          (date ? '<div class="d js-date">' + dateText() + '</div>' : '') + '</div>';
      }
      const k = st === 'bold' || st === 'round' ? 3.0 : st === 'lcd' ? 2.6 : 3.4;
      const fs = Math.max(34, Math.min(c.ph * (date ? 0.62 : 0.85), c.pw / k));
      return '<div class="clock clk-' + st + '" style="--fs:' + Math.round(fs) + 'px' + (m.config.color ? ';color:' + esc(m.config.color) : '') + '">' +
        '<div class="t js-clock" data-sec="' + (sec ? 1 : 0) + '">' + clockHtml(sec) + '</div>' +
        (date ? '<div class="d js-date">' + dateText() + '</div>' : '') + '</div>';
    },
  },
  worldclock: {
    n: 'Zegary świata', e: '🌍', desc: 'Godzina w innych miastach', size: [4, 3], min: [2, 2],
    fields: [F.text('title', 'Tytuł'), F.multi('zones', 'Miasta', WORLD_ZONES)],
    def: {title: 'Zegary świata', zones: ['Europe/London', 'America/New_York', 'Asia/Tokyo']},
    render: (m, c) => {
      const zones = (m.config.zones || []).filter((z) => WORLD_ZONES.some(([k]) => k === z));
      const d = new Date();
      const head = m.config.title ? '<h3>' + esc(m.config.title) + '</h3>' : '';
      if (!zones.length) return head + '<div class="empty">Wybierz miasta w ustawieniach modułu</div>';
      const rows = Math.max(1, Math.floor((c.ph - (m.config.title ? 30 : 0)) / 54));
      return head + '<div class="wclock">' + zones.slice(0, rows).map((z) => {
        const off = zoneOffsetH(z, d), name = WORLD_ZONES.find(([k]) => k === z)[1];
        return '<div><span class="nm">' + esc(name) + '<small>' + (off === 0 ? 'jak u nas' : (off > 0 ? '+' : '') + String(off).replace('.', ',') + ' h') +
          ' · ' + esc(zoneDay(z, d)) + '</small></span><b class="js-wc" data-tz="' + esc(z) + '">' + zoneTime(z, d) + '</b></div>';
      }).join('') + '</div>';
    },
  },
  calendar: {
    n: 'Kalendarz', e: '📅', desc: 'Miesiąc z dzisiejszym dniem i świętami', size: [4, 4], min: [3, 3],
    fields: [F.check('holidays', 'Święta (dni wolne)'), F.check('week', 'Numer tygodnia')], def: {holidays: true, week: true},
    render: (m) => {
      const d = new Date(), y = d.getFullYear(), mo = d.getMonth(), hol = m.config.holidays !== false ? holidaysPL(y) : {};
      const first = new Date(y, mo, 1), startDow = (first.getDay() + 6) % 7, days = new Date(y, mo + 1, 0).getDate();
      const title = d.toLocaleDateString('pl-PL', {month: 'long', year: 'numeric'});
      const onejan = new Date(y, 0, 4), wk = 1 + Math.round(((d - onejan) / 86400000 - 3 + ((onejan.getDay() + 6) % 7)) / 7);
      let cells = '';
      for (let i = 0; i < startDow; i++) cells += '<i></i>';
      for (let dd = 1; dd <= days; dd++) {
        const dow = (startDow + dd - 1) % 7, h = hol[(mo + 1) + '-' + dd];
        cells += '<i class="' + (dd === d.getDate() ? 'today ' : '') + (dow >= 5 || h ? 'free' : '') + '"' + (h ? ' title="' + esc(h) + '"' : '') + '>' + dd + '</i>';
      }
      const next = Object.entries(hol).map(([k, n]) => { const [mm, dd] = k.split('-').map(Number); return [new Date(y, mm - 1, dd), n]; })
        .filter(([dt]) => dt >= new Date(y, mo, d.getDate())).sort((a, b) => a[0] - b[0])[0];
      return '<h3 class="cap">' + esc(title) + (m.config.week !== false ? '<span class="r">tydzień ' + wk + '</span>' : '') + '</h3>' +
        '<div class="cal"><b>Pn</b><b>Wt</b><b>Śr</b><b>Cz</b><b>Pt</b><b class="free">So</b><b class="free">Nd</b>' + cells + '</div>' +
        (next && m.config.holidays !== false ? '<div class="cal-next">' + (next[0].toDateString() === d.toDateString() ? 'Dziś: ' : 'Najbliższe święto: ') +
          '<b>' + esc(next[1]) + '</b> · ' + next[0].toLocaleDateString('pl-PL', {day: 'numeric', month: 'long'}) + '</div>' : '');
    },
  },
  countdown: {
    n: 'Odliczanie', e: '⏳', desc: 'Ile dni zostało do ważnej daty', size: [3, 2], min: [2, 1],
    fields: [F.text('title', 'Do czego'), F.text('date', 'Data', 'RRRR-MM-DD, np. 2026-12-24'), F.text('time', 'Godzina (opcjonalnie)', 'GG:MM')],
    def: {title: 'Do świąt', date: new Date().getFullYear() + '-12-24', time: ''},
    render: (m, c) => {
      const t = countdownText(countdownParts(m.config.date, m.config.time));
      return '<div class="cdown js-cdown" data-date="' + esc(m.config.date || '') + '" data-time="' + esc(m.config.time || '') + '">' +
        '<div class="l">' + esc(m.config.title || 'Odliczanie') + '</div><div class="n" style="--fs:' + Math.round(Math.max(28, Math.min(c.ph * 0.5, c.pw / 3.5))) +
        'px">' + esc(String(t.big)) + '</div><div class="s">' + esc(t.small) + '</div></div>';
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
};
