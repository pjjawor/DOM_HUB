/* Logowanie kodem QR z aplikacji Tuya. */
import {api} from '../core/api.js';
import {closeModal, confirmBox, showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {fmtWhen} from '../core/format.js';
import {oskBind, oskHtml} from '../core/keyboard.js';
import {S} from '../core/state.js';
import {wake} from '../saver/screen.js';
import {openTuya, tuyaError, tuyaResult, tuyaStartChoice} from './tuya.js';

/* Dodawanie urzadzen: logowanie kodem QR z aplikacji Tuya (bez projektu iot.tuya.com)
   Najpierw droga przez aplikacje (zalecana), sejf z projektem zostaje jako zapas. */
const QR_MAX_AUTO = 3;          // ile razy sam odswiezam wygasly kod QR, zanim poprosze o dotkniecie
let QR = null;                  // {timer, left, renew}

export function qrStop() { if (QR) { clearInterval(QR.timer); clearTimeout(QR.poll); } QR = null; }

// Ekran DomHuba: kod QR logowania uruchomiony z telefonu (state.kiosk_qr) - pokaz go, po zalogowaniu/anulowaniu zamknij
export let KQR = 0;

export function kioskQr(s) {
  if (S.mobile || !S.who || !S.who.local) return;          // tylko ekran DomHuba (127.0.0.1)
  const q = s && s.kiosk_qr;
  if (q && q.ts !== KQR) {
    KQR = q.ts;
    if (S.asleep) wake(false);
    showModal('Zeskanuj kod telefonem', '<div class="qr-wrap" id="kqr"><div class="qr-img">' + (q.svg || '') + '</div><div class="qr-side">' +
      '<ol class="steps big"><li>W aplikacji <b>Smart Life</b> / <b>Tuya Smart</b> dotknij <b>+</b> (prawy górny róg) → <b>Skanuj</b>.</li>' +
      '<li>Zeskanuj ten kod i potwierdź <b>Zaloguj</b>.</li><li>Dalej prowadzi telefon.</li></ol></div></div>', '<button class="btn" data-close>Zamknij</button>');
  } else if (!q && KQR) {
    KQR = 0;
    if ($('kqr') && !$('modal').hidden) closeModal();
  }
}

export function tuyaQrForm(st, msg) {
  qrStop();
  let h = (msg || '') + '<div id="tuya-msg"></div>';
  h += '<ol class="steps big"><li>Otwórz na telefonie aplikację <b>Smart Life</b> albo <b>Tuya Smart</b> (tę, w której masz urządzenia).</li>' +
    '<li>Wejdź w <b>Ja</b> → <b>⚙</b> (prawy górny róg) → <b>Konto i bezpieczeństwo</b> → <b>Kod użytkownika</b> (na dole). Dotknij go, żeby skopiować.</li>' +
    '<li>Wpisz ten kod tutaj i dotknij <b>Pokaż kod QR</b>.</li></ol>';
  const phone = !!S.mobile;            // telefon: kod wklejasz tutaj, kod QR pokaze ekran DomHuba, skanujesz tym telefonem
  if (phone) h = (msg || '') + '<div id="tuya-msg"></div><p class="lead">Raz połącz DomHub z aplikacją, potem każde nowe urządzenie doda się samo.</p>' +
    '<ol class="steps big"><li>W aplikacji <b>Smart Life</b> / <b>Tuya Smart</b>: <b>Ja</b> → <b>⚙</b> → <b>Konto i bezpieczeństwo</b> → <b>Kod użytkownika</b> — dotknij, żeby skopiować.</li>' +
    '<li>Wklej kod poniżej i dotknij <b>Pokaż kod na DomHubie</b>.</li><li>Podejdź do ekranu DomHuba i zeskanuj kod tym telefonem.</li></ol>';
  h += '<div class="form"><label for="qr_code">Kod użytkownika</label><input type="text" id="qr_code"' + (phone ? '' : ' data-osk') +
    ' autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="np. a1B2c3"></div>' + (phone ? '' : oskHtml());
  if (!phone) h += '<div class="info-box small">Ta droga to logowanie, którego używa Home Assistant (oficjalny moduł Tuya od 2024 r.). ' +
    'Nie jest opisana przez Tuya dla innych programów, więc kiedyś może przestać działać — wtedy zostaje projekt iot.tuya.com. ' +
    'Sesja daje dostęp do urządzeń Twojego konta, dlatego leży tylko na tym Chromebooku (jak klucze urządzeń) i nie trafia na Dysk. ' +
    '„Wyloguj” w tym oknie ją unieważnia.</div>';
  showModal('Aplikacja Tuya — kod QR', h, '<button class="btn" id="qr-back">← Wstecz</button><span style="flex:1"></span>' +
    '<button class="btn" data-close>Anuluj</button><button class="btn primary osk-enter" id="qr-go">' + (phone ? 'Pokaż kod na DomHubie' : 'Pokaż kod QR') + '</button>');
  const body = $('modal-body');
  if (!phone) oskBind(body);
  if (phone) $('qr-back').hidden = true;
  $('qr-back').onclick = () => (st.configured ? openTuya() : tuyaStartChoice(st));
  $('qr-go').onclick = () => tuyaQrShow(st, $('qr_code').value.trim().replace(/\s+/g, ''), 0);
}

async function tuyaQrShow(st, code, renewed) {
  if (!code) { $('tuya-msg').innerHTML = tuyaError({error: 'Wpisz kod użytkownika z aplikacji.'}); return; }
  const btn = $('qr-go');
  if (btn) { btn.disabled = true; btn.textContent = 'Łączę…'; }
  const onKiosk = !!S.mobile;
  const res = await api('/api/tuya/app/start', {user_code: code, kiosk: onKiosk});
  if (!res.ok) {
    if (btn) { btn.disabled = false; btn.textContent = onKiosk ? 'Pokaż kod na DomHubie' : 'Pokaż kod QR'; }
    if ($('tuya-msg')) $('tuya-msg').innerHTML = tuyaError(res); else tuyaQrForm(st, tuyaError(res));
    return;
  }
  qrStop();
  let h = '<div class="qr-wrap"><div class="qr-img">' + (res.svg || '') + '</div><div class="qr-side">' +
    '<ol class="steps big"><li>W aplikacji dotknij <b>+</b> (prawy górny róg) → <b>Skanuj</b>.</li>' +
    '<li>Zeskanuj ten kod i potwierdź <b>Zaloguj</b> / <b>Autoryzuj</b>.</li><li>Gotowe — DomHub sam to zauważy.</li></ol>' +
    '<div class="qr-time" id="qr-time"></div><div id="tuya-msg"></div></div></div>';
  if (onKiosk) h = '<div class="ok-box">📺 <b>Kod QR jest teraz na ekranie DomHuba.</b></div><ol class="steps big">' +
    '<li>Podejdź do ekranu DomHuba.</li><li>W aplikacji dotknij <b>+</b> (prawy górny róg) → <b>Skanuj</b> i zeskanuj kod.</li>' +
    '<li>Potwierdź <b>Zaloguj</b> / <b>Autoryzuj</b>. Gotowe — ten telefon sam to zauważy.</li></ol><div class="qr-time" id="qr-time"></div><div id="tuya-msg"></div>';
  showModal('Zeskanuj kod w aplikacji Tuya', h, '<button class="btn" id="qr-back">← Wstecz</button><span style="flex:1"></span>' +
    '<button class="btn" id="qr-new">🔄 Nowy kod</button><button class="btn" id="qr-cancel">Anuluj</button>');
  QR = {left: res.seconds || 170, timer: null, poll: null};
  const tick = () => {
    if (!QR) return;
    QR.left -= 1;
    const t = $('qr-time');
    if (t) t.textContent = QR.left > 0 ? 'Kod ważny jeszcze ' + Math.floor(QR.left / 60) + ':' + String(QR.left % 60).padStart(2, '0') : 'Kod wygasł';
  };
  QR.timer = setInterval(tick, 1000);
  tick();
  const poll = async () => {
    if (!QR || $('modal').hidden) { qrStop(); api('/api/tuya/app/cancel', {}); return; }
    const p = await api('/api/tuya/app/poll');
    if (!QR) return;
    if (p.ok && p.state === 'ok') { qrStop(); return tuyaQrDone(p); }
    if (p.ok && p.state === 'expired') {
      qrStop();
      if (renewed < QR_MAX_AUTO) return tuyaQrShow(st, code, renewed + 1);       // sam pokazuje nowy kod
      return tuyaQrForm(st, '<div class="info-box">⌛ Kod QR wygasł. Dotknij <b>Pokaż kod QR</b>, gdy będziesz mieć telefon pod ręką.</div>');
    }
    if (!p.ok && $('tuya-msg')) $('tuya-msg').innerHTML = tuyaError(p);
    QR.poll = setTimeout(poll, 2500);
  };
  QR.poll = setTimeout(poll, 2500);
  $('qr-new').onclick = () => { qrStop(); tuyaQrShow(st, code, 0); };
  $('qr-back').onclick = () => { qrStop(); api('/api/tuya/app/cancel', {}); tuyaQrForm(st); };
  $('qr-cancel').onclick = () => { qrStop(); api('/api/tuya/app/cancel', {}); closeModal(); };
}

async function tuyaQrDone(p) {
  showModal('Aplikacja Tuya', '<div class="ok-box">✅ Zalogowano' + (p.user ? ' jako <b>' + esc(p.user) + '</b>' : '') + '. ' +
    '<b>Automatyczne dodawanie jest włączone.</b></div><div class="info-box busy">⏳ Pobieram listę urządzeń z konta i szukam ich w sieci domowej. To trwa do ok. 30 s…</div>', '');
  const res = await api('/api/tuya/sync', {password: ''});
  if (!res.ok) {
    const st = await api('/api/tuya/cloud');
    return tuyaAppView(st, tuyaError(res));
  }
  tuyaResult(res);
}

export function tuyaAppView(st, banner) {
  const a = st.app || {}, ls = st.last_sync || {};
  let h = (banner || '') + '<div id="tuya-msg"></div>';
  h += a.auto ? '<div class="auto-on">✨ <b>Automatyczne dodawanie jest włączone</b></div>' : '<div class="info-box">Automatyczne dodawanie wyłączone — nowe urządzenia dodasz przyciskiem <b>Szukaj teraz</b>.</div>';
  h += '<ol class="steps big"><li><b>Sparuj</b> urządzenie w aplikacji na telefonie (jak zwykle).</li>' +
    (a.auto ? '<li><b>To wszystko.</b> W ciągu ok. minuty DomHub sam je znajdzie, doda kafelek i pokaże powiadomienie „Dodano: …”.</li>'
      : '<li>Dotknij <b>Szukaj teraz</b>.</li>') + '</ol>';
  h += '<div class="stat small"><div><span>Konto aplikacji</span><b>' + esc(a.user || 'zalogowane') + (a.server ? ' · ' + esc(a.server) : '') + '</b></div>' +
    '<div><span>Zalogowano</span><b>' + esc(fmtWhen(a.since)) + '</b></div>' +
    '<div><span>Ostatnie szukanie</span><b>' + (ls.at ? esc(fmtWhen(ls.at)) + ' · ' + (ls.added && ls.added.length ? 'dodano: ' + esc(ls.added.join(', ')) : 'bez nowych') : 'jeszcze nie') + '</b></div></div>';
  showModal('Dodawanie urządzeń', h, '<button class="btn" id="tc-out">Wyloguj</button><button class="btn" id="tc-autot">' +
    (a.auto ? 'Wyłącz automatyczne' : 'Włącz automatyczne') + '</button><span style="flex:1"></span>' +
    '<button class="btn" data-close>Zamknij</button><button class="btn primary" id="tc-sync">🔍 Szukaj teraz</button>');
  $('tc-autot').onclick = async () => {
    await api('/api/tuya/app/auto', {on: !a.auto});
    tuyaAppView(await api('/api/tuya/cloud'));
  };
  $('tc-out').onclick = () => confirmBox('Wylogować DomHub z aplikacji Tuya? Urządzenia zostaną, tylko nowych nie doda sam.', async () => {
    await api('/api/tuya/app/logout', {});
    openTuya();
  }, 'Wyloguj');
  $('tc-sync').onclick = async () => {
    const btn = $('tc-sync');
    btn.disabled = true; btn.textContent = 'Szukam…';
    $('tuya-msg').innerHTML = '<div class="info-box busy">⏳ Pytam chmurę Tuya o urządzenia i szukam ich w sieci domowej. To trwa do ok. 30 s…</div>';
    const res = await api('/api/tuya/sync', {password: ''});
    if (!res.ok) { btn.disabled = false; btn.textContent = '🔍 Szukaj teraz'; $('tuya-msg').innerHTML = tuyaError(res); return; }
    tuyaResult(res);
  };
}
