/* Listy automatyzacji i scen, przyklady, dziennik. */
import {ED, editItem} from './editor.js';
import {api, postOk} from '../core/api.js';
import {nav, showModal} from '../core/dialog.js';
import {$, clone, esc} from '../core/dom.js';
import {plN, whenTxt} from '../core/format.js';
import {S} from '../core/state.js';
import {toast} from '../core/toast.js';
import {sensorsNow} from '../home/sensors.js';
import {openPresence} from '../settings/presence.js';

export const autoNow = () => (S.state && S.state.auto) || {rules: [], scenes: []};

export function autoLine() {
  const a = autoNow(), on = a.rules.filter((r) => r.enabled).length;
  return a.rules.length ? on + ' ' + plN(on, 'włączona', 'włączone', 'włączonych') + ' z ' + a.rules.length + ' — np. „' + a.rules[0].name + '”' : 'powitanie, światło po zmroku, koniec prania…';
}

export async function loadAuto() {
  const [a, p] = await Promise.all([api('/api/automations'), api('/api/presence')]);
  if (!a.ok) { toast('Nie można wczytać automatyzacji', 'err'); return null; }
  ED.vars = a.placeholders; ED.windows = [...new Set(((p && p.schedule) || []).map((x) => x.name).filter(Boolean))];
  return a;
}

export async function openAutos() {
  const a = await loadAuto();
  if (!a) return;
  const line = (r, k, w) => r.text[k].length ? '<p><i>' + w + '</i> ' + r.text[k].map((t, i) => k === 'if' ? '<span class="' + (r.now[i] ? 'yes' : 'no') + '" title="' + (r.now[i] ? 'teraz spełnione' : 'teraz niespełnione') + '">' + (r.now[i] ? '✓ ' : '✗ ') + esc(t) + '</span>' : esc(t)).join(k === 'do' ? ' → ' : k === 'if' ? (r.match === 'any' ? ' lub ' : ' ') : ' lub ') + '</p>' : '';
  const needs = a.rules.some((r) => r.enabled && [...r.when, ...r.if].some((x) => ['arrive', 'leave', 'presence', 'away_for'].includes(x.type)));
  showModal('Automatyzacje', (needs && !a.presence ? '<div class="info-box">⚠️ Część reguł czeka na wykrywanie obecności (telefon w Wi-Fi albo Bluetooth). <button class="btn small" id="au-pres">Ustaw obecność</button></div>' : '') +
    (a.voice ? '' : '<div class="info-box">🔇 Mowa Mochi jest wyłączona (⚙ → Dźwięk i cisza nocna), więc akcja „Mochi mówi” nic nie powie.</div>') +
    '<div class="au-list">' + (a.rules.map((r) => '<div class="au' + (r.enabled ? '' : ' dim') + '"><button class="au-m" data-au="edit" data-id="' + esc(r.id) + '"><span class="e">' + esc(r.icon) + '</span><span class="au-t"><b>' + esc(r.name) + '</b>' + line(r, 'when', 'Kiedy') + line(r, 'if', 'Jeśli') + line(r, 'do', 'Zrób') +
      '<small>ostatnio: ' + esc(whenTxt(r.last)) + (r.cooldown ? ' · nie częściej niż co ' + r.cooldown + ' min' : '') + '</small></span></button><span class="au-b"><button class="switch teal' + (r.enabled ? ' on' : '') + '" data-au="on" data-id="' + esc(r.id) + '" data-on="' + (r.enabled ? 0 : 1) +
      '" aria-label="Włącz lub wyłącz"></button><button class="btn small" data-au="run" data-id="' + esc(r.id) + '">▶ Próba</button></span></div>').join('') || '<p class="muted">Nie masz jeszcze żadnej reguły. Zacznij od gotowego przykładu.</p>') + '</div>',
    '<button class="btn" id="au-log">📜 Dziennik</button><button class="btn" id="au-sc">🎭 Sceny</button><span class="grow"></span><button class="btn" id="au-tpl">✨ Gotowe przykłady</button><button class="btn primary" id="au-new">＋ Nowa</button>');
  if ($('au-pres')) $('au-pres').onclick = () => nav(openPresence);
  $('au-log').onclick = () => nav(openAutoLog); $('au-sc').onclick = () => nav(openScenes); $('au-tpl').onclick = () => nav(openTemplates);
  $('au-new').onclick = () => editItem('rule', {name: '', icon: '⚙️', when: [], if: [], do: [], cooldown: 0, enabled: true});
  $('modal-body').onclick = async (ev) => {
    const b = ev.target.closest('[data-au]');
    if (!b) return;
    const id = b.dataset.id;
    if (b.dataset.au === 'edit') { const r = clone(a.rules.find((x) => x.id === id)); ['text', 'now', 'last', 'runs'].forEach((k) => delete r[k]); return editItem('rule', r); }
    if (b.dataset.au === 'on') { await postOk('/api/automations/' + id + '/enable', {on: b.dataset.on === '1'}); return openAutos(); }
    const r = await postOk('/api/automations/' + id + '/run', {}); if (r.ok) toast('▶ ' + r.name + ' (próba bez warunków)');
  };
}

