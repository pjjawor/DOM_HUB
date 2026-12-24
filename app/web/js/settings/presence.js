/* Obecnosc w domu. */
import {refresh} from '../app/connection.js';
import {openAutos} from '../automations/list.js';
import {GREET_TIMES} from '../automations/spec.js';
import {api} from '../core/api.js';
import {closeModal, nav, showModal} from '../core/dialog.js';
import {$, clone, esc} from '../core/dom.js';
import {DAYS_PL} from '../core/format.js';
import {oskBind, oskHtml} from '../core/keyboard.js';
import {isKiosk, S} from '../core/state.js';
import {bindSteppers, numStepHtml, timeStepHtml} from '../core/steppers.js';
import {toast} from '../core/toast.js';
import {openScan} from './scan.js';

export function presenceLine() {
  const p = S.state && S.state.presence;
  if (!p || !p.configured) return 'ekran gaśnie, gdy nikogo nie ma (telefon w Wi-Fi)';
  if ((p.stale || []).length) return '⚠️ ' + p.stale.join(', ') + ': sprawdź Wi-Fi w telefonie';
  return p.home ? 'teraz: ktoś jest w domu' : 'teraz: nikogo nie ma, ekran wyłączony';
}

function presenceStatusHtml(st) {
  if (!st.configured) return '<div class="info-box">Wykrywanie jest wyłączone albo nie ma telefonu ani harmonogramu — ekran działa jak dotąd (wygaszacz, potem wyłączenie po czasie z „Ekran i wygaszacz”).</div>';
  const since = st.since ? new Date(st.since * 1000).toLocaleTimeString('pl-PL', {hour: '2-digit', minute: '2-digit'}) : '';
  const why = (st.home ? st.reasons : st.away_reasons) || [];
  const stale = (st.stale || []).length ? '<div class="err-box"><b>📱 ' + esc(st.stale.join(', ')) + ': nie widać od ponad doby, choć ktoś jest w domu.</b> ' +
    'Sprawdź, czy w telefonie jest włączone Wi-Fi (albo Bluetooth) i domowa sieć. Jeśli tak, telefon zmienił adres: usuń go z listy i wybierz ponownie. Do tego czasu nie decyduje o tym, czy ktoś jest.</div>' : '';
  return stale + '<div class="' + (st.home ? 'ok-box' : 'info-box') + '"><b>' + (st.home ? '🏠 Ktoś jest w domu' : '🚪 Nikogo nie ma') + '</b>' +
    (since ? ' od ' + since : '') + (why.length ? '<br>' + esc(why.join(' · ')) : '') + '</div>';
}

