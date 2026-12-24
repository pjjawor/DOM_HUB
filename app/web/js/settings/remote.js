/* Dostep zdalny. */
import {api} from '../core/api.js';
import {showModal} from '../core/dialog.js';
import {esc} from '../core/dom.js';
import {toast} from '../core/toast.js';

export async function openRemote() {
  const st = await api('/api/remote');
  if (!st.ok) return toast('Nie można wczytać ustawień dostępu', 'err');
  const fmtT = (t) => t ? new Date(t * 1000).toLocaleString('pl-PL', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'}) : '—';
  const url = (st.tls ? 'https' : 'http') + '://' + (st.addresses[0] || 'IP-Chromebooka') + ':' + st.port;
  let h = '<div class="stat">' +
    '<div><span>Dostęp zdalny</span><b class="' + (st.enabled ? 'ok-t' : 'warn-t') + '">' + (st.enabled ? 'włączony' : 'wyłączony') + '</b></div>' +
    '<div><span>Adres w sieci domowej</span><b>' + esc(url) + '</b></div>' +
    '<div><span>Hasło</span><b class="' + (st.password_set ? 'ok-t' : 'bad-t') + '">' + (st.password_set ? 'ustawione' : 'brak') + '</b></div>' +
    '<div><span>Szyfrowanie</span><b>' + (st.tls ? 'HTTPS (własny certyfikat)' : 'brak — tylko przez VPN!') + '</b></div>' +
    '<div><span>Dozwolone sieci</span><b>' + esc(st.allow.join(', ')) + '</b></div></div>';
  h += '<h4 class="sub">Zalogowane urządzenia i tokeny</h4>' + (st.sessions.length ? '<div class="inp-list">' + st.sessions.map((x) =>
    '<div class="inp-row"><div class="nm"><b>' + esc(x.name || '?') + '</b><span>' + (x.kind === 'token' ? 'token API · ' : '') + esc(x.ip || '') +
    ' · ostatnio ' + fmtT(x.last) + (x.expires ? ' · do ' + fmtT(x.expires) : '') + '</span></div><button class="btn small danger" data-rv="' + esc(x.id) + '">Wyloguj</button></div>').join('') +
    '</div>' : '<div class="empty" style="margin:0;text-align:left">Brak</div>');
  h += '<div class="info-box">Włączasz w konsoli Chromebooka (przez SSH): <b>hubctl remote-password</b>, potem <b>hubctl remote-on</b>. ' +
    'Z komputera w domu otwórz adres powyżej i zaloguj się hasłem. Spoza domu: tylko przez VPN (np. Tailscale), bez przekierowania portów na routerze. ' +
    'Szczegóły: docs/ZDALNY-DOSTEP.md w repozytorium.</div>';
  showModal('Dostęp zdalny', h, (st.sessions.length ? '<button class="btn danger" data-rv="*">Wyloguj wszystkie przeglądarki</button><span style="flex:1"></span>' : '') +
    '<button class="btn" data-close>Zamknij</button>');
  document.querySelectorAll('#modal [data-rv]').forEach((b) => b.addEventListener('click', async () => {
    await api('/api/remote/revoke', {id: b.dataset.rv});
    toast('Wylogowano'); openRemote();
  }));
}
