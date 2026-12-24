/* Szacowanie zuzycia. */
import {api} from '../core/api.js';
import {confirmBox, showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {fmt} from '../core/format.js';
import {oskBind, oskHtml} from '../core/keyboard.js';
import {toast} from '../core/toast.js';
import {estRun} from '../modules/energy.js';

let EST = null;

function estSummary(m) {
  return m.type === 'use' ? fmt(m.kwh, m.kwh < 1 ? 2 : 1) + ' kWh na użycie · ' + fmt(m.minutes) + ' min'
    : fmt(m.w, m.w < 10 ? 1 : 0) + ' W · ' + fmt(m.hours, m.hours % 1 ? 1 : 0) + ' h dziennie' + (m.hours < 24 ? ' ≈ ' + fmt(m.w * m.hours / 24, 1) + ' W średnio' : '');
}

export async function openEstimates(msg) {
  const r = await api('/api/estimates');
  if (!r.ok) return toast('Nie można wczytać szacunków: ' + (r.error || ''), 'err');
  EST = r;
  let h = (msg || '') + '<div id="est-msg"></div>';
  h += '<p class="lead">Urządzenia bez czujnika też trafią do statystyk i arkusza — jako <b>szacunek</b> (w arkuszu z dopiskiem „(szacunek)”). ' +
    'Wyłączenie albo usunięcie zatrzymuje szacowanie <b>od teraz</b>; historia zostaje.</p>';
  if (!r.energy) h += '<div class="info-box">Kolektor prądu jest wyłączony — szacunki zaczną się liczyć po jego włączeniu.</div>';
  h += '<h4>💡 Żarówki i gniazdka bez pomiaru</h4>';
  if (!r.devices.length) h += '<p class="muted">Wszystkie urządzenia mają własny pomiar.</p>';
  h += r.devices.map((d) => '<div class="est-row"><label class="est-sw"><input type="checkbox" data-est-on="' + esc(d.id) + '"' + (d.on ? ' checked' : '') + '>' +
    '<span><b>' + esc(d.name) + '</b><small>' + (d.kind === 'bulb' ? 'moc przy 100% jasności' + (d.hint ? ' (z nazwy produktu: ' + fmt(d.hint) + ' W)' : '')
      : 'moc, gdy włączone') + (d.on && d.power_w !== null ? ' · teraz ≈ ' + fmt(d.power_w, 1) + ' W' : '') + '</small></span></label>' +
    '<span class="est-w"><input type="text" inputmode="decimal" data-osk data-est-w="' + esc(d.id) + '" value="' + (d.w ? fmt(d.w, d.w % 1 ? 1 : 0) : '') +
    '" placeholder="' + (d.hint ? fmt(d.hint) : 'W') + '" aria-label="Moc w watach"> W</span></div>').join('');
  h += '<h4>🧺 Urządzenia bez gniazdka z pomiarem</h4>';
  if (!r.manual.length) h += '<p class="muted">Np. pralka, zmywarka, router, telewizor. Dodaj je przyciskiem niżej — są podpowiedzi typowych wartości.</p>';
  h += r.manual.map((m) => '<div class="est-row"><label class="est-sw"><input type="checkbox" data-est-act="' + esc(m.id) + '"' + (m.active !== false ? ' checked' : '') + '>' +
    '<span><b>' + esc(m.name) + '</b><small>' + esc(estSummary(m)) + (m.until ? ' · pracuje' : '') + '</small></span></label><span class="est-btns">' +
    (m.type === 'use' && m.active !== false ? '<button class="btn small" data-est-run="' + esc(m.id) + '" data-op="' + (m.until ? 'stop' : 'start') + '">' + (m.until ? '■ Stop' : '▶ Start') + '</button>' : '') +
    '<button class="btn small" data-est-edit="' + esc(m.id) + '">✎</button></span></div>').join('');
  h += oskHtml();
  showModal('Szacowanie zużycia', h, '<span style="flex:1"></span><button class="btn" data-close>Zamknij</button><button class="btn primary" id="est-add">➕ Dodaj urządzenie</button>');
  const body = $('modal-body');
  oskBind(body, true);
  const err = (res) => { $('est-msg').innerHTML = '<div class="err-box">' + esc(res.error || 'Nie udało się zapisać') + '</div>'; };
  body.querySelectorAll('[data-est-on]').forEach((el) => { el.onchange = async () => {
    const res = await api('/api/estimates/device', {id: el.dataset.estOn, on: el.checked}, 'PUT');
    if (!res.ok) return err(res);
    openEstimates();
  }; });
  body.querySelectorAll('[data-est-w]').forEach((el) => { el.onchange = async () => {
    const res = await api('/api/estimates/device', {id: el.dataset.estW, w: el.value.trim()}, 'PUT');
    if (!res.ok) return err(res);
    openEstimates('<div class="ok-box">Zapisano. Nowa moc liczy się od teraz.</div>');
  }; });
  body.querySelectorAll('[data-est-act]').forEach((el) => { el.onchange = async () => {
    const m = EST.manual.find((x) => x.id === el.dataset.estAct);
    const res = await api('/api/estimates/manual', Object.assign({}, m, {active: el.checked}));
    if (!res.ok) return err(res);
    openEstimates();
  }; });
  body.querySelectorAll('[data-est-run]').forEach((el) => { el.onclick = async () => { await estRun(el.dataset.estRun, el.dataset.op); openEstimates(); }; });
  body.querySelectorAll('[data-est-edit]').forEach((el) => { el.onclick = () => openEstEdit(EST.manual.find((x) => x.id === el.dataset.estEdit)); });
  $('est-add').onclick = () => openEstEdit(null);
}

function openEstEdit(m) {
  const cur = Object.assign({type: 'use', name: '', kwh: '', minutes: 60, w: '', hours: 24, active: true}, m || {});
  const num = (v) => (v === '' || v === undefined || v === null ? '' : String(v).replace('.', ','));
  let h = '<div id="est-msg"></div>';
  h += '<div class="form"><label for="es_name">Nazwa</label><input type="text" id="es_name" data-osk maxlength="40" value="' + esc(cur.name) + '" placeholder="np. Pralka Whirlpool"></div>';
  h += '<div class="types est-type"><button data-t="use"' + (cur.type === 'use' ? ' class="rec"' : '') + '><span class="e">▶</span><span><b>Na użycie</b><span>Pralka, zmywarka, czajnik: kWh na jedno użycie. W panelu i na telefonie dotykasz Start.</span></span></button>' +
    '<button data-t="const"' + (cur.type === 'const' ? ' class="rec"' : '') + '><span class="e">⏱</span><span><b>Stały pobór</b><span>Router, telewizor: moc i ile godzin dziennie — liczone samo, równomiernie.</span></span></button></div>';
  h += '<div class="form" id="es-use"><label for="es_kwh">kWh na jedno użycie</label><input type="text" inputmode="decimal" id="es_kwh" data-osk value="' + num(cur.kwh) + '" placeholder="np. 0,7">' +
    '<label for="es_min">Czas trwania (minuty)</label><input type="text" inputmode="numeric" id="es_min" data-osk value="' + num(cur.minutes) + '"></div>';
  h += '<div class="form" id="es-const"><label for="es_w">Moc (W)</label><input type="text" inputmode="decimal" id="es_w" data-osk value="' + num(cur.w) + '" placeholder="np. 8">' +
    '<label for="es_h">Godzin dziennie</label><input type="text" inputmode="decimal" id="es_h" data-osk value="' + num(cur.hours) + '"></div>';
  h += '<h4>Podpowiedzi (orientacyjne)</h4><div class="chips" id="es-presets"></div><div class="info-box small" id="es-note">Najdokładniej: etykieta energetyczna albo tabliczka znamionowa urządzenia.</div>';
  h += oskHtml();
  showModal(m ? 'Edytuj: ' + m.name : 'Nowe urządzenie bez czujnika', h, '<button class="btn" id="es-back">← Wstecz</button>' +
    (m ? '<button class="btn danger" id="es-del">Usuń</button>' : '') + '<span style="flex:1"></span><button class="btn primary osk-enter" id="es-save">Zapisz</button>');
  const body = $('modal-body');
  let type = cur.type;
  const show = () => {
    $('es-use').hidden = type !== 'use'; $('es-const').hidden = type !== 'const';
    body.querySelectorAll('.est-type [data-t]').forEach((b) => b.classList.toggle('rec', b.dataset.t === type));
    $('es-presets').innerHTML = (EST.presets || []).filter((p) => p.type === type).map((p, i) =>
      '<button class="chip" data-p="' + i + '">' + esc(p.name) + '</button>').join('');
    $('es-presets').querySelectorAll('[data-p]').forEach((b) => { b.onclick = () => {
      const p = (EST.presets || []).filter((x) => x.type === type)[Number(b.dataset.p)];
      if (!$('es_name').value.trim()) $('es_name').value = p.name.replace(/ \(.*\)$/, '');
      if (type === 'use') { $('es_kwh').value = num(p.kwh); $('es_min').value = num(p.minutes); } else { $('es_w').value = num(p.w); $('es_h').value = num(p.hours); }
      $('es-note').textContent = p.note || '';
    }; });
  };
  body.querySelectorAll('.est-type [data-t]').forEach((b) => { b.onclick = () => { type = b.dataset.t; show(); }; });
  show();
  oskBind(body);
  $('es-back').onclick = () => openEstimates();
  if ($('es-del')) $('es-del').onclick = () => confirmBox('Usunąć „' + m.name + '”? Szacowanie zatrzyma się od teraz — to, co już policzone, zostaje w statystykach i w arkuszu.', async () => {
    await api('/api/estimates/manual/delete', {id: m.id});
    openEstimates('<div class="ok-box">Usunięto. Historia została.</div>');
  }, 'Usuń');
  $('es-save').onclick = async () => {
    const req = {id: m ? m.id : '', name: $('es_name').value.trim(), type, active: cur.active !== false};
    if (type === 'use') Object.assign(req, {kwh: $('es_kwh').value.trim(), minutes: $('es_min').value.trim()});
    else Object.assign(req, {w: $('es_w').value.trim(), hours: $('es_h').value.trim()});
    const res = await api('/api/estimates/manual', req);
    if (!res.ok) { $('est-msg').innerHTML = '<div class="err-box">' + esc(res.error || 'Nie udało się zapisać') + '</div>'; return; }
    openEstimates('<div class="ok-box">Zapisano „' + esc(res.item.name) + '”.' + (type === 'use' ? ' Gdy włączysz urządzenie, dotknij <b>▶ Start</b> (tu, w module „Bez czujnika” albo na telefonie).' : ' Liczy się samo od teraz.') + '</div>');
  };
}
