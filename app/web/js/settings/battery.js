/* Bateria i brak pradu. */
import {api} from '../core/api.js';
import {navBack, showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {dayHm, hmOf} from '../core/format.js';
import {toast} from '../core/toast.js';

function gapTxt(sec) { const m = Math.max(1, Math.round(sec / 60)); return m < 60 ? m + ' min' : Math.floor(m / 60) + ' h' + (m % 60 ? ' ' + (m % 60) + ' min' : ''); }

export async function openBattery() {
  const r = await api('/api/care');
  if (!r.ok) return toast('Nie można wczytać ustawień baterii', 'err');
  const b = r.battery, hist = (b.history || []).slice().reverse();
  if (!b.present) return showModal('Bateria i brak prądu', '<div class="info-box">Ten komputer nie zgłasza baterii.</div>', '<button class="btn primary" data-close>Gotowe</button>');
  const warn = !b.can ? '<div class="err-box">DomHub nie może sterować ładowaniem' + (b.error ? ' (' + esc(b.error) + ')' : '') + '. Po aktualizacji DomHuba prawa ustawiają się same.</div>' : '';
  showModal('Bateria i brak prądu', warn + '<div class="bat"><div class="bat-ico' + (b.pct <= 20 ? ' low' : '') + '"><i style="width:' + b.pct + '%"></i></div><div><b>' + esc(b.line) + '</b><span>' +
    (b.health ? 'Pojemność: ' + b.health + '% fabrycznej' : '') + (b.cycles ? ' · ' + b.cycles + ' cykli' : '') + '</span></div></div>' +
    '<div class="form"><label for="bt-on">Chroń baterię</label><input type="checkbox" id="bt-on"' + (b.enabled ? ' checked' : '') + '>' +
    '<div class="help">Bateria trzymana stale na 100% szybciej się zużywa. DomHub przestaje ją ładować przy wybranym poziomie.</div>' +
    '<label for="bt-lim">Trzymaj około</label><div class="rng"><input type="range" id="bt-lim" min="50" max="100" step="5" value="' + b.limit + '"><output>' + b.limit + '%</output></div>' +
    '<label for="bt-dr">Zejdź do tego poziomu od razu</label><input type="checkbox" id="bt-dr"' + (b.drain ? ' checked' : '') + '>' +
    '<div class="help">' + (b.drain_bad ? 'Na tym komputerze to nie działa, więc bateria zejdzie sama, powoli.' : 'Raz popracuje z baterii mimo ładowarki. Bez tego zostałaby na 100%.') + '</div></div>' +
    '<h4 class="sub">Kiedy nie było prądu</h4>' + (b.outage ? '<div class="err-box">' + (b.outage.kind === 'charger' ? 'Ładowarka odłączona' : 'Praca na baterii') + ' od ' + hmOf(b.outage.from) + '</div>' : '') +
    (hist.length ? '<ul class="changes">' + hist.map((x) => '<li><b>' + (x.kind === 'outage' ? '⚡ Brak prądu' : '🔌 Odłączona ładowarka') + ': ' + gapTxt(x.to - x.from) + '</b><span>' + dayHm(x.from) + '–' + hmOf(x.to) + '</span></li>').join('') + '</ul>'
      : '<p class="muted">Jeszcze nic nie zapisano.</p>') +
    '<div class="info-box">Gdy zniknie zasilanie, a gniazdka też przestaną odpowiadać, DomHub zapisze brak prądu. Gdy gniazdka działają, uzna, że ktoś odłączył ładowarkę.</div>',
    '<button class="btn" data-close>Anuluj</button><button class="btn primary" id="bt-ok">Zapisz</button>');
  $('bt-lim').oninput = () => { $('bt-lim').nextElementSibling.textContent = $('bt-lim').value + '%'; };
  $('bt-ok').onclick = async () => {
    const x = await api('/api/care', {battery: {enabled: $('bt-on').checked, limit: Number($('bt-lim').value), drain: $('bt-dr').checked}}, 'PUT');
    toast(x.ok ? 'Zapisano. Bateria: ' + x.battery.line : x.error || 'Błąd zapisu', x.ok ? '' : 'err');
    if (x.ok) navBack();
  };
}
