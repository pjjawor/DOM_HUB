/* Slajdy wygaszacza. */
import {api} from '../core/api.js';
import {$, esc} from '../core/dom.js';
import {ago, fmt, zl} from '../core/format.js';
import {S} from '../core/state.js';
import {mascotHtml} from '../modules/mochi.js';
import {saverMode} from './screen.js';
import {weatherScene} from './weather_scene.js';

export function slidesCfg() { return (S.state && S.state.screen && S.state.screen.slides) || {}; }

/* Kolejnosc slajdow: wiadomosci, co N slajdow pogoda, co M slajdow prad (ustawienia: Ekran i wygaszacz). */
export function slideKind(i) {
  const c = slidesCfg(), news = c.saver_news !== false && (S.news || []).length > 0;
  const we = Number(c.saver_weather_every ?? 4), ee = Number(c.saver_energy_every ?? 6);
  const wOk = we > 0 && S.state && S.state.weather, eOk = ee > 0 && S.state && S.state.energy;
  if (!news) {
    const ks = [wOk && 'weather', eOk && 'energy'].filter(Boolean);
    return ks.length ? ks[i % ks.length] : 'none';
  }
  const p = i + 1;
  if (wOk && p % (we + 1) === 0) return 'weather';
  if (eOk && p % (ee + 1) === 0) return 'energy';
  return 'news';
}

/* enter=true tylko przy prawdziwej zmianie slajdu: odswiezenie danych (wiadomosci, wykres) nie odtwarza
   animacji wejscia - wczesniej wygladalo to jak kolejny slajd, wiec slajdy zdawaly sie leciec szybciej. */
export function renderSaver(enter) {
  const w = S.state && S.state.weather;
  $('sv-wx').textContent = w ? w.icon + ' ' + w.temp + '° · ' + w.desc : '';
  $('sv-mochi').innerHTML = saverMode() === 'mochi' ? mascotHtml({config: {caption: false}}, {pw: 300, ph: 280}) : '';
  if (saverMode() !== 'news') { $('sv-news').innerHTML = ''; return; }
  const i = S.slideIdx || 0, kind = S.forceSlide || slideKind(i);
  let html = '';
  if (kind === 'weather') html = weatherSlide(w);
  else if (kind === 'energy') html = energySlide();
  else if (kind === 'news') {
    let n = 0;
    for (let j = 0; j < i; j++) if (slideKind(j) === 'news') n++;
    html = newsSlide(n);
  }
  $('sv-news').innerHTML = html ? '<div class="slide slide-' + kind + (enter ? ' enter' : '') + '">' + html + '</div>' : '';
  $('sv-news').dataset.kind = kind;
}

function newsSlide(n) {
  const items = (S.news || []).filter((x) => x.image).concat((S.news || []).filter((x) => !x.image));
  if (!items.length) return '';
  const cnt = Math.min(items.length, 8), i = n % cnt, hero = items[i];
  const rest = items.filter((x) => x !== hero).slice(0, 3);
  return '<div class="news-hero" data-news="' + esc(hero.link) + '">' + (hero.image ? '<img src="' + esc(hero.image) + '" alt="">' : '') +
    '<div class="cap"><div class="src">' + esc(hero.source) + ' · ' + esc(ago(hero.ts)) + '</div><h2>' + esc(hero.title) + '</h2>' +
    (hero.summary ? '<p>' + esc(hero.summary) + '</p>' : '') + '</div></div>' +
    '<div class="news-dots">' + items.slice(0, cnt).map((_, k) => '<i' + (k === i ? ' class="on"' : '') + '></i>').join('') + '</div>' +
    '<div class="news-list">' + rest.map((x) => '<div class="news-card" data-news="' + esc(x.link) + '">' + (x.image ? '<img src="' + esc(x.image) + '" alt="">' : '<img alt="">') +
      '<b>' + esc(x.title) + '</b><span>' + esc(x.source) + ' · ' + esc(ago(x.ts)) + '</span></div>').join('') + '</div>';
}

