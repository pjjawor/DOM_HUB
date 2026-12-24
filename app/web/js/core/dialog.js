/* Okna dialogowe i nawigacja "Wstecz". */
import {$, esc} from './dom.js';
import {S} from './state.js';

/* Nawigacja "← Wstecz" miedzy oknami ustawien: S.nav to stos ekranow otwartych przez nav() (ustawienia -> asystent
   -> mikrofon...). Okno pokazane bez nav() (potwierdzenie, formularz, log) jest "chwilowe": Wstecz wraca do ekranu
   pod nim. Ten sam tytul = odswiezenie tego samego ekranu (np. po zapisie), stos sie nie zmienia. */
export function nav(fn, ...args) {
  S.nav.push({fn, args, title: null});
  S.navPending = true;
  return fn(...args);
}

export function navRoot(fn, ...args) { S.nav = []; return nav(fn, ...args); }

export function navBack() {
  if (!S.nav.length) return closeModal();
  if (S.navShown !== 'top') S.navShown = null;        // chwilowe okno -> ekran pod nim
  else S.nav.pop();
  const top = S.nav[S.nav.length - 1];
  if (!top) return closeModal();
  S.popup = null;
  S.navPending = true;
  top.fn(...top.args);
}

function navUpdate(title) {
  const top = S.nav[S.nav.length - 1];
  if (S.navPending && top) { S.navPending = false; top.title = title; S.navShown = 'top'; }
  else if (top && top.title === title) S.navShown = 'top';
  else S.navShown = top ? 'transient' : null;
  $('modal-back').hidden = !(S.nav.length > 1 || (S.nav.length && S.navShown === 'transient'));
}

export function showModal(title, body, foot) {
  navUpdate(title);
  $('modal-title').textContent = title;
  $('modal-body').innerHTML = body;
  $('modal-foot').innerHTML = foot || '';
  $('modal-body').onclick = null;
  $('modal').hidden = false;
  $('modal-body').scrollTop = 0;
}

export function closeModal() { $('modal').hidden = true; $('modal-body').onclick = null; S.popup = null; S.nav = []; S.navShown = null; S.navPending = false; }

export function confirmBox(text, yes, yesLabel) {
  S.popup = null;
  showModal('Potwierdź', '<p style="font-size:22px;margin:8px 0 4px">' + esc(text) + '</p>',
    '<button class="btn big" data-close>Anuluj</button><button class="btn primary big" id="cf-yes">' + esc(yesLabel || 'Tak') + '</button>');
  $('cf-yes').onclick = () => { closeModal(); yes(); };
}

export function anyModalOpen() { return !$('modal').hidden; }

export function initDialogs() {
  $('modal-back').addEventListener('click', () => navBack());
  $('modal').addEventListener('click', (ev) => { if (ev.target.id === 'modal' || ev.target.closest('[data-close]')) closeModal(); });
}
