/* Moduly pogody i powietrza. */
import {esc} from '../core/dom.js';
import {F} from '../core/fields.js';
import {fmt} from '../core/format.js';
import {S} from '../core/state.js';
import {airNow} from '../home/sources.js';

export const weatherModules = {
  weather: {
    n: 'Pogoda', e: '⛅', desc: 'Teraz i prognoza (Open-Meteo)', size: [4, 2], min: [2, 2],
    fields: [F.num('days', 'Dni prognozy', 0, 4)], def: {days: 4},
    render: (m, c) => {
      const w = S.state && S.state.weather;
      if (!w) return '<div class="empty">Brak danych pogody<br><small>(potrzebny internet)</small></div>';
      const days = c.ph > 150 ? (w.days || []).slice(1, 1 + Number(m.config.days ?? 4)) : [];
      return '<div class="wx-now"><div class="i">' + w.icon + '</div><div class="t">' + w.temp + '°</div>' +
        (c.pw > 260 ? '<div class="m">odczuwalna ' + w.feels + '°<br>wiatr ' + w.wind + ' km/h<br>wilgotność ' + w.humidity + '%</div>' : '') +
        '</div><p class="wx-desc">' + esc(w.city) + ' · ' + esc(w.desc) + '</p>' +
        (days.length ? '<div class="wx-days">' + days.map((d) => '<div>' + esc(d.day) + '<span class="ii">' + d.icon +
          '</span><b>' + d.max + '°</b> ' + d.min + '°</div>').join('') + '</div>' : '');
    },
  },
  hourly: {
    n: 'Prognoza godzinowa', e: '🕒', desc: 'Temperatura i szansa opadów na najbliższe godziny', size: [6, 2], min: [3, 2],
    fields: [F.num('hours', 'Ile godzin', 3, 12)], def: {hours: 8},
    render: (m, c) => {
      const hs = ((S.state && S.state.weather && S.state.weather.hours) || []).slice(0, Math.min(Number(m.config.hours) || 8, Math.max(3, Math.floor(c.pw / 62))));
      if (!hs.length) return '<div class="empty">Brak prognozy<br><small>(potrzebny internet)</small></div>';
      return '<div class="hourly">' + hs.map((h, i) => '<div' + (i === 0 ? ' class="now"' : '') + '><span>' + (i === 0 ? 'teraz' : h.h + ':00') + '</span><i>' + h.icon +
        '</i><b>' + h.temp + '°</b><small>' + (h.rain ? '💧' + h.rain + '%' : '') + '</small></div>').join('') + '</div>';
    },
  },
  air: {
    n: 'Jakość powietrza', e: '🌫️', desc: 'Smog: indeks AQI i pyły PM2.5/PM10 (Open-Meteo)', size: [3, 2], min: [2, 2],
    fields: [], def: {},
    render: (m, c) => {
      const a = airNow();
      if (a.aqi === undefined) return '<h3>Powietrze</h3><div class="empty">Brak danych<br><small>(potrzebny internet)</small></div>';
      const tip = a.aqi <= 40 ? 'Można spokojnie wietrzyć.' : a.aqi <= 60 ? 'Wietrz krótko.' : 'Lepiej nie wietrzyć, ogranicz spacery.';
      return '<h3>Powietrze<span class="r">' + esc((S.state.weather || {}).city || '') + '</span></h3><div class="air"><div class="aqi" style="--c:' + esc(a.color) + '">' +
        a.aqi + '</div><div><b style="color:' + esc(a.color) + '">' + esc(a.label) + '</b><span>PM2.5 ' + fmt(a.pm25, 0) + ' · PM10 ' + fmt(a.pm10, 0) + ' µg/m³</span>' +
        (c.ph > 150 ? '<span>' + esc(tip) + '</span>' : '') + '</div></div>';
    },
  },
  sun: {
    n: 'Słońce', e: '🌅', desc: 'Wschód i zachód słońca, długość dnia', size: [3, 2], min: [2, 2],
    fields: [], def: {},
    render: () => {
      const d0 = ((S.state && S.state.weather && S.state.weather.days) || [])[0] || {};
      if (!d0.sunrise) return '<h3>Słońce</h3><div class="empty">Brak danych<br><small>(potrzebny internet)</small></div>';
      const toM = (s) => { const [h, mi] = s.split(':').map(Number); return h * 60 + mi; };
      const r = toM(d0.sunrise), s = toM(d0.sunset), now = new Date(), nm = now.getHours() * 60 + now.getMinutes();
      const len = s - r, pct = Math.max(0, Math.min(1, (nm - r) / len));
      const x = 10 + pct * 180, y = 70 - Math.sin(pct * Math.PI) * 55;
      const up = nm >= r && nm <= s;
      return '<h3>Słońce<span class="r">dzień ' + Math.floor(len / 60) + ' h ' + (len % 60) + ' min</span></h3>' +
        '<svg class="sun-arc" viewBox="0 0 200 80"><path d="M10 70 Q100 -40 190 70" fill="none" stroke="currentColor" stroke-dasharray="4 5" opacity=".4"/>' +
        '<line x1="0" y1="70" x2="200" y2="70" stroke="currentColor" opacity=".25"/>' +
        (up ? '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="9" fill="#ffd25e"/>' : '') + '</svg>' +
        '<div class="sun-times"><span>🌅 <b>' + esc(d0.sunrise) + '</b></span>' + (up ? '' : '<span class="sun-st">' + (nm > s ? '🌙 po zachodzie' : '🌙 przed wschodem') + '</span>') +
        '<span><b>' + esc(d0.sunset) + '</b> 🌇</span></div>';
    },
  },
};
