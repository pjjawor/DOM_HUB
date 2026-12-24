/* Mochi: rysunki, miny, teksty. */
import {esc} from '../core/dom.js';
import {F} from '../core/fields.js';
import {S} from '../core/state.js';
import {theme} from '../core/theme.js';
import {renderBodies} from '../panel/render.js';

function mascotState() {
  const s = S.state || {};
  if (Date.now() < S.happyUntil) return 'happy';
  const v = s.voice && s.voice.state;
  if (v === 'listening' || v === 'thinking' || v === 'speaking') return v;
  const h = new Date().getHours();
  if (h >= 23 || h < 6) return 'sleep';
  return 'idle';
}

const MOCHI_LINES = {
  idle: ['Jestem tu!', 'Mochi czuwa', 'Wszystko gra', 'Dotknij mnie!'], happy: ['Hej!', 'Hihi!', 'Miło cię widzieć', 'Mochi!'],
  listening: ['Słucham…'], thinking: ['Hmm…'], speaking: [''], sleep: ['Zzz…'],
};

let mochiLine = '';

export function mascotHtml(m, c) {
  const st = mascotState();
  const file = ['png', 'gif', 'webp', 'svg'].map((x) => st + '.' + x).find((f) => S.mascotFiles.includes(f)) ||
    ['png', 'gif', 'webp', 'svg'].map((x) => 'idle.' + x).find((f) => S.mascotFiles.includes(f));
  const cap = m.config.caption !== false && c.ph > 110;
  const v = (S.state && S.state.voice) || {};
  const line = st === 'speaking' ? (v.said || '') : (mochiLine || MOCHI_LINES[st][0]);
  const svg = theme().preset === 'pixel' || theme().preset === 'terminal' ? MOCHI_PIXEL : MOCHI_SVG;
  const art = file ? '<img class="mochi-img" src="/mascot/' + encodeURIComponent(file) + '" alt="Mochi">' : svg.replace('data-s=""', 'data-s="' + st + '"');
  return '<div class="mochi-wrap" data-a="mochi">' + art + (cap ? '<div class="mochi-say">' + esc(line) + '</div>' : '') + '</div>';
}

/* Mrugniecie co 20 s zamiast ciaglej animacji; spiaca, zajeta i zaslonieta Mochi nie mruga. */
export function mochiBlink() {
  if (document.hidden || document.body.classList.contains('screen-off')) return;
  document.querySelectorAll('.mochi[data-s=idle]').forEach((el) => { el.classList.add('blinks'); setTimeout(() => el.classList.remove('blinks'), 320); });
}

/* Zastepcza Mochi (wlasny rysunek). Prawdziwa grafike wgraj do /var/lib/domhub/mascot:
   idle.png, happy.png, listening.png, thinking.png, speaking.png, sleep.png (albo .gif/.webp/.svg). */