function weatherSlide(w) {
  if (!w) return '';
  const today = (w.days || [])[0] || {};
  const next = (w.days || []).slice(1, 4);
  return '<div class="wx-card' + (w.is_day === false ? ' night' : '') + '">' + weatherScene(w.code, w.is_day) +
    '<div class="wx-info"><div class="wx-t">' + w.temp + '°</div><div class="wx-d">' + esc(w.desc) + '</div>' +
    '<div class="wx-m">' + esc(w.city || '') + ' · odczuwalna ' + w.feels + '° · wiatr ' + w.wind + ' km/h</div>' +
    '<div class="wx-today">Dziś <b>' + (today.max ?? '–') + '°</b> / ' + (today.min ?? '–') + '°' +
    (today.rain !== undefined && today.rain !== null ? ' · opady ' + today.rain + '%' : '') + '</div>' +
    '<div class="wx-next">' + next.map((d) => '<div><span>' + esc(d.day) + '</span><i>' + d.icon + '</i><b>' + d.max + '°</b> ' + d.min + '°</div>').join('') + '</div></div></div>';
}

function energySlide() {
  const e = S.state && S.state.energy, s = S.summary;
  if (!e) return '';
  loadSpark();
  const top = s && s.devices ? s.devices.slice().sort((a, b) => b.today_kwh - a.today_kwh).slice(0, 4) : [];
  const max = Math.max(...top.map((d) => d.today_kwh), 0.001);
  const sp = S.spark && S.spark.pts && S.spark.pts.length > 2 ? sparkSvg(S.spark.pts) : '';
  return '<div class="en-card"><div class="en-head">⚡ Prąd w domu</div>' +
    '<div class="en-row"><div><b class="big">' + fmt(e.power_w) + '</b><span>W teraz</span></div>' +
    '<div><b>' + fmt(s && s.today_kwh, 2) + '</b><span>kWh dziś</span></div>' +
    '<div><b>' + fmt(s && s.month_kwh, 1) + '</b><span>kWh w tym miesiącu</span></div>' +
    '<div><b>' + fmt(s && s.baseline_w) + '</b><span>W stałego zużycia</span></div></div>' +
    (S.state.costs && S.state.costs.today ? '<div class="en-row en-zl"><div><b>' + zl(S.state.costs.today.zl) + '</b><span>dziś</span></div>' +
      '<div><b>' + zl(S.state.costs.month.zl) + '</b><span>w tym miesiącu</span></div>' +
      (S.state.costs.forecast ? '<div><b>≈ ' + zl(S.state.costs.forecast, 0) + '</b><span>prognoza na miesiąc</span></div>' : '') + '</div>' : '') +
    (sp ? '<div class="en-spark">' + sp + '<span>ostatnie 24 h</span></div>' : '') +
    (top.length ? '<div class="en-top">' + top.map((d) => '<div><span>' + esc(d.name) + '</span><i><u style="width:' + Math.max(2, d.today_kwh / max * 100) +
      '%"></u></i><b>' + fmt(d.today_kwh, 2) + ' kWh</b></div>').join('') + '</div>' : '') + '</div>';
}

async function loadSpark() {
  if (S.spark && (Date.now() - S.spark.at < 300000 || S.spark.loading)) return;
  S.spark = Object.assign(S.spark || {}, {loading: true, at: Date.now()});
  const now = Math.floor(Date.now() / 1000);
  const r = await api('/api/energy/total?kind=m&from=' + (now - 86400) + '&to=' + (now + 1));
  S.spark = {at: Date.now(), pts: r.ok ? r.rows.map((x) => [x[0], x[1] || 0]) : []};
  if (S.asleep && $('sv-news').dataset.kind === 'energy') renderSaver();
}

function sparkSvg(pts) {
  const W = 600, H = 110, t0 = pts[0][0], t1 = pts[pts.length - 1][0] || t0 + 1, mx = Math.max(...pts.map((p) => p[1]), 1);
  const xy = pts.map((p) => ((p[0] - t0) / (t1 - t0 || 1) * W).toFixed(1) + ',' + (H - p[1] / mx * (H - 8) - 2).toFixed(1));
  return '<svg viewBox="0 0 ' + W + ' ' + H + '" preserveAspectRatio="none"><polygon points="0,' + H + ' ' + xy.join(' ') + ' ' + W + ',' + H +
    '" fill="#34d3a622"/><polyline points="' + xy.join(' ') + '" fill="none" stroke="#34d3a6" stroke-width="2.5" vector-effect="non-scaling-stroke"/></svg>';
}
