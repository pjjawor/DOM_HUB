/* Polaczenie z usluga: stan przez WebSocket, podsumowanie pradu. */
import {homeState, presenceScreen} from './home_state.js';
import {api} from '../core/api.js';
import {$} from '../core/dom.js';
import {S} from '../core/state.js';
import {toast} from '../core/toast.js';
import {resolve} from '../home/devices.js';
import {renderBodies} from '../panel/render.js';
import {armIdle, saverMode, sleep, wake} from '../saver/screen.js';
import {deviceHtml, deviceLiveHtml} from '../settings/device.js';
import {openTuya} from '../settings/tuya.js';
import {kioskQr} from '../settings/tuya_qr.js';
import {openUpdates} from '../settings/updates.js';
import {renderStatusBar} from '../status/bar.js';

function onState(s) {
  kioskQr(s);
  S.state = s; S.stateAt = Date.now();
  $('conn').classList.toggle('ok', S.connected);
  if (s.flash && s.flash.ts > S.lastFlash) {
    const fresh = Date.now() / 1000 - s.flash.ts < 90;
    S.lastFlash = s.flash.ts;
    if (fresh) {
      if (S.asleep && s.flash.kind === 'timer') wake();
      if (s.flash.kind === 'update') { if (!S.mobile) toast(s.flash.text, 'update', true, ['Zobacz', () => openUpdates()]); }   // telefon: aktualizacje z ekranu DomHuba
      else toast(s.flash.text, s.flash.kind, s.flash.kind === 'timer');
    }
  }
  if (s.version) {
    if (S.version && S.version !== s.version) { toast('Zaktualizowano do ' + s.version + ', odświeżam panel…', 'update'); setTimeout(() => location.reload(), 1500); }
    S.version = s.version;
  }
  const u = s.update || {};
  const ub = $('btn-update');
  ub.hidden = !(u.available || u.runner === 'running' || u.runner === 'queued' || u.runner === 'error');
  ub.textContent = u.runner === 'running' || u.runner === 'queued' ? 'Aktualizuję…' : u.runner === 'error' ? 'Aktualizacja: błąd' : 'Aktualizacja';
  ub.classList.toggle('bad', u.runner === 'error');
  if (S.lastRunner === 'running' && u.runner === 'error') toast('Aktualizacja nieudana, działa poprzednia wersja', 'err', true, ['Szczegóły', () => openUpdates()]);
  S.lastRunner = u.runner || '';
  const ke = (s.key_errors || []).join(', ');
  if (ke && ke !== S.keyErrors) toast('🔑 ' + ke + ': urządzenie nie przyjmuje klucza (sparowane ponownie?)', 'err', false, ['Napraw', () => openTuya()]);
  S.keyErrors = ke;
  if (S.popup && !$('modal').hidden && Date.now() > S.holdUntil) {     // tylko czesc zywa - pola profilu zostaja pod palcem
    const live = $('dev-live'), e = resolve(S.popup);
    if (live && e) live.innerHTML = deviceLiveHtml(e); else if (!live) $('modal-body').innerHTML = deviceHtml(S.popup);
  }
  const v = s.voice && s.voice.state;
  if (S.asleep && (v === 'listening' || v === 'speaking')) wake(false);
  renderBodies();
  renderStatusBar();
  homeState(s);          // powitanie, polecenia dla ekranu, mowa na telefonie
  presenceScreen(s);
  // poczatek albo koniec nocy w trakcie wygaszacza: przejdz miedzy wygaszaczem a zgaszonym ekranem
  // (ekran wylaczony po czasie wygaszacza zostaje wylaczony do dotyku)
  if (S.asleep && !S.dark && saverMode() !== S.sleepMode) sleep();
  armIdle();
}

export async function refresh() {
  try { onState(await (await fetch('/api/state')).json()); } catch (e) { /* usluga niedostepna */ }
}

export async function loadSummary() {
  if (!S.state || !S.state.energy) return;
  const r = await api('/api/energy/summary');
  if (r.ok) { S.summary = r; renderBodies(); }
}

export function connect() {
  const ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws');
  ws.onopen = () => { S.connected = true; renderStatusBar(); };
  ws.onmessage = (msg) => onState(JSON.parse(msg.data));
  ws.onclose = () => {
    S.connected = false; $('conn').classList.remove('ok');
    if (S.state) renderStatusBar();
    setTimeout(connect, 3000);
  };
  ws.onerror = () => ws.close();
}
