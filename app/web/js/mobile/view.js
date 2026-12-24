/* Widok prosty na telefon: wybor widoku i szkielet strony. */
import {$} from '../core/dom.js';
import {isKiosk, S} from '../core/state.js';
import {renderMobile} from './render.js';
import {mvInit} from './voice/index.js';
import {onAction} from '../panel/actions.js';
import {onChange, onInput} from '../panel/input.js';
import {mbCommands} from '../settings/commands.js';
import {statusClick} from '../status/bar.js';

function viewPref() {
  const q = new URLSearchParams(location.search).get('view');
  if (q === 'simple' || q === 'full') return q;
  try { return localStorage.getItem('domhub.view') || ''; } catch (e) { return ''; }
}

function mobileWanted() {
  const p = viewPref();
  if (p) return p === 'simple';
  if (isKiosk() && window.innerHeight > window.innerWidth * 1.1) return true;     // DomHub postawiony pionowo
  return !!(S.who && S.who.local === false) && Math.min(window.innerWidth, screen.width || 9999) < 760;
}

function setView(v) {
  try { localStorage.setItem('domhub.view', v); } catch (e) { /* prywatne okno */ }
  location.href = location.pathname;          // bez ?view=..., wybor zapamietany w przegladarce
}

export function mobileInit() {
  if (!mobileWanted()) {
    if (S.who && S.who.local === false) {             // na komputerze zdalnie: przycisk do widoku prostego
      const b = document.createElement('button');
      b.className = 'view-btn'; b.textContent = '📱 Widok prosty'; b.onclick = () => setView('simple');
      document.querySelector('.bar-right').prepend(b);
    }
    return false;
  }
  S.mobile = true;
  document.body.classList.add('mobile');
  const box = document.createElement('div');
  box.id = 'mobile';
  box.innerHTML = '<header class="mb-top"><b>DomHub</b><span class="mb-wx" id="mb-wx"></span><span class="conn" id="mb-conn"></span>' +
    '<button class="btn small" id="mb-full">Pełny panel</button></header><div class="mb-status" id="mb-status" aria-label="Stan systemu"></div><div id="mb-dyn"></div>' +
    '<section class="mb-card mb-ask" id="mb-ask" data-v="idle"><h3>🎙️ Mochi<span class="mb-orb" id="mb-orb" aria-hidden="true"><i></i></span></h3>' +
    '<button class="mb-wake" id="mb-wake" aria-pressed="false"><span class="mb-ear">👂</span><span class="mb-wake-t"><b>Nasłuch „Hej Mochi”</b>' +
    '<small id="mb-wake-st">wyłączony — dotknij, aby włączyć</small></span><span class="switch" aria-hidden="true"></span></button>' +
    '<div class="mb-chat" id="mb-reply" aria-live="polite"></div><div class="mb-live" id="mb-live" hidden></div>' +
    '<div class="mb-ask-row"><input type="text" id="mb-q" placeholder="np. zgaś światło, ile kosztował prąd?" enterkeyhint="send">' +
    '<button class="btn" id="mb-mic" aria-label="Mów">🎤</button><button class="btn primary" id="mb-send">Wyślij</button></div>' +
    '<details class="mb-opts"><summary>⚙️ Głos i rozmowa</summary>' +
    '<h4>Odpowiedzi</h4>' +
    '<label class="mb-opt"><input type="checkbox" id="mb-tts"><span><b>🔊 Czytaj odpowiedzi na telefonie</b><small>Mochi powie odpowiedź przez głośnik telefonu.</small></span></label>' +
    '<label class="mb-opt sel"><span><b>Głos</b></span><select id="mb-vsel"><option value="auto">Automatycznie</option><option value="phone">Głos telefonu (szybszy)</option>' +
    '<option value="hub">Mochi z DomHuba (jak w domu)</option></select></label>' +
    '<label class="mb-opt"><input type="checkbox" id="mb-home"><span><b>🏠 Mów też w domu</b><small>Odpowiedź dodatkowo z głośnika DomHuba w mieszkaniu — np. gdy chcesz, żeby usłyszał ją ktoś w domu.</small></span></label>' +
    '<h4>Rozmowa</h4>' +
    '<label class="mb-opt sel col"><span><b>Po odpowiedzi</b><small>Bez ponownego „Hej Mochi” — jak „Dalsza rozmowa” w Google. Zakończysz słowem „dziękuję” albo ciszą.</small></span>' +
    '<select id="mb-follow"><option value="question">Słuchaj dalej, gdy Mochi o coś pyta</option><option value="always">Zawsze słuchaj jeszcze 8 sekund</option>' +
    '<option value="never">Nie słuchaj dalej</option></select></label>' +
    '<label class="mb-opt sel col"><span><b>Rozpoznawanie pytania</b><small id="mb-stt-h"></small></span><select id="mb-stt">' +
    '<option value="gemini">DomHub — silnik z ustawień (polecane)</option>' +
    '<option value="google">Google w telefonie — po „Hej Mochi” poczekaj na sygnał</option><option value="local" hidden>Na telefonie — bez wysyłania nagrań</option>' +
    '<option value="hub">DomHub bez internetu (tylko Vosk)</option></select></label>' +
    '<label class="mb-opt sel col"><span><b>Jak Mochi rozumie</b><small>Wspólne dla telefonu i DomHuba. <a href="#" id="mb-eng-more">Opis, zalety i wady →</a></small></span><select id="mb-eng">' +
    '<option value="transcribe">Przepisanie + asystent (polecane)</option><option value="audio">Jedno zapytanie (dźwięk prosto do asystenta)</option>' +
    '<option value="live">Rozmowa na żywo (Gemini Live)</option><option value="local">Tylko lokalnie (bez internetu)</option></select></label>' +
    '<label class="mb-opt sel col"><span><b>Czułość „Hej Mochi”</b><small>Gdy Mochi budzi się sam (np. od telewizora), wybierz niższą.</small></span><select id="mb-level">' +
    '<option value="high">Wysoka — reaguje najszybciej</option><option value="normal">Średnia</option><option value="low">Niska — po „Hej Mochi” zrób krótką pauzę</option></select></label>' +
    '<h4>Dźwięki</h4>' +
    '<label class="mb-opt"><input type="checkbox" id="mb-snd"><span><b>🔔 Sygnały słuchania</b><small>Krótki dźwięk i wibracja, gdy Mochi zaczyna i kończy słuchać.</small></span></label>' +
    '<label class="mb-opt"><input type="checkbox" id="mb-tmr"><span><b>⏱️ Minutniki dzwonią też tutaj</b><small>Gdy minie minutnik, telefon zadzwoni, zawibruje i powie, który.</small></span></label>' +
    '<p class="mb-note">Nasłuch działa, gdy ta strona jest otwarta na ekranie — w tym czasie telefon nie wygasza ekranu. ' +
    'Po zablokowaniu telefonu albo przejściu do innej aplikacji przeglądarka wyłącza mikrofon; po powrocie nasłuch wraca sam. ' +
    'Gdy „Hej Mochi” usłyszy naraz telefon i głośnik w domu, odpowiada tylko jedno z nich. ' +
    'Do DomHuba trafia dźwięk tylko wtedy, gdy ktoś mówi. Przytrzymaj ikonę DomHuba na ekranie głównym, żeby mieć skrót „Zapytaj Mochi”.</p></details></section>' +
    '<div id="mb-dyn3"></div>' +
    '<section class="mb-card mb-cmd-card"><details id="mb-cmd-det"><summary><h3>🛠️ Komendy</h3><small>stan, logi, diagnostyka, restart — bez SSH</small></summary>' +
    '<div id="mb-cmds"><p class="muted">Wczytuję…</p></div></details></section>';
  document.body.appendChild(box);
  $('mb-full').onclick = () => setView('full');
  box.addEventListener('click', onAction);
  box.addEventListener('input', onInput);
  box.addEventListener('change', onChange);
  box.addEventListener('pointerdown', (ev) => { if (ev.target.type === 'range') S.mbHold = Date.now() + 8000; });
  box.addEventListener('pointerup', () => { S.mbHold = Date.now() + 1500; });
  $('mb-status').addEventListener('click', statusClick);
  mvInit();
  renderMobile();
  $('mb-cmd-det').addEventListener('toggle', () => { if ($('mb-cmd-det').open) mbCommands(); });
  return true;
}

/* kiosk postawiony pionowo (tryb "takze pionowo"): widok prosty; z powrotem poziomo - pelny panel */
export function initRotationView() {
  if (!isKiosk() || viewPref()) return;
  const portrait = () => window.innerHeight > window.innerWidth * 1.1;
  let was = portrait();
  window.addEventListener('resize', () => {
    const now = portrait();
    if (now !== was) { was = now; setTimeout(() => location.reload(), 300); }
  });
}
