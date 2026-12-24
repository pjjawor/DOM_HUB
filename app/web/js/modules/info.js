/* Moduly informacyjne. */
import {api} from '../core/api.js';
import {navRoot} from '../core/dialog.js';
import {esc} from '../core/dom.js';
import {F} from '../core/fields.js';
import {ago, plN} from '../core/format.js';
import {I} from '../core/icons.js';
import {S} from '../core/state.js';
import {allDates, leftTxt, partOfDay} from '../home/dates.js';
import {listsNow, todoRow} from '../home/lists.js';
import {nowItems, nowTimers} from '../home/now.js';
import {listTitle} from './common.js';
import {factFor} from './facts.js';
import {renderBodies} from '../panel/render.js';
import {NOW_OK, nowRow} from '../settings/now.js';
import {openStatus, statusItems} from '../status/bar.js';

export function wifiQr(ssid, pass) { const q = (s) => String(s || '').replace(/([\\;,:"])/g, '\\$1'); return 'WIFI:T:' + (pass ? 'WPA' : 'nopass') + ';S:' + q(ssid) + ';' + (pass ? 'P:' + q(pass) + ';' : '') + ';'; }

export const infoModules = {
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
  note: {
    n: 'Notatka', e: '📝', desc: 'Własny tekst, np. lista zakupów', size: [3, 2], min: [1, 1],
    fields: [F.text('title', 'Tytuł'), F.area('text', 'Tekst'), F.num('size', 'Rozmiar tekstu (px)', 12, 80)],
    def: {title: 'Notatka', text: 'Dotknij ✎ i wpisz tekst w ustawieniach modułu.', size: 18},
    render: (m) => (m.config.title ? '<h3>' + esc(m.config.title) + '</h3>' : '') +
      '<div class="note" style="--fs:' + (Number(m.config.size) || 18) + 'px">' + esc(m.config.text) + '</div>',
  },
  alerts: {
    n: 'Na teraz', e: '🔔', desc: 'Tylko to, co wymaga uwagi: brak prądu, burza, coś długo włączone, lodówka bierze za dużo', size: [4, 3], min: [2, 1],
    fields: [F.text('title', 'Tytuł')], def: {title: 'Na teraz'},
    render: (m, c) => {
      const all = nowItems().concat(nowTimers()), fit = Math.max(1, Math.floor(((c && c.ph || 200) - 34) / 58));
      const rows = all.length > fit ? all.slice(0, Math.max(1, fit - 1)) : all;
      return '<h3>' + esc(m.config.title || 'Na teraz') + '</h3>' + (all.length ? '<div class="now-list">' + rows.map(nowRow).join('') +
        (all.length > rows.length ? '<button class="btn small" data-a="now-all">jeszcze ' + (all.length - rows.length) + ' ›</button>' : '') + '</div>' : NOW_OK);
    },
  },
  status: {
    n: 'Stan systemu', e: 'ℹ️', desc: 'Internet, urządzenia, Mochi, nasłuch, arkusz', size: [4, 3], min: [2, 2],
    fields: [], def: {},
    render: () => {
      const items = statusItems();
      return '<h3>Stan systemu</h3><div class="stat st-mod">' + items.map((x) =>
        '<div data-st="' + esc(x.id) + '"><span><i class="st-dot lv-' + x.level + '"></i>' + esc(x.label) + '</span><b class="' +
        ({ok: 'ok-t', warn: 'warn-t', bad: 'bad-t'}[x.level] || '') + '">' + esc(x.value) + '</b></div>').join('') + '</div>';
    },
    after: (el) => { el.querySelector('.st-mod').onclick = () => navRoot(openStatus); },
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
  fact: {
    n: 'Ciekawostka', e: '💡', desc: 'Co godzinę nowa ciekawostka; dotknij, żeby zmienić', size: [4, 2], min: [2, 1],
    fields: [F.text('title', 'Tytuł')], def: {title: 'Ciekawostka od Mochi'},
    render: (m) => {
      const n = (S.factN && S.factN[m.id]) ?? Math.floor(Date.now() / 3600000);
      return (m.config.title ? '<h3>' + esc(m.config.title) + '</h3>' : '') + '<div class="fact" data-a="fact-next" data-mid="' + m.id + '">' + esc(factFor(n)) + '</div>';
    },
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
};
