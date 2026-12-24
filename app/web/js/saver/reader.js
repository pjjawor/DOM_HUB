/* Czytnik wiadomosci. */
import {api} from '../core/api.js';
import {$, esc} from '../core/dom.js';
import {ago} from '../core/format.js';
import {S} from '../core/state.js';
import {renderBodies} from '../panel/render.js';
import {armIdle} from './screen.js';
import {renderSaver} from './slides.js';

export async function openReader(url) {
  const r = $('reader');
  S.reader = url;
  r.classList.add('show');
  if (S.asleep) { S.asleep = false; S.dark = false; $('saver').className = 'saver'; clearInterval(S.saverTimer); clearTimeout(S.saverOffTimer); api('/api/screen', {action: 'wake'}); }
  const it = (S.news || []).find((n) => n.link === url) || {};
  $('reader-src').textContent = (it.source || '') + (it.ts ? ' · ' + ago(it.ts) : '');
  $('reader-inner').innerHTML = '<h1>' + esc(it.title || '') + '</h1>' + (it.image ? '<img class="lead-img" src="' + esc(it.image) + '" alt="">' : '') +
    '<p style="color:var(--dim)">Wczytuję artykuł…</p>';
  $('reader-body').scrollTop = 0;
  const a = await api('/api/news/article?url=' + encodeURIComponent(url));
  if (S.reader !== url) return;
  if (!a.ok) { $('reader-inner').innerHTML += '<p class="note">' + esc(a.error || 'Nie udało się wczytać artykułu.') + '</p>'; return; }
  const img = a.image || it.image;
  $('reader-inner').innerHTML = '<h1>' + esc(a.title || it.title || '') + '</h1>' + (img ? '<img class="lead-img" src="' + esc(img) + '" alt="">' : '') +
    (a.blocks || []).map((b) => b.t === 'img' ? '<img class="in" src="' + esc(b.v) + '" alt="" loading="lazy">' : b.t === 'h' ? '<h3>' + esc(b.v) + '</h3>' : '<p>' + esc(b.v) + '</p>').join('') +
    (a.blocks && a.blocks.length ? '' : '<p class="note">Ta strona nie udostępnia treści do czytania poza przeglądarką.</p>') +
    '<p class="note">Źródło: ' + esc(a.site || it.source || '') + ' — ' + esc(url.replace(/\?.*$/, '')) + '</p>';
}

function closeReader() { S.reader = null; $('reader').classList.remove('show'); armIdle(); }

export async function loadNews() {
  const r = await api('/api/news');
  if (r.ok) { S.news = r.items || []; S.newsErrors = r.errors || {}; if (S.asleep) renderSaver(); renderBodies(); }
}

export function initReader() {
  $('reader-close').addEventListener('click', closeReader);
  $('reader-bigger').addEventListener('click', () => { S.readerZoom = Math.min(1.6, (S.readerZoom || 1) + 0.1); $('reader-inner').style.zoom = S.readerZoom; });
  $('reader-smaller').addEventListener('click', () => { S.readerZoom = Math.max(0.8, (S.readerZoom || 1) - 0.1); $('reader-inner').style.zoom = S.readerZoom; });
}
