/* Dotyk i suwaki w siatce oraz w oknach; przytrzymanie kafla = ustawienia urzadzenia. */
import {refresh} from '../app/connection.js';
import {api} from '../core/api.js';
import {navRoot} from '../core/dialog.js';
import {$} from '../core/dom.js';
import {S} from '../core/state.js';
import {toast} from '../core/toast.js';
import {resolve, setDevice, setLights} from '../home/devices.js';
import {onAction} from './actions.js';
import {endDrag} from './editor.js';
import {findMod} from './layout.js';
import {openDevice} from '../settings/device.js';

function sliderTarget(el) {
  const m = findMod(el.dataset.mid);
  if (el.dataset.id) return el.dataset.id;
  if (m && m.type === 'color') return m.config.target || 'bulbs';
  return m && m.config.id;
}

async function onSlider(el) {
  const target = sliderTarget(el), v = Number(el.value);
  const body = el.dataset.a === 'bri' ? {brightness: v} : {temp: v};
  if (target === 'bulbs' || String(target).startsWith('room:')) await setLights(target, body);
  else { const e = resolve(target); if (e) await setDevice(e.id, body); }
  S.holdUntil = Date.now() + 1200;
}

export function onInput(ev) {
  const el = ev.target;
  if (el.type !== 'range') return;
  const mod = el.closest('.mod');
  S.hold = mod ? mod.dataset.mid : 'popup'; S.holdUntil = Date.now() + 10000;
  el.style.setProperty('--v', el.value + '%');
  const out = el.nextElementSibling;
  if (out) out.textContent = el.value + (el.dataset.a === 'bri' ? '%' : '');
}

export async function onChange(ev) {
  const el = ev.target;
  if (el.type === 'range') return onSlider(el);
  if (el.dataset.a === 'protect') {
    const res = await api('/api/devices/prefs', {[el.dataset.id]: {protect: el.value}}, 'PUT');
    toast(res.ok ? 'Zapisano ochronę' : 'Błąd zapisu', res.ok ? '' : 'err');
    refresh();
  }
}

let lpTimer = null, lpPos = null;

export function initInput() {
  const grid = $('grid');
  grid.addEventListener('click', onAction);
  grid.addEventListener('input', onInput);
  grid.addEventListener('change', onChange);
  $('modal-body').addEventListener('click', onAction);
  $('modal-body').addEventListener('input', onInput);
  $('modal-body').addEventListener('change', onChange);
  grid.addEventListener('pointerdown', (ev) => {
    if (S.edit) return;
    const tile = ev.target.closest('.dev-tile, .dev-head');
    if (!tile) return;
    const idEl = tile.dataset.id ? tile : tile.querySelector('[data-id]');
    if (!idEl) return;
    lpPos = [ev.clientX, ev.clientY];
    clearTimeout(lpTimer);
    lpTimer = setTimeout(() => { S.longPress = true; navRoot(openDevice, idEl.dataset.id); }, 550);
  });
  grid.addEventListener('pointermove', (ev) => {
    if (lpTimer && lpPos && Math.hypot(ev.clientX - lpPos[0], ev.clientY - lpPos[1]) > 12) { clearTimeout(lpTimer); lpTimer = null; }
  });
  ['pointerup', 'pointercancel'].forEach((n) => document.addEventListener(n, () => {
    clearTimeout(lpTimer); lpTimer = null;
    if (S.longPress) setTimeout(() => { S.longPress = false; }, 60);  // klik po przytrzymaniu nie przelacza
  }));
  grid.addEventListener('contextmenu', (ev) => ev.preventDefault());
  grid.addEventListener('pointerup', endDrag);
}
