/* Aktualizacje. */
import {api} from '../core/api.js';
import {confirmBox, showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {bindSteppers, timeStepHtml} from '../core/steppers.js';
import {toast} from '../core/toast.js';

export async function openUpdates(fresh) {
  const st = fresh || await api('/api/update');
  if (!st.ok && !st.runner) return toast('Nie można wczytać stanu aktualizacji', 'err');
  const L = st.latest, r = st.runner || {};
  const ci = {success: ['ok-t', 'testy na GitHubie przeszły'], failure: ['bad-t', 'testy na GitHubie NIE przeszły'],
    pending: ['warn-t', 'testy na GitHubie jeszcze trwają'], none: ['warn-t', 'brak wyniku testów']}[L && L.ci] || ['', ''];
  const when = (iso) => iso ? new Date(iso).toLocaleString('pl-PL', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'}) : '';
  const runTxt = {running: 'Trwa: ' + (r.msg || ''), queued: 'Zlecono, za chwilę start…', ok: (r.msg || 'Zaktualizowano') + (r.version ? ' (' + r.version + ')' : ''),
    error: 'Błąd: ' + (r.msg || ''), stuck: 'Zlecenie czeka, ale usługa aktualizacji nie działa. Uruchom raz w konsoli: hubctl update'}[r.state] || '';
  let h = '<div class="stat">' +
    '<div><span>Zainstalowana wersja</span><b>' + esc(st.current_text || st.current || 'nieznana') + '</b></div>' +
    (L ? '<div><span>Najnowsza na GitHubie</span><b class="' + (st.available ? 'warn-t' : 'ok-t') + '">' + esc(L.short + ' · ' + when(L.date)) + (st.available ? '' : ' · masz ją') + '</b></div>' +
      '<div><span>Testy</span><b class="' + ci[0] + '">' + ci[1] + '</b></div>' : '') +
    (st.checked_at ? '<div><span>Sprawdzono</span><b>' + new Date(st.checked_at * 1000).toLocaleString('pl-PL') + '</b></div>' : '') +
    (runTxt ? '<div><span>Ostatnia aktualizacja</span><b class="' + (r.state === 'error' || r.state === 'stuck' ? 'bad-t' : r.state === 'ok' ? 'ok-t' : 'warn-t') + '">' + esc(runTxt) + '</b></div>' : '') +
    (st.error ? '<div><span>Problem</span><b class="bad-t">' + esc(st.error) + '</b></div>' : '') + '</div>';
  if (st.available && L) {
    h += '<h4 class="sub">Co nowego (' + (L.ahead || L.commits.length || 1) + ')</h4><ul class="changes">' +
      (L.commits.length ? L.commits : [{short: L.short, title: L.title, date: L.date}]).map((c) => '<li><b>' + esc(c.title) + '</b><span>' + esc(c.short + ' · ' + when(c.date)) + '</span></li>').join('') + '</ul>';
  }
  h += '<div class="form" style="margin-top:16px"><label for="up-auto">Aktualizuj automatycznie</label><input type="checkbox" id="up-auto"' + (st.auto ? ' checked' : '') + '>' +
    '<label>O godzinie</label>' + timeStepHtml('up-time', st.auto_time || '03:30') +
    '<div class="help">Tylko wersje z zielonymi testami na GitHubie; przed instalacją testy jeszcze raz na Chromebooku, a gdy usługa nie wstanie, powrót do poprzedniej wersji.</div></div>';
  const busy = r.state === 'running' || r.state === 'queued';
  showModal('Aktualizacje', h, '<button class="btn" id="up-log">Log</button><button class="btn" id="up-check">Sprawdź teraz</button><span style="flex:1"></span>' +
    '<button class="btn" id="up-save">Zapisz ustawienia</button><button class="btn primary" id="up-go"' + (st.available && !busy ? '' : ' disabled') + '>' + (busy ? 'Aktualizuję…' : 'Aktualizuj teraz') + '</button>');
  bindSteppers($('modal-body'));
  $('up-check').onclick = async () => { $('up-check').textContent = 'Sprawdzam…'; openUpdates(await api('/api/update/check', {})); };
  $('up-save').onclick = async () => {
    const res = await api('/api/update/settings', {auto: $('up-auto').checked, auto_time: $('up-time').value}, 'PUT');
    toast(res.ok ? (res.auto ? 'Automatyczne aktualizacje o ' + res.auto_time : 'Aktualizacje tylko na klik') : 'Błąd: ' + (res.error || ''), res.ok ? '' : 'err');
  };
  $('up-log').onclick = async () => {
    const res = await api('/api/update/log');
    showModal('Log aktualizacji', '<pre class="log">' + esc((res.lines || []).join('\n') || 'Brak wpisów') + '</pre>', '<button class="btn" id="up-back">Wróć</button>');
    $('up-back').onclick = () => openUpdates();
  };
  $('up-go').onclick = () => {
    const go = async () => {
      const res = await api('/api/update/install', {sha: L.sha});
      if (!res.ok) return toast(res.error || 'Nie udało się zlecić aktualizacji', 'err');
      toast('Aktualizacja rozpoczęta. Panel odświeży się sam po instalacji (kilka minut).', 'update', true);
      openUpdates();
    };
    if (L.ci !== 'success') return confirmBox('Testy tej wersji na GitHubie nie przeszły albo jeszcze trwają. Zainstalować mimo to? (Chromebook i tak uruchomi testy przed instalacją.)', go, 'Instaluj');
    go();
  };
}
