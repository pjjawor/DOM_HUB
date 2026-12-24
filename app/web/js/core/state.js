/* Stan panelu (S): dane z uslugi, uklad, tryb edycji, wygaszacz. Jeden obiekt dla wszystkich modulow. */

export const S = {
  state: null, panel: null, draft: null, page: 0, edit: false, connected: false,
  summary: null, hold: null, holdUntil: 0, pending: new Map(), sw: {}, chart: {}, chartRange: {},
  mascotFiles: [], popup: null, longPress: false, version: '', lastRunner: '', happyUntil: 0, lastFlash: 0, stateAt: Date.now(), asleep: false, idleTimer: null, lastInput: Date.now(),
  nav: [], navShown: null, navPending: false,      // stos okien (core/dialog.js)
};

export function isKiosk() { return location.hostname === '127.0.0.1' || location.hostname === 'localhost'; }
