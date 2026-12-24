/* Karty widoku na telefon. */
import {autoNow} from '../automations/list.js';
import {$, esc} from '../core/dom.js';
import {fmt, mmss, zl} from '../core/format.js';
import {I} from '../core/icons.js';
import {S} from '../core/state.js';
import {byKind, devStatus, offText} from '../home/devices.js';
import {lightChips, presetById} from '../home/lights.js';
import {listsNow, todoRow} from '../home/lists.js';
import {nowItems} from '../home/now.js';
import {sensorsNow} from '../home/sensors.js';
import {mvOnState} from './voice/index.js';
import {estRowHtml, repHead, weekBars} from '../modules/energy.js';
import {sensorRow} from '../modules/home.js';
import {nowRow} from '../settings/now.js';

export function renderMobile() {
  if (!S.mobile || !$('mb-dyn')) return;
  mvOnState(S.state);
  if (S.mbHold && Date.now() < S.mbHold) return;      // nie przerysowuj pod palcem przesuwajacym suwak
  const s = S.state || {}, w = s.weather, bulbs = byKind('bulb'), plugs = byKind('switch'), on = bulbs.some((e) => e.on);
  const ee = $('mb-eng');
  if (ee && document.activeElement !== ee && s.voice && s.voice.engine && s.voice.engine.engine) ee.value = s.voice.engine.engine;
  $('mb-wx').textContent = w ? w.icon + ' ' + w.temp + '°' : '';
  $('mb-conn').classList.toggle('ok', S.connected);
  let h = '<section class="mb-card"><h3>💡 Światła<span class="r">' + bulbs.filter((e) => e.on).length + ' z ' + bulbs.length + '</span></h3>';
  if (bulbs.length) {
    h += '<button class="big-btn sw-btn mb-master ' + (on ? 'is-on' : 'is-off') + '" data-a="mb-lights">' + (on ? '🌙 Zgaś wszystkie' : '💡 Zapal wszystkie') + '</button>';
    h += bulbs.map((e) => '<div class="mb-dev' + (e.online ? '' : ' offline') + '"><div class="mb-row"><span class="dev-ico' + (e.on ? ' on' : '') + '">' + I.bulb + '</span>' +
      '<span class="mb-name">' + esc(e.name) + '<small>' + esc(devStatus(e)) + '</small></span><button class="switch' + (e.on ? ' on' : '') + '" data-a="toggle" data-id="' +
      esc(e.id) + '" aria-label="Przełącz"></button></div>' +
      (e.on && e.brightness !== null && e.brightness !== undefined ? '<input type="range" class="mb-bri bri" min="1" max="100" value="' + e.brightness + '" data-a="bri" data-id="' + esc(e.id) +
        '" style="--v:' + e.brightness + '%" aria-label="Jasność">' : '') +
      '<div class="mb-presets">' + lightChips(e, []).map((p) => '<button class="chip" data-a="preset" data-p="' + esc(p.id) + '" data-t="' + esc(e.id) + '">' +
        p.e + ' ' + esc(p.n) + '</button>').join('') + '<button class="chip" data-a="dev-open" data-id="' + esc(e.id) + '">⚙ Ustawienia</button></div></div>').join('');
    h += '<div class="mb-presets">' + ['jasno', 'cieple', 'relaks', 'noc'].map(presetById).filter(Boolean).map((p) =>
      '<button class="chip" data-a="preset" data-p="' + p.id + '" data-t="bulbs">' + p.e + ' ' + esc(p.n) + '</button>').join('') + '</div>';
  } else h += '<p class="muted">Brak żarówek.</p>';
  h += '</section>';
  if (plugs.length) {
    h += '<section class="mb-card"><h3>🔌 Gniazdka<span class="r">' + plugs.filter((e) => e.on).length + ' włączonych</span></h3>' + plugs.map((e) =>
      '<div class="mb-dev' + (e.online ? '' : ' offline') + '"><div class="mb-row"><span class="dev-ico plug' + (e.on ? ' on' : '') + '">' + I.plug + '</span><span class="mb-name">' +
      esc(e.name) + '<small>' + esc(e.online ? (e.on ? 'włączone' : 'wyłączone') : offText(e)) + (e.power_w ? ' · ' + fmt(e.power_w, e.power_w < 10 ? 1 : 0) + ' W' : '') +
      '</small></span><button class="switch teal' + (e.on ? ' on' : '') + '" data-a="toggle" data-id="' + esc(e.id) + '" aria-label="Przełącz"></button></div></div>').join('') + '</section>';
  }
  const est = s.estimates || [];
  h += '<section class="mb-card"><h3>🧺 Bez czujnika<span class="r"><button class="btn small" data-a="est-open">⚙ Szacunki</button></span></h3>' +
    (est.length ? est.map(estRowHtml).join('') : '<p class="muted small">Pralka, zmywarka, router… — dodaj szacowane zużycie, a trafi do statystyk i arkusza.</p>') + '</section>';
  h += '<section class="mb-card"><button class="btn primary mb-add" data-a="add-dev">➕ Dodaj urządzenie</button>' +
    '<p class="muted small">' + (s.tuya_auto ? 'Sparuj nowe urządzenie w aplikacji Smart Life — pojawi się tu samo w ciągu ok. minuty.'
      : 'Najpierw raz połącz DomHub z aplikacją Smart Life — potem nowe urządzenia dodają się same.') + '</p></section>';
  if (s.energy) {
    const k = s.costs || {}, sm = S.summary || {};
    h += '<section class="mb-card"><h3>⚡ Prąd</h3><div class="mb-vals"><div><b>' + fmt(s.energy.power_w) + ' W</b><span>teraz</span></div>' +
      '<div><b>' + fmt(sm.today_kwh, 2) + ' kWh</b><span>dziś</span></div>' +
      (k.today ? '<div><b>' + zl(k.today.zl) + '</b><span>dziś</span></div><div><b>' + zl(k.month.zl) + '</b><span>ten miesiąc</span></div>' : '') + '</div></section>';
  }
  const tms = s.timers || [];
  if (tms.length) h += '<section class="mb-card"><h3>⏲️ Minutniki</h3>' + tms.map((t) => '<div class="mb-row"><span class="mb-name">' + esc(t.label) + '</span><b>' +
    '<span class="js-tm" data-rem="' + t.remaining + '" data-p="' + (t.paused ? 1 : 0) + '">' + mmss(t.remaining) + '</span></b><button class="btn small danger" data-a="tm" data-op="cancel" data-t="' + t.id + '">✕</button></div>').join('') + '</section>';
  $('mb-dyn').innerHTML = mobileTop(s) + h;
  $('mb-dyn3').innerHTML = mobileCards(s);
}

