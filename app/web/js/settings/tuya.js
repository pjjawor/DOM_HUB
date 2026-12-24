/* Dodawanie urzadzen: wejscie, sejf z danymi chmury i szukanie. */
import {refresh} from '../app/connection.js';
import {api} from '../core/api.js';
import {showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {fmtWhen} from '../core/format.js';
import {bindEyes, oskBind, oskHtml, pwField} from '../core/keyboard.js';
import {S} from '../core/state.js';
import {toast} from '../core/toast.js';
import {openProtect} from './protect.js';
import {qrStop, tuyaAppView, tuyaQrForm} from './tuya_qr.js';

const TUYA_SOURCES = [
  ['drive', '📄', 'Plik na Dysku Google', 'Plik .txt z Access ID i Secret w folderze DOMHUB → KLUCZE.'],
  ['sheet', '🗄️', 'Kopia sejfu z Dysku', 'Po ponownej instalacji: plik sejf.json z folderu KLUCZE i hasło, które ustawiłeś wcześniej.'],
  ['manual', '⌨️', 'Wpiszę ręcznie', 'Access ID, Access Secret i region z iot.tuya.com (wygodniej z komputera).'],
];

export function tuyaError(res) {
  return '<div class="err-box">' + (res.code === 'blocked' ? '⏳ ' : '⚠️ ') + esc(res.error || 'Nieznany błąd') + '</div>';
}

function tuyaChooseSource(st, again) {
  let h = '<p class="lead">' + (again
    ? 'Zapiszesz nowe dane chmury Tuya. Nowe hasło zastąpi poprzednie.'
    : 'Najpierw jednorazowo zapiszę dane Twojego projektu Tuya w <b>sejfie zaszyfrowanym Twoim hasłem</b>. ' +
      'Potem nowe urządzenie wystarczy sparować w aplikacji Tuya Smart — przy włączonym <b>automatycznym dodawaniu</b> kafelek pojawi się sam.') + '</p>';
  h += '<div class="types tuya-src">' + TUYA_SOURCES.map(([k, e, t, d]) => {
    const off = (k === 'drive' || k === 'sheet') && !st.keys_sheet;
    return '<button data-src="' + k + '"' + (off ? ' disabled' : '') + '><span class="e">' + e + '</span><span><b>' + esc(t) + '</b><span>' +
      esc(off ? 'Wymaga połączenia z Dyskiem (skrypt „DomHub – klucze”, hubctl sheet-setup).' : d) + '</span></span></button>';
  }).join('') + '</div>';
  h += '<div class="info-box">Dane chmury pozwalają sterować urządzeniami przez internet, dlatego DomHub trzyma je tylko zaszyfrowane ' +
    '(na Chromebooku i jako plik sejf.json w folderze KLUCZE). <b>Hasła nie zapisuję nigdzie.</b> Jeśli wybierzesz automatyczne dodawanie, ' +
    'dane chmury zostaną też na tym Chromebooku, chronione tak samo jak klucze urządzeń.</div>';
  showModal('Dodawanie urządzeń — sejf', h, '<button class="btn" data-close>Anuluj</button>');
  document.querySelectorAll('#modal [data-src]').forEach((b) => b.addEventListener('click', () => tuyaSetupForm(st, b.dataset.src)));
}

function tuyaSetupForm(st, src) {
  const [, , title] = TUYA_SOURCES.find((x) => x[0] === src);
  let h = '<div id="tuya-msg"></div><div class="form">';
  if (src === 'manual') {
    h += '<label for="tc_key">Access ID</label><input type="text" id="tc_key" data-osk autocomplete="off" spellcheck="false">' +
      '<label for="tc_secret">Access Secret</label><input type="text" id="tc_secret" data-osk autocomplete="off" spellcheck="false">' +
      '<label for="tc_region">Region</label><select id="tc_region">' + Object.entries(st.regions).map(([k, v]) =>
        '<option value="' + k + '"' + (k === 'eu' ? ' selected' : '') + '>' + esc(v + ' (' + k + ')') + '</option>').join('') + '</select>';
  }
  if (src === 'drive') h += '<div class="span2 help-lg">DomHub pobierze najnowszy plik .txt z folderu KLUCZE, wyciągnie z niego Access ID, Access Secret i region (inne linie pominie), zaszyfruje i zapisze.</div>';
  if (src === 'sheet') {
    h += '<div class="span2 help-lg">Wpisz hasło, którym zabezpieczyłeś sejf przy pierwszej konfiguracji.</div>' + pwField('tc_pw', 'Hasło');
  } else {
    h += pwField('tc_pw', 'Nowe hasło', 'Co najmniej ' + st.min_password + ' znaków. Potrzebne po ponownej instalacji i do zmian sejfu.') +
      pwField('tc_pw2', 'Powtórz hasło');
  }
  h += autoChoiceHtml(true);
  h += '</div>' + oskHtml();
  showModal('Sejf: ' + title, h, '<button class="btn" id="tc-back">← Wstecz</button><span style="flex:1"></span>' +
    '<button class="btn" data-close>Anuluj</button><button class="btn primary osk-enter" id="tc-save">Zapisz sejf</button>');
  const body = $('modal-body');
  oskBind(body); bindEyes(body);
  $('tc-back').onclick = () => tuyaChooseSource(st);
  $('tc-save').onclick = async () => {
    const req = {source: src, password: $('tc_pw').value, auto: $('tc_auto').checked};
    if ($('tc_pw2')) req.password2 = $('tc_pw2').value;
    if (src === 'manual') Object.assign(req, {api_key: $('tc_key').value.trim(), api_secret: $('tc_secret').value.trim(), region: $('tc_region').value});
    const btn = $('tc-save');
    btn.disabled = true; btn.textContent = 'Zapisuję…';
    const res = await api('/api/tuya/cloud/setup', req);
    if (!res.ok) { btn.disabled = false; btn.textContent = 'Zapisz sejf'; $('tuya-msg').innerHTML = tuyaError(res); return; }
    const fresh = await api('/api/tuya/cloud');
    tuyaSearchView(fresh, '<div class="ok-box">✅ Sejf zapisany' + (res.file ? ' (dane z pliku ' + esc(res.file) + ')' : '') + '.' +
      (res.sheet_saved ? ' Zaszyfrowana kopia (sejf.json) jest też w folderze KLUCZE.' : res.sheet_error ? ' Kopii na Dysku nie udało się zapisać: ' + esc(res.sheet_error) : '') +
      (src === 'drive' ? '<br>Jawny plik .txt możesz teraz usunąć z Dysku — DomHub już go nie potrzebuje.' : '') +
      (res.auto ? '<br><b>Automatyczne dodawanie włączone</b> — od teraz wystarczy sparować urządzenie w aplikacji.' : '') + '</div>');
  };
}

function autoChoiceHtml(checked) {
  return '<label class="span2 auto-choice"><input type="checkbox" id="tc_auto"' + (checked ? ' checked' : '') + '><span><b>Dodawaj nowe urządzenia automatycznie</b>' +
    '<small>Po sparowaniu w aplikacji Tuya Smart DomHub sam zauważy urządzenie w sieci, pobierze jego klucz i doda kafelek — bez hasła. ' +
    'Sam też naprawi urządzenie sparowane ponownie. Dane chmury zostają wtedy na tym Chromebooku.</small></span></label>';
}

function tuyaAutoView(st, banner) {
  const ls = st.last_sync || {};
  let h = (banner || '') + '<div id="tuya-msg"></div>';
  h += '<div class="auto-on">✨ <b>Automatyczne dodawanie jest włączone</b></div>';
  h += '<ol class="steps big"><li><b>Sparuj</b> urządzenie w aplikacji <b>Tuya Smart</b> na telefonie (jak zwykle).</li>' +
    '<li><b>To wszystko.</b> W ciągu ok. minuty DomHub sam je znajdzie, doda kafelek i pokaże powiadomienie „Dodano: …”.</li></ol>';
  h += '<div class="info-box">Nie pojawia się po kilku minutach? Dotknij <b>Szukaj teraz</b>. Urządzenie musi być włączone i w tej samej sieci Wi-Fi.</div>';
  h += '<div class="stat small"><div><span>Ostatnie szukanie</span><b>' + (ls.at ? esc(fmtWhen(ls.at)) + ' · ' + (ls.added && ls.added.length ? 'dodano: ' + esc(ls.added.join(', ')) : 'bez nowych') : 'jeszcze nie') + '</b></div>' +
    '<div><span>Sejf</span><b>' + esc(st.region_name || st.region) + ' · ' + esc(fmtWhen(st.saved_at)) + '</b></div></div>';
  showModal('Dodawanie urządzeń', h, '<button class="btn" id="tc-auto-off">Wyłącz automatyczne</button><button class="btn" id="tc-change">Zmień dane chmury</button><span style="flex:1"></span>' +
    '<button class="btn" data-close>Zamknij</button><button class="btn primary" id="tc-sync">🔍 Szukaj teraz</button>');
  $('tc-change').onclick = () => tuyaChooseSource(st, true);
  $('tc-auto-off').onclick = async () => {
    await api('/api/tuya/auto', {on: false});
    tuyaSearchView(await api('/api/tuya/cloud'), '<div class="info-box">Automatyczne dodawanie wyłączone. Dane chmury zostały tylko w sejfie (z hasłem).</div>');
  };
  $('tc-sync').onclick = async () => {
    const btn = $('tc-sync');
    btn.disabled = true; btn.textContent = 'Szukam…';
    $('tuya-msg').innerHTML = '<div class="info-box busy">⏳ Pytam chmurę Tuya o urządzenia i szukam ich w sieci domowej. To trwa do ok. 30 s…</div>';
    const res = await api('/api/tuya/sync', {password: ''});
    if (!res.ok) { btn.disabled = false; btn.textContent = '🔍 Szukaj teraz'; $('tuya-msg').innerHTML = tuyaError(res); return; }
    tuyaResult(res);
  };
}

function tuyaSearchView(st, banner) {
  if (st.auto) return tuyaAutoView(st, banner);
  const ls = st.last_sync || {};
  let h = (banner || '') + '<div id="tuya-msg"></div>';
  if (st.key_errors && st.key_errors.length) {
    h += '<div class="err-box">🔑 Nie przyjmują klucza: <b>' + esc(st.key_errors.join(', ')) + '</b>. ' +
      'Pewnie zostały sparowane ponownie — „Szukaj nowych” pobierze aktualne klucze.</div>';
  }
  h += '<ol class="steps"><li><b>Sparuj</b> nowe urządzenie w aplikacji <b>Tuya Smart</b> na telefonie (jak zwykle).</li>' +
    '<li><b>Wpisz hasło</b> sejfu i dotknij <b>Szukaj nowych</b>.</li>' +
    '<li>Gotowe — kafelek pojawi się sam, a prąd zacznie się liczyć.</li></ol>';
  h += '<div class="form">' + pwField('tc_pw', 'Hasło sejfu') + autoChoiceHtml(false) + '</div>' + oskHtml();
  h += '<div class="stat small"><div><span>Sejf</span><b>' + esc(st.region_name || st.region) + ' · ' + esc(fmtWhen(st.saved_at)) + '</b></div>' +
    '<div><span>Ostatnie szukanie</span><b>' + (ls.at ? esc(fmtWhen(ls.at)) + ' · ' + (ls.added && ls.added.length ? 'dodano: ' + esc(ls.added.join(', ')) : 'bez nowych') : 'jeszcze nie') + '</b></div></div>';
  showModal('Dodawanie urządzeń', h, '<button class="btn" id="tc-change">Zmień dane chmury</button><span style="flex:1"></span>' +
    '<button class="btn" data-close>Zamknij</button><button class="btn primary osk-enter" id="tc-sync">🔍 Szukaj nowych</button>');
  const body = $('modal-body');
  oskBind(body); bindEyes(body);
  $('tc-change').onclick = () => tuyaChooseSource(st, true);
  $('tc-sync').onclick = async () => {
    const pw = $('tc_pw').value;
    if (!pw) { $('tuya-msg').innerHTML = tuyaError({error: 'Wpisz hasło sejfu.'}); return; }
    const btn = $('tc-sync');
    btn.disabled = true; $('tc-change').disabled = true;
    btn.textContent = 'Szukam…';
    $('tuya-msg').innerHTML = '<div class="info-box busy">⏳ Pytam chmurę Tuya o urządzenia i szukam ich w sieci domowej. To trwa do ok. 30 s…</div>';
    if ($('tc_auto').checked) {        // wlaczenie automatycznego dodawania tym samym haslem
      const a = await api('/api/tuya/auto', {on: true, password: pw});
      if (!a.ok) { btn.disabled = false; $('tc-change').disabled = false; btn.textContent = '🔍 Szukaj nowych'; $('tuya-msg').innerHTML = tuyaError(a); return; }
    }
    const res = await api('/api/tuya/sync', {password: pw});
    if (!res.ok) { btn.disabled = false; $('tc-change').disabled = false; btn.textContent = '🔍 Szukaj nowych'; $('tuya-msg').innerHTML = tuyaError(res); return; }
    tuyaResult(res);
  };
}

export function tuyaResult(res) {
  const li = (items) => '<ul>' + items.map((x) => '<li>' + x + '</li>').join('') + '</ul>';
  let h = '';
  if (res.added.length) {
    h += '<div class="ok-box"><b>✅ Dodano ' + res.added.length + '</b>' + li(res.added.map((a) =>
      ({dj: '💡 ', dd: '💡 ', cz: '🔌 ', pc: '🔌 '}[a.category] || '• ') + esc(a.name) + (a.ip ? ' <span class="dim">(' + esc(a.ip) + ')</span>' : ''))) + '</div>';
  } else h += '<div class="info-box">Nie ma nowych urządzeń. Jeśli dopiero je sparowałeś, odczekaj minutę i spróbuj ponownie.</div>';
  if (res.updated.length) h += '<div class="info-box">🔑 Odświeżone klucze: <b>' + esc(res.updated.join(', ')) + '</b></div>';
  if (res.no_ip.length) h += '<div class="info-box">📡 Nie odpowiedziały w skanie (DomHub poszuka ich sam przy połączeniu; jeśli nie zadziałają, sprawdź czy są włączone): <b>' + esc(res.no_ip.join(', ')) + '</b></div>';
  if (res.missing.length) h += '<div class="info-box">ℹ️ Nie ma ich już w aplikacji Tuya (zostawiłem w DomHub): <b>' + esc(res.missing.join(', ')) + '</b></div>';
  h += '<div class="stat small"><div><span>Urządzeń razem</span><b>' + res.total + '</b></div><div><span>Kopia kluczy na Dysku</span><b>' +
    (res.backup ? 'zapisana' : res.backup_error ? '<span class="bad-t">błąd: ' + esc(res.backup_error) + '</span>' : res.changed ? 'Dysk niepodłączony' : 'bez zmian') + '</b></div></div>';
  if (res.added.length) h += '<div class="info-box">' + (res.added.some((a) => a.category === 'cz' || a.category === 'pc') ? 'Nowe gniazdka mają ochronę <b>„pytaj”</b>. ' : '') +
    'Nazwę, pokój (do poleceń głosowych) i ochronę zmienisz w <b>Nazwy, pokoje i ochrona</b>.</div>';
  showModal('Dodawanie urządzeń — wynik', h, (res.added.length ? '<button class="btn" id="tc-prefs">Nazwy, pokoje i ochrona</button><span style="flex:1"></span>' : '') +
    '<button class="btn primary" data-close>Gotowe</button>');
  if ($('tc-prefs')) $('tc-prefs').onclick = () => openProtect();
  refresh();
}

export async function openTuya() {
  qrStop();
  const st = await api('/api/tuya/cloud');
  if (!st.ok) return toast('Nie można wczytać ustawień: ' + (st.error || ''), 'err');
  if (st.app && st.app.logged) return tuyaAppView(st);
  if (S.mobile) return tuyaQrForm(st);               // telefon: zawsze najprostsza droga (kod QR na ekranie DomHuba)
  if (!st.configured) return tuyaStartChoice(st);
  tuyaSearchView(st, '<div class="info-box">💡 Prościej: <b>zaloguj się aplikacją Tuya kodem QR</b> — bez projektu na iot.tuya.com i bez hasła sejfu. ' +
    '<button class="btn small" id="tc-goqr">📱 Zaloguj kodem QR</button></div>');
  if ($('tc-goqr')) $('tc-goqr').onclick = () => tuyaQrForm(st);
}

export function tuyaStartChoice(st) {
  let h = '<p class="lead">Jak DomHub ma pobierać klucze nowych urządzeń z chmury Tuya?</p>';
  h += '<div class="types tuya-src">' +
    '<button data-way="qr" class="rec"><span class="e">📱</span><span><b>Aplikacja Tuya — kod QR</b><span>Zalecane. Wpisujesz kod użytkownika z aplikacji i skanujesz kod QR telefonem. Bez konta developera i bez przedłużania okresu próbnego.</span></span></button>' +
    '<button data-way="vault"><span class="e">🔐</span><span><b>Projekt iot.tuya.com</b><span>Stara droga: Access ID i Secret z konta Tuya Developer, zaszyfrowane hasłem.</span></span></button>' +
    '</div>';
  showModal('Dodawanie urządzeń', h, '<button class="btn" data-close>Anuluj</button>');
  document.querySelector('#modal [data-way=qr]').onclick = () => tuyaQrForm(st);
  document.querySelector('#modal [data-way=vault]').onclick = () => tuyaChooseSource(st);
}
