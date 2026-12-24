/* Start panelu. */
import {connect, loadSummary, refresh} from './app/connection.js';
import {api} from './core/api.js';
import {initDialogs} from './core/dialog.js';
import {$} from './core/dom.js';
import {S} from './core/state.js';
import {applyTheme} from './core/theme.js';
import {initRotationView, mobileInit} from './mobile/view.js';
import {registerModules} from './modules/index.js';
import {mochiBlink} from './modules/mochi.js';
import {initEditor} from './panel/editor.js';
import {initInput} from './panel/input.js';
import {initPages} from './panel/pages.js';
import {fastTick, p2tick, renderBodies, renderPage, tick} from './panel/render.js';
import {migratePanel} from './panel/templates.js';
import {initReader, loadNews} from './saver/reader.js';
import {initSaver} from './saver/screen.js';
import {initSettings} from './settings/menu.js';
import {initStatusBar} from './status/bar.js';

async function start() {
  registerModules();
  initInput(); initPages(); initEditor(); initDialogs(); initSettings(); initSaver(); initReader(); initStatusBar(); initRotationView();
  setInterval(mochiBlink, 20000);
  setInterval(p2tick, 1000);
  S.who = await api('/api/whoami');
  if (S.who && S.who.local === false) { $('remote-badge').hidden = false; $('remote-badge').textContent = 'zdalnie'; document.body.classList.add('remote'); }
  const p = await api('/api/panel');
  S.panel = p && p.pages ? p : {version: 1, pages: [{id: 'dom', title: 'Dom', modules: []}]};
  if (migratePanel(S.panel)) api('/api/panel', S.panel, 'PUT');
  mobileInit();
  try { S.page = Math.min(Number(localStorage.getItem('domhub.page') || 0), S.panel.pages.length - 1); } catch (e) { S.page = 0; }
  const mf = await api('/api/mascot');
  S.mascotFiles = (mf && mf.files) || [];
  applyTheme();
  renderPage();
  loadNews();
  setInterval(loadNews, 300000);
  await refresh();
  await loadSummary();
  connect();
  tick();
  setInterval(tick, 1000);
  setInterval(fastTick, 100);
  setInterval(loadSummary, 30000);
  setInterval(() => { if (!S.connected) refresh(); }, 10000);
  setInterval(() => { for (const id in S.chart) S.chart[id].at = 0; renderBodies(); }, 300000);
  let rz = null;
  window.addEventListener('resize', () => { clearTimeout(rz); rz = setTimeout(() => renderBodies(true), 150); });
}

start();
