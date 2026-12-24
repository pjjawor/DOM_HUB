/* Wygaszanie ekranu: licznik od ostatniego dotyku, noc, nieobecnosc, budzenie. */
import {api} from '../core/api.js';
import {anyModalOpen, closeModal} from '../core/dialog.js';
import {$} from '../core/dom.js';
import {isKiosk, S} from '../core/state.js';
import {greetDismiss, greetNow} from './greeting.js';
import {mochiVisit, saverStep, svApplyClock} from './mochi.js';
import {loadNews, openReader} from './reader.js';
import {renderSaver, slidesCfg} from './slides.js';

/* Wygaszacz liczy czas od ostatniego DOTYKU (S.lastInput). Stan z uslugi przychodzi co ~20 s i nie moze
   odkladac wygaszania - wczesniej kazda aktualizacja zaczynala odliczanie od nowa i wygaszacz nigdy nie ruszal. */
export function touched() { S.lastInput = Date.now(); }

export function armIdle() {
  clearTimeout(S.idleTimer);
  const secs = Number(S.state && S.state.screen ? S.state.screen.idle_seconds : 0);
  // wygaszanie tylko na samym Chromebooku, nie w podgladzie z innego komputera
  if (!(secs > 0) || S.asleep || S.edit || !isKiosk()) return;
  const left = secs * 1000 - (Date.now() - (S.lastInput || Date.now()));
  S.idleTimer = setTimeout(() => {
    if (S.asleep || S.edit) return;
    if (anyModalOpen()) closeModal();       // zostawione okno ustawien nie moze trzymac ekranu cala noc
    sleep();
  }, Math.max(250, left));
}

export function saverMode() {
  const sc = (S.state && S.state.screen) || {};
  if (sc.night && sc.saver_night_off !== false && !greetNow()) return 'off';   // w nocy zgaszony ekran zamiast wygaszacza (powitanie widac)
  if (isAway() && sc.away_off !== false) return 'off';          // nikogo nie ma w domu: ekran wylaczony
  return sc.saver || 'news';
}

/* Obecnosc w domu (usluga: home/presence.py): "poza domem" tylko, gdy wykrywanie jest ustawione. */
function isAway() { const p = S.state && S.state.presence; return !!(p && p.configured && p.home === false); }

/* Wygaszacz -> po saver_minutes ekran calkowicie wylaczony (usluga: podswietlenie 0 + DPMS off). */
/* Zasloniety panel nie moze pracowac w tle: animacje pod wygaszaczem stoja, przy zgaszonym ekranie stoi wszystko
   (Chromebook, 2026-12-22: przy zgaszonym ekranie Chromium i X bralo razem ok. pol rdzenia). */
function coverSync() {
  const c = $('saver').classList, show = c.contains('show');
  document.body.classList.toggle('covered', show);
  document.body.classList.toggle('screen-off', show && c.contains('dark'));
}

export function goDark() {
  if (S.reader || S.edit) return;
  clearInterval(S.saverTimer); clearTimeout(S.saverOffTimer); clearTimeout(S.idleTimer);
  mochiVisit(false);
  S.asleep = true; S.dark = true; S.sleepMode = 'off';
  $('saver').className = 'saver show dark only-clock blank';
  api('/api/screen', {action: 'sleep'});
}

export function sleep() {
  if (S.reader) return armIdle();                 // czytanie artykulu nie wygasza ekranu
  clearTimeout(S.saverOffTimer);
  S.dark = false;
  S.asleep = true;
  const mode = saverMode(), sv = $('saver');
  sv.className = 'saver show' + (mode === 'clock' ? ' only-clock' : mode === 'mochi' ? ' only-mochi' : mode === 'off' ? ' dark only-clock' : '');
  svApplyClock();
  renderSaver(true);
  if (mode === 'news' && !(S.news || []).length) loadNews();
  // usluga sama gasi ekran w nocy albo przy wygaszaczu "Wyłącz ekran" i pilnuje przejscia noc/dzien
  api('/api/screen', {action: 'dim'});
  S.sleepMode = mode;
  clearInterval(S.saverTimer);
  if (mode === 'off') return;                     // zgaszony ekran: bez przewijania slajdow (mniej pracy procesora)
  const mins = Number(slidesCfg().saver_minutes ?? 10);
  if (mins > 0) S.saverOffTimer = setTimeout(goDark, mins * 60000);
  const secs = Math.max(5, Number(slidesCfg().saver_seconds) || 12);
  S.saverTimer = setInterval(() => {
    if (saverStep()) return;     // wizyta Mochi: slajd stoi
    S.slideIdx = (S.slideIdx || 0) + 1; renderSaver(true);
  }, secs * 1000);
}

export function wake(tell = true) {
  touched();
  S.asleep = false; S.dark = false; $('saver').className = 'saver';
  clearInterval(S.saverTimer); clearTimeout(S.saverOffTimer);
  mochiVisit(false);
  if (tell) api('/api/screen', {action: 'wake'});
  armIdle();
}

/* dotyk = ktos jest w domu (najwyzej raz na minute do uslugi; tylko ekran DomHuba, nie telefon zdalnie) */
function presenceTouch() {
  if (!isKiosk()) return;
  greetDismiss();       // dotyk gdziekolwiek zamyka powitanie
  if (Date.now() - (S.presTouch || 0) < 60000) return;
  S.presTouch = Date.now();
  api('/api/presence/touch', {});
}

export function initSaver() {
  new MutationObserver(coverSync).observe($('saver'), {attributes: true, attributeFilter: ['class']});
  $('saver').addEventListener('pointerdown', (ev) => {
    ev.preventDefault(); ev.stopPropagation();
    const n = ev.target.closest('[data-news]');
    if (n) { openReader(n.dataset.news); return; }
    setTimeout(wake, 150);
  });
  document.addEventListener('pointerdown', () => { touched(); presenceTouch(); if (!S.asleep) armIdle(); }, true);
  document.addEventListener('keydown', () => { touched(); if (!S.asleep) armIdle(); }, true);
}
