/* Zmiany stanu, na ktore reaguje ekran: obecnosc, powitanie, polecenia dla kiosku, mowa na telefonie. */
import {anyModalOpen, closeModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {isKiosk, S} from '../core/state.js';
import {applyTheme, theme} from '../core/theme.js';
import {mvSay} from '../mobile/voice/speak.js';
import {MV} from '../mobile/voice/state.js';
import {goPage} from '../panel/pages.js';
import {greetCard, greetNow} from '../saver/greeting.js';
import {goDark, saverMode, sleep, touched, wake} from '../saver/screen.js';

/* Wyjscie z domu: ekran wylaczony. Powrot: wygaszacz, panel albo dalej ciemno (⚙ → Obecność w domu). */
export function presenceScreen(s) {
  const p = s.presence || {}, sc = s.screen || {};
  const home = !(p.configured && p.home === false);
  const was = S.wasHome;
  S.wasHome = home;
  if (was === undefined || was === home || !isKiosk() || sc.away_off === false) return;
  if (!home) {
    if (S.edit || S.reader) return;
    if (anyModalOpen()) closeModal();
    goDark();
  } else if (S.dark || (S.asleep && S.sleepMode === 'off')) {
    if (p.quiet) return;                                    // krotkie wyjscie (przerwa przy telefonie): czeka na dotyk
    if (sc.arrive === 'panel') wake(false);
    else if (sc.arrive !== 'dark') sleep();
  }
}

export function homeState(s) {
  const b = greetNow(), sv = $('sv-banner'), now = Date.now() / 1000, first = !S.homeSeen;
  S.homeSeen = true;                  // pierwszy stan po wczytaniu strony: stare polecenia nie wykonuja sie drugi raz
  sv.hidden = !b;
  if (b) sv.innerHTML = '<b>' + esc(b.title) + '</b>' + (b.text ? '<span>' + esc(b.text) + '</span>' : '');
  if (!b) greetCard(null);
  else if (b.ts !== S.greetTs) {
    const fresh = now - b.ts < 120;
    S.greetTs = b.ts;
    if (fresh && S.dark && isKiosk() && saverMode() !== 'off' && (s.screen || {}).arrive !== 'dark') sleep();       // ciemny ekran -> wygaszacz z napisem
    if (fresh && !S.asleep && !S.mobile && !S.edit) greetCard(b);
  }
  const night = !!(theme().night && s.screen && s.screen.night);
  if (theme().night && night !== !!S.themeNight) { applyTheme(); S.themeNight = night; }
  const k = s.kiosk_cmd;
  if (k && k.ts !== S.kcmdTs) {
    S.kcmdTs = k.ts;
    if (!first && now - k.ts < 15 && isKiosk() && !S.edit) {
      if (k.op === 'saver') { if (anyModalOpen()) closeModal(); sleep(); }
      else if (k.op === 'off') { if (anyModalOpen()) closeModal(); goDark(); }
      else { if (S.asleep) wake(false); touched(); if (k.op === 'page') goPage(Number(k.page) - 1); }
    }
  }
  const sp = s.spoken;
  if (sp && sp.ts !== S.spokenTs) { S.spokenTs = sp.ts; if (!first && S.mobile && now - sp.ts < 15 && MV.state === 'idle') mvSay(sp.text); }
}
