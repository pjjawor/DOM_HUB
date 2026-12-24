/* Urzadzenia: wyszukiwanie, opis stanu, przelaczanie, pokoje. */
import {api} from '../core/api.js';
import {fmt} from '../core/format.js';
import {S} from '../core/state.js';
import {toast} from '../core/toast.js';
import {tempName} from './lights.js';
import {sensorsNow} from './sensors.js';

export function ents() {
  const list = (S.state && S.state.devices) || [];
  for (const d of list) {
    const p = S.pending.get(d.id);
    if (p) { if (p.until < Date.now() || p.on === d.on) S.pending.delete(d.id); else d.on = p.on; }
  }
  return list;
}

export function byKind(kind) {
  return ents().filter((e) => kind === 'all' || e.kind === kind).sort((a, b) => a.name.localeCompare(b.name, 'pl'));
}

export function resolve(id) {
  if (!id) return null;
  const m = /^auto:(bulb|switch):(\d+)$/.exec(id);
  if (m) return byKind(m[1])[Number(m[2])] || null;
  return ents().find((e) => e.id === id) || null;
}

export function targetIds(target) {
  if (!target || target === 'bulbs') return null;   // null = wszystkie swiatla
  if (String(target).startsWith('room:')) {
    const r = target.slice(5).trim().toLowerCase();
    return byKind('bulb').filter((e) => (e.room || '').trim().toLowerCase() === r).map((e) => e.id);
  }
  const e = resolve(target);
  return e ? [e.id] : [];
}

export function offText(e) { return e.key_error ? 'zły klucz' : 'brak prądu?'; }

export function devStatus(e) {
  if (!e.online) return offText(e);
  if (!e.on) return 'wyłączone';
  if (e.kind === 'bulb') {
    const b = e.brightness ? e.brightness + '%' : 'włączone';
    return e.mode === 'colour' ? b + ' · kolor' : b + (e.temp !== null && e.temp !== undefined ? ' · ' + tempName(e.temp) : '');
  }
  return e.power_w !== null && e.power_w !== undefined ? fmt(e.power_w, e.power_w < 10 ? 1 : 0) + ' W' : 'włączone';
}

export const lockMark = (e) => (e.protect === 'lock' ? '🔒 ' : '');

export async function setDevice(id, body) {
  const res = await api('/api/device/' + encodeURIComponent(id), body);
  if (!res.ok) toast(res.error || 'Nie udało się', 'err');
  return res;
}

export async function setLights(target, body) {
  const ids = targetIds(target);
  if (ids && !ids.length) { toast('Nie znaleziono urządzenia', 'err'); return; }
  const res = await api('/api/all', Object.assign({kind: 'bulb'}, ids ? {ids} : {}, body));
  if (!res.ok) toast('Nie wszystkie światła odpowiedziały', 'err');
}

export const PROTECT = [['none', 'Bez ochrony'], ['confirm', 'Pytaj „Na pewno?”'], ['lock', 'Zablokowane']];

export function deviceOptions(kind, withAll) {
  const out = [];
  if (withAll) out.push(['bulbs', 'Wszystkie światła']);
  const kinds = kind === 'all' ? ['bulb', 'switch'] : [kind];
  for (const k of kinds) {
    const label = k === 'bulb' ? 'żarówka' : 'gniazdko/przełącznik';
    for (let i = 0; i < 4; i++) out.push(['auto:' + k + ':' + i, 'Automatycznie: ' + (i + 1) + '. ' + label]);
  }
  for (const e of ents()) if (kind === 'all' || e.kind === kind) out.push([e.id, e.name + (e.room ? ' · ' + e.room : '')]);
  return out;
}

export const roomsNow = () => [...new Set(ents().concat(sensorsNow()).map((x) => (x.room || '').trim()).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'pl'));
export const sameRoom = (x, r) => (x.room || '').trim().toLowerCase() === String(r || '').trim().toLowerCase();

export function lightTargets() { return [['bulbs', 'Wszystkie światła']].concat(roomsNow().filter((r) => byKind('bulb').some((e) => sameRoom(e, r))).map((r) => ['room:' + r.toLowerCase(), 'Pokój: ' + r]), byKind('bulb').map((e) => [e.id, e.name])); }
