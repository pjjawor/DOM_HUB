/* Obracanie ekranu. */
import {api} from '../core/api.js';
import {showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {S} from '../core/state.js';
import {toast} from '../core/toast.js';

const ROT_LIST = [['normal', 'Prosto', 0], ['right', 'W prawo', 90], ['inverted', 'Do góry nogami', 180], ['left', 'W lewo', 270]];

const ROT_MODES = [
  ['auto_landscape', '🔄', 'Automatycznie — tylko poziomo', 'polecane',
    'Obrócisz DomHuba do góry nogami (namiot, zawias w drugą stronę) — obraz obróci się sam. Postawiony na boku zostaje poziomy, bo panel jest poziomy.'],
  ['auto', '📱', 'Automatycznie — także pionowo', '',
    'Jak wyżej, a postawiony na boku pokazuje obraz pionowo — wtedy panel przechodzi na widok prosty (jak na telefonie).'],
  ['fixed', '📌', 'Zawsze tak samo', '', 'Obraz zawsze w położeniu wybranym niżej. Czujnik nie ma znaczenia.'],
  ['off', '⛔', 'Nie obracaj', '', 'DomHub nie zmienia obrotu — zostaje to, co ustawiono w kiosk.env (ROTATE).']];

function rotGlyph(deg, on) {
  return '<span class="rot-g' + (on ? ' on' : '') + '"><span style="transform:rotate(' + deg + 'deg)"><i>↑</i></span></span>';
}

export function rotLine() {
  const r = (S.state || {}).rotation || {};
  const m = (ROT_MODES.find((x) => x[0] === r.mode) || ROT_MODES[0])[2].replace('Automatycznie — ', 'auto, ');
  return m + ' · teraz: ' + ({normal: 'prosto', right: 'w prawo', inverted: 'do góry nogami', left: 'w lewo'}[r.current] || 'prosto');
}

function rotWhere(st) {
  if (!st.using) return {t: 'Nie znaleziono czujnika położenia', d: 'Automatyczne obracanie nie zadziała — wybierz „Zawsze tak samo” i położenie ręcznie.', lv: 'warn'};
  if (!st.accel) return {t: 'Czujnik nie odpowiada', d: 'Nie da się odczytać czujnika ' + st.using + '.', lv: 'bad'};
  const [x, y, z] = st.accel, g = Math.hypot(x, y, z) || 1;
  if (Math.hypot(x, y) < 0.45 * g) return {t: 'DomHub leży płasko', d: 'Czujnik nie wie, gdzie jest góra — obraz zostaje, jak jest.', lv: 'off'};
  const n = st.names || {};
  return {t: 'Czujnik: obraz powinien być „' + (n[st.sensor_rot] || st.sensor_rot || '?') + '”', lv: 'ok',
    d: 'Czujnik w ' + (st.sensor_location === 'lid' ? 'pokrywie (ekranie)' : (st.sensor_location || st.using)) + (st.calibrated ? ', nauczony na Twoich pozycjach.' : ', bez nauki (ustawienia fabryczne).')};
}

export async function openRotation(msg) {
  const st = await api('/api/rotation');
  if (!st || st.ok === false) return toast('Nie można wczytać ustawień obracania', 'err');
  const w = rotWhere(st), n = st.names || {};
  const learned = Object.entries(st.calib || {});
  const body = (msg ? '<div class="info-box">' + esc(msg) + '</div>' : '') +
    '<div class="rot-now lv-' + w.lv + '" id="rot-now"><span class="st-ico"><i class="st-dot"></i></span><div><b>' + esc(w.t) + '</b><span>' + esc(w.d) +
    ' Obraz teraz: <b>' + esc(n[st.current] || st.current || '?') + '</b>.</span></div></div>' +
    (st.error ? '<div class="err-box">' + esc(st.error) + '</div>' : '') +
    '<h4 class="sub">Jak ma się zachowywać</h4><div class="engs">' + ROT_MODES.map(([id, e, t, b, d]) =>
      '<div class="eng' + (id === st.mode ? ' sel' : '') + '"><button type="button" class="eng-h" data-rmode="' + id + '"><span class="e">' + e + '</span><span class="eng-t"><b>' +
      esc(t) + (b ? ' <i class="badge">' + esc(b) + '</i>' : '') + '</b><small>' + esc(d) + '</small></span><span class="radio" aria-hidden="true"></span></button></div>').join('') + '</div>' +
    (st.mode === 'fixed'
      ? '<h4 class="sub">Położenie obrazu</h4><p class="muted">Dotknij obrazu, który wygląda prosto (strzałka wskazuje górę).</p>'
      : '<h4 class="sub">Obraz źle się obraca? Naucz DomHuba</h4><ol class="rot-steps"><li>Postaw DomHuba tak, jak ma stać.</li>' +
        '<li>Dotknij obrazu, który wygląda prosto — strzałka ↑ ma wskazywać górę. Ekran obróci się od razu.</li>' +
        '<li>Powtórz w drugiej pozycji (np. normalnie i do góry nogami) — wtedy DomHub obraca dobrze we wszystkich.</li></ol>') +
    '<div class="rot-pick">' + ROT_LIST.map(([r, t, deg]) => '<button type="button" data-rset="' + r + '">' + rotGlyph(deg, r === st.current) + '<b>' + esc(t) + '</b></button>').join('') + '</div>' +
    (st.mode !== 'fixed' ? '<p class="muted small">' + (learned.length ? 'Nauczone pozycje: ' + learned.length + ' z 4' + (st.mirror ? ' (czujnik zamontowany odwrotnie — uwzględnione)' : '') +
      '. <button class="btn small" id="rot-reset" type="button">Zapomnij naukę</button>' : 'Bez nauki DomHub używa ustawień fabrycznych czujnika.') + '</p>' : '') +
    '<h4 class="sub">Reaguj po</h4><div class="chips">' + [[1, '1 s'], [1.5, '1,5 s'], [3, '3 s'], [5, '5 s']].map(([v, t]) =>
      '<button class="chip' + (Number(st.delay) === v ? ' on' : '') + '" data-rdelay="' + v + '">' + t + '</button>').join('') + '</div>' +
    '<p class="muted small">Tyle DomHub czeka, aż przestaniesz go obracać, zanim obróci obraz. Dotyk obraca się razem z obrazem.' +
    (st.sensors && st.sensors.length > 1 ? ' Czujników: ' + st.sensors.length + ' — używany: ' + esc(st.using) + ' (' + esc(st.sensor_location || '?') + ').' : '') + '</p>';
  showModal('Obracanie ekranu', body, '<button class="btn primary" data-close>Gotowe</button>');
  const save = async (ch, note) => {
    const r = await api('/api/rotation', ch, 'PUT');
    if (!r.ok) return toast('Błąd: ' + (r.error || ''), 'err');
    if (note) toast(note);
    const y = $('modal-body').scrollTop;
    await openRotation();
    $('modal-body').scrollTop = y;                 // zostajemy w tym samym miejscu okna
  };
  $('modal-body').onclick = async (ev) => {
    const m = ev.target.closest('[data-rmode]'), s = ev.target.closest('[data-rset]'), d = ev.target.closest('[data-rdelay]');
    if (m) return save({mode: m.dataset.rmode}, 'Obracanie: ' + ROT_MODES.find((x) => x[0] === m.dataset.rmode)[2]);
    if (d) return save({delay: Number(d.dataset.rdelay)});
    if (ev.target.id === 'rot-reset') return save({calib_reset: true}, 'Zapomniano naukę obracania');
    if (s) {
      const r = await api('/api/rotation/set', {rot: s.dataset.rset});
      if (!r.ok) return toast('Nie udało się obrócić: ' + (r.error || 'brak ekranu X'), 'err');
      await openRotation(r.learned ? 'Zapamiętane: w tej pozycji obraz ' + (n[s.dataset.rset] || s.dataset.rset) + '. Obróć DomHuba w inną pozycję i sprawdź.' :
        st.mode === 'fixed' ? 'Obraz zawsze: ' + (n[s.dataset.rset] || s.dataset.rset) + '.' : 'Obrócono. (Czujnik leży płasko albo go nie ma — pozycja niezapamiętana.)');
    }
  };
  clearInterval(S.rotTimer);
  S.rotTimer = setInterval(async () => {      // na zywo: co pokazuje czujnik (bez przerysowania calego okna)
    if ($('modal').hidden || $('modal-title').textContent !== 'Obracanie ekranu') return clearInterval(S.rotTimer);
    const s2 = await api('/api/rotation');
    const el = $('rot-now');
    if (!s2 || !s2.ok || !el) return;
    const w2 = rotWhere(s2);
    el.className = 'rot-now lv-' + w2.lv;
    el.querySelector('div').innerHTML = '<b>' + esc(w2.t) + '</b><span>' + esc(w2.d) + ' Obraz teraz: <b>' + esc(n[s2.current] || s2.current || '?') + '</b>.</span>';
    $('modal-body').querySelectorAll('[data-rset]').forEach((b) => b.querySelector('.rot-g').classList.toggle('on', b.dataset.rset === s2.current));
  }, 1500);
}
