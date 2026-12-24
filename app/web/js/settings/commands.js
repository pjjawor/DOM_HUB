/* Szybkie komendy. */
import {api} from '../core/api.js';
import {confirmBox, showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {S} from '../core/state.js';
import {toast} from '../core/toast.js';
import {openUpdates} from './updates.js';

async function cmdList() {
  if (!S.cmds || !S.cmds.length) { const r = await api('/api/commands'); S.cmds = r && r.ok ? r.commands : []; }
  return S.cmds;
}

function cmdGridHtml(list, compact) {
  const groups = {};
  for (const c of list) (groups[c.group] = groups[c.group] || []).push(c);
  return Object.entries(groups).map(([g, cs]) => '<h4>' + esc(g) + '</h4><div class="cmd-grid' + (compact ? ' compact' : '') + '">' +
    cs.map((c) => '<button class="cmd-btn" type="button" data-cmd="' + esc(c.id) + '"><span class="e">' + c.icon + '</span><b>' + esc(c.name) + '</b>' +
      (compact ? '' : '<small>' + esc(c.desc) + '</small>') + '</button>').join('') + '</div>').join('');
}

export async function openCommands() {
  const list = await cmdList();
  if (!list.length) return toast('Nie można wczytać komend', 'err');
  showModal('Komendy', '<p class="muted">Gotowe polecenia na Chromebooku — to samo co hubctl przez SSH, bez logowania. ' +
    'Działa tylko to, co jest na liście.</p>' + cmdGridHtml(list) +
    '<h4>Aktualizacja</h4><div class="cmd-grid"><button class="cmd-btn" type="button" id="cmd-upd"><span class="e">⬆️</span><b>Aktualizacja</b><small>sprawdź i zainstaluj nową wersję</small></button></div>',
  '<span style="flex:1"></span><button class="btn" data-close>Zamknij</button>');
  $('modal-body').onclick = (ev) => {
    const b = ev.target.closest('[data-cmd]');
    if (b) runCmd(b.dataset.cmd);
    else if (ev.target.closest('#cmd-upd')) openUpdates();
  };
}

async function runCmd(id) {
  await cmdList();
  const c = (S.cmds || []).find((x) => x.id === id);
  if (!c) return;
  const go = async () => {
    const tok = (S.cmdTok = (S.cmdTok || 0) + 1);
    const foot = (extra) => '<button class="btn" id="cmd-back" type="button">← Komendy</button>' + (extra || '') +
      '<span style="flex:1"></span><button class="btn" data-close>Zamknij</button>';
    showModal(c.icon + ' ' + c.name, '<div class="info-box busy">⏳ ' + esc(c.desc) + '…</div>', foot());
    $('cmd-back').onclick = openCommands;
    const r = await api('/api/commands/run', {id});
    if (tok !== S.cmdTok || $('modal').hidden) return;          // okno zamkniete albo inna komenda w miedzyczasie
    const out = r.ok ? r.output : '';
    $('modal-body').innerHTML = r.ok
      ? '<pre class="cmd-out" id="cmd-out">' + esc(out) + '</pre><p class="muted">' + esc(c.desc) + (r.code ? ' · kod wyjścia ' + r.code : '') +
        (r.seconds ? ' · ' + r.seconds + ' s' : '') + '</p>'
      : '<div class="err-box">' + esc(r.error || 'Nie udało się') + '</div>';
    $('modal-foot').innerHTML = foot((r.ok ? '<button class="btn" id="cmd-copy" type="button">📋 Kopiuj</button>' : '') +
      (c.id === 'restart' ? '' : '<button class="btn" id="cmd-again" type="button">↻ Jeszcze raz</button>'));
    $('cmd-back').onclick = openCommands;
    if ($('cmd-again')) $('cmd-again').onclick = () => runCmd(id);
    if ($('cmd-copy')) $('cmd-copy').onclick = async () => {
      try { await navigator.clipboard.writeText(out); toast('Skopiowano'); } catch (e) {
        const sel = window.getSelection(), rg = document.createRange();
        rg.selectNodeContents($('cmd-out')); sel.removeAllRanges(); sel.addRange(rg);
        toast('Zaznaczono — skopiuj z menu telefonu');
      }
    };
    const pre = $('cmd-out');
    if (pre && /logs|update_log/.test(id)) pre.scrollTop = pre.scrollHeight;     // najnowsze na dole
  };
  if (c.confirm) confirmBox(c.name + '?', go, 'Uruchom'); else go();
}

export async function mbCommands() {
  const box = $('mb-cmds');
  if (!box) return;
  const list = await cmdList();
  box.innerHTML = list.length ? cmdGridHtml(list, true) : '<p class="muted">Nie można wczytać komend.</p>';
  box.onclick = (ev) => { const b = ev.target.closest('[data-cmd]'); if (b) { ev.stopPropagation(); runCmd(b.dataset.cmd); } };
}
