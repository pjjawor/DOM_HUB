/* Edytor automatyzacji i scen. */
import {openAutos, openScenes} from './list.js';
import {lookOf, LOOKS, OPS, RULE_ICONS, SPEC} from './spec.js';
import {api, postOk} from '../core/api.js';
import {confirmBox, nav, navBack, navRoot, showModal} from '../core/dialog.js';
import {$, clone, esc} from '../core/dom.js';
import {DAYS_PL} from '../core/format.js';
import {oskBind, oskHtml} from '../core/keyboard.js';
import {S} from '../core/state.js';
import {bindSteppers, numStepHtml, timeStepHtml} from '../core/steppers.js';
import {toast} from '../core/toast.js';
import {MEAS, sensorsNow} from '../home/sensors.js';
import {openPresence} from '../settings/presence.js';
import {openScan} from '../settings/scan.js';

export let ED = {};           // {kind, d (szkic), windows, vars}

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

export function edRead() {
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

export function edDraw() {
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

export function openEditor(kind, item) {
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
export function editItem(kind, item) { ED.fresh = item; return nav(editScreen, kind); }

function editScreen(kind) { const it = ED.fresh; ED.fresh = null; return openEditor(kind, it); }
