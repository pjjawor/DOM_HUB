/* Okno z formularzem zbudowanym z opisu pol. */
import {closeModal, navBack, showModal} from './dialog.js';
import {$, esc} from './dom.js';
import {oskBind, oskHtml} from './keyboard.js';
import {S} from './state.js';
import {bindSteppers, numStepHtml, timeStepHtml} from './steppers.js';

export function openForm(title, fields, values, onOk, extraFoot) {
  let h = '<div class="form">';
  for (const f of fields) {
    if (f.t === 'head') { h += '<h4>' + esc(f.l) + '</h4>'; continue; }
    const v = values[f.k], id = 'f_' + f.k;
    h += '<label for="' + id + '">' + esc(f.l) + '</label>';
    if (f.t === 'text') h += '<input type="text" data-osk id="' + id + '" value="' + esc(v ?? '') + '">';
    else if (f.t === 'area') h += '<textarea data-osk id="' + id + '">' + esc(v ?? '') + '</textarea>';
    else if (f.t === 'num') h += numStepHtml(f, id, v);
    else if (f.t === 'time') h += timeStepHtml(id, v);
    else if (f.t === 'range') h += '<div class="rng"><input type="range" id="' + id + '" min="' + f.min + '" max="' + f.max + '" step="' + (f.step || 1) +
      '" value="' + esc(v ?? f.min) + '" oninput="this.nextElementSibling.textContent=this.value+\'' + (f.unit || '') + '\'"><output>' + esc(v ?? f.min) + (f.unit || '') + '</output></div>';
    else if (f.t === 'color') h += '<input type="color" id="' + id + '" value="' + esc(v || '#ffb547') + '">';
    else if (f.t === 'check') h += '<input type="checkbox" id="' + id + '"' + (v !== false && v !== undefined && v !== '' ? ' checked' : '') + '>';
    else if (f.t === 'sel') {
      const opts = typeof f.opts === 'function' ? f.opts() : f.opts;
      if (v && !opts.some((o) => o[0] === v)) opts.push([v, v + ' (niedostępne)']);
      h += '<select id="' + id + '">' + opts.map(([k, l]) => '<option value="' + esc(k) + '"' + (k === v ? ' selected' : '') + '>' + esc(l) + '</option>').join('') + '</select>';
    } else if (f.t === 'multi') {
      const opts = typeof f.opts === 'function' ? f.opts() : f.opts, cur = Array.isArray(v) ? v : [];
      h += '<div class="checks" id="' + id + '">' + opts.map(([k, l]) => '<label><input type="checkbox" value="' + esc(k) + '"' + (cur.includes(k) ? ' checked' : '') + '>' + esc(l) + '</label>').join('') + '</div>';
    }
    if (f.help) h += '<div class="help">' + esc(f.help) + '</div>';
  }
  h += '</div>' + (fields.some((f) => f.t === 'text' || f.t === 'area') ? oskHtml() : '');
  showModal(title, h, (extraFoot || '') + '<button class="btn" data-close>Anuluj</button><button class="btn primary" id="form-ok">Zastosuj</button>');
  bindSteppers($('modal-body'));
  oskBind($('modal-body'), true);             // sam Chromebook: klawiatura ekranowa po dotknieciu pola
  $('form-ok').onclick = () => {
    const out = Object.assign({}, values);
    for (const f of fields) {
      if (f.t === 'head') continue;
      const el = $('f_' + f.k);
      if (f.t === 'check') out[f.k] = el.checked;
      else if (f.t === 'num' || f.t === 'range') out[f.k] = el.value === '' ? '' : Math.max(f.min ?? -1e9, Math.min(f.max ?? 1e9, Number(el.value)));
      else if (f.t === 'multi') {
        // zachowaj kolejnosc zaznaczonych zgodnie z poprzednia lista, nowe na koncu
        const sel = [...el.querySelectorAll('input:checked')].map((i) => i.value), prev = Array.isArray(values[f.k]) ? values[f.k] : [];
        out[f.k] = prev.filter((k) => sel.includes(k)).concat(sel.filter((k) => !prev.includes(k)));
      } else out[f.k] = el.value;
    }
    if (S.nav.length > 1 && S.navShown === 'top') { onOk(out); return navBack(); }   // ekran ustawien -> z powrotem do listy
    closeModal();
    onOk(out);
  };
}
