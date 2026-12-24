/* Moduly pradu i kosztow. */
import {api} from '../core/api.js';
import {esc} from '../core/dom.js';
import {F, RANGES} from '../core/fields.js';
import {fmt, kwhPl, zl, zlPl} from '../core/format.js';
import {S} from '../core/state.js';
import {toast} from '../core/toast.js';
import {source, sourceOptions, sumDev, valueHtml} from '../home/sources.js';
import {drawChart} from './chart.js';

export function estRowHtml(x) {
  const run = x.type === 'use' && x.until;
  const st = x.type === 'use' ? (run ? 'pracuje do ' + new Date(x.until * 1000).toLocaleTimeString('pl-PL', {hour: '2-digit', minute: '2-digit'}) + ' · ≈ ' + fmt(x.power_w) + ' W' : 'wyłączone')
    : '≈ ' + fmt(x.power_w, x.power_w < 10 ? 1 : 0) + ' W średnio';
  return '<div class="est-item' + (run ? ' on' : '') + '"><span class="mb-name">' + esc(x.name) + '<small>' + esc(st) + '</small></span>' +
    (x.type === 'use' ? '<button class="btn small' + (run ? ' danger' : ' primary') + '" data-a="est-run" data-id="' + esc(x.id) + '" data-op="' + (run ? 'stop' : 'start') + '">' +
      (run ? '■ Stop' : '▶ Start') + '</button>' : '') + '</div>';
}

export async function estRun(id, op) {
  const r = await api('/api/estimates/run', {id, op});
  if (!r.ok) return toast(r.error || 'Nie udało się', 'err');
  const it = (r.manual || []).find((x) => x.id === id);
  toast(op === 'start' ? '▶ ' + (it ? it.name : '') + ': liczę zużycie do ' + new Date(r.item.until * 1000).toLocaleTimeString('pl-PL', {hour: '2-digit', minute: '2-digit'}) : '■ Zatrzymano');
}

function gaugeSvg(v, min, max, warn, txt, unit) {
  const f = v === null || v === undefined ? 0 : Math.max(0, Math.min(1, (v - min) / ((max - min) || 1))), len = 2 * Math.PI * 80 * 0.75;
  const hot = warn !== '' && warn !== undefined && warn !== null && v !== null && v !== undefined && v >= Number(warn);
  return '<svg class="gauge" viewBox="0 0 200 172"><path class="g-bg" d="M43.4 156.6A80 80 0 1 1 156.6 156.6"/><path class="g-fg' + (hot ? ' hot' : '') + '" d="M43.4 156.6A80 80 0 1 1 156.6 156.6" stroke-dasharray="' +
    (f * len).toFixed(1) + ' 1000"' + (f ? '' : ' style="opacity:0"') + '/><text x="100" y="108" class="g-n">' + esc(txt) + '</text><text x="100" y="134" class="g-u">' + esc(unit) + '</text></svg>';
}

const WEEK_D = ['pn', 'wt', 'śr', 'cz', 'pt', 'so', 'nd'];

export function weekBars(days) {
  const max = Math.max(0.01, ...days), top = days.indexOf(Math.max(...days));
  return '<div class="wk">' + days.map((d, i) => '<div class="' + (i === top ? 'top' : '') + '"><em>' + Number(d).toFixed(1).replace('.', ',') + '</em><i style="height:' + Math.round(6 + 74 * d / max) + 'px"></i><span>' + WEEK_D[i] + '</span></div>').join('') + '</div>';
}

const pctHtml = (p) => p == null ? '' : '<span class="wk-pct ' + (p > 0 ? 'warn-t' : 'ok-t') + '">' + (p === 0 ? 'tyle samo co' : Math.abs(p) + '% ' + (p > 0 ? 'więcej' : 'mniej') + ' niż') + ' tydzień wcześniej</span>';
export const repHead = (r) => '<div class="wk-sum"><b>' + kwhPl(r.kwh) + '</b>' + (r.zl != null ? '<b>' + zlPl(r.zl) + '</b>' : '') + pctHtml(r.pct) + '</div>';

