/* Okno jednego urzadzenia: sterowanie i profil. */
import {refresh} from '../app/connection.js';
import {api} from '../core/api.js';
import {closeModal, confirmBox, nav, showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {fmt} from '../core/format.js';
import {I} from '../core/icons.js';
import {oskBind, oskHtml} from '../core/keyboard.js';
import {S} from '../core/state.js';
import {toast} from '../core/toast.js';
import {lockMark, offText, PROTECT, resolve, setDevice} from '../home/devices.js';
import {lightPresets, lightSummary, presetById, PRESETS, sameLight} from '../home/lights.js';
import {lightHtml} from '../modules/lights.js';
import {openLightModes, openPresetEdit, savePanelPresets} from './light_modes.js';

export function deviceLiveHtml(e) {
  let h = '';
  if (e.kind === 'bulb') {
    h += lightHtml({id: 'popup', config: {id: e.id, temp: true, presets: true, colors: true, list: PRESETS.map((p) => p.id)}}, {pw: 760, ph: 330});
  } else {
    const d = (S.summary && S.summary.devices || []).find((x) => x.id === (e.uid || 'tuya:' + e.device));
    h += '<div class="dev-head"><div class="dev-ico plug' + (e.on ? ' on' : '') + '">' + I.plug + '</div><div class="dev-text"><div class="dev-name">' +
      esc(e.name) + '</div><div class="dev-st">' + lockMark(e) + esc(e.online ? (e.on ? 'włączone' : 'wyłączone') : offText(e)) +
      '</div></div><button class="switch teal' + (e.on ? ' on' : '') + '" data-a="toggle" data-id="' + esc(e.id) + '" aria-label="Przełącz"></button></div>';
    h += '<div class="vals" style="--vc:3;margin-top:14px"><div><div class="n">' + fmt(e.power_w, e.power_w < 10 ? 1 : 0) + '<span class="u">W</span></div><div class="l">moc teraz</div></div>' +
      '<div><div class="n">' + fmt(d && d.today_kwh, 2) + '<span class="u">kWh</span></div><div class="l">dziś</div></div>' +
      '<div><div class="n">' + fmt(d && d.baseline_w, 1) + '<span class="u">W</span></div><div class="l">stałe zużycie</div></div></div>';
  }
  return h;
}

export function deviceHtml(id) {
  const e = resolve(id);
  if (!e) return '<div class="empty">Urządzenie zniknęło</div>';
  return '<div id="dev-live">' + deviceLiveHtml(e) + '</div>' + deviceProfileHtml(e);
}

export function openDevice(id) {
  const e = resolve(id);
  if (!e) return;
  S.popup = e.id;
  showModal(e.name + (e.room ? ' · ' + e.room : ''), deviceHtml(e.id), deviceProfileFoot(e));
  deviceProfileBind(e);
}

/* Okno urzadzenia (⚙ na module zarowki, przytrzymanie kafla): profil tego urzadzenia - domyslne swiatlo po zapaleniu,
   wlasne tryby tylko tej zarowki, nazwa i pokoj dla glosu, ochrona. Ogolne tryby (dla wszystkich) zostaja w
   ⚙ -> Tryby i domyslne swiatla. */
function curLight(e) { return {brightness: e.brightness, temp: e.mode === 'colour' ? null : e.temp, color: e.mode === 'colour' ? e.color : null}; }

function defaultOptions(e) {
  const d = e.default, all = lightPresets(), own = all.filter((p) => p.dev === e.id), gen = all.filter((p) => !p.dev);
  const match = d ? (own.concat(gen)).find((p) => sameLight(p.v, d)) : null;
  const o = (p) => '<option value="' + esc(p.id) + '"' + (match && match.id === p.id ? ' selected' : '') + '>' + esc(p.e + ' ' + p.n + ' (' + lightSummary(p.v) + ')') + '</option>';
  let h = '<option value="">— jak ostatnio świeciła —</option>';
  if (d && !match) h += '<option value="__keep" selected>' + esc('⭐ ' + (d.name ? d.name + ' — ' : 'Własne — ') + lightSummary(d)) + '</option>';
  if (e.on) h += '<option value="__now">' + esc('💡 Obecne światło: ' + lightSummary(curLight(e))) + '</option>';
  if (own.length) h += '<optgroup label="Tryby tej żarówki">' + own.map(o).join('') + '</optgroup>';
  h += '<optgroup label="Wszystkie tryby">' + gen.map(o).join('') + '</optgroup>';
  return h;
}

function deviceProfileHtml(e) {
  let h = '<div class="dev-prof" id="dev-prof">';
  if (e.kind === 'bulb') {
    const own = (S.panel.presets || []).filter((p) => p.dev === e.id);
    h += '<h4 class="sub">Domyślne tej żarówki</h4><div class="form">' +
      '<label for="dp-def">Po zapaleniu</label><select id="dp-def">' + defaultOptions(e) + '</select>' +
      '<span></span><label class="chk"><input type="checkbox" id="dp-pow"' + (e.default_power ? ' checked' : '') + '> także po włączeniu prądu (wyłącznikiem na ścianie)</label>' +
      '<div class="help">Żarówka dostaje to światło przy każdym zapaleniu: z panelu, telefonu, głosem i minutnikiem. Na module świeci jako „⭐ Domyślne”.</div></div>' +
      '<h4 class="sub">Tryby tej żarówki</h4><div class="my-modes">' + (own.length ? own.map((p) => '<div class="mm-row"><span class="e" style="background:' + esc(p.c) + '33">' + esc(p.e) +
        '</span><span class="mm-t"><b>' + esc(p.n) + '</b><small>' + esc(lightSummary(p.v)) + '</small></span>' +
        '<button class="btn small" data-dp-try="' + esc(p.id) + '">Wypróbuj</button><button class="btn small" data-dp-edit="' + esc(p.id) + '">Edytuj</button>' +
        '<button class="btn small danger" data-dp-del="' + esc(p.id) + '">Usuń</button></div>').join('')
        : '<p class="muted small">Brak — dodaj tryb, który ma być tylko przy tej żarówce (pokaże się na jej module, nie przy innych).</p>') +
      '<div class="def-btns"><button class="btn small" data-dp-new="1">＋ Nowy tryb dla tej żarówki</button>' +
      (e.on ? '<button class="btn small" data-dp-snap="1">⭐ Zapisz obecne światło jako tryb</button>' : '') + '</div></div>';
  }
  h += '<h4 class="sub">Nazwa i ochrona</h4><div class="form">' +
    '<label for="dp-name">Nazwa</label><input type="text" id="dp-name" data-osk value="' + esc(e.name) + '" maxlength="40">' +
    '<label for="dp-room">Pokój</label><input type="text" id="dp-room" data-osk value="' + esc(e.room || '') + '" placeholder="np. Pokój" maxlength="30">' +
    '<span></span><div class="help">Nazwą i pokojem mówisz do Mochi: „zgaś ' + esc((e.name || '').toLowerCase()) + '”, „zgaś światło w pokoju”.</div>' +
    '<label for="dp-prot">Ochrona</label><select id="dp-prot">' + PROTECT.map(([k, l]) => '<option value="' + k + '"' + (k === e.protect ? ' selected' : '') + '>' + esc(l) + '</option>').join('') + '</select>' +
    '<span></span><div class="help">„Pytaj” działa też głosem: Mochi najpierw zapyta „Czy na pewno…?” i przełączy dopiero po „tak”.</div></div>' + oskHtml() + '</div>';
  return h;
}

function deviceProfileFoot(e) {
  return (e.kind === 'bulb' ? '<button class="btn" id="dp-modes">💡 Wszystkie tryby…</button>' : '') + '<span style="flex:1"></span>' +
    '<button class="btn" data-close>Zamknij</button><button class="btn primary" id="dp-save">Zapisz</button>';
}

function deviceProfileBind(e) {
  const box = $('dev-prof');
  if (!box) return;
  oskBind(box, true);
  box.addEventListener('click', async (ev) => {
    const tr = ev.target.closest('[data-dp-try]'), ed = ev.target.closest('[data-dp-edit]'), del = ev.target.closest('[data-dp-del]');
    const nw = ev.target.closest('[data-dp-new]'), snap = ev.target.closest('[data-dp-snap]');
    if (tr) { const p = presetById(tr.dataset.dpTry); if (p) setDevice(e.id, p.v); return; }
    if (ed) return nav(openPresetEdit, (S.panel.presets || []).find((p) => p.id === ed.dataset.dpEdit), {dev: e.id});
    if (nw) return nav(openPresetEdit, null, {dev: e.id});
    if (snap) {
      const cur = resolve(e.id) || e;
      return nav(openPresetEdit, null, {dev: e.id, v: Object.assign({on: true}, cur.mode === 'colour' ? {brightness: cur.brightness, color: cur.color} : {brightness: cur.brightness, temp: cur.temp})});
    }
    if (del) {
      const id = del.dataset.dpDel, p = (S.panel.presets || []).find((x) => x.id === id);
      return confirmBox('Usunąć tryb „' + ((p || {}).n || '') + '”?', async () => {
        await savePanelPresets((S.panel.presets || []).filter((x) => x.id !== id));
        openDevice(e.id);
      });
    }
  });
  if ($('dp-modes')) $('dp-modes').onclick = () => nav(openLightModes);
  $('dp-save').onclick = async () => {
    const cur = resolve(e.id) || e, body = {name: $('dp-name').value.trim() || cur.name, room: $('dp-room').value.trim(), protect: $('dp-prot').value};
    if (cur.kind === 'bulb') {
      const v = $('dp-def').value;
      body.default_power = $('dp-pow').checked;
      if (v === '__now') body.default = Object.assign(curLight(cur), {name: 'Obecne'});
      else if (v !== '__keep') { const p = v ? presetById(v) : null; body.default = p ? Object.assign({}, p.v, {name: p.n}) : null; }
      if (body.default) delete body.default.on;
    }
    const res = await api('/api/devices/prefs', {[e.id]: body}, 'PUT');
    toast(res.ok ? 'Zapisano ustawienia: ' + body.name : 'Błąd zapisu: ' + (res.error || ''), res.ok ? '' : 'err');
    if (res.ok) { closeModal(); refresh(); }
  };
}
