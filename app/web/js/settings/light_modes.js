/* Tryby i domyslne swiatla. */
import {refresh} from '../app/connection.js';
import {api} from '../core/api.js';
import {closeModal, confirmBox, nav, navBack, navRoot, showModal} from '../core/dialog.js';
import {$, clone, esc} from '../core/dom.js';
import {oskBind, oskHtml} from '../core/keyboard.js';
import {S} from '../core/state.js';
import {toast} from '../core/toast.js';
import {byKind, resolve, setDevice, setLights} from '../home/devices.js';
import {lightPresets, lightSummary, presetById, sameLight, SWATCHES, syncCustomPresets, tempLabel} from '../home/lights.js';
import {renderBodies} from '../panel/render.js';
import {openDevice} from './device.js';

const LIGHT_EMOJI = ['⭐', '💡', '☀️', '🕯️', '📖', '🛋️', '🎬', '🌙', '🌅', '🔥', '❄️', '❤️', '🌿', '💜', '🧘', '🍽️'];

export async function savePanelPresets(list) {
  S.panel.presets = list;
  if (S.draft) S.draft.presets = clone(list);
  const res = await api('/api/panel', S.panel, 'PUT');
  if (res && res.ok && res.panel) S.panel.presets = res.panel.presets;
  syncCustomPresets(S.panel);
  renderBodies(true);
  return res;
}

export async function openLightModes(msg) {
  S.popup = null;                       // okno urzadzenia nie moze nadpisac tego okna przy odswiezeniu
  const bulbs = byKind('bulb');
  const custom = (S.panel.presets || []);
  const opt = (e) => {
    const d = e.default, match = d ? lightPresets().filter((p) => !p.dev || p.dev === e.id).find((p) => sameLight(p.v, d)) : null;
    let o = '<option value="">— jak ostatnio świeciła —</option>' + lightPresets().filter((p) => !p.dev || p.dev === e.id).map((p) => '<option value="' + esc(p.id) + '"' +
      (match && match.id === p.id ? ' selected' : '') + '>' + esc(p.e + ' ' + p.n + ' (' + lightSummary(p.v) + ')') + '</option>').join('');
    if (d && !match) o += '<option value="__cur" selected>' + esc('Własne: ' + (d.name ? d.name + ' — ' : '') + lightSummary(d)) + '</option>';
    return o;
  };
  let h = (msg || '') + '<div class="info-box">Tryb to zapisane światło: jasność i barwa (albo kolor). Tutaj są tryby dla wszystkich żarówek; jedną żarówkę ' +
    '(jej domyślne i tryby tylko dla niej) ustawisz też przyciskiem ⚙ na jej module. Ustawienie domyślne żarówka dostaje przy każdym ' +
    'zapaleniu — z panelu, telefonu, głosem i minutnikiem.</div>';
  h += '<h4>Domyślnie po zapaleniu</h4>';
  h += bulbs.length ? '<div class="def-list">' + bulbs.map((e) => '<div class="def-row"><b>' + esc(e.name) + '</b><select data-defsel="' + esc(e.id) + '">' + opt(e) +
    '</select><label class="def-pow"><input type="checkbox" data-defpow="' + esc(e.id) + '"' + (e.default_power ? ' checked' : '') + '> także po włączeniu prądu przełącznikiem</label></div>').join('') + '</div>'
    : '<p class="muted">Brak żarówek.</p>';
  h += '<h4>Twoje tryby</h4><div class="my-modes">' + (custom.length ? custom.map((p) => '<div class="mm-row"><span class="e" style="background:' + esc(p.c) + '33">' + esc(p.e) +
    '</span><span class="mm-t"><b>' + esc(p.n) + '</b><small>' + esc(lightSummary(p.v)) + (p.dev ? ' · tylko ' + esc((resolve(p.dev) || {name: 'jednej żarówki'}).name) : '') + '</small></span>' +
    '<button class="btn small" data-mm-try="' + esc(p.id) + '">Wypróbuj</button><button class="btn small" data-mm-edit="' + esc(p.id) + '">Edytuj</button>' +
    '<button class="btn small danger" data-mm-del="' + esc(p.id) + '">Usuń</button></div>').join('') : '<p class="muted">Nie masz jeszcze własnych trybów.</p>') + '</div>';
  showModal('Tryby i domyślne światła', h, '<button class="btn" id="mm-new">+ Nowy tryb</button><span style="flex:1"></span>' +
    '<button class="btn" data-close>Zamknij</button><button class="btn primary" id="def-save">Zapisz domyślne</button>');
  $('mm-new').onclick = () => nav(openPresetEdit, null);
  $('modal-body').onclick = async (ev) => {
    const ed = ev.target.closest('[data-mm-edit]'), del = ev.target.closest('[data-mm-del]'), tr = ev.target.closest('[data-mm-try]');
    if (ed) return nav(openPresetEdit, custom.find((p) => p.id === ed.dataset.mmEdit));
    if (tr) { const p = presetById(tr.dataset.mmTry); if (p) (p.dev ? setDevice(p.dev, p.v) : setLights('bulbs', p.v)); return; }
    if (del) {
      const id = del.dataset.mmDel;
      return confirmBox('Usunąć tryb „' + ((custom.find((p) => p.id === id) || {}).n || '') + '”?', async () => {
        for (const pg of S.panel.pages) for (const m of pg.modules) if (Array.isArray(m.config.list)) m.config.list = m.config.list.filter((x) => x !== id);
        await savePanelPresets(custom.filter((p) => p.id !== id));
        openLightModes();
      });
    }
  };
  $('def-save').onclick = async () => {
    const body = {};
    document.querySelectorAll('[data-defsel]').forEach((sel) => {
      const id = sel.dataset.defsel, e = resolve(id), pow = document.querySelector('[data-defpow="' + CSS.escape(id) + '"]').checked;
      if (sel.value === '__cur') { body[id] = {default_power: pow}; return; }
      const p = sel.value ? presetById(sel.value) : null;
      body[id] = {default: p ? Object.assign({}, p.v, {name: p.n}) : null, default_power: pow};
      if (!e) delete body[id];
    });
    const res = await api('/api/devices/prefs', body, 'PUT');
    toast(res.ok ? 'Zapisano ustawienia domyślne' : 'Błąd: ' + (res.error || ''), res.ok ? '' : 'err');
    if (res.ok) closeModal();
    refresh();
  };
}

