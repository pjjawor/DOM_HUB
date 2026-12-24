/* Raport tygodniowy. */
import {api} from '../core/api.js';
import {showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {kwhPl, zlPl} from '../core/format.js';
import {toast} from '../core/toast.js';
import {repHead, weekBars} from '../modules/energy.js';

export async function openReport(i = 0) {
  const r = await api('/api/report');
  if (!r.ok) return toast('Nie można wczytać raportu', 'err');
  const it = r.items || [], x = it[i];
  if (!x) return showModal('Raport tygodniowy', '<div class="info-box">Pierwszy raport powstanie w poniedziałek rano, po pełnym tygodniu pomiarów.</div>', '<button class="btn primary" data-close>Gotowe</button>');
  if (i === 0) api('/api/report/seen', {});
  const row = (d) => { const ch = d.prev == null ? null : d.kwh - d.prev;
    return '<tr><td>' + esc(d.name) + '</td><td>' + kwhPl(d.kwh) + '</td><td>' + (d.zl != null ? zlPl(d.zl) : '') + '</td><td class="' + (ch == null || Math.abs(ch) < 0.05 ? 'muted' : ch > 0 ? 'warn-t' : 'ok-t') + '">' +
      (ch == null ? '—' : Math.abs(ch) < 0.05 ? 'bez zmian' : (ch > 0 ? '+' : '−') + kwhPl(Math.abs(ch))) + '</td></tr>'; };
  showModal('Raport tygodniowy', '<div class="wk-nav"><button class="btn" id="wk-prev"' + (i + 1 < it.length ? '' : ' disabled') + ' aria-label="Starszy tydzień">◀</button><b>' + esc(x.title) + '</b><button class="btn" id="wk-next"' + (i > 0 ? '' : ' disabled') + ' aria-label="Nowszy tydzień">▶</button></div>' +
    repHead(x) + '<ul class="wk-notes">' + (x.notes || []).map((n) => '<li>' + esc(n) + '</li>').join('') + '</ul>' + weekBars(x.days) +
    '<table class="wk-t"><thead><tr><th>Urządzenie</th><th>Zużycie</th><th>Koszt</th><th>Zmiana</th></tr></thead><tbody>' + x.devices.map(row).join('') + '</tbody></table>' +
    '<div class="info-box">Liczą się tylko urządzenia z pomiarem i szacowane, nie cały rachunek. ' + (x.zl == null ? 'Kwoty pojawią się, gdy policzy je arkusz.' : 'Kwoty liczy arkusz według Twojego cennika.') + '</div>',
    '<button class="btn primary" data-close>Gotowe</button>');
  $('wk-prev').onclick = () => openReport(i + 1);
  $('wk-next').onclick = () => openReport(i - 1);
}
