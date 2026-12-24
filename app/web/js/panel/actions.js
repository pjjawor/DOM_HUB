/* Akcje dotyku. */
import {refresh} from '../app/connection.js';
import {openAutos, openScenes} from '../automations/list.js';
import {api, postOk} from '../core/api.js';
import {confirmBox, nav, navRoot} from '../core/dialog.js';
import {$} from '../core/dom.js';
import {F} from '../core/fields.js';
import {openForm} from '../core/form.js';
import {S} from '../core/state.js';
import {toast} from '../core/toast.js';
import {byKind, offText, resolve, sameRoom, setDevice, setLights, targetIds} from '../home/devices.js';
import {defaultLight, presetById} from '../home/lights.js';
import {estRun} from '../modules/energy.js';
import {petMochi} from '../modules/mochi.js';
import {swNow} from '../modules/time.js';
import {findMod} from './layout.js';
import {goPage} from './pages.js';
import {renderBodies} from './render.js';
import {openReader} from '../saver/reader.js';
import {openBackup} from '../settings/backup.js';
import {openBattery} from '../settings/battery.js';
import {openDates} from '../settings/dates.js';
import {openDevice} from '../settings/device.js';
import {openEstimates} from '../settings/estimates.js';
import {openLightModes} from '../settings/light_modes.js';
import {NOW_GO, nowOp, openNow} from '../settings/now.js';
import {openPresence} from '../settings/presence.js';
import {openProtect} from '../settings/protect.js';
import {openReport} from '../settings/report.js';
import {openScan} from '../settings/scan.js';
import {openSensors} from '../settings/sensors.js';
import {openTuya} from '../settings/tuya.js';
import {openWarnings} from '../settings/warnings.js';

