/* Okno "Na teraz": wiersze spraw, "Wiem" i przejscie do wlasciwego okna. */
import {postOk} from '../core/api.js';
import {closeModal, nav, showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {S} from '../core/state.js';
import {nowItems, nowTimers} from '../home/now.js';
import {renderMobile} from '../mobile/render.js';
import {goPage} from '../panel/pages.js';
import {renderPage} from '../panel/render.js';
import {openBackup} from './backup.js';
import {openBattery} from './battery.js';
import {openPresence} from './presence.js';
import {openProtect} from './protect.js';
import {openReport} from './report.js';
import {openSensors} from './sensors.js';
import {openTuya} from './tuya.js';
import {openUpdates} from './updates.js';
import {openWarnings} from './warnings.js';
import {openStatus, renderStatusBar} from '../status/bar.js';

const NOW_CLS = {bad: 'bad-t', warn: 'warn-t', info: ''};

export const NOW_GO = {battery: () => openBattery(), warnings: () => openWarnings(), report: () => openReport(), backup: () => openBackup(), energy: () => goEnergy(),
  devices: () => openProtect(), tuya: () => openTuya(), sensors: () => openSensors(), presence: () => openPresence(), update: () => openUpdates(), status: () => openStatus()};

export function nowRow(x) {
  const can = !x.timer && x.id !== 'conn' && x.id !== 'demo';
  return '<div class="now-row lv-' + x.level + '"><button class="now-main" data-a="now-open" data-go="' + esc(x.go || '') + '"' + (NOW_GO[x.go] ? '' : ' disabled') + '><span class="e">' + x.icon + '</span>' +
    '<span><b class="' + NOW_CLS[x.level] + '">' + esc(x.title) + '</b>' + (x.text ? '<small>' + esc(x.text) + '</small>' : '') + '</span></button>' +
    (can ? '<button class="now-ok" data-a="now-dismiss" data-id="' + esc(x.id) + '" aria-label="Wiem, ukryj">Wiem</button>' : '') + '</div>';
}

export const NOW_OK = '<div class="empty now-calm"><span class="ok-t">✓</span> Nic nie wymaga uwagi</div>';

export function openNow() {
  const n = (S.state || {}).now || {}, all = nowItems().concat(nowTimers());
  showModal('Na teraz', '<div class="now-list big">' + (all.map(nowRow).join('') || NOW_OK) + '</div>' +
    '<div class="info-box"><b>Wiem</b> chowa sprawę, dopóki się nie skończy. Gdy pojawi się od nowa, znowu ją zobaczysz.</div>',
    (n.hidden ? '<button class="btn" id="now-back">Pokaż ukryte (' + n.hidden + ')</button><span class="grow"></span>' : '') +
    '<button class="btn" id="now-set">⚙ Co pilnować</button><button class="btn primary" data-close>Gotowe</button>');
  $('now-set').onclick = () => nav(openWarnings);
  if ($('now-back')) $('now-back').onclick = () => nowOp('restore');
}

export const nowOp = async (op, body) => {
  const r = await postOk('/api/now/' + op, body || {});
  if (r.ok && S.state) { S.state.now = r.now; renderStatusBar(); if (S.mobile) renderMobile(); else renderPage(); }
  if (!$('modal').hidden && S.nav.length && S.nav[S.nav.length - 1].fn === openNow) openNow();
};

function goEnergy() {
  const i = ((S.panel || {}).pages || []).findIndex((p) => (p.modules || []).some((m) => m.type === 'energylist' || m.type === 'chart'));
  closeModal();
  if (i >= 0 && !S.mobile) goPage(i);
}
