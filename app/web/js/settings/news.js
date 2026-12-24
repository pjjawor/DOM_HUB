/* Zrodla wiadomosci. */
import {api} from '../core/api.js';
import {closeModal, showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {oskBind, oskHtml} from '../core/keyboard.js';
import {S} from '../core/state.js';
import {toast} from '../core/toast.js';
import {loadNews} from '../saver/reader.js';

export async function openNewsSources(msg) {
  const st = await api('/api/news/sources');
  if (!st || !st.catalog) return toast('Nie można wczytać źródeł wiadomości', 'err');
  S.newsCustom = (st.custom || []).map((c) => ({name: c.name, url: c.url}));
  const groups = {};
  for (const c of st.catalog) (groups[c.group] = groups[c.group] || []).push(c);
  const count = (name) => st.counts && st.counts[name] ? ' <small>' + st.counts[name] + ' teraz</small>' : '';
  const err = (url) => st.errors && st.errors[url] ? ' <small class="bad-t">błąd</small>' : '';
  let h = (msg || '') + '<p class="muted">Zaznacz źródła, z których panel i wygaszacz biorą wiadomości. Możesz też dodać własny kanał RSS.</p>';
  for (const [g, list] of Object.entries(groups)) {
    h += '<h4>' + esc(g) + '</h4><div class="checks src-checks">' + list.map((c) => '<label><input type="checkbox" data-src="' + esc(c.id) + '"' + (c.on ? ' checked' : '') +
      '>' + esc(c.name) + count(c.name) + err(c.url) + '</label>').join('') + '</div>';
  }
  h += '<h4>Bez przykrych wiadomości</h4><div class="form"><label for="ns-sad">Ukrywaj wypadki, przestępstwa, tragedie, wojny</label>' +
    '<input type="checkbox" id="ns-sad"' + (st.hide_sad !== false ? ' checked' : '') + '>' +
    '<label for="ns-words">Ukrywaj też, gdy w tytule jest (po przecinku)</label><input type="text" id="ns-words" data-osk value="' + esc((st.sad_words || []).join(', ')) +
    '" placeholder="np. remont, utrudnienia"></div>' +
    (st.hide_sad !== false && st.hidden ? '<p class="muted">Teraz ukrytych: ' + st.hidden + '.</p>' : '') +
    '<h4>Własne kanały RSS</h4><div id="ns-custom"></div>' +
    '<div class="form"><label for="ns-name">Nazwa</label><input type="text" id="ns-name" data-osk placeholder="np. Mój blog">' +
    '<label for="ns-url">Adres RSS</label><input type="text" id="ns-url" data-osk placeholder="https://…/rss">' +
    '<span></span><button class="btn" id="ns-add" type="button">Sprawdź i dodaj</button></div><div id="ns-msg"></div>' + oskHtml();
  showModal('Wiadomości', h, '<button class="btn" data-close>Anuluj</button><button class="btn primary" id="ns-save">Zapisz</button>');
  const drawCustom = () => {
    $('ns-custom').innerHTML = S.newsCustom.length ? S.newsCustom.map((c, i) => '<div class="ns-row"><b>' + esc(c.name) + '</b><span>' + esc(c.url) + '</span>' +
      '<button class="btn small danger" data-ns-del="' + i + '" type="button">Usuń</button></div>').join('') : '<p class="muted">Brak — dodaj poniżej.</p>';
  };
  drawCustom();
  oskBind($('modal-body'), true);
  $('ns-custom').onclick = (ev) => { const b = ev.target.closest('[data-ns-del]'); if (b) { S.newsCustom.splice(Number(b.dataset.nsDel), 1); drawCustom(); } };
  $('ns-add').onclick = async () => {
    const url = $('ns-url').value.trim(), name = $('ns-name').value.trim();
    if (!url) return;
    $('ns-msg').innerHTML = '<div class="info-box busy">⏳ Sprawdzam kanał…</div>';
    const r = await api('/api/news/test', {url});
    if (!r.ok) { $('ns-msg').innerHTML = '<div class="err-box">' + esc(r.error || 'Nie działa') + '</div>'; return; }
    S.newsCustom.push({name: name || url.split('/')[2] || url, url});
    $('ns-url').value = ''; $('ns-name').value = '';
    $('ns-msg').innerHTML = '<div class="info-box">✓ Działa: ' + r.count + ' wiadomości, np. „' + esc(r.first) + '”. Pamiętaj o „Zapisz”.</div>';
    drawCustom();
  };
  $('ns-save').onclick = async () => {
    const sources = [...document.querySelectorAll('[data-src]')].filter((x) => x.checked).map((x) => x.dataset.src);
    const res = await api('/api/news/sources', {sources, custom: S.newsCustom, hide_sad: $('ns-sad').checked,
      sad_words: $('ns-words').value.split(',').map((x) => x.trim()).filter(Boolean)}, 'PUT');
    if (!res.ok) { $('ns-msg').innerHTML = '<div class="err-box">' + esc(res.error || 'Błąd zapisu') + '</div>'; return; }
    closeModal();
    toast('Zapisano źródła wiadomości — pobieram nowe');
    setTimeout(loadNews, 8000);
  };
}