export function openPresetEdit(p, opts = {}) {
  S.popup = null;                       // okno urzadzenia nie moze nadpisac tego okna przy odswiezeniu
  const isNew = !p, bulbs = byKind('bulb');
  const dev = p ? p.dev || '' : opts.dev || '', devE = dev ? resolve(dev) : null;   // tryb tylko tej zarowki
  const v = p ? Object.assign({}, p.v) : Object.assign({brightness: 100, temp: 0}, opts.v || {});
  let mode = v.color ? 'color' : 'white';
  const st = {n: p ? p.n : 'Mój tryb ' + ((S.panel.presets || []).length + 1), e: p ? p.e : '⭐', bri: v.brightness || 100, temp: v.temp ?? 0, color: v.color || '#ffb547'};
  const draw = () => {
    let h = '<div class="form">' +
      '<label for="pe-n">Nazwa</label><input type="text" id="pe-n" data-osk value="' + esc(st.n) + '" maxlength="24">' +
      '<label>Ikona</label><div class="pe-emoji">' + LIGHT_EMOJI.map((x) => '<button type="button" class="chip' + (x === st.e ? ' on' : '') + '" data-pe-e="' + x + '">' + x + '</button>').join('') + '</div>' +
      '<label>Rodzaj</label><div class="seg pe-mode"><button type="button" data-pe-m="white"' + (mode === 'white' ? ' class="on"' : '') + '>Biel (barwa)</button>' +
      '<button type="button" data-pe-m="color"' + (mode === 'color' ? ' class="on"' : '') + '>Kolor</button></div>' +
      '<label for="pe-bri">Jasność</label><div class="rng"><input type="range" class="bri" id="pe-bri" min="1" max="100" value="' + st.bri + '" style="--v:' + st.bri +
      '%"><output>' + st.bri + '%</output></div>';
    if (mode === 'white') h += '<label for="pe-tmp">Barwa</label><div class="rng"><input type="range" class="tmp" id="pe-tmp" min="0" max="100" value="' + st.temp +
      '"><output>' + tempLabel(st.temp) + '</output></div><span></span><div class="help">W lewo cieplej (żółte światło), w prawo zimniej (białe).</div>';
    else h += '<label>Kolor</label><div class="swatches pe-sw" style="--sw:6">' + SWATCHES.map((s) => '<button type="button" data-pe-c="' + s + '" style="background:' + s + '"' +
      (s === st.color ? ' class="cur"' : '') + '></button>').join('') + '</div>';
    h += (bulbs.length ? '<label for="pe-from">Weź z żarówki</label><div class="pe-from"><select id="pe-from"><option value="">— wybierz —</option>' +
      bulbs.map((e) => '<option value="' + esc(e.id) + '">' + esc(e.name + (e.on ? ' (' + lightSummary({brightness: e.brightness, temp: e.mode === 'colour' ? null : e.temp, color: e.mode === 'colour' ? e.color : null}) + ')' : ' (zgaszona)')) +
      '</option>').join('') + '</select></div>' : '') +
      (dev ? '<label>Gdzie</label><div class="help" style="margin:0">Tylko przy żarówce <b>' + esc(devE ? devE.name : dev) + '</b>: na jej module i w jej ustawieniach.</div>' +
        '<label for="pe-def">Domyślne</label><select id="pe-def"><option value="">— nie zmieniaj —</option><option value="' + esc(dev) + '">ustaw jako domyślne tej żarówki</option></select>'
      : '<label for="pe-show">Szybkie tryby</label><label class="chk"><input type="checkbox" id="pe-show"' + (isNew ? ' checked' : '') + '> pokaż w modułach światła i „Szybkie tryby”</label>' +
      '<label for="pe-def">Domyślne</label><select id="pe-def"><option value="">— nie zmieniaj —</option><option value="bulbs">ustaw jako domyślne dla wszystkich żarówek</option>' +
      bulbs.map((e) => '<option value="' + esc(e.id) + '">ustaw jako domyślne: ' + esc(e.name) + '</option>').join('') + '</select>') +
      '</div><div id="pe-msg"></div>' + oskHtml();
    showModal((isNew ? 'Nowy tryb' : 'Edytuj tryb') + ' światła' + (devE ? ' · ' + devE.name : ''), h, '<button class="btn" id="pe-try">💡 Wypróbuj</button><span style="flex:1"></span>' +
      '<button class="btn" data-close>Anuluj</button><button class="btn primary" id="pe-save">Zapisz tryb</button>');
    oskBind($('modal-body'), true);
    const body = $('modal-body');
    body.oninput = (ev) => {
      const el = ev.target;
      if (el.id === 'pe-bri') { st.bri = Number(el.value); el.style.setProperty('--v', el.value + '%'); el.nextElementSibling.textContent = el.value + '%'; }
      if (el.id === 'pe-tmp') { st.temp = Number(el.value); el.nextElementSibling.textContent = tempLabel(st.temp); }
      if (el.id === 'pe-n') st.n = el.value;
    };
    body.onclick = (ev) => {
      const e1 = ev.target.closest('[data-pe-e]'), m1 = ev.target.closest('[data-pe-m]'), c1 = ev.target.closest('[data-pe-c]');
      if (e1) { st.e = e1.dataset.peE; st.n = $('pe-n').value; draw(); }
      if (m1) { mode = m1.dataset.peM; st.n = $('pe-n').value; draw(); }
      if (c1) { st.color = c1.dataset.peC; st.n = $('pe-n').value; draw(); }
    };
    if ($('pe-from')) $('pe-from').onchange = () => {
      const e = resolve($('pe-from').value);
      if (!e) return;
      st.n = $('pe-n').value;
      if (e.brightness) st.bri = e.brightness;
      if (e.mode === 'colour' && e.color) { mode = 'color'; st.color = e.color; } else { mode = 'white'; if (e.temp !== null && e.temp !== undefined) st.temp = e.temp; }
      draw();
    };
    const value = () => mode === 'color' ? {on: true, brightness: st.bri, color: st.color} : {on: true, brightness: st.bri, temp: st.temp};
    const back = () => (S.nav.length > 1 ? navBack() : dev ? navRoot(openDevice, dev) : navRoot(openLightModes));
    $('pe-try').onclick = () => (dev ? setDevice(dev, value()) : setLights('bulbs', value()));
    $('pe-save').onclick = async () => {
      const name = $('pe-n').value.trim() || 'Mój tryb';
      const list = (S.panel.presets || []).slice();
      const id = p ? p.id : 'u_' + Date.now().toString(36);
      const item = {id, n: name, e: st.e, c: mode === 'color' ? st.color : '#ffb547', v: value()};
      if (dev) item.dev = dev;
      const i = list.findIndex((x) => x.id === id);
      if (i >= 0) list[i] = item; else list.push(item);
      if ($('pe-show') && $('pe-show').checked) {
        for (const pg of S.panel.pages) for (const m of pg.modules) {
          if ((m.type === 'light' || m.type === 'scenes') && Array.isArray(m.config.list) && !m.config.list.includes(id)) {
            const k = m.config.list.indexOf('off');
            if (k >= 0) m.config.list.splice(k, 0, id); else m.config.list.push(id);
          }
        }
      }
      const def = $('pe-def').value;
      const res = await savePanelPresets(list);
      if (!res || !res.ok) { $('pe-msg').innerHTML = '<div class="err-box">' + esc((res && res.error) || 'Błąd zapisu') + '</div>'; return; }
      if (def) {
        const ids = def === 'bulbs' ? bulbs.map((e) => e.id) : [def], body = {};
        ids.forEach((x) => { body[x] = {default: Object.assign({}, item.v, {name: item.n})}; });
        await api('/api/devices/prefs', body, 'PUT');
        await refresh();
      }
      toast('Zapisano tryb „' + name + '”' + (def ? ' i ustawiono jako domyślny' : ''));
      back();
    };
  };
  draw();
}