export function toggle(id) {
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

/* Akcje dotyku: element z data-a="nazwa" wywoluje ACTIONS[nazwa](element). Nowa akcja = wpis tutaj. */
const lightsOn = (filter) => byKind('bulb').some((e) => e.on && filter(e));
const isAny = () => true;
const windowAction = (fn) => () => navRoot(fn);

async function runPreset(t) {
  if (t.dataset.p === '__def') {
    const e = resolve(t.dataset.t);
    if (e && e.default) { t.classList.add('on'); await setDevice(e.id, defaultLight(e)); }
    return;
  }
  const p = presetById(t.dataset.p);
  if (p) { t.classList.add('on'); await setLights(t.dataset.t, p.v); }
}

function pickColor(t) {
  const target = t.dataset.id || (findMod(t.dataset.mid) || {config: {}}).config.target || 'bulbs', body = {color: t.dataset.c, on: true};
  if (target === 'bulbs') return setLights('bulbs', body);
  const e = resolve(target);
  return e && setDevice(e.id, body);
}

function customTimer(t) {
  const m = findMod(t.dataset.mid);
  openForm('Własny minutnik', [F.num('min', 'Minuty', 1, 1440), F.text('label', 'Nazwa')], {min: 20, label: ''}, (v) => {
    startTimer(Number(v.min) || 1, {config: Object.assign({}, m ? m.config : {}, v.label ? {label: v.label} : {})});
  });
}

function stopwatch(t) {
  const s = S.sw[t.dataset.mid] || (S.sw[t.dataset.mid] = {acc: 0, start: 0, run: false, laps: []});
  if (t.dataset.op === 'toggle') { if (s.run) { s.acc += Date.now() - s.start; s.run = false; } else { s.start = Date.now(); s.run = true; } }
  else if (t.dataset.op === 'lap') s.laps.push(swNow(s));
  else Object.assign(s, {acc: 0, start: 0, run: false, laps: []});
  renderBodies(true);
}

async function listenNow() {
  const r = await api('/api/voice/listen', {});
  if (!r.ok && r.error) toast(r.error, 'err');
}

async function refreshCosts() {
  toast('Pytam arkusz o koszty…');
  const r = await api('/api/costs/refresh', {});
  if (r && r.ok === false && r.error) toast(r.error, 'err');
}

function nextFact(t) {
  const id = t.dataset.mid;
  S.factN = S.factN || {};
  S.factN[id] = (S.factN[id] ?? Math.floor(Date.now() / 3600000)) + 1;
  renderBodies(true);
}

async function runScene(t) {
  t.classList.add('run');
  const r = await postOk('/api/automations/' + t.dataset.id + '/run', {});
  if (r.ok) toast('🎭 ' + (r.name || 'Scena'));
}

function dimToggle(t) {
  const ids = targetIds(t.dataset.t);
  return setLights(t.dataset.t, {on: !lightsOn((e) => !ids || ids.includes(e.id))});
}

function addToList(t) {
  openForm(t.dataset.l === 'zakupy' ? 'Dopisz do zakupów' : 'Dopisz zadanie', [F.text('text', 'Co?', 'kilka rzeczy oddziel przecinkami')], {text: ''},
    (v) => v.text.trim() && postOk('/api/lists/' + t.dataset.l, {text: v.text}));
}

function openNowItem(t) {
  const f = NOW_GO[t.dataset.go];
  if (f) return $('modal').hidden ? navRoot(f) : nav(f);
}

const ACTIONS = {
  // urzadzenia i swiatlo
  toggle: (t) => toggle(t.dataset.id), 'dev-open': (t) => navRoot(openDevice, t.dataset.id), 'add-dev': windowAction(openTuya),
  preset: runPreset, color: pickColor, 'def-more': () => openLightModes(), 'dim-toggle': dimToggle,
  'mb-lights': () => setLights('bulbs', {on: !lightsOn(isAny)}),
  'room-lights': (t) => setLights('room:' + t.dataset.r, {on: !lightsOn((e) => sameRoom(e, t.dataset.r))}), 'p3-rooms': windowAction(openProtect),
  // czas
  timer: (t) => startTimer(Number(t.dataset.min), findMod(t.dataset.mid)), 'timer-custom': customTimer,
  tm: (t) => api('/api/timers/' + t.dataset.t + '/' + t.dataset.op, {}), sw: stopwatch, 'dates-open': (t) => navRoot(openDates, t.dataset.mid),
  // prad
  range: (t) => { S.chartRange[t.dataset.mid] = t.dataset.r; renderBodies(true); }, 'cost-refresh': refreshCosts,
  'est-open': windowAction(openEstimates), 'est-run': (t) => estRun(t.dataset.id, t.dataset.op), 'report-open': windowAction(openReport),
  // automatyzacje, sceny, listy
  button: (t) => { const m = findMod(t.dataset.mid); return m && runButton(m); }, 'scene-run': runScene,
  'auto-toggle': (t) => postOk('/api/automations/' + t.dataset.id + '/enable', {on: t.dataset.on === '1'}),
  'autos-open': windowAction(openAutos), 'scenes-open': windowAction(openScenes), 'scan-open': windowAction(openScan),
  'sensors-open': windowAction(openSensors), 'presence-open': windowAction(openPresence), 'todo-add': addToList,
  'todo-tick': (t) => postOk('/api/lists/' + t.dataset.l, {op: 'toggle', id: t.dataset.id}), 'todo-clean': (t) => postOk('/api/lists/' + t.dataset.l, {op: 'clear_done'}),
  // Mochi, wiadomosci, "Na teraz"
  mic: listenNow, mochi: petMochi, news: (t) => openReader(t.dataset.url), 'fact-next': nextFact, 'banner-clear': () => api('/api/banner/clear', {}),
  'now-open': openNowItem, 'now-dismiss': (t) => nowOp('dismiss', {id: t.dataset.id}), 'now-all': windowAction(openNow),
  'battery-open': windowAction(openBattery), 'backup-open': windowAction(openBackup), 'warnings-open': windowAction(openWarnings),
};

export function onAction(ev) {
  if (S.edit) return;
  if (S.longPress) { S.longPress = false; ev.preventDefault(); return; }
  const t = ev.target.closest('[data-a]');
  if (!t || t.tagName === 'INPUT') return;
  const run = ACTIONS[t.dataset.a];
  if (run) return run(t, ev);
}