export const MOCHI_SVG = '<svg class="mochi" data-s="" viewBox="0 0 200 190" aria-label="Mochi">' +
  '<defs><radialGradient id="mg" cx="40%" cy="35%" r="75%"><stop offset="0" stop-color="#ffffff"/><stop offset=".7" stop-color="#ffe9f1"/>' +
  '<stop offset="1" stop-color="#ffc9dc"/></radialGradient></defs>' +
  '<ellipse cx="100" cy="172" rx="58" ry="9" fill="#000" opacity=".28"/>' +
  '<g class="body"><path d="M100 40c46 0 74 34 74 74 0 34-26 52-74 52s-74-18-74-52c0-40 28-74 74-74z" fill="url(#mg)"/>' +
  '<path d="M82 42c6-14 16-20 24-18-4 6-6 12-5 17" fill="#7fd6a4"/><path d="M104 41c8-12 20-15 28-11-8 3-14 8-17 13" fill="#5cc48b"/>' +
  '<ellipse class="blush" cx="62" cy="122" rx="12" ry="7" fill="#ff8fb3"/><ellipse class="blush" cx="138" cy="122" rx="12" ry="7" fill="#ff8fb3"/>' +
  '<g class="eye"><ellipse cx="74" cy="104" rx="9" ry="12" fill="#2a2233"/><circle class="pupil" cx="77" cy="99" r="3.4" fill="#fff"/></g>' +
  '<g class="eye"><ellipse cx="126" cy="104" rx="9" ry="12" fill="#2a2233"/><circle class="pupil" cx="129" cy="99" r="3.4" fill="#fff"/></g>' +
  '<path class="mouth" d="M90 124q10 9 20 0" stroke="#2a2233" stroke-width="4" fill="none" stroke-linecap="round"/>' +
  '<ellipse class="mouth-o" cx="100" cy="127" rx="8" ry="7" fill="#6b2740"/></g>' +
  '<g class="zz" fill="#9fb0c8" font-weight="700" font-family="sans-serif"><text x="150" y="52" font-size="20">z</text><text x="166" y="34" font-size="14">z</text></g>' +
  '<g class="dots" fill="#ffb547"><circle cx="150" cy="44" r="5"/><circle cx="166" cy="36" r="5"/><circle cx="182" cy="28" r="5"/></g>' +
  '<g class="waves" stroke="#ffb547" stroke-width="4" fill="none" stroke-linecap="round"><path d="M18 90q-8 22 0 44"/><path d="M182 90q8 22 0 44"/></g></svg>';

/* Mochi w pixel arcie (motywy Pixel i Terminal): siatka 16x14, kazdy znak = piksel. */
const MOCHI_PIX = [
  '......gG........', '.....gGG.gg.....', '......GGgGg.....', '....wwwwwwww....', '..wwwwwwwwwwww..', '.wwwwwwwwwwwwwww',
  'wwwwkwwwwwwkwwww', 'wwwwkwwwwwwkwwww', 'wwppwwwwwwwwppww', 'wwwwwwkwwkwwwwww', 'wwwwwwwkkwwwwwww', '.wwwwwwwwwwwwww.',
  '..wwwwwwwwwwww..', '....ssssssss....'];

export const MOCHI_PIXEL = (() => {
  const col = {g: '#5cc48b', G: '#3fa36c', w: '#fff1f5', k: '#2a2233', p: '#ff8fb3', s: '#0000004d'};
  let r = '';
  MOCHI_PIX.forEach((row, y) => [...row].forEach((ch, x) => {
    if (col[ch]) r += '<rect x="' + x + '" y="' + y + '" width="1.08" height="1.08" fill="' + col[ch] + '"' +
      (ch === 'k' && y < 9 ? ' class="eye-px"' : '') + (ch === 'k' && y >= 9 ? ' class="mouth"' : '') + '/>';
  }));
  return '<svg class="mochi px" data-s="" viewBox="-1 -2 18 17" aria-label="Mochi"><g class="body">' + r +
    '</g><g class="zz" fill="#9fb0c8"><rect x="15" y="0" width="1" height="1"/><rect x="16" y="-1" width="1" height="1"/></g></svg>';
})();

/* Dotkniecie Mochi: radosna mina i krotki tekst. */
export function petMochi() {
  const lines = MOCHI_LINES.happy;
  S.happyUntil = Date.now() + 2200;
  mochiLine = lines[Math.floor(Math.random() * lines.length)];
  renderBodies(true);
  setTimeout(() => { mochiLine = ''; renderBodies(); }, 2400);
}

export function mochiArt() {
  const pixel = theme().preset === 'pixel' || theme().preset === 'terminal';
  return (pixel ? MOCHI_PIXEL : MOCHI_SVG).replace('data-s=""', 'data-s="happy"');
}

export const mochiModules = {
  mascot: {
    n: 'Mochi', e: '🍡', desc: 'Maskotka reagująca na głos, sen i dotyk', size: [2, 2], min: [1, 1],
    fields: [F.check('caption', 'Podpis pod maskotką')], def: {caption: true}, flat: true,
    render: (m, c) => mascotHtml(m, c),
  },
};
