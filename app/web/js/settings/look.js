/* Wyglad. */
import {api} from '../core/api.js';
import {$, clone, esc} from '../core/dom.js';
import {F} from '../core/fields.js';
import {openForm} from '../core/form.js';
import {ACCENTS, BACKGROUNDS, FONTS, SWITCH_STYLES, THEMES} from '../core/looks.js';
import {S} from '../core/state.js';
import {applyTheme, theme} from '../core/theme.js';
import {toast} from '../core/toast.js';
import {renderPage} from '../panel/render.js';

async function saveTheme(t) {
  S.panel.theme = Object.assign({}, S.panel.theme || {}, t);
  if (S.draft) S.draft.theme = clone(S.panel.theme);
  applyTheme(); renderPage();
  const res = await api('/api/panel', S.panel, 'PUT');
  if (!res.ok) toast('Nie zapisano wyglądu: ' + (res.error || ''), 'err');
}

export function openLook() {
  const t = theme();
  const cur = t.preset || 'grafit';
  const html = '<div class="themes">' + THEMES.map(([k, n, c]) => '<button data-theme="' + k + '"' + (k === cur ? ' class="on"' : '') +
    '><div class="pv" style="background:' + c[0] + '"><i style="background:' + c[1] + '"></i><i style="background:' + c[2] + '"></i></div><b>' + esc(n) + '</b></button>').join('') + '</div>';
  openForm('Wygląd', [F.sel('accent', 'Kolor akcentu', ACCENTS), F.sel('font', 'Czcionka', FONTS),
    {k: 'scale', l: 'Rozmiar całego panelu', t: 'range', min: 70, max: 150, step: 5, unit: '%'},
    {k: 'radius', l: 'Zaokrąglenie rogów', t: 'range', min: 0, max: 30, step: 1, unit: ' px',
      help: 'Motyw zmienia się od razu po dotknięciu. Rozmiar tekstu jednego modułu: ✎ u góry → ✎ na module → Wygląd modułu.'}],
  {accent: t.accent || '', font: t.font || '', scale: t.scale || 100, radius: t.radius === undefined || t.radius === '' ? (cur === 'pixel' ? 0 : cur === 'pastel' ? 26 : cur === 'terminal' ? 2 : 18) : t.radius},
  (v) => saveTheme(v));
  $('modal-body').insertAdjacentHTML('afterbegin', html);
  $('modal-body').querySelectorAll('[data-theme]').forEach((b) => b.addEventListener('click', () => {
    const p = b.dataset.theme;
    saveTheme({preset: p, radius: ''});
    $('modal-body').querySelectorAll('[data-theme]').forEach((x) => x.classList.toggle('on', x === b));
  }));
  const box = $('modal-body').querySelector('.form');
  const sel = (id, l, opts, v, help) => '<label for="' + id + '">' + l + '</label><select id="' + id + '">' + opts.map(([k, n]) => '<option value="' + k + '"' + (k === (v || '') ? ' selected' : '') + '>' + esc(n) + '</option>').join('') + '</select>' + (help ? '<div class="help">' + help + '</div>' : '');
  box.insertAdjacentHTML('afterbegin', sel('lk-bg', 'Tło', BACKGROUNDS, t.bg) + sel('lk-sw', 'Włączniki w całym panelu', SWITCH_STYLES, t.sw) + sel('lk-night', 'Motyw nocny', [['', 'taki sam jak w dzień']].concat(THEMES.map((x) => [x[0], x[1]])), t.night, 'zmienia się sam w godzinach nocy z „Ekran i wygaszacz”'));
  for (const [id, k] of [['lk-bg', 'bg'], ['lk-sw', 'sw'], ['lk-night', 'night']]) $(id).onchange = () => saveTheme({[k]: $(id).value});
}
