/* Kopia ustawien. */
import {api} from '../core/api.js';
import {confirmBox, showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {dayHm} from '../core/format.js';
import {isKiosk} from '../core/state.js';
import {toast} from '../core/toast.js';

const DRIVE_TXT = {ok: ['ok-t', 'działa'], off: ['', 'nieskonfigurowana'], disabled: ['', 'wyłączona'], error: ['bad-t', 'ostatnio się nie udała'], old_script: ['warn-t', 'czeka na nowy skrypt']};

export async function openBackup(msg) {
  const r = await api('/api/backup');
  if (!r.ok) return toast('Nie można wczytać kopii', 'err');
  const d = DRIVE_TXT[r.drive] || DRIVE_TXT.off, loc = r.local || [];
  showModal('Kopia ustawień', (typeof msg === 'string' ? msg : '') + '<div class="stat"><div><span>Ostatnia kopia na Chromebooku</span><b>' + (r.at ? dayHm(r.at) : 'jeszcze nie było') + '</b></div>' +
    '<div><span>Kopia na Dysku Google</span><b class="' + d[0] + '">' + d[1] + (r.drive === 'ok' && r.drive_at ? ', ' + dayHm(r.drive_at) : '') + '</b></div>' + (r.drive_error ? '<div><span>Powód</span><b>' + esc(r.drive_error) + '</b></div>' : '') + '</div>' +
    (r.drive === 'old_script' ? '<div class="info-box"><b>Jak włączyć kopię na Dysku</b><ol><li>Na komputerze otwórz arkusz „DomHub - klucze”, potem Rozszerzenia → Apps Script.</li><li>Wklej cały nowy plik <b>sheets/klucze.gs</b> z GitHuba i zapisz.</li>' +
      '<li>Wdróż → Zarządzaj wdrożeniami → ołówek → Wersja: Nowa wersja → Wdróż. Adres zostaje ten sam.</li><li>Wróć tutaj i dotknij „Zrób kopię teraz”.</li></ol></div>' : '') +
    '<div class="info-box">W kopii są: ' + esc((r.what || []).join(', ')) + ' oraz ustawienia głosu, ekranu i wiadomości. Robi się sama raz na dobę, gdy coś się zmieni. <b>Haseł i kluczy w niej nie ma.</b> Wyjątek: hasło Wi-Fi dla gości, jeśli masz je w module z kodem QR.</div>' +
    '<h4 class="sub">Przywróć</h4><div class="bk-list">' + (r.drive === 'ok' ? '<button class="btn" data-bk="drive">☁️ Najnowsza z Dysku</button>' : '') +
    loc.map((x) => '<button class="btn" data-bk="' + esc(x.name) + '">💾 ' + esc(x.at) + '</button>').join('') + (loc.length ? '' : '<span class="muted">Brak kopii na Chromebooku.</span>') + '</div>' +
    '<input type="file" id="bk-file" accept=".json,application/json" hidden>',
    (isKiosk() ? '' : '<a class="btn" href="/api/backup/file" download>⬇ Pobierz plik</a><button class="btn" id="bk-up">⬆ Z pliku</button>') + '<span class="grow"></span><button class="btn primary" id="bk-now">Zrób kopię teraz</button>');
  $('bk-now').onclick = async () => {
    const b = $('bk-now'); b.disabled = true; b.textContent = 'Zapisuję…';
    const x = await api('/api/backup', {});
    openBackup(x.ok ? '<div class="ok-box">Kopia zapisana' + (x.drive === 'ok' ? ' na Chromebooku i na Dysku.' : ' na Chromebooku.') + '</div>' : '<div class="err-box">' + esc(x.error || 'Nie udało się zapisać kopii') + '</div>');
  };
  const ask = async (src) => {
    const c = await api('/api/backup/restore', Object.assign({check: true}, src));
    if (!c.ok) return openBackup('<div class="err-box">' + esc(c.error || 'Nie udało się wczytać kopii') + '</div>');
    confirmBox('Przywrócić kopię z ' + c.saved_at.replace('T', ' ').slice(0, 16) + '? Wróci: ' + (c.what || []).concat(c.config && c.config.length ? ['ustawienia'] : []).join(', ') +
      '. Obecny stan najpierw zapiszę jako kopię, potem DomHub uruchomi się ponownie (ok. 20 s).', async () => {
      const x = await api('/api/backup/restore', src);
      toast(x.ok ? 'Przywrócono. DomHub uruchamia się ponownie…' + (x.errors && x.errors.length ? ' Nie udało się: ' + x.errors.join('; ') : '') : x.error || 'Nie udało się przywrócić', x.ok ? '' : 'err');
      if (x.ok) setTimeout(() => location.reload(), 22000);
    }, 'Przywróć');
  };
  $('modal-body').onclick = (ev) => { const b = ev.target.closest('[data-bk]'); if (b) ask(b.dataset.bk === 'drive' ? {source: 'drive'} : {name: b.dataset.bk}); };
  if ($('bk-up')) {
    $('bk-up').onclick = () => $('bk-file').click();
    $('bk-file').onchange = async () => {
      const f = $('bk-file').files[0];
      if (!f) return;
      let data = null;
      try { data = JSON.parse(await f.text()); } catch (e) { return openBackup('<div class="err-box">Ten plik nie jest kopią ustawień DomHuba.</div>'); }
      ask({source: 'file', data});
    };
  }
}
