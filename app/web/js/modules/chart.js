/* Wykres mocy i zuzycia. */
import {api} from '../core/api.js';
import {fmt, pad} from '../core/format.js';
import {S} from '../core/state.js';
import {cssVar} from '../core/theme.js';

function rangeSpec(r) {
  const now = Math.floor(Date.now() / 1000);
  const sec = {'1h': 3600, '6h': 21600, '24h': 86400, '7d': 604800, '30d': 2592000}[r] || 86400;
  return {from: now - sec, to: now + 1, kind: sec > 86400 ? 'h' : 'm', sec};
}

async function loadChart(m) {
  const r = S.chartRange[m.id] || m.config.range || '24h';
  const src = m.config.source || 'total', sp = rangeSpec(r);
  const key = src + '|' + r;
  const cur = S.chart[m.id];
  if (cur && cur.key === key && (Date.now() - cur.at < 60000 || cur.loading)) return;
  S.chart[m.id] = {key, at: Date.now(), pts: cur && cur.key === key ? cur.pts : null, loading: true};
  let pts = [];
  if (src === 'total') {
    const res = await api('/api/energy/total?kind=' + sp.kind + '&from=' + sp.from + '&to=' + sp.to);
    if (res.ok) pts = res.rows.map((x) => [x[0], x[1]]);
  } else if (sp.sec <= 21600) {
    const res = await api('/api/energy/samples?id=' + encodeURIComponent(src) + '&from=' + sp.from + '&to=' + sp.to);
    if (res.ok) pts = res.rows.filter((x) => x[1]).map((x) => [x[0], x[2]]);
  } else {
    const res = await api('/api/energy/buckets?id=' + encodeURIComponent(src) + '&kind=' + sp.kind + '&from=' + sp.from + '&to=' + sp.to);
    if (res.ok) { const ci = (res.columns || []).indexOf('avg_w'); pts = res.rows.map((x) => [x[0], x[ci >= 0 ? ci : 2]]); }
  }
  S.chart[m.id] = {key, at: Date.now(), pts, from: sp.from, to: sp.to - 1};
  const el = document.querySelector('canvas[data-chart="' + m.id + '"]');
  if (el) drawChart(el.closest('.mod'), m);
}

export function drawChart(modEl, m) {
  const cv = modEl && modEl.querySelector('canvas');
  if (!cv) return;
  const d = S.chart[m.id];
  loadChart(m);  // sam sprawdza, czy dane sa swieze (60 s)
  const dpr = window.devicePixelRatio || 1, W = cv.clientWidth, H = cv.clientHeight;
  if (!W || !H) return;
  cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext('2d');
  g.scale(dpr, dpr);
  g.font = '12px Inter, "Noto Sans", sans-serif';
  const cDim = cssVar('--dim') || '#5d6a7e', cLine = cssVar('--line') || '#263041', cAcc = (modElAcc(modEl) || cssVar('--teal') || '#34d3a6');
  if (!d || !d.pts) { g.fillStyle = cDim; g.fillText('Wczytywanie…', 8, 20); return; }
  if (!d.pts.length) { g.fillStyle = cDim; g.textAlign = 'center'; g.fillText('Brak danych w tym zakresie', W / 2, H / 2); return; }
  const maxV = Math.max(...d.pts.map((p) => p[1] || 0), 1);
  const step = niceStep(maxV / 4), top = Math.ceil(maxV / step) * step;
  const L = Math.ceil(g.measureText(fmt(top, step < 1 ? 1 : 0) + ' W').width) + 12, R = 8, T = 8, B = 22, pw = W - L - R, ph = H - T - B;
  const x = (t) => L + (t - d.from) / (d.to - d.from) * pw, y = (v) => T + ph - (v / top) * ph;
  g.strokeStyle = cLine; g.fillStyle = cDim; g.lineWidth = 1; g.textAlign = 'right'; g.textBaseline = 'middle';
  for (let v = 0; v <= top + 1e-9; v += step) {
    g.beginPath(); g.moveTo(L, Math.round(y(v)) + .5); g.lineTo(W - R, Math.round(y(v)) + .5); g.stroke();
    g.fillText(fmt(v, step < 1 ? 1 : 0) + ' W', L - 6, y(v));
  }
  g.textAlign = 'center'; g.textBaseline = 'alphabetic';
  const span = d.to - d.from, ticks = 6;
  for (let i = 0; i <= ticks; i++) {
    const t = d.from + span * i / ticks, dt = new Date(t * 1000);
    const lab = span > 172800 ? dt.toLocaleDateString('pl-PL', {day: 'numeric', month: 'numeric'}) : pad(dt.getHours()) + ':' + pad(dt.getMinutes());
    g.fillText(lab, Math.min(W - R - 14, Math.max(L + 14, x(t))), H - 5);
  }
  const grad = g.createLinearGradient(0, T, 0, T + ph);
  grad.addColorStop(0, hexA(cAcc, 0.33)); grad.addColorStop(1, hexA(cAcc, 0));
  const gapLim = span / Math.max(d.pts.length, 1) * 6 + 600;
  let seg = [];
  const flush = () => {
    if (!seg.length) return;
    g.beginPath(); g.moveTo(x(seg[0][0]), y(0));
    for (const p of seg) g.lineTo(x(p[0]), y(p[1] || 0));
    g.lineTo(x(seg[seg.length - 1][0]), y(0)); g.closePath(); g.fillStyle = grad; g.fill();
    g.beginPath();
    seg.forEach((p, i) => (i ? g.lineTo(x(p[0]), y(p[1] || 0)) : g.moveTo(x(p[0]), y(p[1] || 0))));
    g.strokeStyle = cAcc; g.lineWidth = 2; g.stroke();
    seg = [];
  };
  let prev = null;
  for (const p of d.pts) { if (prev && p[0] - prev > gapLim) flush(); seg.push(p); prev = p[0]; }
  flush();
}

function modElAcc(el) { return el ? getComputedStyle(el).getPropertyValue('--teal').trim() : ''; }

function hexA(c, a) {
  const m = /^#([0-9a-f]{6})$/i.exec(c.trim());
  if (!m) return c;
  const n = parseInt(m[1], 16);
  return 'rgba(' + (n >> 16) + ',' + ((n >> 8) & 255) + ',' + (n & 255) + ',' + a + ')';
}

function niceStep(v) {
  const p = Math.pow(10, Math.floor(Math.log10(Math.max(v, 1e-6)))), n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
}