export async function openTemplates() {
  const a = await loadAuto();
  if (!a) return;
  showModal('Gotowe przykłady', '<p class="muted">Dotknij przykładu, sprawdź godziny i urządzenia, zapisz. Wszystko możesz potem zmienić.</p><div class="types">' + a.templates.map((t, i) => '<button data-tp="' + i + '"><span class="e">' + t.icon + '</span><span><b>' + esc(t.name) + '</b><span>' + esc(t.desc) +
    (t.need === 'presence' && !a.presence ? ' <i class="need">wymaga obecności</i>' : t.need === 'meter' ? ' <i class="need">wybierzesz gniazdko</i>' : t.need === 'sensor' && !sensorsNow().length ? ' <i class="need">wymaga czujnika</i>' : '') + '</span></span></button>').join('') + '</div>', '');
  $('modal-body').onclick = (ev) => { const b = ev.target.closest('[data-tp]'); if (b) { const t = a.templates[Number(b.dataset.tp)]; S.nav.pop(); editItem('rule', Object.assign({enabled: true, cooldown: 0}, clone(t.rule))); } };
}

export async function openAutoLog() {
  const a = await api('/api/automations');
  const ic = {run: '✅', ok: '✅', skip: '⏭️', error: '⚠️'};
  showModal('Dziennik automatyzacji', '<p class="muted">Kiedy reguła ruszyła, a kiedy nie i dlaczego (od ostatniego startu DomHuba).</p>' + ((a.log || []).map((x) => '<div class="inp-row"><div class="nm"><b>' + (ic[x.result] || '•') + ' ' + esc((x.icon || '') + ' ' + x.name) + '</b><span>' + esc(whenTxt(x.ts)) + ' · ' + esc(x.why) +
    (x.detail ? ' · ' + (x.result === 'skip' ? 'pominięta: ' : '') + esc(x.detail) : '') + '</span></div></div>').join('') || '<p class="muted">Jeszcze nic się nie wydarzyło.</p>'), '<button class="btn" id="al-r">↻ Odśwież</button>');
  $('al-r').onclick = () => openAutoLog();
}

export async function openScenes() {
  const a = await loadAuto();
  if (!a) return;
  showModal('Sceny', '<p class="muted">Scena to kilka akcji naraz. Uruchomisz ją modułem „Sceny”, z telefonu, automatyzacją albo głosem.</p><div class="au-list">' + (a.scenes.map((s) => '<div class="au"><button class="au-m" data-sc="edit" data-id="' + esc(s.id) + '"><span class="e" style="background:' + esc(s.color) + '55">' + esc(s.icon) +
    '</span><span class="au-t"><b>' + esc(s.name) + '</b><p>' + s.text.map(esc).join(' → ') + '</p>' + (s.phrase ? '<small>🎙️ „' + esc(s.phrase) + '”</small>' : '') + '</span></button><span class="au-b"><button class="btn small" data-sc="run" data-id="' + esc(s.id) + '">▶ Uruchom</button></span></div>').join('') || '<p class="muted">Brak scen.</p>') + '</div>',
    '<button class="btn primary" id="sc-new">＋ Nowa scena</button>');
  $('sc-new').onclick = () => editItem('scene', {name: '', icon: '✨', color: '#ffb547', phrase: '', do: []});
  $('modal-body').onclick = async (ev) => {
    const b = ev.target.closest('[data-sc]');
    if (!b) return;
    if (b.dataset.sc === 'run') { const r = await postOk('/api/automations/' + b.dataset.id + '/run', {}); if (r.ok) toast('🎭 ' + (r.name || 'Scena uruchomiona')); return; }
    const s = clone(a.scenes.find((x) => x.id === b.dataset.id)); delete s.text; editItem('scene', s);
  };
}
