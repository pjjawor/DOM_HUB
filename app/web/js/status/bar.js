/* Pasek stanu i okno "Stan systemu". */
import {api} from '../core/api.js';
import {nav, navRoot, showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {ago, plN} from '../core/format.js';
import {I} from '../core/icons.js';
import {S} from '../core/state.js';
import {toast} from '../core/toast.js';
import {nowItems} from '../home/now.js';
import {MV, MV_TXT} from '../mobile/voice/state.js';
import {openAssistant} from '../settings/assistant.js';
import {openCommands} from '../settings/commands.js';
import {openNow} from '../settings/now.js';
import {openProtect} from '../settings/protect.js';
import {openScreen} from '../settings/screen.js';
import {openTuya} from '../settings/tuya.js';
import {openUpdates} from '../settings/updates.js';
import {openVoice} from '../settings/voice.js';

/* pasek stanu (na dole ekranu DomHuba, u gory na telefonie) i okno "Stan systemu"
   Dane: state.status z uslugi (system/status.py): internet i rodzaj sieci, urzadzenia Tuya, jak Mochi rozumie
   (Gemini / Vosk), kto nasluchuje "Hej Mochi", arkusz, system. Kolory: zielony dziala, zolty dziala gorzej albo
   zapasowo, czerwony nie dziala, szary wylaczone/nieustawione, niebieski wlasnie pracuje. Dotkniecie = szczegoly. */
const ST_LEVEL = {ok: 'działa', warn: 'działa słabiej, zapasowo albo czeka na Ciebie', bad: 'nie działa', off: 'wyłączone lub nieustawione', busy: 'właśnie pracuje'};

const ST_ICON = {
  net: (it) => (it.value || '').startsWith('kabel')
    ? '<svg viewBox="0 0 24 24"><rect x="4" y="9" width="16" height="9" rx="2"/><path d="M8 18v3M12 18v3M16 18v3M9 9V5h6v4"/></svg>'
    : wifiSvg(it._sig),
  dev: () => I.plug,
  voice: () => I.mic,
  listen: () => '<svg viewBox="0 0 24 24"><path d="M6 9a6 6 0 1 1 12 0c0 3-2 4-3 5.5S14 18 12 18.5 9 20 9 20"/><path d="M9.5 9.5a2.5 2.5 0 0 1 5 0"/></svg>',
  sheet: () => '<svg viewBox="0 0 24 24"><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M4 9h16M4 15h16M10 3v18"/></svg>',
  sys: () => '<svg viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/></svg>',
  hub: () => '<svg viewBox="0 0 24 24"><path d="M5 12.5a10 10 0 0 1 14 0M8.5 16a5 5 0 0 1 7 0"/><circle cx="12" cy="19.5" r="1.2"/></svg>',
  phone: () => '<svg viewBox="0 0 24 24"><rect x="7" y="2" width="10" height="20" rx="2.5"/><path d="M11 18h2"/></svg>',
};

const ST_GO = {assistant: () => openAssistant(), voice: () => openVoice(), tuya: () => openTuya(), devices: () => openProtect(),
  cmds: () => openCommands(), update: () => openUpdates(), screen: () => openScreen()};

const ST_GO_TXT = {assistant: 'Asystent i mowa', voice: 'Słowa budzące i mikrofon', tuya: 'Dodaj / napraw urządzenia',
  devices: 'Nazwy, pokoje i ochrona', cmds: 'Komendy i diagnostyka', update: 'Aktualizacje', screen: 'Ekran'};

function wifiSvg(sig) {        // luki Wi-Fi zapalone wedlug sily sygnalu
  const n = sig == null ? 3 : sig >= 65 ? 3 : sig >= 35 ? 2 : 1;
  const o = (k) => ' style="opacity:' + (k <= n ? 1 : 0.25) + '"';
  return '<svg viewBox="0 0 24 24"><path' + o(3) + ' d="M2.5 9a14 14 0 0 1 19 0"/><path' + o(2) + ' d="M5.5 12.5a9.5 9.5 0 0 1 13 0"/>' +
    '<path' + o(1) + ' d="M8.8 16a5 5 0 0 1 6.4 0"/><circle cx="12" cy="19.3" r="1.3" fill="currentColor"/></svg>';
}

/* Pozycje paska: najpierw polaczenie z usluga (bez niego reszta jest nieaktualna), na telefonie jeszcze nasluch telefonu. */
export function statusItems() {
  const s = S.state || {}, st = s.status;
  const items = st && st.items ? st.items.map((x) => Object.assign({}, x)) : [];
  const net = items.find((x) => x.id === 'net');
  if (net) net._sig = ((s.health || {}).net || {}).signal;
  if (!S.connected) {
    items.forEach((x) => { x._stale = true; });
    items.unshift({id: 'hub', level: 'bad', label: 'DomHub', value: 'brak połączenia z usługą', short: 'brak połączenia',
      detail: 'Panel nie ma połączenia z usługą DomHub — wszystko poniżej może być nieaktualne. Panel sam łączy się ponownie co kilka sekund.',
      fix: S.mobile ? 'Sprawdź, czy telefon jest w sieci domowej (albo VPN). Gdy DomHub nie wraca: Komendy → Restart usługi przez SSH.'
        : 'Gdy to trwa dłużej niż minutę: przez SSH hubctl restart albo hubctl diag.'});
  }
  if (S.mobile) {
    const ph = !MV.wanted ? {level: 'off', value: 'nasłuch wyłączony', fix: 'Karta Mochi niżej → włącz „Nasłuch „Hej Mochi””.'}
      : MV.ready ? {level: MV.state === 'idle' ? 'ok' : 'busy', value: MV.state === 'idle' ? 'słucha „Hej Mochi”' : (MV_TXT[MV.state] || 'pracuje').replace(/ \(.*/, '')}
      : {level: 'warn', value: 'łączę z DomHubem…', fix: 'Gdy to trwa: sprawdź Wi-Fi telefonu i zgodę na mikrofon (kłódka obok adresu).'};
    items.splice(items.findIndex((x) => x.id === 'listen') + 1 || items.length, 0, Object.assign({id: 'phone', label: 'Ten telefon',
      detail: 'Nasłuch na tym telefonie działa tylko przy otwartej stronie DomHuba (ekran włączony).'}, ph));
  }
  return items;
}

export function statusSummary(items) {
  const probs = items.filter((x) => (x.level === 'bad' || x.level === 'warn') && x.id !== 'phone');
  const lvl = probs.some((x) => x.level === 'bad') ? 'bad' : probs.length ? 'warn' : 'ok';
  const txt = !S.connected ? 'Brak połączenia' : !probs.length ? 'Wszystko działa'
    : probs.length === 1 ? (probs[0].level === 'bad' ? 'Problem: ' : 'Uwaga: ') + probs[0].label
    : probs.length + (probs.length < 5 ? ' problemy' : ' problemów');
  return {lvl, txt, n: probs.length};
}

function chipHtml(x) {
  const ico = (ST_ICON[x.id] || ST_ICON.sys)(x);
  return '<button class="st-chip lv-' + x.level + (x._stale ? ' stale' : '') + '" data-st="' + esc(x.id) + '" title="' + esc(x.label + ': ' + x.value) + '">' +
    '<span class="st-ico">' + ico + '<i class="st-dot"></i></span><span class="st-txt"><small>' + esc(x.label) + '</small><b>' + esc(x.short || x.value) + '</b></span></button>';
}

export function renderStatusBar() {
  const items = statusItems(), sum = statusSummary(items);
  const bar = S.mobile ? $('mb-status') : $('sbar');
  if (bar) {
    const shown = S.mobile ? items : items.filter((x) => x.id !== 'sys' || x.level !== 'ok');      // wersja tylko w szczegolach
    bar.innerHTML = '<button class="st-sum lv-' + sum.lvl + '" data-st="all"><i class="st-dot"></i><b>' + esc(sum.txt) + '</b></button>' +
      shown.map(chipHtml).join('') + (S.mobile ? '' : '<button class="st-more" data-st="all" aria-label="Szczegóły stanu">›</button>');
    if (!S.mobile) {                  // za ciasno: chowamy podpisy, zanim zaczniemy ucinac teksty
      const cut = () => [...bar.querySelectorAll('.st-txt b')].some((b) => b.scrollWidth > b.clientWidth + 1) || bar.scrollWidth > bar.clientWidth + 1;
      bar.classList.remove('compact', 'compact2');
      if (cut()) { bar.classList.add('compact'); if (cut()) bar.classList.add('compact2'); }
    }
  }
  const now = nowItems().filter((x) => x.level !== 'info' && x.id !== 'conn');
  if (bar && !S.mobile && now.length) {      // 🔔 z liczba spraw
    bar.firstElementChild.insertAdjacentHTML('afterend', '<button class="st-now lv-' + now[0].level + '" data-now>🔔 ' + esc(now.length === 1 ? now[0].title : now.length + ' ' + plN(now.length, 'sprawa', 'sprawy', 'spraw')) + '</button>');
  }
  const sv = $('sv-status');          // wygaszacz: tylko to, czego nie wolno przegapic, i to, co nie dziala
  if (sv) {
    const bad = items.filter((x) => x.level === 'bad'), big = now.filter((x) => /^(power:lost|imgw:|alarm:|silent:|long:)/.test(x.id)).slice(0, 3);
    sv.hidden = !bad.length && !big.length;
    sv.innerHTML = big.map((x) => '<div>' + x.icon + ' ' + esc(x.title) + (x.text ? ' <small>' + esc(x.text) + '</small>' : '') + '</div>').join('') + bad.map((x) => '<div><i class="st-dot lv-bad"></i>' + esc(x.label) + ': ' + esc(x.value) + '</div>').join('');
  }
  if (!$('modal').hidden && S.nav.length && S.nav[S.nav.length - 1].fn === openStatus && S.navShown === 'top') openStatus(true);
}

export function openStatus(refresh) {
  const items = statusItems(), sum = statusSummary(items), s = S.state || {}, st = s.status || {};
  const keep = refresh ? $('modal-body').scrollTop : 0;
  const head = '<div class="st-head lv-' + sum.lvl + '"><i class="st-dot"></i><div><b>' + esc(sum.txt) + '</b><span>' +
    (sum.n ? 'Dotknij przycisku przy pozycji, żeby od razu przejść do ustawień.' : 'Internet, urządzenia, Mochi i arkusz działają.') +
    (st.checked ? ' Sieć sprawdzona ' + esc(ago(st.checked)) + '.' : '') + '</span></div></div>';
  const order = {bad: 0, warn: 1, busy: 2, ok: 3, off: 4};
  const rows = items.slice().sort((a, b) => order[a.level] - order[b.level]).map((x) => '<div class="st-row lv-' + x.level + '">' +
    '<span class="st-ico">' + (ST_ICON[x.id] || ST_ICON.sys)(x) + '<i class="st-dot"></i></span><div class="st-body">' +
    '<div class="st-title"><b>' + esc(x.label) + '</b><span class="st-badge">' + esc(ST_LEVEL[x.level] || '') + '</span></div>' +
    '<div class="st-val">' + esc(x.value) + '</div>' + (x.detail ? '<p>' + esc(x.detail) + '</p>' : '') +
    (x.fix && x.level !== 'ok' ? '<p class="st-fix"><b>Co zrobić:</b> ' + esc(x.fix) + '</p>' : '') + '</div>' +
    (x.go && ST_GO[x.go] ? '<button class="btn small" data-go="' + esc(x.go) + '">' + esc(ST_GO_TXT[x.go]) + ' ›</button>' : '') + '</div>').join('');
  const legend = '<div class="st-legend">' + ['ok', 'warn', 'bad', 'off', 'busy'].map((l) => '<span class="lv-' + l + '"><i class="st-dot"></i>' + esc(ST_LEVEL[l]) + '</span>').join('') + '</div>';
  showModal('Stan systemu', head + '<div class="st-list">' + rows + '</div>' + legend,
    '<button class="btn" id="st-cmds">🩺 Diagnostyka</button><span class="grow"></span><button class="btn" id="st-check">↻ Sprawdź teraz</button><button class="btn primary" data-close>Gotowe</button>');
  $('modal-body').scrollTop = keep;
  $('modal-body').onclick = (ev) => { const b = ev.target.closest('[data-go]'); if (b && ST_GO[b.dataset.go]) nav(ST_GO[b.dataset.go]); };
  $('st-cmds').onclick = () => nav(openCommands);
  $('st-check').onclick = async () => {
    const b = $('st-check');
    b.disabled = true; b.textContent = 'Sprawdzam…';
    const r = await api('/api/health/check', {});
    if (r && r.status && S.state) { S.state.status = r.status; }
    toast(r && r.ok ? 'Sprawdzono: ' + statusSummary(statusItems()).txt.toLowerCase() : 'Nie udało się sprawdzić (brak połączenia z DomHubem)', r && r.ok ? '' : 'err');
    openStatus(true);
  };
}

export function statusClick(ev) {
  if (ev.target.closest('[data-now]')) { ev.stopPropagation(); return navRoot(openNow); }
  const b = ev.target.closest('[data-st]');
  if (!b) return;
  ev.stopPropagation();
  navRoot(openStatus);
}

export function initStatusBar() {
  $('sbar').addEventListener('click', statusClick);
  setInterval(() => { if (S.state) renderStatusBar(); }, 5000);   // "brak polaczenia" i czasy "x min temu" bez czekania na stan
}