function mobileTop(s) {
  const sc = autoNow().scenes;
  const items = nowItems().filter((x) => x.id !== 'conn');
  return (items.length ? '<section class="mb-card mb-now"><h3>🔔 Na teraz</h3><div class="now-list">' + items.map(nowRow).join('') + '</div></section>' : '') +
    (s.banner ? '<button class="mb-card mb-greet" data-a="banner-clear"><b>' + esc(s.banner.title) + '</b><span>' + esc(s.banner.text || '') + '</span></button>' : '') +
    (sc.length ? '<section class="mb-card"><h3>🎭 Sceny<span class="r"><button class="btn small" data-a="scenes-open">✎ Zmień</button></span></h3><div class="p3-scenes" style="--k:2">' + sc.map((x) => '<button data-a="scene-run" data-id="' + esc(x.id) + '" class="' + (x.running ? 'run' : '') + '" style="--sc-c:' + esc(x.color) + '"><span class="e">' + esc(x.icon) + '</span>' + esc(x.name) + '</button>').join('') + '</div></section>' : '');
}

function mobileCards(s) {
  const r = s.report, l = listsNow(), se = sensorsNow(), au = autoNow().rules, todo = (k, t) => {
    const it = (l[k] || []).slice().sort((a, b) => a.done - b.done);
    return '<section class="mb-card"><h3>' + t + '<span class="r"><button class="btn small" data-a="todo-add" data-l="' + k + '">＋ Dopisz</button></span></h3><div class="p3-todo">' + (it.map((x) => todoRow(k, x)).join('') || '<p class="muted small">Pusto. Możesz też powiedzieć: „dopisz mleko do listy zakupów”.</p>') + '</div>' +
      (it.some((x) => x.done) ? '<button class="btn small" data-a="todo-clean" data-l="' + k + '">Usuń skreślone</button>' : '') + '</section>';
  };
  return (se.length ? '<section class="mb-card"><h3>🌡️ Czujniki<span class="r"><button class="btn small" data-a="sensors-open">✎ Zmień</button></span></h3>' + se.map(sensorRow).join('') + '</section>' : '') + todo('zakupy', '🛒 Zakupy') + todo('zadania', '✅ Zadania') +
    '<section class="mb-card"><h3>⚡ Automatyzacje<span class="r"><button class="btn small" data-a="autos-open">✎ Zmień</button></span></h3>' + (au.map((r) => '<div class="p3-row' + (r.enabled ? '' : ' dim') + '"><span class="e">' + esc(r.icon) + '</span><span class="nm">' + esc(r.name) + '<small>' + esc(r.when) + '</small></span><button class="switch teal' +
      (r.enabled ? ' on' : '') + '" data-a="auto-toggle" data-id="' + esc(r.id) + '" data-on="' + (r.enabled ? 0 : 1) + '" aria-label="Włącz lub wyłącz"></button></div>').join('') || '<p class="muted small">Brak reguł.</p>') +
    '<button class="btn mb-add" data-a="scan-open">🔎 Szukaj urządzeń w domu</button></section>' +
    '<section class="mb-card"><h3>📊 Raport tygodniowy</h3>' + (r ? '<button class="wk-mod" data-a="report-open"><small>' + esc(r.title) + '</small>' + repHead(r) + weekBars(r.days) + '</button>' : '<p class="muted small">Pierwszy powstanie w poniedziałek rano.</p>') + '</section>' +
    '<section class="mb-card"><h3>🛡️ Opieka</h3><div class="bk-list"><button class="btn" data-a="warnings-open">⛈️ Ostrzeżenia</button><button class="btn" data-a="battery-open">🔋 Bateria</button><button class="btn" data-a="backup-open">🗄️ Kopia ustawień</button></div></section>';
}
