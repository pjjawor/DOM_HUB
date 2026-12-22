/* DomHub: opieka nad domem (app/care.py). Laduje sie po panel3.js i uzywa jego funkcji.
   "Na teraz" (state.now), bateria i brak pradu, ostrzezenia IMGW, raport tygodniowy, kopia ustawien. */
'use strict';

const NOW_CLS = {bad: 'bad-t', warn: 'warn-t', info: ''};
const NOW_GO = {battery: () => openBattery(), warnings: () => openWarnings(), report: () => openReport(), backup: () => openBackup(), energy: () => goEnergy(),
  devices: () => openProtect(), tuya: () => openTuya(), sensors: () => openSensors(), presence: () => openPresence(), update: () => openUpdates(), status: () => openStatus()};
const kwhPl = (x, d = 1) => Number(x || 0).toFixed(d).replace('.', ',') + ' kWh';
const zlPl = (x) => Number(x || 0).toFixed(2).replace('.', ',') + ' zł';
const dayHm = (ts) => new Date(ts * 1000).toLocaleString('pl-PL', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'});

/* ===== "Na teraz" ============================================================================================= */
/* Lista z uslugi + to, co wie tylko panel (brak polaczenia, tryb demo, minutniki). */
function nowItems() {
  const s = S.state, out = [];
  if (!s || !S.connected) out.push({id: 'conn', level: 'bad', icon: '📡', title: 'Brak połączenia z DomHubem', text: 'Lista może być nieaktualna.'});
  if (!s) return out;
  if (s.demo) out.push({id: 'demo', level: 'warn', icon: '🧪', title: 'Tryb demo', text: 'hubctl import-devices'});
  return out.concat((s.now || {}).items || []);
}
function nowTimers() {
  return ((S.state || {}).timers || []).map((t) => ({id: 'timer:' + t.id, level: 'info', icon: '⏱️', title: t.label,
    text: 'Zostało ' + mmss(t.remaining - (t.paused ? 0 : (Date.now() - S.stateAt) / 1000)), timer: true}));
}
function nowRow(x) {
  const can = !x.timer && x.id !== 'conn' && x.id !== 'demo';
  return '<div class="now-row lv-' + x.level + '"><button class="now-main" data-a="now-open" data-go="' + esc(x.go || '') + '"' + (NOW_GO[x.go] ? '' : ' disabled') + '><span class="e">' + x.icon + '</span>' +
    '<span><b class="' + NOW_CLS[x.level] + '">' + esc(x.title) + '</b>' + (x.text ? '<small>' + esc(x.text) + '</small>' : '') + '</span></button>' +
    (can ? '<button class="now-ok" data-a="now-dismiss" data-id="' + esc(x.id) + '" aria-label="Wiem, ukryj">Wiem</button>' : '') + '</div>';
}
const NOW_OK = '<div class="empty now-calm"><span class="ok-t">✓</span> Nic nie wymaga uwagi</div>';
alerts = nowItems;                      // eslint-disable-line no-func-assign
Object.assign(MODULES.alerts, {
  desc: 'Tylko to, co wymaga uwagi: brak prądu, burza, coś długo włączone, lodówka bierze za dużo', size: [4, 3],
  render: (m, c) => {
    const all = nowItems().concat(nowTimers()), fit = Math.max(1, Math.floor(((c && c.ph || 200) - 34) / 58));
    const rows = all.length > fit ? all.slice(0, Math.max(1, fit - 1)) : all;
    return '<h3>' + esc(m.config.title || 'Na teraz') + '</h3>' + (all.length ? '<div class="now-list">' + rows.map(nowRow).join('') +
      (all.length > rows.length ? '<button class="btn small" data-a="now-all">jeszcze ' + (all.length - rows.length) + ' ›</button>' : '') + '</div>' : NOW_OK);
  },
});
function openNow() {
  const n = (S.state || {}).now || {}, all = nowItems().concat(nowTimers());
  showModal('Na teraz', '<div class="now-list big">' + (all.map(nowRow).join('') || NOW_OK) + '</div>' +
    '<div class="info-box"><b>Wiem</b> chowa sprawę, dopóki się nie skończy. Gdy pojawi się od nowa, znowu ją zobaczysz.</div>',
    (n.hidden ? '<button class="btn" id="now-back">Pokaż ukryte (' + n.hidden + ')</button><span class="grow"></span>' : '') +
    '<button class="btn" id="now-set">⚙ Co pilnować</button><button class="btn primary" data-close>Gotowe</button>');
  $('now-set').onclick = () => nav(openWarnings);
  if ($('now-back')) $('now-back').onclick = () => nowOp('restore');
}
const nowOp = async (op, body) => {
  const r = await postOk('/api/now/' + op, body || {});
  if (r.ok && S.state) { S.state.now = r.now; renderStatusBar(); if (S.mobile) renderMobile(); else renderPage(); }
  if (!$('modal').hidden && S.nav.length && S.nav[S.nav.length - 1].fn === openNow) openNow();
};
function goEnergy() {
  const i = ((S.panel || {}).pages || []).findIndex((p) => (p.modules || []).some((m) => m.type === 'energylist' || m.type === 'chart'));
  closeModal();
  if (i >= 0 && !S.mobile) goPage(i);
}
Object.assign(ACT3, {
  'now-open': (t) => { const f = NOW_GO[t.dataset.go]; if (f) return $('modal').hidden ? navRoot(f) : nav(f); },
  'now-dismiss': (t) => nowOp('dismiss', {id: t.dataset.id}), 'now-all': () => navRoot(openNow),
  'report-open': () => navRoot(openReport), 'battery-open': () => navRoot(openBattery), 'backup-open': () => navRoot(openBackup), 'warnings-open': () => navRoot(openWarnings),
});

/* Pasek na dole: 🔔 z liczba spraw; wygaszacz: tylko to, czego nie wolno przegapic. */
const oldStatusBar = renderStatusBar;
renderStatusBar = function () {         // eslint-disable-line no-func-assign
  oldStatusBar();
  const items = nowItems().filter((x) => x.level !== 'info' && x.id !== 'conn'), bar = S.mobile ? null : $('sbar');
  if (bar && items.length && bar.firstElementChild) {
    bar.firstElementChild.insertAdjacentHTML('afterend', '<button class="st-now lv-' + items[0].level + '" data-now>🔔 ' + esc(items.length === 1 ? items[0].title : items.length + ' ' + plN(items.length, 'sprawa', 'sprawy', 'spraw')) + '</button>');
  }
  const sv = $('sv-status'), big = items.filter((x) => /^(power:lost|imgw:|alarm:|silent:|long:)/.test(x.id)).slice(0, 3);
  if (sv && big.length) {
    sv.hidden = false;
    sv.innerHTML = big.map((x) => '<div>' + x.icon + ' ' + esc(x.title) + (x.text ? ' <small>' + esc(x.text) + '</small>' : '') + '</div>').join('') + sv.innerHTML;
  }
};
$('sbar').addEventListener('click', (ev) => { if (ev.target.closest('[data-now]')) { ev.stopImmediatePropagation(); navRoot(openNow); } }, true);

/* ===== bateria i brak pradu =================================================================================== */
const batLine = () => ((S.state || {}).battery || {}).line || '';
function gapTxt(sec) { const m = Math.max(1, Math.round(sec / 60)); return m < 60 ? m + ' min' : Math.floor(m / 60) + ' h' + (m % 60 ? ' ' + (m % 60) + ' min' : ''); }
async function openBattery() {
  const r = await api('/api/care');
  if (!r.ok) return toast('Nie można wczytać ustawień baterii', 'err');
  const b = r.battery, hist = (b.history || []).slice().reverse();
  if (!b.present) return showModal('Bateria i brak prądu', '<div class="info-box">Ten komputer nie zgłasza baterii.</div>', '<button class="btn primary" data-close>Gotowe</button>');
  const warn = !b.can ? '<div class="err-box">DomHub nie może sterować ładowaniem' + (b.error ? ' (' + esc(b.error) + ')' : '') + '. Po aktualizacji DomHuba prawa ustawiają się same.</div>' : '';
  showModal('Bateria i brak prądu', warn + '<div class="bat"><div class="bat-ico' + (b.pct <= 20 ? ' low' : '') + '"><i style="width:' + b.pct + '%"></i></div><div><b>' + esc(b.line) + '</b><span>' +
    (b.health ? 'Pojemność: ' + b.health + '% fabrycznej' : '') + (b.cycles ? ' · ' + b.cycles + ' cykli' : '') + '</span></div></div>' +
    '<div class="form"><label for="bt-on">Chroń baterię</label><input type="checkbox" id="bt-on"' + (b.enabled ? ' checked' : '') + '>' +
    '<div class="help">Bateria trzymana stale na 100% szybciej się zużywa. DomHub przestaje ją ładować przy wybranym poziomie.</div>' +
    '<label for="bt-lim">Trzymaj około</label><div class="rng"><input type="range" id="bt-lim" min="50" max="100" step="5" value="' + b.limit + '"><output>' + b.limit + '%</output></div>' +
    '<label for="bt-dr">Zejdź do tego poziomu od razu</label><input type="checkbox" id="bt-dr"' + (b.drain ? ' checked' : '') + '>' +
    '<div class="help">' + (b.drain_bad ? 'Na tym komputerze to nie działa, więc bateria zejdzie sama, powoli.' : 'Raz popracuje z baterii mimo ładowarki. Bez tego zostałaby na 100%.') + '</div></div>' +
    '<h4 class="sub">Kiedy nie było prądu</h4>' + (b.outage ? '<div class="err-box">' + (b.outage.kind === 'charger' ? 'Ładowarka odłączona' : 'Praca na baterii') + ' od ' + hmOf(b.outage.from) + '</div>' : '') +
    (hist.length ? '<ul class="changes">' + hist.map((x) => '<li><b>' + (x.kind === 'outage' ? '⚡ Brak prądu' : '🔌 Odłączona ładowarka') + ': ' + gapTxt(x.to - x.from) + '</b><span>' + dayHm(x.from) + '–' + hmOf(x.to) + '</span></li>').join('') + '</ul>'
      : '<p class="muted">Jeszcze nic nie zapisano.</p>') +
    '<div class="info-box">Gdy zniknie zasilanie, a gniazdka też przestaną odpowiadać, DomHub zapisze brak prądu. Gdy gniazdka działają, uzna, że ktoś odłączył ładowarkę.</div>',
    '<button class="btn" data-close>Anuluj</button><button class="btn primary" id="bt-ok">Zapisz</button>');
  $('bt-lim').oninput = () => { $('bt-lim').nextElementSibling.textContent = $('bt-lim').value + '%'; };
  $('bt-ok').onclick = async () => {
    const x = await api('/api/care', {battery: {enabled: $('bt-on').checked, limit: Number($('bt-lim').value), drain: $('bt-dr').checked}}, 'PUT');
    toast(x.ok ? 'Zapisano. Bateria: ' + x.battery.line : x.error || 'Błąd zapisu', x.ok ? '' : 'err');
    if (x.ok) navBack();
  };
}

/* ===== ostrzezenia pogodowe i progi =========================================================================== */
async function openWarnings() {
  const r = await api('/api/care');
  if (!r.ok) return toast('Nie można wczytać ustawień', 'err');
  const a = r.alerts, w = r.warnings;
  const list = (w.items || []).map((x) => '<div class="now-row lv-' + (x.level >= 3 ? 'bad' : 'warn') + '"><div class="now-main"><span class="e">' + x.icon + '</span><span><b>' + esc(x.name) + ' · stopień ' + x.level +
    (x.prob ? ' · ' + esc(x.prob) + '%' : '') + '</b><small>' + esc(x.when) + '</small><p>' + esc(x.text) + '</p></span></div></div>').join('');
  showModal('Ostrzeżenia i czego pilnować', (list ? '<div class="now-list big">' + list + '</div>' : '<div class="ok-box">' + (w.enabled ? 'Nie ma teraz ostrzeżeń dla Twojej okolicy.' : 'Ostrzeżenia pogodowe są wyłączone.') + '</div>') +
    (w.error ? '<div class="err-box">IMGW nie odpowiada: ' + esc(w.error) + '</div>' : '') +
    '<div class="form"><h4>Pogoda</h4><label for="wa-on">Ostrzeżenia IMGW</label><input type="checkbox" id="wa-on"' + (a.imgw ? ' checked' : '') + '>' +
    '<label for="wa-t">Kod powiatu</label><input type="text" data-osk id="wa-t" value="' + esc(a.teryt || '') + '">' +
    '<div class="help">4 cyfry. Poznań to 3064, powiat poznański 3021. Kilka kodów oddziel przecinkiem.</div>' +
    '<h4>Coś jest długo włączone</h4><label>Pobiera ponad</label>' + numStepHtml({k: 'w', min: 0, max: 5000, step: 50, unit: 'W'}, 'wa-w', a.long_watts) +
    '<label>Dłużej niż</label>' + numStepHtml({k: 'm', min: 0, max: 1440, step: 15, unit: 'min'}, 'wa-m', a.long_minutes) +
    '<div class="help">Na przykład piekarnik albo grzejnik. 0 wyłącza pilnowanie.</div></div>' +
    '<p class="muted small">Źródło ostrzeżeń: Instytut Meteorologii i Gospodarki Wodnej – Państwowy Instytut Badawczy (IMGW-PIB). Dane zostały przetworzone.' + (w.checked ? ' Sprawdzono ' + esc(ago(w.checked)) + '.' : '') + '</p>' + oskHtml(),
    '<button class="btn" data-close>Anuluj</button><button class="btn primary" id="wa-ok">Zapisz</button>');
  bindSteppers($('modal-body'));
  oskBind($('modal-body'), true);
  $('wa-ok').onclick = async () => {
    const x = await api('/api/care', {alerts: {imgw: $('wa-on').checked, teryt: $('wa-t').value, long_watts: $('wa-w').value, long_minutes: $('wa-m').value}}, 'PUT');
    toast(x.ok ? 'Zapisano' : x.error || 'Błąd zapisu', x.ok ? '' : 'err');
    if (x.ok) navBack();
  };
}

/* ===== raport tygodniowy ====================================================================================== */
const WEEK_D = ['pn', 'wt', 'śr', 'cz', 'pt', 'so', 'nd'];
function weekBars(days) {
  const max = Math.max(0.01, ...days), top = days.indexOf(Math.max(...days));
  return '<div class="wk">' + days.map((d, i) => '<div class="' + (i === top ? 'top' : '') + '"><em>' + Number(d).toFixed(1).replace('.', ',') + '</em><i style="height:' + Math.round(6 + 74 * d / max) + 'px"></i><span>' + WEEK_D[i] + '</span></div>').join('') + '</div>';
}
const pctHtml = (p) => p == null ? '' : '<span class="wk-pct ' + (p > 0 ? 'warn-t' : 'ok-t') + '">' + (p === 0 ? 'tyle samo co' : Math.abs(p) + '% ' + (p > 0 ? 'więcej' : 'mniej') + ' niż') + ' tydzień wcześniej</span>';
const repHead = (r) => '<div class="wk-sum"><b>' + kwhPl(r.kwh) + '</b>' + (r.zl != null ? '<b>' + zlPl(r.zl) + '</b>' : '') + pctHtml(r.pct) + '</div>';
MODULES.report = {
  n: 'Raport tygodniowy', e: '📊', desc: 'Ostatni pełny tydzień: ile prądu, ile złotych, co zużyło więcej', size: [4, 3], min: [3, 2],
  fields: [F.text('title', 'Tytuł')], def: {title: 'Ostatni tydzień'},
  render: (m, c) => {
    const r = (S.state || {}).report;
    return '<h3>' + esc(m.config.title || 'Ostatni tydzień') + '</h3>' + (r ? '<button class="wk-mod" data-a="report-open"><small>' + esc(r.title) + '</small>' + repHead(r) + ((c && c.ph || 0) >= 230 ? weekBars(r.days) : '') + '</button>'
      : '<div class="empty">Pierwszy raport powstanie w poniedziałek rano, po pełnym tygodniu pomiarów.</div>');
  },
};
async function openReport(i = 0) {
  const r = await api('/api/report');
  if (!r.ok) return toast('Nie można wczytać raportu', 'err');
  const it = r.items || [], x = it[i];
  if (!x) return showModal('Raport tygodniowy', '<div class="info-box">Pierwszy raport powstanie w poniedziałek rano, po pełnym tygodniu pomiarów.</div>', '<button class="btn primary" data-close>Gotowe</button>');
  if (i === 0) api('/api/report/seen', {});
  const row = (d) => { const ch = d.prev == null ? null : d.kwh - d.prev;
    return '<tr><td>' + esc(d.name) + '</td><td>' + kwhPl(d.kwh) + '</td><td>' + (d.zl != null ? zlPl(d.zl) : '') + '</td><td class="' + (ch == null || Math.abs(ch) < 0.05 ? 'muted' : ch > 0 ? 'warn-t' : 'ok-t') + '">' +
      (ch == null ? '—' : Math.abs(ch) < 0.05 ? 'bez zmian' : (ch > 0 ? '+' : '−') + kwhPl(Math.abs(ch))) + '</td></tr>'; };
  showModal('Raport tygodniowy', '<div class="wk-nav"><button class="btn" id="wk-prev"' + (i + 1 < it.length ? '' : ' disabled') + ' aria-label="Starszy tydzień">◀</button><b>' + esc(x.title) + '</b><button class="btn" id="wk-next"' + (i > 0 ? '' : ' disabled') + ' aria-label="Nowszy tydzień">▶</button></div>' +
    repHead(x) + '<ul class="wk-notes">' + (x.notes || []).map((n) => '<li>' + esc(n) + '</li>').join('') + '</ul>' + weekBars(x.days) +
    '<table class="wk-t"><thead><tr><th>Urządzenie</th><th>Zużycie</th><th>Koszt</th><th>Zmiana</th></tr></thead><tbody>' + x.devices.map(row).join('') + '</tbody></table>' +
    '<div class="info-box">Liczą się tylko urządzenia z pomiarem i szacowane, nie cały rachunek. ' + (x.zl == null ? 'Kwoty pojawią się, gdy policzy je arkusz.' : 'Kwoty liczy arkusz według Twojego cennika.') + '</div>',
    '<button class="btn primary" data-close>Gotowe</button>');
  $('wk-prev').onclick = () => openReport(i + 1);
  $('wk-next').onclick = () => openReport(i - 1);
}

/* ===== kopia ustawien ========================================================================================= */
const DRIVE_TXT = {ok: ['ok-t', 'działa'], off: ['', 'nieskonfigurowana'], disabled: ['', 'wyłączona'], error: ['bad-t', 'ostatnio się nie udała'], old_script: ['warn-t', 'czeka na nowy skrypt']};
async function openBackup(msg) {
  const r = await api('/api/backup');
  if (!r.ok) return toast('Nie można wczytać kopii', 'err');
  const d = DRIVE_TXT[r.drive] || DRIVE_TXT.off, loc = r.local || [];
  showModal('Kopia ustawień', (typeof msg === 'string' ? msg : '') + '<div class="stat"><div><span>Ostatnia kopia na Chromebooku</span><b>' + (r.at ? dayHm(r.at) : 'jeszcze nie było') + '</b></div>' +
    '<div><span>Kopia na Dysku Google</span><b class="' + d[0] + '">' + d[1] + (r.drive === 'ok' && r.drive_at ? ', ' + dayHm(r.drive_at) : '') + '</b></div>' + (r.drive_error ? '<div><span>Powód</span><b>' + esc(r.drive_error) + '</b></div>' : '') + '</div>' +
    (r.drive === 'old_script' ? '<div class="info-box"><b>Jak włączyć kopię na Dysku</b><ol><li>Na komputerze otwórz arkusz „DomHub - klucze”, potem Rozszerzenia → Apps Script.</li><li>Wklej cały nowy plik <b>sheets/klucze.gs</b> z GitHuba i zapisz.</li>' +
      '<li>Wdróż → Zarządzaj wdrożeniami → ołówek → Wersja: Nowa wersja → Wdróż. Adres zostaje ten sam.</li><li>Wróć tutaj i dotknij „Zrób kopię teraz”.</li></ol></div>' : '') +
    '<div class="info-box">W kopii są: ' + esc((r.what || []).join(', ')) + ' oraz ustawienia głosu, ekranu i wiadomości. Robi się sama raz na dobę, gdy coś się zmieni. <b>Haseł i kluczy w niej nie ma.</b> Wyjątek: hasło Wi-Fi dla gości, jeśli masz je w module z kodem QR.</div>' +
    '<h4 class="sub">Przywróć</h4><div class="bk-list">' + (r.drive === 'ok' ? '<button class="btn" data-bk="drive">☁️ Najnowsza z Dysku</button>' : '') +
    loc.map((x) => '<button class="btn" data-bk="' + esc(x.name) + '">💾 ' + esc(x.at) + '</button>').join('') + (loc.length ? '' : '<span class="muted">Brak kopii na Chromebooku.</span>') + '</div>' +
    '<input type="file" id="bk-file" accept=".json,application/json" hidden>',
    (isKiosk() ? '' : '<a class="btn" href="/api/backup/file" download>⬇ Pobierz plik</a><button class="btn" id="bk-up">⬆ Z pliku</button>') + '<span class="grow"></span><button class="btn primary" id="bk-now">Zrób kopię teraz</button>');
  $('bk-now').onclick = async () => {
    const b = $('bk-now'); b.disabled = true; b.textContent = 'Zapisuję…';
    const x = await api('/api/backup', {});
    openBackup(x.ok ? '<div class="ok-box">Kopia zapisana' + (x.drive === 'ok' ? ' na Chromebooku i na Dysku.' : ' na Chromebooku.') + '</div>' : '<div class="err-box">' + esc(x.error || 'Nie udało się zapisać kopii') + '</div>');
  };
  const ask = async (src) => {
    const c = await api('/api/backup/restore', Object.assign({check: true}, src));
    if (!c.ok) return openBackup('<div class="err-box">' + esc(c.error || 'Nie udało się wczytać kopii') + '</div>');
    confirmBox('Przywrócić kopię z ' + c.saved_at.replace('T', ' ').slice(0, 16) + '? Wróci: ' + (c.what || []).concat(c.config && c.config.length ? ['ustawienia'] : []).join(', ') +
      '. Obecny stan najpierw zapiszę jako kopię, potem DomHub uruchomi się ponownie (ok. 20 s).', async () => {
      const x = await api('/api/backup/restore', src);
      toast(x.ok ? 'Przywrócono. DomHub uruchamia się ponownie…' + (x.errors && x.errors.length ? ' Nie udało się: ' + x.errors.join('; ') : '') : x.error || 'Nie udało się przywrócić', x.ok ? '' : 'err');
      if (x.ok) setTimeout(() => location.reload(), 22000);
    }, 'Przywróć');
  };
  $('modal-body').onclick = (ev) => { const b = ev.target.closest('[data-bk]'); if (b) ask(b.dataset.bk === 'drive' ? {source: 'drive'} : {name: b.dataset.bk}); };
  if ($('bk-up')) {
    $('bk-up').onclick = () => $('bk-file').click();
    $('bk-file').onchange = async () => {
      const f = $('bk-file').files[0];
      if (!f) return;
      let data = null;
      try { data = JSON.parse(await f.text()); } catch (e) { return openBackup('<div class="err-box">Ten plik nie jest kopią ustawień DomHuba.</div>'); }
      ask({source: 'file', data});
    };
  }
}

/* ===== menu ustawien i telefon ================================================================================ */
Object.assign(SETTINGS_GO, {now: openNow, battery: openBattery, warnings: openWarnings, report: openReport, backup: openBackup});
const oldTop3 = mobileTop3;
mobileTop3 = function (s) {             // eslint-disable-line no-func-assign
  const items = nowItems().filter((x) => x.id !== 'conn');
  return (items.length ? '<section class="mb-card mb-now"><h3>🔔 Na teraz</h3><div class="now-list">' + items.map(nowRow).join('') + '</div></section>' : '') + oldTop3(s);
};
const oldCards3 = mobileCards3;
mobileCards3 = function (s) {           // eslint-disable-line no-func-assign
  const r = s.report;
  return oldCards3(s) + '<section class="mb-card"><h3>📊 Raport tygodniowy</h3>' + (r ? '<button class="wk-mod" data-a="report-open"><small>' + esc(r.title) + '</small>' + repHead(r) + weekBars(r.days) + '</button>' : '<p class="muted small">Pierwszy powstanie w poniedziałek rano.</p>') + '</section>' +
    '<section class="mb-card"><h3>🛡️ Opieka</h3><div class="bk-list"><button class="btn" data-a="warnings-open">⛈️ Ostrzeżenia</button><button class="btn" data-a="battery-open">🔋 Bateria</button><button class="btn" data-a="backup-open">🗄️ Kopia ustawień</button></div></section>';
};
MODULE_CATS.find((c) => c[0] === 'energy')[2].push('report');

/* Jednorazowo: "Na teraz" na stronie Centrum w miejscu drugiej pogody (pogoda zostaje na pierwszej stronie i w powitaniu). */
const oldMigrate3 = migratePanel3;
migratePanel3 = function (p) {          // eslint-disable-line no-func-assign
  let ch = oldMigrate3(p);
  if (p && p.pages && (p.mig || 0) < 2) {
    p.mig = 2; ch = true;
    const pg = p.pages.find((x) => x.id === 'centrum'), w = pg && pg.modules.find((m) => m.type === 'weather' && m.x === 8 && m.y === 0 && m.w === 4 && m.h === 2);
    if (w && !pg.modules.some((m) => m.type === 'alerts') && p.pages.some((x) => x !== pg && x.modules.some((m) => m.type === 'weather'))) {
      pg.modules[pg.modules.indexOf(w)] = Object.assign(M3('alerts', 8, 0, 4, 2), {id: 'c-now'});
    }
  }
  return ch;
};
