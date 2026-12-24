/* Zegar i wizyty Mochi na wygaszaczu. */
import {$, esc} from '../core/dom.js';
import {fmt, mmss, pad, zl} from '../core/format.js';
import {S} from '../core/state.js';
import {analogSvg, analogUpdate} from '../modules/clocks.js';
import {factFor} from '../modules/facts.js';
import {mochiArt} from '../modules/mochi.js';
import {saverMode} from './screen.js';
import {slidesCfg} from './slides.js';

function saverCfg() { return slidesCfg(); }

export function svApplyClock() {
  const c = saverCfg(), sv = $('saver');
  const st = c.saver_clock_style || 'bold';
  sv.dataset.clk = st;
  sv.style.setProperty('--svclk-size', (Number(c.saver_clock_size) || 150) + 'px');
  sv.style.setProperty('--svclk-color', c.saver_clock_color || '#e8edf5');
  sv.classList.toggle('no-date', c.saver_date === false);
  sv.classList.toggle('no-wx', c.saver_weather === false);
  const el = $('sv-clock');
  if (st === 'analog') {
    if (!el.querySelector('.js-analog')) el.innerHTML = analogSvg(!!c.saver_clock_seconds, c.saver_clock_color || '#e8edf5');
    analogUpdate(el.querySelector('.js-analog'), new Date());
  } else {
    const d = new Date();
    el.innerHTML = pad(d.getHours()) + ':' + pad(d.getMinutes()) + (c.saver_clock_seconds ? '<span class="sec">' + pad(d.getSeconds()) + '</span>' : '');
  }
}

export const MOCHI_TOPICS = [['pogoda', 'Pogoda'], ['godzina', 'Godzina i pora dnia'], ['ciekawostka', 'Ciekawostka'], ['prad', 'Prąd i koszty'], ['minutniki', 'Minutniki']];

function mochiSays(topic) {
  const s = S.state || {}, w = s.weather, d = new Date(), h = d.getHours();
  if (topic === 'pogoda' && w) {
    const t0 = (w.days || [])[0] || {};
    let tip = '';
    if ((t0.rain || 0) >= 60) tip = ' Weź parasol! ☂️';
    else if (w.temp <= 0) tip = ' Czapka i rękawiczki! 🧤';
    else if (w.temp >= 27) tip = ' Pij dużo wody! 💧';
    else if (w.air && w.air.aqi > 60) tip = ' Powietrze kiepskie — nie wietrz długo.';
    return 'Na dworze ' + w.temp + '°, ' + w.desc.toLowerCase() + '.' + tip;
  }
  if (topic === 'godzina') {
    const part = h < 5 ? 'Późno już… dobranoc! 🌙' : h < 10 ? 'Dzień dobry! ☀️' : h < 13 ? 'Miłego przedpołudnia!' : h < 18 ? 'Miłego popołudnia!' : h < 22 ? 'Dobry wieczór!' : 'Pora powoli kończyć dzień. 🌙';
    const ss = ((w && w.days) || [])[0];
    let sun = '';
    if (ss && ss.sunset) {
      const [sh, sm] = ss.sunset.split(':').map(Number), left = sh * 60 + sm - (h * 60 + d.getMinutes());
      if (left > 0 && left < 180) sun = ' Do zachodu słońca ' + (left >= 60 ? Math.floor(left / 60) + ' h ' : '') + (left % 60) + ' min.';
    }
    return 'Jest ' + pad(h) + ':' + pad(d.getMinutes()) + '. ' + part + sun;
  }
  if (topic === 'prad' && s.energy) {
    const k = s.costs || {};
    return 'Teraz dom bierze ' + fmt(s.energy.power_w) + ' W.' + (k.today ? ' Dziś prąd kosztował ' + zl(k.today.zl) + '.' : '') +
      (k.forecast ? ' Prognoza na miesiąc: ok. ' + zl(k.forecast, 0) + '.' : '');
  }
  if (topic === 'minutniki' && (s.timers || []).length) {
    const t = s.timers[0];
    return 'Minutnik „' + t.label + '”: zostało ' + mmss(t.remaining - (Date.now() - S.stateAt) / 1000) + '.';
  }
  return 'Wiesz, że… ' + factFor(Math.floor(Date.now() / 60000));
}

function mochiTopicNext() {
  const c = saverCfg(), wanted = (Array.isArray(c.saver_mochi_topics) && c.saver_mochi_topics.length ? c.saver_mochi_topics : ['ciekawostka']);
  const s = S.state || {};
  const ok = wanted.filter((t) => (t !== 'pogoda' || s.weather) && (t !== 'prad' || s.energy) && (t !== 'minutniki' || (s.timers || []).length));
  const list = ok.length ? ok : ['ciekawostka'];
  S.mochiTopicIdx = ((S.mochiTopicIdx || 0) + 1) % list.length;
  return list[S.mochiTopicIdx];
}

export function mochiVisit(show) {
  let box = $('sv-visit');
  if (!box) { box = document.createElement('div'); box.id = 'sv-visit'; $('saver').appendChild(box); }
  if (!show) { box.className = ''; box.innerHTML = ''; S.mochiVisiting = false; return; }
  const secs = Math.max(8, Number(saverCfg().saver_seconds) || 12);
  box.style.setProperty('--hop', secs + 's');
  box.innerHTML = '<div class="hopper"><div class="bubble">' + esc(mochiSays(mochiTopicNext())) + '</div><div class="art">' + mochiArt() + '</div></div>';
  box.className = 'on';
  S.mochiVisiting = true;
}

/* Co "Czas jednego slajdu": true = ten krok to wizyta Mochi (slajd stoi). */
export function saverStep() {
  const every = Number(saverCfg().saver_mochi_every ?? 5);
  S.saverStepN = (S.saverStepN || 0) + 1;
  if (every > 0 && S.saverStepN % (every + 1) === 0 && saverMode() !== 'off') { mochiVisit(true); return true; }
  if (S.mochiVisiting) mochiVisit(false);
  return false;
}