export async function openPresence(msg) {
  const r = await api('/api/presence');
  if (!r || !r.ok) return toast('Nie można wczytać ustawień obecności', 'err');
  const P = S.pres = {phones: r.phones.map((p) => ({name: p.name, mac: p.mac, gap: p.gap})), schedule: clone(r.schedule || []),
    bt: (r.bt || []).map((p) => ({name: p.name, mac: p.mac, role: p.role, gap: p.gap}))};
  const ago = (ts) => {
    if (!ts) return 'jeszcze nie widziany';
    const m = Math.round((Date.now() / 1000 - ts) / 60);
    return m < 2 ? 'w sieci przed chwilą' : 'ostatnio ' + (m < 90 ? m + ' min temu' : new Date(ts * 1000).toLocaleString('pl-PL', {weekday: 'short', hour: '2-digit', minute: '2-digit'}));
  };
  const known = Object.fromEntries(r.phones.map((p) => [p.mac, p])), knownBt = Object.fromEntries((r.bt || []).map((p) => [p.mac, p]));
  let h = (msg || '') + presenceStatusHtml(r.state) +
    '<div class="form"><label for="pr-en">Wykrywaj, czy ktoś jest w domu</label><input type="checkbox" id="pr-en"' + (r.enabled ? ' checked' : '') + '></div>' +
    '<h4>📱 Telefon w Wi-Fi</h4><p class="muted">Telefon w domowej sieci = jesteś w domu. Telefony usypiają Wi-Fi, dlatego „poza domem” dopiero po kilkunastu minutach bez odpowiedzi.</p>' +
    '<div id="pr-phones"></div>' +
    '<div class="row-btns" style="display:flex;gap:10px;flex-wrap:wrap;margin:10px 0">' +
    (isKiosk() ? '' : '<button class="btn" id="pr-me" type="button">📱 To jest mój telefon</button>') +
    '<button class="btn" id="pr-scan" type="button">🔎 Wybierz z urządzeń w sieci</button></div><div id="pr-net"></div>' +
    '<div class="form"><label for="pr-name">Nazwa</label><input type="text" id="pr-name" data-osk placeholder="np. Mój telefon">' +
    '<label for="pr-mac">Adres MAC</label><input type="text" id="pr-mac" data-osk placeholder="np. a4:5e:60:12:34:56">' +
    '<span></span><button class="btn" id="pr-add" type="button">Dodaj telefon</button></div>' + oskHtml() + '<div class="form">' +
    '<label for="pr-away">Poza domem, gdy telefonu nie ma przez</label>' +
    numStepHtml({min: 3, max: 240, step: 1, unit: ' min', presets: [[10, '10 min'], [15, '15 min'], [30, '30 min'], [60, '1 h']]}, 'pr-away', r.away_minutes) + '</div>' +
    '<div class="info-box">W telefonie ustaw dla domowej sieci Wi-Fi <b>stały adres</b>: Android → Wi-Fi → sieć → Prywatność → „Użyj MAC urządzenia” albo stały losowy; iPhone → Wi-Fi → (i) → „Prywatny adres Wi-Fi”: „Stały” lub wyłączony. Inaczej telefon co jakiś czas zmieni adres i zniknie z listy. iPhone w uśpieniu bywa niewidoczny — wtedy wydłuż czas wyżej.</div>' +
    '<h4>🔵 Telefon lub zegarek przez Bluetooth</h4><p class="muted">Dobre uzupełnienie Wi-Fi: DomHub co minutę pyta telefon o tym adresie, czy jest w pobliżu (ok. 10 m, bez parowania). Działa też, gdy Wi-Fi w telefonie śpi.</p>' +
    '<div id="pr-bt"></div><div class="row-btns" style="display:flex;gap:10px;flex-wrap:wrap;margin:10px 0"><button class="btn" id="pr-btscan" type="button">🔎 Znajdź przez Bluetooth</button>' +
    '<button class="btn" id="pr-btadd" type="button">Dodaj wpisany niżej adres</button></div>' +
    '<div class="form"><label for="pr-btname">Nazwa</label><input type="text" id="pr-btname" data-osk placeholder="np. Mój telefon"><label for="pr-btmac">Adres Bluetooth</label><input type="text" id="pr-btmac" data-osk placeholder="np. A4:5E:60:12:34:56">' +
    '<div class="help">Android: Ustawienia → Informacje o telefonie → Informacje o stanie → Adres Bluetooth. Zegarek zostawiony w domu nie znaczy, że ktoś jest — liczy się tylko, gdy pojawi się po dłuższej przerwie.</div>' +
    '<label for="pr-whrs">Zegarek: znak powrotu po przerwie</label>' + numStepHtml({min: 1, max: 48, step: 1, unit: ' h', presets: [[2, '2 h'], [3, '3 h'], [6, '6 h']]}, 'pr-whrs', r.watch_hours) + '</div>' +
    '<h4>👋 Powitanie po powrocie</h4>' + (r.greet ? '<div class="form"><label for="pr-greet">Mochi wita: napis „Witaj w domu” i głos</label><input type="checkbox" id="pr-greet"' + (r.greet.enabled ? ' checked' : '') + '>' +
      (r.greet.minutes == null ? '' : '<label for="pr-gmin">Jak długo widać napis (dotknięcie zawsze go zamyka)</label>' + numStepHtml({min: 0, max: 360, step: 1, unit: ' min', presets: GREET_TIMES}, 'pr-gmin', r.greet.minutes)) + '</div>' : '') +
    '<p class="muted">Przy każdym telefonie i zegarku wybierasz, po jakiej przerwie powitać. Wrócisz wcześniej — nie ma powitania, a ekran czeka na dotyk. Wyjścia krótsze niż ' + r.away_minutes + ' min DomHub w ogóle pomija. ' +
    'Ten sam telefon w Wi-Fi i w Bluetooth ustaw tak samo. W ciszy nocnej jest sam napis, bez głosu.</p>' +
    '<h4>Co jeszcze znaczy „ktoś jest”</h4><div class="form">' +
    '<label for="pr-motion">Czujnik ruchu lub obecności' + ((r.motion_now || []).length ? ' (teraz: ' + esc(r.motion_now.join(', ')) + ')' : '') + '</label><input type="checkbox" id="pr-motion"' + (r.motion !== false ? ' checked' : '') + '>' +
    '<label for="pr-touch">Dotyk panelu lub „Hej Mochi” — ktoś jest przez</label>' +
    numStepHtml({min: 1, max: 240, step: 5, unit: ' min', presets: [[15, '15 min'], [30, '30 min'], [60, '1 h']]}, 'pr-touch', r.touch_minutes) +
    '<label for="pr-lights">Zapalone światło</label><input type="checkbox" id="pr-lights"' + (r.lights ? ' checked' : '') + '></div>' +
    (r.devices.length ? '<p class="muted">Urządzenie pobiera więcej niż próg (np. włączony komputer):</p><div class="pr-devs">' + r.devices.map((d) =>
      '<div class="inp-row"><label class="nm"><input type="checkbox" data-pd="' + esc(d.id) + '"' + (d.watts ? ' checked' : '') + '> <b style="display:inline">' + esc(d.name) + '</b>' +
      '<span> · teraz ' + (d.power_w == null ? '—' : Math.round(d.power_w) + ' W') + '</span></label>' +
      '<span class="muted">powyżej</span><input type="number" class="pr-w" data-pw="' + esc(d.id) + '" min="1" max="5000" value="' + (d.watts || 20) + '" style="width:80px"> W</div>').join('') + '</div>' : '') +
    '<h4>🗓️ Harmonogram: zwykle nikogo nie ma</h4><p class="muted">Np. praca pn–pt. Nazwy okna użyjesz w automatyzacjach („wracam z: Praca”). W tych godzinach ekran jest wyłączony, chyba że telefon jest w sieci, ktoś dotknie panelu albo działa wybrane urządzenie.</p>' +
    '<div id="pr-sched"></div><button class="btn" id="pr-sadd" type="button">➕ Dodaj godziny</button>' +
    '<h4>🖥️ Ekran</h4><div class="form">' +
    '<label for="pr-off">Gdy nikogo nie ma — ekran całkowicie wyłączony (bez wygaszacza i wiadomości)</label><input type="checkbox" id="pr-off"' + (r.screen.away_off !== false ? ' checked' : '') + '>' +
    '<label for="pr-arr">Gdy wracasz do domu</label><select id="pr-arr">' + [['saver', 'pokaż wygaszacz (zegar, wiadomości), potem wyłącz po czasie'], ['panel', 'włącz panel'], ['dark', 'nic — ekran czeka na dotyk']]
      .map(([k, l]) => '<option value="' + k + '"' + (r.screen.arrive === k ? ' selected' : '') + '>' + esc(l) + '</option>').join('') + '</select></div>' +
    '<div class="info-box">Bez nikogo w domu ekran nie świeci i nie przewija wiadomości. Wygaszacz przy obecności gaśnie po ' + (r.screen.saver_minutes || 0) + ' min (⚙ → Ekran i wygaszacz).</div>' +
    '<div class="info-box">Co ma się dziać po powrocie albo wyjściu (powitanie, światło…): <button class="btn small" type="button" id="pr-autos">⚡ Automatyzacje</button></div><div id="pr-msg"></div>';
  showModal('Obecność w domu', h, '<button class="btn" id="pr-check">↻ Sprawdź teraz</button><span style="flex:1"></span><button class="btn" data-close>Anuluj</button><button class="btn primary" id="pr-save">Zapisz</button>');
  bindSteppers($('modal-body'));
  oskBind($('modal-body'), true);
  $('pr-autos').onclick = () => nav(openAutos);
  const say = (cls, t) => { $('pr-msg').innerHTML = '<div class="' + cls + '">' + t + '</div>'; };
  // po jakiej nieobecnosci powitac: osobno dla kazdego telefonu i zegarka
  const gapSel = (list, i, p) => {
    const v = p.gap ?? (p.role === 'watch' ? 180 : 30), opts = [0, 15, 30, 45, 60, 120, 180, 360, 720];
    if (!opts.includes(v)) opts.push(v);
    return '<label class="pr-gap">👋 powitaj <select data-gap="' + list + ':' + i + '" aria-label="Po jakiej przerwie powitać: ' + esc(p.name) + '">' + opts.sort((a, b) => a - b).map((m) =>
      '<option value="' + m + '"' + (m === v ? ' selected' : '') + '>' + (!m ? 'zawsze' : 'po ' + (m < 60 || m % 60 ? m + ' min' : m / 60 + ' h')) + '</option>').join('') + '</select></label>';
  };
  const drawPhones = () => {
    $('pr-phones').innerHTML = P.phones.length ? P.phones.map((p, i) => {
      const k = known[p.mac];
      return '<div class="inp-row"><div class="nm"><b>' + (k && k.here ? '🟢 ' : '⚪ ') + esc(p.name) + '</b><span>' + esc(p.mac) + (k && k.ip ? ' · ' + esc(k.ip) : '') +
        ' · ' + esc(k ? ago(k.last) : 'nowy — sprawdzę po zapisaniu') + (k && k.random ? ' · adres prywatny' : '') + '</span></div>' +
        gapSel('phones', i, p) + '<button class="btn small danger" type="button" data-prdel="' + i + '">Usuń</button></div>';
    }).join('') : '<p class="muted">Brak telefonu — dodaj go niżej.</p>';
  };
  const addPhone = (name, mac) => {
    mac = String(mac || '').trim().toLowerCase().replace(/-/g, ':');
    if (!/^[0-9a-f]{2}(:[0-9a-f]{2}){5}$/.test(mac)) return say('err-box', 'Zły adres MAC: 6 par znaków 0–9 a–f, np. a4:5e:60:12:34:56.');
    if (P.phones.some((p) => p.mac === mac)) return say('info-box', 'Ten telefon już jest na liście.');
    if (P.phones.length >= 5) return say('err-box', 'Najwyżej 5 telefonów.');
    P.phones.push({name: (name || 'Telefon').slice(0, 30), mac});
    drawPhones();
    say('info-box', '✓ Dodano ' + esc(mac) + '. Pamiętaj o „Zapisz”.');
  };
  const drawSched = () => {
    $('pr-sched').innerHTML = P.schedule.map((rl, i) => '<div class="pr-rule" data-ri="' + i + '"><div class="checks">' +
      DAYS_PL.map((d, j) => '<label><input type="checkbox" data-rd="' + (j + 1) + '"' + (rl.days.includes(j + 1) ? ' checked' : '') + '>' + d + '</label>').join('') +
      '<button class="btn small danger" type="button" data-rdel="' + i + '">Usuń</button></div>' +
      '<input type="text" data-osk data-rn="' + i + '" value="' + esc(rl.name || '') + '" maxlength="24" placeholder="Nazwa, np. Praca, Trening" aria-label="Nazwa okna">' +
      '<div class="pr-times"><span class="muted">od</span>' + timeStepHtml('pr-s' + i, rl.start) + '<span class="muted">do</span>' + timeStepHtml('pr-e' + i, rl.end) + '</div></div>').join('') ||
      '<p class="muted">Brak — ekran zależy tylko od telefonu i dotyku.</p>';
    bindSteppers($('pr-sched'));
    oskBind($('modal-body'), true);
  };
  const drawBt = () => {
    $('pr-bt').innerHTML = P.bt.length ? P.bt.map((p, i) => {
      const k = knownBt[p.mac];
      return '<div class="inp-row"><div class="nm"><b>' + (k && k.here ? '🟢 ' : '⚪ ') + (p.role === 'watch' ? '⌚ ' : '📱 ') + esc(p.name) + '</b><span>' + esc(p.mac) + ' · ' +
        esc(k ? (k.result === 'error' ? 'Bluetooth DomHuba nie odpowiada' : k.last ? ago(k.last).replace('w sieci', 'w pobliżu') : 'jeszcze nie odpowiedział') : 'nowy — sprawdzę po zapisaniu') + '</span></div>' +
        gapSel('bt', i, p) + '<button class="btn small" type="button" data-btrole="' + i + '">' + (p.role === 'watch' ? 'to telefon' : 'to zegarek') + '</button><button class="btn small" type="button" data-bttest="' + i + '">Sprawdź</button>' +
        '<button class="btn small danger" type="button" data-btdel="' + i + '">Usuń</button></div>';
    }).join('') : '<p class="muted">Brak — możesz dodać telefon i zegarek.</p>';
  };
  const readSched = () => {
    document.querySelectorAll('.pr-rule').forEach((row) => {
      const i = Number(row.dataset.ri);
      P.schedule[i] = {days: [...row.querySelectorAll('[data-rd]')].filter((x) => x.checked).map((x) => Number(x.dataset.rd)),
        start: $('pr-s' + i).value, end: $('pr-e' + i).value, name: row.querySelector('[data-rn]').value.trim()};
    });
  };
  drawPhones(); drawSched(); drawBt();
  $('modal-body').onchange = (ev) => {
    const g = ev.target.closest('[data-gap]');
    if (g) { const [k, i] = g.dataset.gap.split(':'); P[k][Number(i)].gap = Number(g.value); }
  };
  $('modal-body').onclick = async (ev) => {
    const bt = ev.target.closest('[data-btdel],[data-btrole],[data-bttest]');
    if (bt) {
      const d = bt.dataset;
      if (d.btdel) P.bt.splice(Number(d.btdel), 1);
      else if (d.btrole) { const p = P.bt[Number(d.btrole)]; p.role = p.role === 'watch' ? 'phone' : 'watch'; p.gap = p.role === 'watch' ? 180 : 30; }
      else {
        bt.textContent = '⏳…';
        const t = await api('/api/bluetooth/test', {mac: P.bt[Number(d.bttest)].mac});
        toast(t.text || t.error || 'Błąd', t.ok ? '' : 'err');
      }
      return drawBt();
    }
    const d = ev.target.closest('[data-prdel]');
    if (d) { P.phones.splice(Number(d.dataset.prdel), 1); drawPhones(); return; }
    const rd = ev.target.closest('[data-rdel]');
    if (rd) { readSched(); P.schedule.splice(Number(rd.dataset.rdel), 1); drawSched(); return; }
    const pick = ev.target.closest('[data-pick]');
    if (pick) addPhone(pick.dataset.name || 'Telefon', pick.dataset.pick);
  };
  $('pr-btscan').onclick = () => nav(openScan, 'bt');
  $('pr-btadd').onclick = () => {
    const mac = $('pr-btmac').value.trim().toLowerCase().replace(/-/g, ':');
    if (!/^[0-9a-f]{2}(:[0-9a-f]{2}){5}$/.test(mac)) return say('err-box', 'Zły adres Bluetooth: 6 par znaków 0–9 a–f, np. A4:5E:60:12:34:56.');
    if (P.bt.some((p) => p.mac === mac)) return say('info-box', 'Ten adres już jest na liście.');
    P.bt.push({name: ($('pr-btname').value.trim() || 'Telefon').slice(0, 30), mac, role: /watch|zegar/i.test($('pr-btname').value) ? 'watch' : 'phone'});
    drawBt();
    say('info-box', '✓ Dodano ' + esc(mac) + '. Pamiętaj o „Zapisz”.');
  };
  $('pr-add').onclick = () => addPhone($('pr-name').value.trim(), $('pr-mac').value);
  $('pr-sadd').onclick = () => { readSched(); P.schedule.push({days: [1, 2, 3, 4, 5], start: '07:30', end: '16:00'}); drawSched(); };
  if ($('pr-me')) $('pr-me').onclick = async () => {
    say('info-box busy', '⏳ Sprawdzam ten telefon…');
    const w = await api('/api/presence/whoami');
    if (!w.ok) return say('err-box', esc(w.error || 'Nie udało się'));
    addPhone('Mój telefon', w.mac);
    if (w.random) say('info-box', '✓ Dodano ' + esc(w.mac) + ' (adres prywatny — ustaw go jako stały, patrz niżej). Pamiętaj o „Zapisz”.');
  };
  $('pr-scan').onclick = async () => {
    $('pr-net').innerHTML = '<div class="info-box busy">⏳ Szukam urządzeń w sieci (ok. 5 s)…</div>';
    const n = await api('/api/presence/network');
    if (!n.ok) { $('pr-net').innerHTML = '<div class="err-box">' + esc(n.error || 'Błąd') + '</div>'; return; }
    const list = n.devices.filter((x) => !x.tuya);
    $('pr-net').innerHTML = '<p class="muted">Dotknij swojego telefonu. Nie wiesz, który? Wyłącz w nim Wi-Fi, odśwież listę, włącz i odśwież znowu — nowy wpis to on. Telefony zwykle mają „adres prywatny”.</p>' +
      (list.length ? list.map((x) => '<div class="inp-row"><div class="nm"><b>' + esc(x.name || x.ip) + '</b><span>' + esc(x.ip) + ' · ' + esc(x.mac) +
        (x.random ? ' · adres prywatny (zwykle telefon)' : '') + '</span></div><button class="btn small" type="button" data-pick="' + esc(x.mac) + '" data-name="' +
        esc((x.name || 'Telefon').split('.')[0]) + '">Wybierz</button></div>').join('') : '<p class="muted">Nic nie znaleziono.</p>');
  };
  $('pr-check').onclick = async () => {
    say('info-box busy', '⏳ Sprawdzam (ok. 10 s)…');
    const c = await api('/api/presence/check', {});
    if (c.ok) { for (const p of c.phones) known[p.mac] = p; for (const p of c.bt || []) knownBt[p.mac] = p; drawPhones(); drawBt(); $('pr-msg').innerHTML = presenceStatusHtml(c.state); }
  };
  $('pr-save').onclick = async () => {
    readSched();
    const devices = [...document.querySelectorAll('[data-pd]')].filter((x) => x.checked)
      .map((x) => ({id: x.dataset.pd, watts: Number(document.querySelector('[data-pw="' + CSS.escape(x.dataset.pd) + '"]').value) || 20}));
    const body = {enabled: $('pr-en').checked, phones: P.phones, away_minutes: Number($('pr-away').value) || 15,
      touch_minutes: Number($('pr-touch').value) || 30, lights: $('pr-lights').checked, motion: $('pr-motion').checked, watch_hours: Number($('pr-whrs').value) || 3,
      bt_phones: P.bt.filter((p) => p.role !== 'watch'), bt_watches: P.bt.filter((p) => p.role === 'watch'), devices, schedule: P.schedule,
      screen: {away_off: $('pr-off').checked, arrive: $('pr-arr').value}};
    if ($('pr-greet')) body.greet = Object.assign({enabled: $('pr-greet').checked}, $('pr-gmin') ? {minutes: Number($('pr-gmin').value)} : {});
    if (body.schedule.some((x) => !x.days.length)) return say('err-box', 'W każdym wierszu harmonogramu zaznacz co najmniej jeden dzień.');
    const res = await api('/api/presence', body, 'PUT');
    if (!res.ok) return say('err-box', esc(res.error || 'Błąd zapisu'));
    closeModal();
    toast(res.state.configured ? (res.state.home ? 'Zapisano. Teraz: ktoś jest w domu' : 'Zapisano. Teraz: nikogo nie ma') : 'Zapisano. Wykrywanie obecności wyłączone');
    refresh();
  };
}
