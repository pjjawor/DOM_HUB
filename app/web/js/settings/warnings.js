/* Ostrzezenia pogodowe i progi. */
import {api} from '../core/api.js';
import {navBack, showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {ago} from '../core/format.js';
import {oskBind, oskHtml} from '../core/keyboard.js';
import {bindSteppers, numStepHtml} from '../core/steppers.js';
import {toast} from '../core/toast.js';

export async function openWarnings() {
  const r = await api('/api/care');
  if (!r.ok) return toast('Nie można wczytać ustawień', 'err');
  const a = r.alerts, w = r.warnings;
  const list = (w.items || []).map((x) => '<div class="now-row lv-' + (x.level >= 3 ? 'bad' : 'warn') + '"><div class="now-main"><span class="e">' + x.icon + '</span><span><b>' + esc(x.name) + ' · stopień ' + x.level +
    (x.prob ? ' · ' + esc(x.prob) + '%' : '') + '</b><small>' + esc(x.when) + '</small><p>' + esc(x.text) + '</p></span></div></div>').join('');
  showModal('Ostrzeżenia i czego pilnować', (list ? '<div class="now-list big">' + list + '</div>' : '<div class="ok-box">' + (w.enabled ? 'Nie ma teraz ostrzeżeń dla Twojej okolicy.' : 'Ostrzeżenia pogodowe są wyłączone.') + '</div>') +
    (w.error ? '<div class="err-box">IMGW nie odpowiada: ' + esc(w.error) + '</div>' : '') +
    '<div class="form"><h4>Pogoda</h4><label for="wa-on">Ostrzeżenia IMGW</label><input type="checkbox" id="wa-on"' + (a.imgw ? ' checked' : '') + '>' +
    '<label for="wa-t">Kod powiatu</label><input type="text" data-osk id="wa-t" value="' + esc(a.teryt || '') + '">' +
    '<div class="help">4 cyfry. Poznań to 3064, powiat poznański 3021. Kilka kodów oddziel przecinkiem.</div>' +
    '<h4>Coś jest długo włączone</h4><label>Pobiera ponad</label>' + numStepHtml({k: 'w', min: 0, max: 5000, step: 50, unit: 'W'}, 'wa-w', a.long_watts) +
    '<label>Dłużej niż</label>' + numStepHtml({k: 'm', min: 0, max: 1440, step: 15, unit: 'min'}, 'wa-m', a.long_minutes) +
    '<div class="help">Na przykład piekarnik albo grzejnik. 0 wyłącza pilnowanie.</div></div>' +
    '<p class="muted small">Źródło ostrzeżeń: Instytut Meteorologii i Gospodarki Wodnej – Państwowy Instytut Badawczy (IMGW-PIB). Dane zostały przetworzone.' + (w.checked ? ' Sprawdzono ' + esc(ago(w.checked)) + '.' : '') + '</p>' + oskHtml(),
    '<button class="btn" data-close>Anuluj</button><button class="btn primary" id="wa-ok">Zapisz</button>');
  bindSteppers($('modal-body'));
  oskBind($('modal-body'), true);
  $('wa-ok').onclick = async () => {
    const x = await api('/api/care', {alerts: {imgw: $('wa-on').checked, teryt: $('wa-t').value, long_watts: $('wa-w').value, long_minutes: $('wa-m').value}}, 'PUT');
    toast(x.ok ? 'Zapisano' : x.error || 'Błąd zapisu', x.ok ? '' : 'err');
    if (x.ok) navBack();
  };
}