export const energyModules = {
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
  cost: {
    n: 'Koszt prądu', e: '💰', desc: 'Złotówki z arkusza Google: dziś, miesiąc, prognoza, najdroższe', size: [4, 4], min: [2, 2],
    fields: [F.text('title', 'Tytuł'), F.check('forecast', 'Prognoza na cały miesiąc'), F.check('prev', 'Poprzedni miesiąc'),
      F.check('devices', 'Najdroższe urządzenia w tym miesiącu'),
      F.head('Kwoty liczy arkusz według Twojego cennika (z datami). Panel pyta arkusz co 30 minut.')],
    def: {title: 'Koszt prądu', forecast: true, prev: true, devices: true},
    render: (m, c) => {
      const k = (S.state && S.state.costs) || {};
      const head = '<h3>' + esc(m.config.title || 'Koszt prądu') + '<span class="r">' + (k.at ? 'arkusz · ' + new Date(k.at * 1000).toLocaleTimeString('pl-PL', {hour: '2-digit', minute: '2-digit'}) : '') +
        ' <button class="mini" data-a="cost-refresh" aria-label="Odśwież">↻</button></span></h3>';
      if (!k.set) return head + '<div class="empty">Arkusz Google nie jest połączony<br><small>hubctl sheet-setup</small></div>';
      if (!k.today) return head + '<div class="empty">' + (k.error ? 'Błąd arkusza: ' + esc(k.error) : 'Pytam arkusz…') + '</div>';
      let h = head + '<div class="cost-big"><span class="n">' + zl(k.today.zl) + '</span><span class="u">dziś · ' + fmt(k.today.kwh, 2) + ' kWh</span></div>';
      if (c.ph > 130) {
        h += '<div class="en-grid"><div><b>' + zl(k.month.zl) + '</b><span>ten miesiąc</span></div>' +
          (m.config.forecast !== false ? '<div><b>' + (k.forecast ? '≈ ' + zl(k.forecast, 0) : '–') + '</b><span>prognoza na miesiąc</span></div>' : '') +
          (m.config.prev !== false && c.ph > 190 ? '<div><b>' + zl(k.prev.zl) + '</b><span>poprzedni miesiąc</span></div>' : '') + '</div>';
      }
      const devs = k.devices || [];
      if (m.config.devices !== false && devs.length && c.ph > 260) {
        const rows = Math.max(1, Math.floor((c.ph - 250) / 30)), max = Math.max(...devs.map((d) => d.zl), 0.01);
        h += '<div class="bars cost-bars">' + devs.slice(0, rows).map((d) => '<div class="row"><span class="nm">' + esc(d.name) + '</span><span class="tr"><i style="width:' +
          Math.max(2, d.zl / max * 100) + '%"></i></span><span class="vv">' + zl(d.zl) + '</span></div>').join('') + '</div>';
      }
      if (k.error) h += '<div class="en-note bad-t">Ostatnie pytanie nieudane: ' + esc(k.error) + '</div>';
      else if (k.no_rate) h += '<div class="en-note warn-t">' + k.no_rate + ' godz. bez stawki w cenniku — uzupełnij arkusz „Cennik”.</div>';
      return h;
    },
  },
  /* modul "Bez czujnika": przyciski Start/Stop urzadzen recznych (pralka...) i szacowana moc teraz */
  estimates: {
    n: 'Bez czujnika', e: '🧺', desc: 'Pralka, zmywarka i inne bez gniazdka z pomiarem: Start/Stop i szacowane zużycie', size: [4, 3], min: [3, 2],
    fields: [F.text('title', 'Tytuł'), F.head('Urządzenia i wartości ustawisz w ⚙ → Szacowanie zużycia.')],
    def: {title: 'Bez czujnika'},
    render: (m) => {
      const list = (S.state && S.state.estimates) || [];
      let h = '<h3>' + esc(m.config.title || 'Bez czujnika') + '<span class="r"><button class="h-add" data-a="est-open">⚙ Ustaw</button></span></h3>';
      if (!list.length) return h + '<div class="empty">Brak urządzeń bez czujnika.<br><button class="btn primary" data-a="est-open">➕ Dodaj (np. pralkę)</button></div>';
      return h + '<div class="est-list">' + list.map(estRowHtml).join('') + '</div>';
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
  report: {
    n: 'Raport tygodniowy', e: '📊', desc: 'Ostatni pełny tydzień: ile prądu, ile złotych, co zużyło więcej', size: [4, 3], min: [3, 2],
    fields: [F.text('title', 'Tytuł')], def: {title: 'Ostatni tydzień'},
    render: (m, c) => {
      const r = (S.state || {}).report;
      return '<h3>' + esc(m.config.title || 'Ostatni tydzień') + '</h3>' + (r ? '<button class="wk-mod" data-a="report-open"><small>' + esc(r.title) + '</small>' + repHead(r) + ((c && c.ph || 0) >= 230 ? weekBars(r.days) : '') + '</button>'
        : '<div class="empty">Pierwszy raport powstanie w poniedziałek rano, po pełnym tygodniu pomiarów.</div>');
    },
  },
};
