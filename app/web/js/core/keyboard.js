/* Klawiatura ekranowa i pola hasel. */
import {$, esc} from './dom.js';
import {S} from './state.js';

const OSK_LAYERS = {
  abc: ['1234567890', 'qwertyuiop', 'asdfghjkl', 'zxcvbnm'],
  sym: ['1234567890', '!@#$%&*-_+', '=?/\\:;.,()', 'ąćęłńóśźż'],
};

function oskWanted() { return !S.who || S.who.local !== false; }

export function oskHtml() { return oskWanted() ? '<div class="osk" id="osk"></div>' : ''; }

export function oskBind(root, lazy) {
  // lazy: klawiatura schowana, dopoki nie dotkniesz pola tekstowego (okna, w ktorych pisanie jest opcjonalne)
  const inputs = [...root.querySelectorAll('[data-osk]')];
  const box = root.querySelector('#osk');
  if (!inputs.length) return;
  const mark = (el) => { S.oskTarget = el; inputs.forEach((i) => i.classList.toggle('osk-on', i === el)); if (box && lazy) { box.hidden = false; el.scrollIntoView({block: 'start'}); } };
  inputs.forEach((i) => { i.addEventListener('focus', () => mark(i)); i.addEventListener('pointerdown', () => mark(i)); });
  if (lazy && box) box.hidden = true; else mark(inputs[0]);
  if (!box) return;
  let shift = false, layer = 'abc';
  const key = (k, label, cls) => '<button type="button" class="' + (cls || '') + '" data-k="' + esc(k) + '">' + esc(label || k) + '</button>';
  const draw = () => {
    const rows = OSK_LAYERS[layer].map((r, i) => {
      let h = [...r].map((c) => key(shift ? c.toUpperCase() : c)).join('');
      if (i === 3) h = key('shift', '⇧', 'wide' + (shift ? ' on' : '')) + h + key('back', '⌫', 'wide');
      return '<div class="osk-row">' + h + '</div>';
    });
    rows.push('<div class="osk-row">' + key('layer', layer === 'abc' ? '!#ą' : 'abc', 'wide') + key(' ', 'spacja', 'space') +
      key('clear', 'wyczyść', 'wide') + key('next', 'dalej ↵', 'wide') + '</div>');
    box.innerHTML = rows.join('');
  };
  box.onpointerdown = (ev) => {              // przypisanie, nie addEventListener: ponowne podpiecie nie podwaja liter
    const b = ev.target.closest('[data-k]');
    if (!b) return;
    ev.preventDefault();
    const t = S.oskTarget, k = b.dataset.k;
    if (k === 'shift') { shift = !shift; return draw(); }
    if (k === 'layer') { layer = layer === 'abc' ? 'sym' : 'abc'; return draw(); }
    if (!t) return;
    if (k === 'back') t.value = t.value.slice(0, -1);
    else if (k === 'clear') t.value = '';
    else if (k === 'next') {
      const i = inputs.indexOf(t);
      if (i < inputs.length - 1) mark(inputs[i + 1]);
      else if (lazy) { box.hidden = true; inputs.forEach((x) => x.classList.remove('osk-on')); S.oskTarget = null; }
      else document.querySelector('#modal .osk-enter')?.click();
      return;
    } else { t.value += b.textContent === 'spacja' ? ' ' : b.textContent; if (shift) { shift = false; draw(); } }
    t.dispatchEvent(new Event('input'));
  };
  draw();
}

export function pwField(id, label, help) {
  return '<label for="' + id + '">' + esc(label) + '</label><div class="pw"><input type="password" id="' + id +
    '" data-osk autocomplete="off" autocapitalize="off" spellcheck="false"><button type="button" class="btn small" data-eye="' + id +
    '" title="Pokaż hasło">👁</button></div>' + (help ? '<div class="help">' + esc(help) + '</div>' : '');
}

export function bindEyes(root) {
  root.querySelectorAll('[data-eye]').forEach((b) => b.addEventListener('click', () => {
    const el = $(b.dataset.eye); el.type = el.type === 'password' ? 'text' : 'password';
  }));
}
