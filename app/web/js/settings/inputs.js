/* Klawiatura i touchpad Chromebooka. */
import {api} from '../core/api.js';
import {closeModal, showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {toast} from '../core/toast.js';

export async function openInputs() {
  const st = await api('/api/inputs');
  const label = {keyboard: 'Klawiatura', touchpad: 'Touchpad', mouse: 'Mysz', touchscreen: 'Ekran dotykowy'};
  const off = new Set(st.disabled || []);
  const rows = (st.devices || []).map((d) => '<div class="inp-row"><div class="nm"><b>' + esc(label[d.type] || d.type) + '</b><span>' + esc(d.name) + '</span></div>' +
    (d.type === 'touchscreen' ? '<span style="color:var(--dim)">zawsze włączony</span>'
      : '<button class="switch' + (off.has(d.name) ? '' : ' on') + '" data-inp="' + esc(d.name) + '" aria-label="Przełącz"></button>') + '</div>').join('');
  const h = '<div class="form"><label>Tryb</label><select id="inp-mode">' + [['manual', 'Ręcznie: wyłączone urządzenia z listy poniżej'],
    ['auto', 'Automatycznie po obróceniu ekranu (jeśli jest czujnik kąta)'], ['off', 'Nic nie wyłączaj']].map(([k, l]) =>
    '<option value="' + k + '"' + (k === st.mode ? ' selected' : '') + '>' + l + '</option>').join('') + '</select></div>' +
    '<h4 class="sub">Urządzenia (włączone = świeci)</h4><div class="inp-list">' + (rows || '<div class="empty">' + esc(st.error || 'Brak urządzeń wejścia') + '</div>') + '</div>' +
    '<div class="info-box">Czujnik kąta zawiasu: <b>' + (st.lid_angle === null || st.lid_angle === undefined ? 'nie wykryto' : st.lid_angle + '°') + '</b>' +
    (st.mode === 'auto' ? ' · tryb tabletu: <b>' + (st.tablet ? 'tak' : 'nie') + '</b>' : '') +
    '. Ekranu dotykowego nie da się wyłączyć z panelu. Awaryjnie przez SSH: <b>hubctl edit</b>, sekcja [input].</div>';
  showModal('Klawiatura i touchpad', h, '<button class="btn" data-close>Zamknij</button><button class="btn primary" id="inp-save">Zapisz</button>');
  $('modal-body').querySelectorAll('[data-inp]').forEach((b) => b.addEventListener('click', () => b.classList.toggle('on')));
  $('inp-save').onclick = async () => {
    const disabled = [...$('modal-body').querySelectorAll('[data-inp]')].filter((b) => !b.classList.contains('on')).map((b) => b.dataset.inp);
    const r = await api('/api/inputs', {mode: $('inp-mode').value, disabled}, 'PUT');
    toast(r.ok ? 'Zapisano: ' + (disabled.length ? 'wyłączone ' + disabled.length : 'wszystko włączone') : 'Błąd zapisu', r.ok ? '' : 'err');
    if (r.ok) closeModal();
  };
}
