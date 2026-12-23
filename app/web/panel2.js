/* DomHub - dodatki panelu (laduje sie po panel.js i korzysta z jego funkcji):
   koszty w zl z arkusza, nowe moduly (zegary, kalendarz, odliczanie, powietrze, prognoza godzinowa, slonce,
   ciekawostka), przelacznik swiatel, wybor modulow z kategoriami, zrodla wiadomosci, zegar i Mochi na wygaszaczu,
   widok prosty na telefon. */

/* --- zrodla wartosci: zlotowki (liczy arkusz) i powietrze ------------------------------------ */
const costOf = (k) => S.state && S.state.costs ? S.state.costs[k] : null;
const airNow = () => (S.state && S.state.weather && S.state.weather.air) || {};
Object.assign(BASE_SOURCES, {
  cost_today: {l: 'Koszt prądu dziś', u: 'zł', d: 2, g: () => (costOf('today') || {}).zl},
  cost_month: {l: 'Koszt w tym miesiącu', u: 'zł', d: 2, g: () => (costOf('month') || {}).zl},
  cost_prev: {l: 'Koszt w poprzednim miesiącu', u: 'zł', d: 2, g: () => (costOf('prev') || {}).zl},
  cost_forecast: {l: 'Prognoza na ten miesiąc', u: 'zł', d: 0, g: () => costOf('forecast')},
  aqi: {l: 'Jakość powietrza (AQI)', u: '', d: 0, g: () => airNow().aqi},
  pm25: {l: 'Pył PM2.5', u: 'µg/m³', d: 0, g: () => airNow().pm25},
});
const zl = (v, d = 2) => v === null || v === undefined ? '–' : fmt(v, Math.abs(v) >= 100 ? 0 : d) + ' zł';

/* --- ciekawostki (Mochi na wygaszaczu i modul "Ciekawostka") ---------------------------------- */
const FACTS = [
  'Ośmiornica ma trzy serca i niebieską krew.',
  'Banan to botanicznie jagoda, a truskawka — nie.',
  'Doba na Wenus trwa dłużej niż cały jej rok.',
  'Światło ze Słońca leci do Ziemi około 8 minut i 20 sekund.',
  'Koziołki na poznańskim ratuszu trykają się codziennie w południe.',
  'Płetwal błękitny to największe zwierzę, jakie kiedykolwiek żyło na Ziemi.',
  'Serce kolibra potrafi bić ponad tysiąc razy na minutę.',
  'Policz sekundy od błysku do grzmotu i podziel przez 3 — wyjdzie odległość burzy w kilometrach.',
  'Krople deszczu nie mają kształtu łezki — małe są prawie kuliste.',
  'Wydry morskie trzymają się za łapy we śnie, żeby nie odpłynąć od siebie.',
  'Na Marsie zachody słońca są niebieskawe.',
  'Pojedyncze kryształki lodu są przezroczyste, a śnieg wygląda na biały.',
  'Księżyc oddala się od Ziemi o około 3,8 cm rocznie.',
  'Najjaśniejszą gwiazdą nocnego nieba jest Syriusz, a nie Gwiazda Polarna.',
  'Żyrafa ma w szyi tyle samo kręgów co człowiek — siedem.',
  'Koty śpią zwykle od 12 do 16 godzin na dobę.',
  'W Polsce są tysiące jezior, najwięcej na Mazurach.',
  'Najwyższy szczyt Polski to Rysy — 2499 m n.p.m.',
  'Wisła ma ponad tysiąc kilometrów długości.',
  'Maria Skłodowska-Curie dostała Nagrodę Nobla z fizyki i z chemii.',
  'Mikołaj Kopernik urodził się w Toruniu.',
  'Zamarzająca woda zwiększa objętość o około 9%.',
  'Dorosły człowiek ma 206 kości.',
  'Jowisz jest cięższy niż wszystkie pozostałe planety Układu Słonecznego razem wzięte.',
  'W wodzie dźwięk biegnie ponad cztery razy szybciej niż w powietrzu.',
  'Rogal świętomarciński ma unijne chronione oznaczenie geograficzne.',
  'Na Ziemi rośnie więcej drzew, niż jest gwiazd w Drodze Mlecznej.',
  'Zebra ma pod paskami ciemną skórę.',
  'Flamingi są różowe dzięki barwnikom z pożywienia.',
  'Najniższą temperaturę na Ziemi, około −89 °C, zmierzono na Antarktydzie.',
  'Bursztyn to skamieniała żywica drzew sprzed milionów lat.',
  'Błyskawica jest kilka razy gorętsza niż powierzchnia Słońca.',
  'Jajo pingwina cesarskiego wysiaduje samiec, trzymając je na stopach.',
  'Delfiny śpią „pół mózgu naraz” — druga połowa czuwa.',
  'Sowa nie porusza gałkami ocznymi, za to obraca głowę nawet o 270°.',
  'Lata podzielne przez 100 nie są przestępne, chyba że dzielą się też przez 400.',
  'Pomidor to botanicznie owoc.',
  'Ślimak ma na czułkach oczy.',
  'Mrówki potrafią unieść wielokrotność własnej masy.',
  'Pszczoły tańcem pokazują innym pszczołom, gdzie są kwiaty.',
];
function factFor(n) { return FACTS[((n % FACTS.length) + FACTS.length) % FACTS.length]; }

/* --- swieta w Polsce (dni wolne) do kalendarza ---------------------------------------------- */
function easter(y) {          // algorytm Gaussa (anonimowy gregorianski)
  const a = y % 19, b = Math.floor(y / 100), c = y % 100, d = Math.floor(b / 4), e = b % 4, f = Math.floor((b + 8) / 25);
  const g = Math.floor((b - f + 1) / 3), h = (19 * a + b - d - g + 15) % 30, i = Math.floor(c / 4), k = c % 4;
  const l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451);
  const month = Math.floor((h + l - 7 * m + 114) / 31), day = ((h + l - 7 * m + 114) % 31) + 1;
  return new Date(y, month - 1, day);
}
function holidaysPL(y) {
  const out = {}, add = (d, n) => { out[d.getMonth() + 1 + '-' + d.getDate()] = n; };
  [[1, 1, 'Nowy Rok'], [1, 6, 'Trzech Króli'], [5, 1, 'Święto Pracy'], [5, 3, 'Święto Konstytucji 3 Maja'],
    [8, 15, 'Wniebowzięcie NMP'], [11, 1, 'Wszystkich Świętych'], [11, 11, 'Święto Niepodległości'],
    [12, 25, 'Boże Narodzenie'], [12, 26, 'Drugi dzień świąt']].forEach(([mo, d, n]) => add(new Date(y, mo - 1, d), n));
  if (y >= 2025) add(new Date(y, 11, 24), 'Wigilia');
  const e = easter(y), shift = (n) => new Date(e.getFullYear(), e.getMonth(), e.getDate() + n);
  add(e, 'Wielkanoc'); add(shift(1), 'Poniedziałek Wielkanocny'); add(shift(49), 'Zielone Świątki'); add(shift(60), 'Boże Ciało');
  return out;
}

/* --- zegary ------------------------------------------------------------------------------------ */
const CLOCK_STYLES = [['digital', 'Jak motyw panelu'], ['bold', 'Pogrubiony (najczytelniejszy)'], ['thin', 'Cienki'],
  ['pixel', 'Pikselowy'], ['lcd', 'Wyświetlacz LCD'], ['round', 'Zaokrąglony'], ['analog', 'Wskazówkowy']];
const CLOCK_COLORS = [['', 'Z motywu'], ['#ffffff', 'Biały'], ['#e8edf5', 'Jasnoszary'], ['#ffb547', 'Bursztyn'], ['#ffd25e', 'Żółty'],
  ['#34d3a6', 'Mięta'], ['#6aa8ff', 'Niebieski'], ['#ff8fb3', 'Róż'], ['#ff5a3c', 'Czerwony (noc)']];
function analogSvg(sec, color) {
  const ticks = Array.from({length: 60}, (_, i) => {
    const big = i % 5 === 0;
    return '<line x1="100" y1="' + (big ? 10 : 12) + '" x2="100" y2="' + (big ? 24 : 17) + '" stroke-width="' + (big ? 5 : 2) +
      '" stroke-linecap="round" transform="rotate(' + i * 6 + ' 100 100)" opacity="' + (big ? 0.95 : 0.4) + '"/>';
  }).join('');
  return '<svg class="analog js-analog" data-sec="' + (sec ? 1 : 0) + '" viewBox="0 0 200 200" style="color:' + esc(color || 'currentColor') + '">' +
    '<circle cx="100" cy="100" r="96" fill="none" stroke="currentColor" stroke-width="3" opacity=".25"/>' +
    '<g stroke="currentColor">' + ticks + '</g>' +
    '<line class="hh" x1="100" y1="108" x2="100" y2="52" stroke="currentColor" stroke-width="9" stroke-linecap="round"/>' +
    '<line class="mm" x1="100" y1="112" x2="100" y2="28" stroke="currentColor" stroke-width="6" stroke-linecap="round"/>' +
    (sec ? '<line class="ss" x1="100" y1="118" x2="100" y2="22" stroke="var(--accent, #ffb547)" stroke-width="2.5" stroke-linecap="round"/>' : '') +
    '<circle cx="100" cy="100" r="6" fill="var(--accent, #ffb547)"/></svg>';
}
function analogHtml(sec, color) {          // od razu z ustawionymi wskazowkami (bez mrugniecia na 12:00)
  const box = document.createElement('div');
  box.innerHTML = analogSvg(sec, color);
  analogUpdate(box.firstElementChild, new Date());
  return box.innerHTML;
}
function analogUpdate(el, d) {
  const s = d.getSeconds(), m = d.getMinutes() + s / 60, h = (d.getHours() % 12) + m / 60;
  const set = (cls, deg) => { const l = el.querySelector('.' + cls); if (l) l.setAttribute('transform', 'rotate(' + deg.toFixed(2) + ' 100 100)'); };
  set('hh', h * 30); set('mm', m * 6); set('ss', s * 6);
}
const WORLD_ZONES = [['Europe/London', 'Londyn'], ['Europe/Lisbon', 'Lizbona'], ['Europe/Kyiv', 'Kijów'], ['Europe/Istanbul', 'Stambuł'],
  ['Asia/Dubai', 'Dubaj'], ['Asia/Kolkata', 'Delhi'], ['Asia/Bangkok', 'Bangkok'], ['Asia/Shanghai', 'Pekin'], ['Asia/Tokyo', 'Tokio'],
  ['Australia/Sydney', 'Sydney'], ['Pacific/Auckland', 'Auckland'], ['America/Sao_Paulo', 'São Paulo'], ['America/New_York', 'Nowy Jork'],
  ['America/Chicago', 'Chicago'], ['America/Denver', 'Denver'], ['America/Los_Angeles', 'Los Angeles'], ['Pacific/Honolulu', 'Honolulu']];
function zoneTime(tz, d) {
  try { return new Intl.DateTimeFormat('pl-PL', {timeZone: tz, hour: '2-digit', minute: '2-digit', hour12: false}).format(d); } catch (e) { return '–'; }
}
function zoneOffsetH(tz, d) {
  try {
    const p = (z) => new Date(d.toLocaleString('en-US', {timeZone: z}));
    return Math.round((p(tz) - p(Intl.DateTimeFormat().resolvedOptions().timeZone)) / 360000) / 10;
  } catch (e) { return 0; }
}
function zoneDay(tz, d) {
  try { return new Intl.DateTimeFormat('pl-PL', {timeZone: tz, weekday: 'short'}).format(d); } catch (e) { return ''; }
}

/* --- odliczanie ----------------------------------------------------------------------------- */
function countdownParts(dateStr, timeStr) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(dateStr || '').trim());
  if (!m) return null;
  const [hh, mi] = /^\d{1,2}:\d{2}$/.test(timeStr || '') ? timeStr.split(':').map(Number) : [0, 0];
  const target = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), hh, mi);
  return {target, ms: target - new Date()};
}
function countdownText(p) {
  if (!p) return {big: '?', small: 'Wpisz datę w ustawieniach (RRRR-MM-DD)'};
  if (p.ms <= 0) {
    const daysAgo = Math.floor(-p.ms / 86400000);
    return daysAgo === 0 ? {big: 'Dziś!', small: '🎉'} : {big: daysAgo, small: daysAgo === 1 ? 'dzień temu' : 'dni temu'};
  }
  const days = Math.floor(p.ms / 86400000), hours = Math.floor(p.ms / 3600000) % 24, mins = Math.floor(p.ms / 60000) % 60;
  if (days >= 2) return {big: days, small: 'dni · ' + hours + ' h'};
  if (days === 1) return {big: '1', small: 'dzień · ' + hours + ' h ' + mins + ' min'};
  return {big: hours + ':' + pad(mins), small: 'godzin do końca'};
}

/* --- moduly --------------------------------------------------------------------------------- */
const oldClock = MODULES.clock;
Object.assign(MODULES, {
  clock: Object.assign({}, oldClock, {
    desc: 'Godzina i data: kilka stylów, także wskazówkowy',
    fields: [F.sel('style', 'Styl', CLOCK_STYLES), F.check('seconds', 'Sekundy'), F.check('date', 'Data'), F.sel('color', 'Kolor cyfr', CLOCK_COLORS)],
    def: {style: 'digital', seconds: true, date: true, color: ''},
    render: (m, c) => {
      const st = m.config.style || 'digital', sec = m.config.seconds !== false, date = m.config.date !== false;
      if (st === 'analog') {
        const size = Math.max(60, Math.min(c.ph - (date ? 34 : 6), c.pw - 8));
        return '<div class="clock clk-analog"><div style="width:' + size + 'px;height:' + size + 'px">' + analogHtml(sec, m.config.color) + '</div>' +
          (date ? '<div class="d js-date">' + dateText() + '</div>' : '') + '</div>';
      }
      const k = st === 'bold' || st === 'round' ? 3.0 : st === 'lcd' ? 2.6 : 3.4;
      const fs = Math.max(34, Math.min(c.ph * (date ? 0.62 : 0.85), c.pw / k));
      return '<div class="clock clk-' + st + '" style="--fs:' + Math.round(fs) + 'px' + (m.config.color ? ';color:' + esc(m.config.color) : '') + '">' +
        '<div class="t js-clock" data-sec="' + (sec ? 1 : 0) + '">' + clockHtml(sec) + '</div>' +
        (date ? '<div class="d js-date">' + dateText() + '</div>' : '') + '</div>';
    },
  }),
  worldclock: {
    n: 'Zegary świata', e: '🌍', desc: 'Godzina w innych miastach', size: [4, 3], min: [2, 2],
    fields: [F.text('title', 'Tytuł'), F.multi('zones', 'Miasta', WORLD_ZONES)],
    def: {title: 'Zegary świata', zones: ['Europe/London', 'America/New_York', 'Asia/Tokyo']},
    render: (m, c) => {
      const zones = (m.config.zones || []).filter((z) => WORLD_ZONES.some(([k]) => k === z));
      const d = new Date();
      const head = m.config.title ? '<h3>' + esc(m.config.title) + '</h3>' : '';
      if (!zones.length) return head + '<div class="empty">Wybierz miasta w ustawieniach modułu</div>';
      const rows = Math.max(1, Math.floor((c.ph - (m.config.title ? 30 : 0)) / 54));
      return head + '<div class="wclock">' + zones.slice(0, rows).map((z) => {
        const off = zoneOffsetH(z, d), name = WORLD_ZONES.find(([k]) => k === z)[1];
        return '<div><span class="nm">' + esc(name) + '<small>' + (off === 0 ? 'jak u nas' : (off > 0 ? '+' : '') + String(off).replace('.', ',') + ' h') +
          ' · ' + esc(zoneDay(z, d)) + '</small></span><b class="js-wc" data-tz="' + esc(z) + '">' + zoneTime(z, d) + '</b></div>';
      }).join('') + '</div>';
    },
  },
  calendar: {
    n: 'Kalendarz', e: '📅', desc: 'Miesiąc z dzisiejszym dniem i świętami', size: [4, 4], min: [3, 3],
    fields: [F.check('holidays', 'Święta (dni wolne)'), F.check('week', 'Numer tygodnia')], def: {holidays: true, week: true},
    render: (m) => {
      const d = new Date(), y = d.getFullYear(), mo = d.getMonth(), hol = m.config.holidays !== false ? holidaysPL(y) : {};
      const first = new Date(y, mo, 1), startDow = (first.getDay() + 6) % 7, days = new Date(y, mo + 1, 0).getDate();
      const title = d.toLocaleDateString('pl-PL', {month: 'long', year: 'numeric'});
      const onejan = new Date(y, 0, 4), wk = 1 + Math.round(((d - onejan) / 86400000 - 3 + ((onejan.getDay() + 6) % 7)) / 7);
      let cells = '';
      for (let i = 0; i < startDow; i++) cells += '<i></i>';
      for (let dd = 1; dd <= days; dd++) {
        const dow = (startDow + dd - 1) % 7, h = hol[(mo + 1) + '-' + dd];
        cells += '<i class="' + (dd === d.getDate() ? 'today ' : '') + (dow >= 5 || h ? 'free' : '') + '"' + (h ? ' title="' + esc(h) + '"' : '') + '>' + dd + '</i>';
      }
      const next = Object.entries(hol).map(([k, n]) => { const [mm, dd] = k.split('-').map(Number); return [new Date(y, mm - 1, dd), n]; })
        .filter(([dt]) => dt >= new Date(y, mo, d.getDate())).sort((a, b) => a[0] - b[0])[0];
      return '<h3 class="cap">' + esc(title) + (m.config.week !== false ? '<span class="r">tydzień ' + wk + '</span>' : '') + '</h3>' +
        '<div class="cal"><b>Pn</b><b>Wt</b><b>Śr</b><b>Cz</b><b>Pt</b><b class="free">So</b><b class="free">Nd</b>' + cells + '</div>' +
        (next && m.config.holidays !== false ? '<div class="cal-next">' + (next[0].toDateString() === d.toDateString() ? 'Dziś: ' : 'Najbliższe święto: ') +
          '<b>' + esc(next[1]) + '</b> · ' + next[0].toLocaleDateString('pl-PL', {day: 'numeric', month: 'long'}) + '</div>' : '');
    },
  },
  countdown: {
    n: 'Odliczanie', e: '⏳', desc: 'Ile dni zostało do ważnej daty', size: [3, 2], min: [2, 1],
    fields: [F.text('title', 'Do czego'), F.text('date', 'Data', 'RRRR-MM-DD, np. 2026-12-24'), F.text('time', 'Godzina (opcjonalnie)', 'GG:MM')],
    def: {title: 'Do świąt', date: new Date().getFullYear() + '-12-24', time: ''},
    render: (m, c) => {
      const t = countdownText(countdownParts(m.config.date, m.config.time));
      return '<div class="cdown js-cdown" data-date="' + esc(m.config.date || '') + '" data-time="' + esc(m.config.time || '') + '">' +
        '<div class="l">' + esc(m.config.title || 'Odliczanie') + '</div><div class="n" style="--fs:' + Math.round(Math.max(28, Math.min(c.ph * 0.5, c.pw / 3.5))) +
        'px">' + esc(String(t.big)) + '</div><div class="s">' + esc(t.small) + '</div></div>';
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
  fact: {
    n: 'Ciekawostka', e: '💡', desc: 'Co godzinę nowa ciekawostka; dotknij, żeby zmienić', size: [4, 2], min: [2, 1],
    fields: [F.text('title', 'Tytuł')], def: {title: 'Ciekawostka od Mochi'},
    render: (m) => {
      const n = (S.factN && S.factN[m.id]) ?? Math.floor(Date.now() / 3600000);
      return (m.config.title ? '<h3>' + esc(m.config.title) + '</h3>' : '') + '<div class="fact" data-a="fact-next" data-mid="' + m.id + '">' + esc(factFor(n)) + '</div>';
    },
  },
  cost: {
    n: 'Koszt prądu', e: '💰', desc: 'Złotówki z arkusza Google: dziś, miesiąc, prognoza, najdroższe', size: [4, 4], min: [2, 2],
    fields: [F.text('title', 'Tytuł'), F.check('forecast', 'Prognoza na cały miesiąc'), F.check('prev', 'Poprzedni miesiąc'),
      F.check('devices', 'Najdroższe urządzenia w tym miesiącu'),
      F.head('Kwoty liczy arkusz według Twojego cennika (z datami). Panel pyta arkusz co 30 minut.')],
    def: {title: 'Koszt prądu', forecast: true, prev: true, devices: true},
    render: (m, c) => {
      const k = (S.state && S.state.costs) || {};
      const head = '<h3>' + esc(m.config.title || 'Koszt prądu') + '<span class="r">' + (k.at ? 'arkusz · ' + new Date(k.at * 1000).toLocaleTimeString('pl-PL', {hour: '2-digit', minute: '2-digit'}) : '') +
        ' <button class="mini" data-a="cost-refresh" aria-label="Odśwież">↻</button></span></h3>';
      if (!k.set) return head + '<div class="empty">Arkusz Google nie jest połączony<br><small>hubctl sheet-setup</small></div>';
      if (!k.today) return head + '<div class="empty">' + (k.error ? 'Błąd arkusza: ' + esc(k.error) : 'Pytam arkusz…') + '</div>';
      let h = head + '<div class="cost-big"><span class="n">' + zl(k.today.zl) + '</span><span class="u">dziś · ' + fmt(k.today.kwh, 2) + ' kWh</span></div>';
      if (c.ph > 130) {
        h += '<div class="en-grid"><div><b>' + zl(k.month.zl) + '</b><span>ten miesiąc</span></div>' +
          (m.config.forecast !== false ? '<div><b>' + (k.forecast ? '≈ ' + zl(k.forecast, 0) : '–') + '</b><span>prognoza na miesiąc</span></div>' : '') +
          (m.config.prev !== false && c.ph > 190 ? '<div><b>' + zl(k.prev.zl) + '</b><span>poprzedni miesiąc</span></div>' : '') + '</div>';
      }
      const devs = k.devices || [];
      if (m.config.devices !== false && devs.length && c.ph > 260) {
        const rows = Math.max(1, Math.floor((c.ph - 250) / 30)), max = Math.max(...devs.map((d) => d.zl), 0.01);
        h += '<div class="bars cost-bars">' + devs.slice(0, rows).map((d) => '<div class="row"><span class="nm">' + esc(d.name) + '</span><span class="tr"><i style="width:' +
          Math.max(2, d.zl / max * 100) + '%"></i></span><span class="vv">' + zl(d.zl) + '</span></div>').join('') + '</div>';
      }
      if (k.error) h += '<div class="en-note bad-t">Ostatnie pytanie nieudane: ' + esc(k.error) + '</div>';
      else if (k.no_rate) h += '<div class="en-note warn-t">' + k.no_rate + ' godz. bez stawki w cenniku — uzupełnij arkusz „Cennik”.</div>';
      return h;
    },
  },
});
/* modul "Bez czujnika": przyciski Start/Stop urzadzen recznych (pralka...) i szacowana moc teraz */
MODULES.estimates = {
  n: 'Bez czujnika', e: '🧺', desc: 'Pralka, zmywarka i inne bez gniazdka z pomiarem: Start/Stop i szacowane zużycie', size: [4, 3], min: [3, 2],
  fields: [F.text('title', 'Tytuł'), F.head('Urządzenia i wartości ustawisz w ⚙ → Szacowanie zużycia.')],
  def: {title: 'Bez czujnika'},
  render: (m) => {
    const list = (S.state && S.state.estimates) || [];
    let h = '<h3>' + esc(m.config.title || 'Bez czujnika') + '<span class="r"><button class="h-add" data-a="est-open">⚙ Ustaw</button></span></h3>';
    if (!list.length) return h + '<div class="empty">Brak urządzeń bez czujnika.<br><button class="btn primary" data-a="est-open">➕ Dodaj (np. pralkę)</button></div>';
    return h + '<div class="est-list">' + list.map(estRowHtml).join('') + '</div>';
  },
};
function estRowHtml(x) {
  const run = x.type === 'use' && x.until;
  const st = x.type === 'use' ? (run ? 'pracuje do ' + new Date(x.until * 1000).toLocaleTimeString('pl-PL', {hour: '2-digit', minute: '2-digit'}) + ' · ≈ ' + fmt(x.power_w) + ' W' : 'wyłączone')
    : '≈ ' + fmt(x.power_w, x.power_w < 10 ? 1 : 0) + ' W średnio';
  return '<div class="est-item' + (run ? ' on' : '') + '"><span class="mb-name">' + esc(x.name) + '<small>' + esc(st) + '</small></span>' +
    (x.type === 'use' ? '<button class="btn small' + (run ? ' danger' : ' primary') + '" data-a="est-run" data-id="' + esc(x.id) + '" data-op="' + (run ? 'stop' : 'start') + '">' +
      (run ? '■ Stop' : '▶ Start') + '</button>' : '') + '</div>';
}
async function estRun(id, op) {
  const r = await api('/api/estimates/run', {id, op});
  if (!r.ok) return toast(r.error || 'Nie udało się', 'err');
  const it = (r.manual || []).find((x) => x.id === id);
  toast(op === 'start' ? '▶ ' + (it ? it.name : '') + ': liczę zużycie do ' + new Date(r.item.until * 1000).toLocaleTimeString('pl-PL', {hour: '2-digit', minute: '2-digit'}) : '■ Zatrzymano');
}

/* --- okno "Szacowanie zuzycia" (⚙): zarowki i gniazdka bez pomiaru + urzadzenia reczne ------------ */
let EST = null;
function estSummary(m) {
  return m.type === 'use' ? fmt(m.kwh, m.kwh < 1 ? 2 : 1) + ' kWh na użycie · ' + fmt(m.minutes) + ' min'
    : fmt(m.w, m.w < 10 ? 1 : 0) + ' W · ' + fmt(m.hours, m.hours % 1 ? 1 : 0) + ' h dziennie' + (m.hours < 24 ? ' ≈ ' + fmt(m.w * m.hours / 24, 1) + ' W średnio' : '');
}
async function openEstimates(msg) {
  const r = await api('/api/estimates');
  if (!r.ok) return toast('Nie można wczytać szacunków: ' + (r.error || ''), 'err');
  EST = r;
  let h = (msg || '') + '<div id="est-msg"></div>';
  h += '<p class="lead">Urządzenia bez czujnika też trafią do statystyk i arkusza — jako <b>szacunek</b> (w arkuszu z dopiskiem „(szacunek)”). ' +
    'Wyłączenie albo usunięcie zatrzymuje szacowanie <b>od teraz</b>; historia zostaje.</p>';
  if (!r.energy) h += '<div class="info-box">Kolektor prądu jest wyłączony — szacunki zaczną się liczyć po jego włączeniu.</div>';
  h += '<h4>💡 Żarówki i gniazdka bez pomiaru</h4>';
  if (!r.devices.length) h += '<p class="muted">Wszystkie urządzenia mają własny pomiar.</p>';
  h += r.devices.map((d) => '<div class="est-row"><label class="est-sw"><input type="checkbox" data-est-on="' + esc(d.id) + '"' + (d.on ? ' checked' : '') + '>' +
    '<span><b>' + esc(d.name) + '</b><small>' + (d.kind === 'bulb' ? 'moc przy 100% jasności' + (d.hint ? ' (z nazwy produktu: ' + fmt(d.hint) + ' W)' : '')
      : 'moc, gdy włączone') + (d.on && d.power_w !== null ? ' · teraz ≈ ' + fmt(d.power_w, 1) + ' W' : '') + '</small></span></label>' +
    '<span class="est-w"><input type="text" inputmode="decimal" data-osk data-est-w="' + esc(d.id) + '" value="' + (d.w ? fmt(d.w, d.w % 1 ? 1 : 0) : '') +
    '" placeholder="' + (d.hint ? fmt(d.hint) : 'W') + '" aria-label="Moc w watach"> W</span></div>').join('');
  h += '<h4>🧺 Urządzenia bez gniazdka z pomiarem</h4>';
  if (!r.manual.length) h += '<p class="muted">Np. pralka, zmywarka, router, telewizor. Dodaj je przyciskiem niżej — są podpowiedzi typowych wartości.</p>';
  h += r.manual.map((m) => '<div class="est-row"><label class="est-sw"><input type="checkbox" data-est-act="' + esc(m.id) + '"' + (m.active !== false ? ' checked' : '') + '>' +
    '<span><b>' + esc(m.name) + '</b><small>' + esc(estSummary(m)) + (m.until ? ' · pracuje' : '') + '</small></span></label><span class="est-btns">' +
    (m.type === 'use' && m.active !== false ? '<button class="btn small" data-est-run="' + esc(m.id) + '" data-op="' + (m.until ? 'stop' : 'start') + '">' + (m.until ? '■ Stop' : '▶ Start') + '</button>' : '') +
    '<button class="btn small" data-est-edit="' + esc(m.id) + '">✎</button></span></div>').join('');
  h += oskHtml();
  showModal('Szacowanie zużycia', h, '<span style="flex:1"></span><button class="btn" data-close>Zamknij</button><button class="btn primary" id="est-add">➕ Dodaj urządzenie</button>');
  const body = $('modal-body');
  oskBind(body, true);
  const err = (res) => { $('est-msg').innerHTML = '<div class="err-box">' + esc(res.error || 'Nie udało się zapisać') + '</div>'; };
  body.querySelectorAll('[data-est-on]').forEach((el) => { el.onchange = async () => {
    const res = await api('/api/estimates/device', {id: el.dataset.estOn, on: el.checked}, 'PUT');
    if (!res.ok) return err(res);
    openEstimates();
  }; });
  body.querySelectorAll('[data-est-w]').forEach((el) => { el.onchange = async () => {
    const res = await api('/api/estimates/device', {id: el.dataset.estW, w: el.value.trim()}, 'PUT');
    if (!res.ok) return err(res);
    openEstimates('<div class="ok-box">Zapisano. Nowa moc liczy się od teraz.</div>');
  }; });
  body.querySelectorAll('[data-est-act]').forEach((el) => { el.onchange = async () => {
    const m = EST.manual.find((x) => x.id === el.dataset.estAct);
    const res = await api('/api/estimates/manual', Object.assign({}, m, {active: el.checked}));
    if (!res.ok) return err(res);
    openEstimates();
  }; });
  body.querySelectorAll('[data-est-run]').forEach((el) => { el.onclick = async () => { await estRun(el.dataset.estRun, el.dataset.op); openEstimates(); }; });
  body.querySelectorAll('[data-est-edit]').forEach((el) => { el.onclick = () => openEstEdit(EST.manual.find((x) => x.id === el.dataset.estEdit)); });
  $('est-add').onclick = () => openEstEdit(null);
}
function openEstEdit(m) {
  const cur = Object.assign({type: 'use', name: '', kwh: '', minutes: 60, w: '', hours: 24, active: true}, m || {});
  const num = (v) => (v === '' || v === undefined || v === null ? '' : String(v).replace('.', ','));
  let h = '<div id="est-msg"></div>';
  h += '<div class="form"><label for="es_name">Nazwa</label><input type="text" id="es_name" data-osk maxlength="40" value="' + esc(cur.name) + '" placeholder="np. Pralka Whirlpool"></div>';
  h += '<div class="types est-type"><button data-t="use"' + (cur.type === 'use' ? ' class="rec"' : '') + '><span class="e">▶</span><span><b>Na użycie</b><span>Pralka, zmywarka, czajnik: kWh na jedno użycie. W panelu i na telefonie dotykasz Start.</span></span></button>' +
    '<button data-t="const"' + (cur.type === 'const' ? ' class="rec"' : '') + '><span class="e">⏱</span><span><b>Stały pobór</b><span>Router, telewizor: moc i ile godzin dziennie — liczone samo, równomiernie.</span></span></button></div>';
  h += '<div class="form" id="es-use"><label for="es_kwh">kWh na jedno użycie</label><input type="text" inputmode="decimal" id="es_kwh" data-osk value="' + num(cur.kwh) + '" placeholder="np. 0,7">' +
    '<label for="es_min">Czas trwania (minuty)</label><input type="text" inputmode="numeric" id="es_min" data-osk value="' + num(cur.minutes) + '"></div>';
  h += '<div class="form" id="es-const"><label for="es_w">Moc (W)</label><input type="text" inputmode="decimal" id="es_w" data-osk value="' + num(cur.w) + '" placeholder="np. 8">' +
    '<label for="es_h">Godzin dziennie</label><input type="text" inputmode="decimal" id="es_h" data-osk value="' + num(cur.hours) + '"></div>';
  h += '<h4>Podpowiedzi (orientacyjne)</h4><div class="chips" id="es-presets"></div><div class="info-box small" id="es-note">Najdokładniej: etykieta energetyczna albo tabliczka znamionowa urządzenia.</div>';
  h += oskHtml();
  showModal(m ? 'Edytuj: ' + m.name : 'Nowe urządzenie bez czujnika', h, '<button class="btn" id="es-back">← Wstecz</button>' +
    (m ? '<button class="btn danger" id="es-del">Usuń</button>' : '') + '<span style="flex:1"></span><button class="btn primary osk-enter" id="es-save">Zapisz</button>');
  const body = $('modal-body');
  let type = cur.type;
  const show = () => {
    $('es-use').hidden = type !== 'use'; $('es-const').hidden = type !== 'const';
    body.querySelectorAll('.est-type [data-t]').forEach((b) => b.classList.toggle('rec', b.dataset.t === type));
    $('es-presets').innerHTML = (EST.presets || []).filter((p) => p.type === type).map((p, i) =>
      '<button class="chip" data-p="' + i + '">' + esc(p.name) + '</button>').join('');
    $('es-presets').querySelectorAll('[data-p]').forEach((b) => { b.onclick = () => {
      const p = (EST.presets || []).filter((x) => x.type === type)[Number(b.dataset.p)];
      if (!$('es_name').value.trim()) $('es_name').value = p.name.replace(/ \(.*\)$/, '');
      if (type === 'use') { $('es_kwh').value = num(p.kwh); $('es_min').value = num(p.minutes); } else { $('es_w').value = num(p.w); $('es_h').value = num(p.hours); }
      $('es-note').textContent = p.note || '';
    }; });
  };
  body.querySelectorAll('.est-type [data-t]').forEach((b) => { b.onclick = () => { type = b.dataset.t; show(); }; });
  show();
  oskBind(body);
  $('es-back').onclick = () => openEstimates();
  if ($('es-del')) $('es-del').onclick = () => confirmBox('Usunąć „' + m.name + '”? Szacowanie zatrzyma się od teraz — to, co już policzone, zostaje w statystykach i w arkuszu.', async () => {
    await api('/api/estimates/manual/delete', {id: m.id});
    openEstimates('<div class="ok-box">Usunięto. Historia została.</div>');
  }, 'Usuń');
  $('es-save').onclick = async () => {
    const req = {id: m ? m.id : '', name: $('es_name').value.trim(), type, active: cur.active !== false};
    if (type === 'use') Object.assign(req, {kwh: $('es_kwh').value.trim(), minutes: $('es_min').value.trim()});
    else Object.assign(req, {w: $('es_w').value.trim(), hours: $('es_h').value.trim()});
    const res = await api('/api/estimates/manual', req);
    if (!res.ok) { $('est-msg').innerHTML = '<div class="err-box">' + esc(res.error || 'Nie udało się zapisać') + '</div>'; return; }
    openEstimates('<div class="ok-box">Zapisano „' + esc(res.item.name) + '”.' + (type === 'use' ? ' Gdy włączysz urządzenie, dotknij <b>▶ Start</b> (tu, w module „Bez czujnika” albo na telefonie).' : ' Liczy się samo od teraz.') + '</div>');
  };
}

const MODULE_CATS = [
  ['time', '🕐 Czas', ['clock', 'worldclock', 'calendar', 'countdown', 'timer', 'stopwatch']],
  ['home', '💡 Światła i urządzenia', ['button', 'light', 'scenes', 'color', 'devices', 'switch']],
  ['energy', '⚡ Prąd i koszty', ['cost', 'energy', 'energylist', 'estimates', 'chart', 'value', 'values']],
  ['weather', '⛅ Pogoda i powietrze', ['weather', 'hourly', 'air', 'sun']],
  ['info', '📰 Informacje', ['news', 'fact', 'alerts', 'status']],
  ['other', '🍡 Mochi i reszta', ['mascot', 'voice', 'note']],
];

/* --- przycisk: swiatla jako przelacznik (Zgas / Zapal w tym samym miejscu) -------------------- */
Object.assign(MODULES.button, {
  desc: 'Przełącznik świateł albo dowolna akcja: tryb, strona, minutnik, mowa',
  fields: [F.sel('action', 'Akcja', [['lights_toggle', 'Światła: zgaś / zapal (przełącznik)'], ['toggle', 'Przełącz urządzenie'],
    ['lights_off', 'Tylko zgaś wszystkie światła'], ['lights_on', 'Tylko zapal wszystkie światła'], ['preset', 'Tryb światła'],
    ['page', 'Przejdź do strony'], ['timer', 'Minutnik'], ['say', 'Powiedz tekst'], ['command', 'Polecenie głosowe (tekst)']]),
    F.head('Przełącznik: napis i kolor zależą od tego, czy światło świeci'),
    F.text('label', 'Napis, gdy świeci (dotyk zgasi)'), F.text('icon', 'Ikona, gdy świeci'),
    F.text('label_off', 'Napis, gdy zgaszone (dotyk zapali)'), F.text('icon_off', 'Ikona, gdy zgaszone'),
    F.sel('target', 'Urządzenie / cel', () => deviceOptions('all', true), 'dla: przełącznik, przełącz, tryb światła'),
    F.head('Pozostałe akcje'),
    F.sel('preset', 'Tryb', () => PRESETS.map((p) => [p.id, p.e + ' ' + p.n])),
    F.num('page', 'Numer strony', 1, 12), F.num('minutes', 'Minuty', 1, 1440), F.text('text', 'Tekst', 'dla: powiedz, polecenie'),
    F.check('accent', 'Wyróżniony')],
  def: {action: 'lights_toggle', label: 'Zgaś światła', icon: '🌙', label_off: 'Zapal światła', icon_off: '💡', target: 'bulbs',
    preset: 'jasno', page: 1, minutes: 10, text: '', accent: false},
  render: (m) => {
    const c = m.config;
    if (c.action === 'lights_toggle' || c.action === 'toggle') {
      const tg = c.target || 'bulbs';
      const on = tg === 'bulbs' ? byKind('bulb').some((e) => e.on) : !!(resolve(tg) || {}).on;
      const lab = on ? (c.label || (c.action === 'toggle' ? 'Wyłącz' : 'Zgaś światła')) : (c.label_off || (c.action === 'toggle' ? 'Włącz' : 'Zapal światła'));
      const ico = on ? (c.icon ?? '🌙') : (c.icon_off ?? '💡');
      return '<button class="big-btn sw-btn ' + (on ? 'is-on' : 'is-off') + '" data-a="button" data-mid="' + m.id + '" aria-pressed="' + on + '">' +
        (ico ? '<span class="e">' + esc(ico) + '</span>' : '') + esc(lab) + '</button>';
    }
    return '<button class="big-btn' + (c.accent ? ' accent' : '') + '" data-a="button" data-mid="' + m.id + '">' +
      (c.icon ? '<span class="e">' + esc(c.icon) + '</span>' : '') + esc(c.label || 'Przycisk') + '</button>';
  },
});
/* Stary przycisk "Zgaś światła" z domyslnego panelu staje sie przelacznikiem (raz, przy wczytaniu ukladu). */
function migratePanel(p) {
  syncCustomPresets(p);
  let changed = false;
  for (const pg of (p && p.pages) || []) {
    for (const m of pg.modules || []) {
      const c = m.config || {};
      if (m.type === 'button' && c.action === 'lights_off' && (c.label || 'Zgaś światła') === 'Zgaś światła' && (c.target || 'bulbs') === 'bulbs') {
        m.config = Object.assign({}, c, {action: 'lights_toggle', label: 'Zgaś światła', icon: c.icon || '🌙', label_off: 'Zapal światła', icon_off: '💡'});
        changed = true;
      }
    }
  }
  return changed;
}

/* --- dodatkowe akcje dotyku (wywoluje onAction z panel.js) ----------------------------------- */
async function onAction2(a, t) {
  if (typeof ACT3 === 'object' && ACT3[a]) return ACT3[a](t);            // panel3.js
  if (a === 'def-more') return openLightModes();
  if (a === 'mb-lights') return setLights('bulbs', {on: !byKind('bulb').some((e) => e.on)});
  if (a === 'cost-refresh') { toast('Pytam arkusz o koszty…'); const r = await api('/api/costs/refresh', {}); if (r && r.ok === false && r.error) toast(r.error, 'err'); return; }
  if (a === 'fact-next') { S.factN = S.factN || {}; const id = t.dataset.mid; S.factN[id] = (S.factN[id] ?? Math.floor(Date.now() / 3600000)) + 1; return renderBodies(true); }
}

/* --- co sekunde: zegary wskazowkowe, zegary swiata, odliczania -------------------------------- */
function p2tick() {
  const d = new Date();
  document.querySelectorAll('.js-analog').forEach((el) => analogUpdate(el, d));
  if (d.getSeconds() === 0 || !S.p2ticked) {
    document.querySelectorAll('.js-wc').forEach((el) => { el.textContent = zoneTime(el.dataset.tz, d); });
    document.querySelectorAll('.js-cdown').forEach((el) => {
      const t = countdownText(countdownParts(el.dataset.date, el.dataset.time));
      el.querySelector('.n').textContent = String(t.big); el.querySelector('.s').textContent = t.small;
    });
  }
  S.p2ticked = true;
}
setInterval(p2tick, 1000);

/* --- wybor modulu: kategorie zamiast jednej dlugiej listy ------------------------------------ */
function openAdd() {
  const used = new Set();
  let body = '<div class="add-cats">';
  for (const [, title, types] of MODULE_CATS) {
    const list = types.filter((k) => MODULES[k]);
    list.forEach((k) => used.add(k));
    body += '<h4>' + esc(title) + '</h4><div class="types">' + list.map((k) => typeBtn(k)).join('') + '</div>';
  }
  const rest = Object.keys(MODULES).filter((k) => !used.has(k));
  if (rest.length) body += '<h4>Inne</h4><div class="types">' + rest.map((k) => typeBtn(k)).join('') + '</div>';
  showModal('Dodaj moduł', body + '</div>', '');
  $('modal-body').onclick = (ev) => {
    const b = ev.target.closest('[data-type]');
    if (!b) return;
    const d = MODULES[b.dataset.type], page = curPage();
    let [w, h] = d.size, spot = freeSpot(page, w, h);
    if (!spot) { [w, h] = d.min; spot = freeSpot(page, w, h); }
    closeModal();
    if (!spot) return toast('Brak miejsca na tej stronie: zmniejsz albo usuń moduł', 'err');
    const m = {id: uid(), type: b.dataset.type, x: spot.x, y: spot.y, w, h, config: clone(d.def || {})};
    page.modules.push(m);
    renderPage();
    if (d.fields.length) openModSettings(m);
  };
}
function typeBtn(k) {
  const d = MODULES[k];
  return '<button data-type="' + k + '"><span class="e">' + d.e + '</span><span><b>' + esc(d.n) + '</b><span>' + esc(d.desc) + '</span></span></button>';
}

/* --- zrodla wiadomosci ------------------------------------------------------------------------ */
async function openNewsSources(msg) {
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

/* --- wygaszacz: zegar (styl, rozmiar, kolor) i Mochi co N slajdow ----------------------------- */
function saverCfg() { return slidesCfg(); }
function svApplyClock() {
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
const MOCHI_TOPICS = [['pogoda', 'Pogoda'], ['godzina', 'Godzina i pora dnia'], ['ciekawostka', 'Ciekawostka'], ['prad', 'Prąd i koszty'], ['minutniki', 'Minutniki']];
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
function mochiArt() {
  const pixel = theme().preset === 'pixel' || theme().preset === 'terminal';
  return (pixel ? MOCHI_PIXEL : MOCHI_SVG).replace('data-s=""', 'data-s="happy"');
}
function mochiVisit(show) {
  let box = $('sv-visit');
  if (!box) { box = document.createElement('div'); box.id = 'sv-visit'; $('saver').appendChild(box); }
  if (!show) { box.className = ''; box.innerHTML = ''; S.mochiVisiting = false; return; }
  const secs = Math.max(8, Number(saverCfg().saver_seconds) || 12);
  box.style.setProperty('--hop', secs + 's');
  box.innerHTML = '<div class="hopper"><div class="bubble">' + esc(mochiSays(mochiTopicNext())) + '</div><div class="art">' + mochiArt() + '</div></div>';
  box.className = 'on';
  S.mochiVisiting = true;
}
/* Wolane przez panel.js co "Czas jednego slajdu": true = ten krok to wizyta Mochi (slajd stoi). */
function saverStep() {
  const every = Number(saverCfg().saver_mochi_every ?? 5);
  S.saverStepN = (S.saverStepN || 0) + 1;
  if (every > 0 && S.saverStepN % (every + 1) === 0 && saverMode() !== 'off') { mochiVisit(true); return true; }
  if (S.mochiVisiting) mochiVisit(false);
  return false;
}

/* --- widok prosty na telefon (dostep zdalny) ------------------------------------------------- */
function viewPref() {
  const q = new URLSearchParams(location.search).get('view');
  if (q === 'simple' || q === 'full') return q;
  try { return localStorage.getItem('domhub.view') || ''; } catch (e) { return ''; }
}
function mobileWanted() {
  const p = viewPref();
  if (p) return p === 'simple';
  if (isKiosk() && window.innerHeight > window.innerWidth * 1.1) return true;     // DomHub postawiony pionowo
  return !!(S.who && S.who.local === false) && Math.min(window.innerWidth, screen.width || 9999) < 760;
}
function setView(v) {
  try { localStorage.setItem('domhub.view', v); } catch (e) { /* prywatne okno */ }
  location.href = location.pathname;          // bez ?view=..., wybor zapamietany w przegladarce
}
function mobileInit() {
  if (!mobileWanted()) {
    if (S.who && S.who.local === false) {             // na komputerze zdalnie: przycisk do widoku prostego
      const b = document.createElement('button');
      b.className = 'view-btn'; b.textContent = '📱 Widok prosty'; b.onclick = () => setView('simple');
      document.querySelector('.bar-right').prepend(b);
    }
    return false;
  }
  S.mobile = true;
  document.body.classList.add('mobile');
  const box = document.createElement('div');
  box.id = 'mobile';
  box.innerHTML = '<header class="mb-top"><b>DomHub</b><span class="mb-wx" id="mb-wx"></span><span class="conn" id="mb-conn"></span>' +
    '<button class="btn small" id="mb-full">Pełny panel</button></header><div class="mb-status" id="mb-status" aria-label="Stan systemu"></div><div id="mb-dyn"></div>' +
    '<section class="mb-card mb-ask" id="mb-ask" data-v="idle"><h3>🎙️ Mochi<span class="mb-orb" id="mb-orb" aria-hidden="true"><i></i></span></h3>' +
    '<button class="mb-wake" id="mb-wake" aria-pressed="false"><span class="mb-ear">👂</span><span class="mb-wake-t"><b>Nasłuch „Hej Mochi”</b>' +
    '<small id="mb-wake-st">wyłączony — dotknij, aby włączyć</small></span><span class="switch" aria-hidden="true"></span></button>' +
    '<div class="mb-chat" id="mb-reply" aria-live="polite"></div><div class="mb-live" id="mb-live" hidden></div>' +
    '<div class="mb-ask-row"><input type="text" id="mb-q" placeholder="np. zgaś światło, ile kosztował prąd?" enterkeyhint="send">' +
    '<button class="btn" id="mb-mic" aria-label="Mów">🎤</button><button class="btn primary" id="mb-send">Wyślij</button></div>' +
    '<details class="mb-opts"><summary>⚙️ Głos i rozmowa</summary>' +
    '<h4>Odpowiedzi</h4>' +
    '<label class="mb-opt"><input type="checkbox" id="mb-tts"><span><b>🔊 Czytaj odpowiedzi na telefonie</b><small>Mochi powie odpowiedź przez głośnik telefonu.</small></span></label>' +
    '<label class="mb-opt sel"><span><b>Głos</b></span><select id="mb-vsel"><option value="auto">Automatycznie</option><option value="phone">Głos telefonu (szybszy)</option>' +
    '<option value="hub">Mochi z DomHuba (jak w domu)</option></select></label>' +
    '<label class="mb-opt"><input type="checkbox" id="mb-home"><span><b>🏠 Mów też w domu</b><small>Odpowiedź dodatkowo z głośnika DomHuba w mieszkaniu — np. gdy chcesz, żeby usłyszał ją ktoś w domu.</small></span></label>' +
    '<h4>Rozmowa</h4>' +
    '<label class="mb-opt sel col"><span><b>Po odpowiedzi</b><small>Bez ponownego „Hej Mochi” — jak „Dalsza rozmowa” w Google. Zakończysz słowem „dziękuję” albo ciszą.</small></span>' +
    '<select id="mb-follow"><option value="question">Słuchaj dalej, gdy Mochi o coś pyta</option><option value="always">Zawsze słuchaj jeszcze 8 sekund</option>' +
    '<option value="never">Nie słuchaj dalej</option></select></label>' +
    '<label class="mb-opt sel col"><span><b>Rozpoznawanie pytania</b><small id="mb-stt-h"></small></span><select id="mb-stt">' +
    '<option value="gemini">DomHub — silnik z ustawień (polecane)</option>' +
    '<option value="google">Google w telefonie — po „Hej Mochi” poczekaj na sygnał</option><option value="local" hidden>Na telefonie — bez wysyłania nagrań</option>' +
    '<option value="hub">DomHub bez internetu (tylko Vosk)</option></select></label>' +
    '<label class="mb-opt sel col"><span><b>Jak Mochi rozumie</b><small>Wspólne dla telefonu i DomHuba. <a href="#" id="mb-eng-more">Opis, zalety i wady →</a></small></span><select id="mb-eng">' +
    '<option value="transcribe">Przepisanie + asystent (polecane)</option><option value="audio">Jedno zapytanie (dźwięk prosto do asystenta)</option>' +
    '<option value="live">Rozmowa na żywo (Gemini Live)</option><option value="local">Tylko lokalnie (bez internetu)</option></select></label>' +
    '<label class="mb-opt sel col"><span><b>Czułość „Hej Mochi”</b><small>Gdy Mochi budzi się sam (np. od telewizora), wybierz niższą.</small></span><select id="mb-level">' +
    '<option value="high">Wysoka — reaguje najszybciej</option><option value="normal">Średnia</option><option value="low">Niska — po „Hej Mochi” zrób krótką pauzę</option></select></label>' +
    '<h4>Dźwięki</h4>' +
    '<label class="mb-opt"><input type="checkbox" id="mb-snd"><span><b>🔔 Sygnały słuchania</b><small>Krótki dźwięk i wibracja, gdy Mochi zaczyna i kończy słuchać.</small></span></label>' +
    '<label class="mb-opt"><input type="checkbox" id="mb-tmr"><span><b>⏱️ Minutniki dzwonią też tutaj</b><small>Gdy minie minutnik, telefon zadzwoni, zawibruje i powie, który.</small></span></label>' +
    '<p class="mb-note">Nasłuch działa, gdy ta strona jest otwarta na ekranie — w tym czasie telefon nie wygasza ekranu. ' +
    'Po zablokowaniu telefonu albo przejściu do innej aplikacji przeglądarka wyłącza mikrofon; po powrocie nasłuch wraca sam. ' +
    'Gdy „Hej Mochi” usłyszy naraz telefon i głośnik w domu, odpowiada tylko jedno z nich. ' +
    'Do DomHuba trafia dźwięk tylko wtedy, gdy ktoś mówi. Przytrzymaj ikonę DomHuba na ekranie głównym, żeby mieć skrót „Zapytaj Mochi”.</p></details></section>' +
    '<div id="mb-dyn3"></div>' +
    '<section class="mb-card mb-cmd-card"><details id="mb-cmd-det"><summary><h3>🛠️ Komendy</h3><small>stan, logi, diagnostyka, restart — bez SSH</small></summary>' +
    '<div id="mb-cmds"><p class="muted">Wczytuję…</p></div></details></section>';
  document.body.appendChild(box);
  $('mb-full').onclick = () => setView('full');
  box.addEventListener('click', onAction);
  box.addEventListener('input', onInput);
  box.addEventListener('change', onChange);
  box.addEventListener('pointerdown', (ev) => { if (ev.target.type === 'range') S.mbHold = Date.now() + 8000; });
  box.addEventListener('pointerup', () => { S.mbHold = Date.now() + 1500; });
  $('mb-status').addEventListener('click', statusClick);
  mvInit();
  renderMobile();
  $('mb-cmd-det').addEventListener('toggle', () => { if ($('mb-cmd-det').open) mbCommands(); });
  return true;
}
/* --- Mochi na telefonie: nasluch "Hej Mochi", rozmowa glosem, odpowiedz z glosnika telefonu ------------------------
   Wzorowane na Home Assistant (satelity Wyoming / Assist na Androidzie), Google Assistant i Alexie:
   - nasluch: mikrofon -> wake-worklet.js (PCM 16 kHz) -> prog glosu (VAD, z zapasem 0,5 s) -> WebSocket /ws/wake ->
     DomHub (Vosk, te same slowa i czulosc jak "trigger level") -> {"ev":"wake"} albo {"ev":"dup"} (odpowiada glosnik w domu)
   - pytanie: Google (Web Speech), na telefonie (processLocally) albo DomHub (dalej ten sam strumien, ?stt=hub)
   - odpowiedz: glos telefonu albo glos Mochi z /api/tts; potem "dalsza rozmowa" (8 s jak w Google) albo powrot do nasluchu
   - sygnaly: start/koniec sluchania, blad, minutnik (jak dzwieki Voice PE). */
const MB_DEF = {tts: true, voice: 'auto', home: false, wake: false, follow: 'question', stt: 'gemini', level: 'normal', sounds: true, timers: true};
function mbPrefs() {
  try { return Object.assign({}, MB_DEF, JSON.parse(localStorage.getItem('domhub.mb') || '{}')); } catch (e) { return Object.assign({}, MB_DEF); }
}
function mbSet(k, v) {
  const p = mbPrefs(); p[k] = v;
  try { localStorage.setItem('domhub.mb', JSON.stringify(p)); } catch (e) { /* prywatne okno */ }
  return p;
}
/* Poczatek pytania, ktory jest tylko wolaniem Mochi (Google pisze "hej mochi" jako "Hej Moczi", "hey mochi", "emoji"...).
   To samo robi wake.strip_wake po stronie DomHuba. */
const WAKE_LEAD = /^\s*(?:(?:hej|hey|hejka|ej|hi|hello|halo)[\s,.!?]*)?(?:mochi|mocchi|moczi|moczy|mocy|moci|moji|mochy|moshi|mohi|motchi|mo chi)(?=$|[\s,.!?:;])[\s,.!?:;]*/i;
const WAKE_MISHEARD = /^\s*(?:emoji|emotki|emocji|emoci|emotji|(?:hej|hey|hejka|ej)[\s,.!?]+mafii?)(?=$|[\s,.!?:;])[\s,.!?:;]*/i;
function wakeStrip(text, words) {
  let t = String(text || '').trim(), prev = null;
  const own = (words || []).map((w) => new RegExp('^\\s*' + String(w).trim().split(/\s+/).map((x) => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
    .join('[\\s,.!?]+') + '(?=$|[\\s,.!?:;])[\\s,.!?:;]*', 'i'));
  while (t && t !== prev) {
    prev = t;
    t = t.replace(WAKE_MISHEARD, '').replace(WAKE_LEAD, '');
    own.forEach((rx) => { t = t.replace(rx, ''); });
    t = t.trim();
  }
  return t;
}
/* koniec dalszej rozmowy (jak "Thank you" / "I'm done" w Google) */
const MV_END = /^(?:dzięki|dziękuję|dziekuje|dzieki|to wszystko|to tyle|stop|nic|nic więcej|koniec|wystarczy|już nic|ok dzięki|okej dzięki)[\s.!]*$/i;

const MV = {state: 'idle', words: [], rec: null, ws: null, ready: false, ctx: null, node: null, src: null, stream: null, lock: null,
  audioP: null, mode: 'off', wanted: false, keep: false, retry: 0, tries: 0, audio: null, token: 0, why: '', hubT: null,
  vad: {floor: 0.01, hang: 0, pre: []}, hist: [], flashTs: 0, partial: '',
  trackOk: (() => { try { return localStorage.getItem('domhub.srtrack') !== '0'; } catch (e) { return true; } })()};
const SRClass = () => window.SpeechRecognition || window.webkitSpeechRecognition;
const MV_TXT = {listening: 'Słucham…', thinking: 'Myślę…', speaking: 'Mówię… (dotknij, aby przerwać)'};

function mvWakeLabel(text) { const el = $('mb-wake-st'); if (el) el.textContent = text; }
function mvWaitLabel() { return 'czekam na „' + (MV.words[0] || 'hej mochi') + '”'; }
function mvStatus(state, live) {
  MV.state = state;
  const box = $('mb-ask');
  if (box) box.dataset.v = state;
  const l = $('mb-live');
  if (l) { const t = live || MV_TXT[state] || ''; l.textContent = t; l.hidden = !t; }
  const mic = $('mb-mic');
  if (mic) { mic.classList.toggle('rec', state === 'listening'); mic.textContent = state === 'listening' || state === 'speaking' ? '■' : '🎤'; }
  if (state === 'idle') mvWakeLabel(MV.wanted ? (MV.mode === 'wake' ? mvWaitLabel() : 'włączam…') : 'wyłączony — dotknij, aby włączyć');
  else if (MV.wanted) mvWakeLabel({listening: 'słucham pytania…', thinking: 'myślę…', speaking: 'mówię — potem znowu nasłuch'}[state] || '');
}
function mvFlash(text, ms) {        // krotki komunikat w pasku stanu, gdy nic sie nie dzieje
  mvStatus('idle', text);
  setTimeout(() => { if (MV.state === 'idle' && $('mb-live') && $('mb-live').textContent === text) mvStatus('idle'); }, ms || 3500);
}

/* --- sygnaly (earcony) ---------------------------------------------------------------------------- */
const MV_TONES = {wake: [[660, 0, 0.09], [990, 0.09, 0.12]], done: [[880, 0, 0.07], [620, 0.07, 0.1]], end: [[700, 0, 0.08], [470, 0.1, 0.14]],
  error: [[320, 0, 0.14], [240, 0.18, 0.2]], timer: [[1047, 0, 0.16], [1319, 0.18, 0.16], [1568, 0.36, 0.28], [1047, 1.0, 0.16], [1319, 1.18, 0.16], [1568, 1.36, 0.28]]};
const MV_VIB = {wake: 50, error: [80, 60, 80], timer: [300, 150, 300, 150, 300]};
function mvTone(kind) {
  const p = mbPrefs();
  if (kind === 'timer' ? !p.timers : !p.sounds) return;
  try {
    const c = mvOutCtx();
    if (c.state === 'suspended') c.resume().catch(() => {});
    const t0 = c.currentTime + 0.01;
    for (const [f, at, d] of MV_TONES[kind]) {
      const o = c.createOscillator(), g = c.createGain();
      o.type = 'sine'; o.frequency.value = f;
      g.gain.setValueAtTime(0.0001, t0 + at); g.gain.exponentialRampToValueAtTime(0.22, t0 + at + 0.015);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + at + d);
      o.connect(g); g.connect(c.destination); o.start(t0 + at); o.stop(t0 + at + d + 0.02);
    }
  } catch (e) { /* bez dzwieku */ }
  if (navigator.vibrate && MV_VIB[kind]) navigator.vibrate(MV_VIB[kind]);
}

/* --- historia rozmowy (tylko na czas karty przegladarki) ----------------------------------------- */
function mvRenderChat() {
  const el = $('mb-reply');
  if (!el) return;
  el.innerHTML = MV.hist.slice(-6).map((h) => '<div class="mb-b q">' + esc(h.q) + '</div>' +
    (h.a == null ? '<div class="mb-b a wait"><i></i><i></i><i></i></div>' : '<div class="mb-b a">' + esc(h.a) + '</div>')).join('') +
    (MV.hist.length > 1 ? '<button class="mb-clear" id="mb-clear">Wyczyść rozmowę</button>' : '');
  const c = $('mb-clear');
  if (c) c.onclick = () => { MV.hist = []; mvSaveChat(); mvRenderChat(); };
  el.scrollTop = el.scrollHeight;
}
function mvSaveChat() { try { sessionStorage.setItem('domhub.mbchat', JSON.stringify(MV.hist.slice(-6))); } catch (e) { /* bez zapisu */ } }

function mvInit() {
  const p = mbPrefs(), SR = SRClass();
  try { MV.hist = JSON.parse(sessionStorage.getItem('domhub.mbchat') || '[]'); } catch (e) { MV.hist = []; }
  mvRenderChat();
  const bind = (id, key, prop, after) => {
    const el = $(id);
    el[prop] = p[key];
    el.onchange = () => { mbSet(key, el[prop]); if (after) after(el[prop]); };
  };
  bind('mb-tts', 'tts', 'checked');
  bind('mb-home', 'home', 'checked', () => mvReconnect());
  bind('mb-snd', 'sounds', 'checked');
  bind('mb-tmr', 'timers', 'checked');
  bind('mb-vsel', 'voice', 'value', () => mvSay('Tak będę teraz mówić.'));
  bind('mb-follow', 'follow', 'value');
  bind('mb-level', 'level', 'value', () => mvReconnect());
  // 2026-12-16: Google gubil poczatek pytania mowionego jednym tchem - raz przenosimy na "DomHub + Gemini"
  if (!p.sttv2) { if (p.stt === 'google') mbSet('stt', 'gemini'); mbSet('sttv2', 1); }
  if (SR && SR.available) $('mb-stt').querySelector('[value=local]').hidden = false;
  if (!SR) $('mb-stt').querySelector('[value=google]').disabled = true;
  if (p.stt === 'local' && !(SR && SR.available)) mbSet('stt', SR ? 'google' : 'hub');
  if (!SR && !['hub', 'gemini'].includes(mbPrefs().stt)) mbSet('stt', 'gemini');
  bind('mb-stt', 'stt', 'value', (v) => { mvSttHelp(); mvReconnect(); if (v === 'local') mvLocalCheck(true); });
  $('mb-stt').value = mbPrefs().stt;
  mvSttHelp();
  const eng = ((S.state || {}).voice || {}).engine || {};
  if (eng.engine) $('mb-eng').value = eng.engine;
  $('mb-eng').onchange = async () => {
    const r = await api('/api/settings', {voice: {engine: $('mb-eng').value}}, 'PUT');
    toast(r.ok ? 'Mochi rozumie teraz przez: ' + ENGINE_NAMES[r.voice.engine] : 'Błąd: ' + (r.error || ''), r.ok ? '' : 'err');
    if (r.ok) { MV.engine = (r.voice.status || {}).now_phone || r.voice.engine; mvSttHelp(); mvReconnect(); }
  };
  $('mb-eng-more').onclick = (ev) => { ev.preventDefault(); navRoot(openAssistant); };
  $('mb-send').onclick = () => mvAsk($('mb-q').value);
  $('mb-q').addEventListener('keydown', (ev) => { if (ev.key === 'Enter') mvAsk($('mb-q').value); });
  $('mb-live').onclick = () => { if (MV.state === 'speaking') mvStopSpeaking(true); };
  $('mb-mic').onclick = () => {
    if (MV.state === 'listening') return mvStopListening();
    if (MV.state === 'speaking') return mvStopSpeaking(true);
    if (MV.state === 'idle') mvCapture('tap');
  };
  $('mb-wake').onclick = () => mvWakeToggle(!MV.wanted);
  document.addEventListener('visibilitychange', () => {
    if (!MV.wanted) return;
    if (document.hidden) mvMicOff();                    // w tle przegladarka i tak odcina mikrofon
    else if (MV.state === 'idle') mvWakeResume();
  });
  if (window.speechSynthesis) { speechSynthesis.getVoices(); speechSynthesis.onvoiceschanged = () => speechSynthesis.getVoices(); }
  MV.flashTs = ((S.state || {}).flash || {}).ts || 0;
  mvStatus('idle');
  if (p.wake) mvWakeToggle(true, true);
  if (/[?&]ask=1\b/.test(location.search)) {          // skrot "Zapytaj Mochi" z ikony na ekranie glownym
    history.replaceState(null, '', location.pathname + location.search.replace(/[?&]ask=1\b/, '').replace(/^&/, '?'));
    setTimeout(() => { if (MV.state === 'idle') mvCapture('tap'); }, 500);
  }
}
const ENGINE_TXT = {
  transcribe: 'Teraz: „Przepisanie + asystent” — nagranie przepisuje Gemini Transcribe, odpowiada asystent.',
  audio: 'Teraz: „Jedno zapytanie” — nagranie idzie od razu do asystenta.',
  live: 'Teraz: „Rozmowa na żywo” — Gemini Live odpowiada własnym głosem, od razu.',
  local: 'Teraz: tylko lokalnie — DomHub bez internetu (Vosk), proste polecenia.'};
function mvSttHelp() {
  const v = mbPrefs().stt;
  const noKey = v === 'gemini' && MV.gemini === false && MV.engine !== 'local';
  $('mb-stt-h').textContent = noKey ? '⚠️ Na DomHubie nie ma klucza Gemini — teraz pytanie rozpoznaje DomHub (Vosk). Klucz: hubctl gemini-key.' : {
    gemini: 'Mów naturalnie, także jednym tchem: „Hej Mochi, jakie jest teraz zużycie”. Jak Mochi rozumie, wybierasz na panelu: ⚙ → Asystent i mowa. ' +
      (ENGINE_TXT[MV.engine] || '') + ' Bez internetu odpowiada DomHub sam.',
    google: 'Rozpoznaje Google w telefonie. Po „Hej Mochi” poczekaj na sygnał — Android potrzebuje chwili na przełączenie mikrofonu.',
    local: 'Rozpoznaje sam telefon (Chrome); za pierwszym razem pobierze polski pakiet mowy.',
    hub: 'Rozpoznaje DomHub, nic nie wychodzi poza dom. Rozumie gorzej niż Gemini, ale możesz mówić jednym tchem: „Hej Mochi, zgaś światło”.'}[v] || '';
}
async function mvLocalCheck(install) {
  const SR = SRClass();
  if (!SR || !SR.available) return false;
  try {
    const st = await SR.available({langs: ['pl-PL'], processLocally: true});
    if (st === 'available') return true;
    if (st === 'unavailable') { toast('Ten telefon nie rozpoznaje polskiej mowy bez internetu — zostaje Google.', 'err', true); mbSet('stt', 'google'); $('mb-stt').value = 'google'; mvSttHelp(); return false; }
    if (install) {
      toast('Pobieram polski pakiet mowy do telefonu…');
      const ok = await SR.install({langs: ['pl-PL'], processLocally: true});
      toast(ok ? 'Gotowe — pytania rozpoznaje teraz telefon.' : 'Nie udało się pobrać pakietu mowy.', ok ? 'ok' : 'err');
      return !!ok;
    }
  } catch (e) { /* starsza przegladarka */ }
  return false;
}
function mvOnState(s) {             // minutnik skonczony -> dzwonek, wibracja i komunikat tez na telefonie
  const f = (s || {}).flash;
  if (!f || !f.ts || f.ts <= MV.flashTs) return;
  MV.flashTs = f.ts;
  if (f.kind !== 'timer' || !mbPrefs().timers || document.hidden || Date.now() / 1000 - f.ts > 20) return;
  mvTone('timer');
  if (MV.state === 'idle') setTimeout(() => { if (MV.state === 'idle') mvSay(f.text, () => mvIdle()); }, 1900);
}

/* --- odpowiedz na glos ---------------------------------------------------------------------- */
function plVoice() { return (window.speechSynthesis ? speechSynthesis.getVoices() : []).find((v) => /^pl(-|_|$)/i.test(v.lang)); }
function mvStopSpeaking(user) {
  MV.token++;
  mvLiveStop(); MV.live = null;
  if (window.speechSynthesis) speechSynthesis.cancel();
  if (MV.audio) { MV.audio.pause(); MV.audio = null; }
  if (user && MV.state === 'speaking') mvIdle();
}
function mvSay(text, done) {
  const p = mbPrefs(), finish = () => { if (done) done(); };
  if (!text || !p.tts) return finish();
  mvStopSpeaking();
  const tok = MV.token;
  let ended = false;
  const end = () => { if (ended || tok !== MV.token) return; ended = true; MV.audio = null; finish(); };
  const guard = setTimeout(end, 8000 + text.length * 110);          // gdyby przegladarka nie zglosila konca
  const endG = () => { clearTimeout(guard); end(); };
  const phone = () => {
    if (!window.speechSynthesis) return endG();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = 'pl-PL';
    const v = plVoice();
    try { if (v) u.voice = v; } catch (e) { /* zostaje glos dla pl-PL */ }
    u.onend = endG; u.onerror = endG;
    speechSynthesis.speak(u);
  };
  const hub = () => {
    const a = new Audio('/api/tts?text=' + encodeURIComponent(text.slice(0, 500)));
    MV.audio = a;
    a.onended = endG;
    a.onerror = () => { if (tok === MV.token && MV.audio === a) { MV.audio = null; phone(); } };   // DomHub nie mowi -> glos telefonu
    a.play().catch(() => { if (tok === MV.token && MV.audio === a) { MV.audio = null; phone(); } });
  };
  if (MV.state !== 'idle' || done) mvStatus('speaking');
  if (p.voice === 'hub' || (p.voice === 'auto' && window.speechSynthesis && speechSynthesis.getVoices().length && !plVoice()) || !window.speechSynthesis) hub();
  else phone();
}

/* --- rozmowa ------------------------------------------------------------------------------- */
function mvIdle(msg) {              // koniec rozmowy: nasluch albo zwolnienie mikrofonu
  clearTimeout(MV.hubT);
  MV.why = '';
  if (msg) mvFlash(msg); else mvStatus('idle');
  if (MV.wanted) mvWakeResume();
  else if (MV.keep || MV.ws || MV.stream) { MV.keep = false; mvStreamDown(); }   // pytanie bez nasluchu: mikrofon zwolniony
}
function mvAfter(reply, voice) {    // po odpowiedzi: dalsza rozmowa bez "Hej Mochi" (Google: ok. 8 s) albo nasluch
  const f = mbPrefs().follow;
  if (voice && (f === 'always' || (f === 'question' && /\?["”»)\s]*$/.test(reply || '')))) return mvCapture('follow');
  mvIdle();
}
async function mvAsk(raw, opts = {}) {
  if (!String(raw || '').trim()) return;
  const text = wakeStrip(raw, MV.words);
  if (!text) { $('mb-q').value = ''; return mvCapture('again'); }      // samo "Hej Mochi" -> slucham pytania
  if (opts.voice && MV.why === 'follow' && MV_END.test(text)) { $('mb-q').value = ''; mvTone('end'); return mvIdle('Koniec rozmowy.'); }
  mvStatus('thinking');
  const h = {q: text, a: null};
  MV.hist.push(h); MV.hist = MV.hist.slice(-6); mvRenderChat();
  $('mb-q').value = '';
  const r = await api('/api/command', {text, speak: mbPrefs().home});
  h.a = (r && r.reply) || (r && r.error) || 'Brak odpowiedzi';
  mvSaveChat(); mvRenderChat();
  mvSay(r && r.reply, () => mvAfter(r && r.reply, !!opts.voice));
}
function mvCapture(why) {           // why: tap | wake | again | follow
  if (why !== 'again') MV.tries = 0;
  MV.why = why === 'again' ? (MV.why || 'tap') : why;
  mvStopSpeaking();
  if (['hub', 'gemini'].includes(mbPrefs().stt)) return mvHubListen(why);
  return mvListen(why);
}
function mvStopListening() {        // drugie dotkniecie mikrofonu: koniec mowienia teraz
  MV.tries = 9;
  if (MV.rec) { try { MV.rec.stop(); } catch (e) { /* juz stoi */ } return; }
  if (MV.mode === 'cmd') {           // DomHub: to, co juz slychac, jest pytaniem
    mvHold();
    const q = MV.partial;
    MV.partial = '';
    if (q) { mvTone('done'); mvAsk(q, {voice: true}); } else mvIdle();
  }
}

/* pytanie przez rozpoznawanie mowy przegladarki (Google albo na telefonie) */
function mvListen(why, noTrack) {   // noTrack: zwykly mikrofon zamiast naszego strumienia
  const SR = SRClass();
  if (!SR) { toast('Ta przeglądarka nie rozpoznaje mowy — wybierz „DomHub” w ustawieniach albo wpisz pytanie.', 'err'); return mvIdle(); }
  const rec = new SR();
  MV.rec = rec;
  rec.lang = 'pl-PL'; rec.interimResults = true; rec.continuous = false; rec.maxAlternatives = 1;
  if (mbPrefs().stt === 'local') { try { rec.processLocally = true; } catch (e) { /* starsza przegladarka */ } }
  let heard = '', err = '', usedTrack = false;
  const stopT = why === 'follow' ? setTimeout(() => { try { rec.stop(); } catch (e) { /* juz stoi */ } }, 8000) : null;
  rec.onstart = () => mvStatus('listening', why === 'follow' ? 'Słucham dalej… (powiedz „dziękuję”, żeby skończyć)' : '');
  rec.onresult = (e) => {          // caly tekst od nowa (wyniki koncowe i tymczasowe po kolei), bez dopisywania
    let all = '';
    for (let k = 0; k < e.results.length; k++) all += e.results[k][0].transcript + ' ';
    heard = all.trim();
    const q = wakeStrip(heard, MV.words);
    $('mb-q').value = q;
    mvStatus('listening', q ? '„' + q + '”' : 'Słucham…');
  };
  rec.onerror = (e) => { err = e.error || 'błąd'; };
  rec.onend = () => {
    clearTimeout(stopT);
    if (MV.rec !== rec) return;
    MV.rec = null;
    if (usedTrack && !heard && ['audio-capture', 'not-allowed', 'service-not-allowed', 'aborted'].includes(err)) {
      MV.trackOk = false;           // ta przegladarka nie slucha z naszego strumienia -> zwalniamy mikrofon jak dawniej
      try { localStorage.setItem('domhub.srtrack', '0'); } catch (e) { /* bez zapisu */ }
      return mvListen(why);
    }
    // przegladarka przyjela nasz strumien, ale nic z niego nie uslyszala: ta sama proba raz na zwyklym mikrofonie
    if (usedTrack && !heard && err === 'no-speech' && why !== 'follow') return mvListen(why, true);
    const q = wakeStrip(heard, MV.words);       // Android potrafi skonczyc bez wyniku koncowego
    if (q) { MV.tries = 0; mvTone('done'); return mvAsk(q, {voice: true}); }
    // samo "Hej Mochi" (albo krotka cisza zaraz po nim) -> slucham dalej, najwyzej 2 razy
    if (why !== 'follow' && MV.tries < 2 && (heard || ((why === 'wake' || why === 'again') && err === 'no-speech'))) { MV.tries++; return mvListen('again', noTrack); }
    MV.tries = 0;
    const msg = {'not-allowed': 'Przeglądarka nie ma zgody na mikrofon (ikona kłódki obok adresu → Uprawnienia).',
      'service-not-allowed': 'Rozpoznawanie mowy jest wyłączone w przeglądarce.', 'network': 'Rozpoznawanie mowy Google potrzebuje internetu — możesz wybrać „DomHub” w ustawieniach.',
      'language-not-supported': 'Telefon nie ma polskiego pakietu mowy — wybierz Google albo DomHub.', 'audio-capture': 'Mikrofon jest zajęty przez inną aplikację.'}[err];
    if (msg) { toast(msg, 'err', true); mvTone('error'); return mvIdle(); }
    if (why === 'follow') { mvTone('end'); return mvIdle(); }          // cisza po odpowiedzi = koniec rozmowy
    if (err !== 'aborted' && (why !== 'tap' || err === 'no-speech')) { mvTone('error'); return mvIdle('Nie usłyszałem pytania.'); }
    mvIdle();
  };
  // Chrome na Androidzie nie obsluguje start(sciezka): po cichu slucha zwyklego mikrofonu, a ten trzyma nasluch "Hej Mochi"
  // -> cisza i "Nie uslyszalem pytania". Tam zawsze najpierw zwalniamy mikrofon (jak w pierwszej wersji).
  const android = /Android/i.test(navigator.userAgent || '');
  const tr = !noTrack && !android && MV.trackOk && MV.stream ? MV.stream.getAudioTracks()[0] : null;
  try {
    if (tr && tr.readyState === 'live') { mvHold(); usedTrack = true; rec.start(tr); }   // ten sam mikrofon, bez przerwy
    else { mvMicOff(); rec.start(); }
  } catch (e) {
    try { usedTrack = false; mvMicOff(); rec.start(); } catch (e2) { MV.rec = null; mvIdle(); }
  }
}

/* pytanie rozpoznawane na DomHubie: dalej ten sam strumien dzwieku, bez Google */
async function mvHubListen(why) {
  if (why !== 'wake') {
    MV.keep = MV.keep || !MV.wanted;
    mvStatus('listening', MV.ready ? '' : 'Łączę z DomHubem…');
    try {
      if (await mvStreamUp() === 'tap') { toast('Dotknij ekranu jeszcze raz, żeby włączyć mikrofon.'); return mvIdle(); }
      await mvWsReady();
    } catch (e) { mvMicError(e); return mvIdle(); }
    MV.ws.send(JSON.stringify({op: 'listen', seconds: why === 'follow' ? 8 : undefined}));
    if (why !== 'again') mvTone('wake');
  }
  MV.mode = 'cmd'; MV.partial = '';
  mvStatus('listening', why === 'follow' ? 'Słucham dalej… (powiedz „dziękuję”, żeby skończyć)' : '');
  clearTimeout(MV.hubT);
  MV.hubT = setTimeout(() => { if (MV.state === 'listening' && MV.mode === 'cmd') { mvHold(); mvTone('error'); mvIdle('DomHub nie odpowiedział.'); } }, 25000);
}
function mvHubText(text) {
  clearTimeout(MV.hubT);
  if (MV.state !== 'listening') return;
  MV.mode = 'hold'; MV.partial = '';
  const q = wakeStrip(text, MV.words);
  if (q) { mvTone('done'); return mvAsk(q, {voice: true}); }
  if (MV.why === 'follow') { mvTone('end'); return mvIdle(); }
  mvTone('error');
  mvIdle('Nie usłyszałem pytania.');
}

/* silnik "Jedno zapytanie": DomHub odsyla od razu i to, co uslyszal, i odpowiedz */
function mvHubAnswer(m) {
  clearTimeout(MV.hubT);
  MV.mode = 'hold'; MV.partial = '';
  const q = wakeStrip(m.q || '', MV.words);
  if (!q && !m.a) {
    if (MV.why === 'follow') { mvTone('end'); return mvIdle(); }
    mvTone('error');
    return mvIdle('Nie usłyszałem pytania.');
  }
  mvTone('done');
  const h = {q: q || '🎙 (nagranie)', a: m.a || ''};
  MV.hist.push(h); MV.hist = MV.hist.slice(-6); mvSaveChat(); mvRenderChat();
  $('mb-q').value = '';
  if (MV.why === 'follow' && MV_END.test(q)) { mvTone('end'); return mvIdle('Koniec rozmowy.'); }
  mvStatus('speaking');
  mvSay(m.a, () => mvAfter(m.a, true));
}
/* Gemini Live: glos odpowiedzi przychodzi kawalkami (PCM 16 bit, 24 kHz) i gra od razu, jeden za drugim */
function mvLivePlay(buf) {
  if (!MV.live || !mbPrefs().tts) return;
  const c = mvOutCtx(), a = new Int16Array(buf);
  if (!a.length) return;
  const ab = c.createBuffer(1, a.length, 24000), ch = ab.getChannelData(0);
  for (let i = 0; i < a.length; i++) ch[i] = a[i] / 32768;
  const s = c.createBufferSource();
  s.buffer = ab; s.connect(c.destination);
  const at = Math.max(c.currentTime + 0.04, MV.live.t || 0);
  s.start(at);
  MV.live.t = at + ab.duration;
  MV.live.src.push(s);
  if (MV.state !== 'speaking') mvStatus('speaking');
}
function mvLiveStop() {
  if (!MV.live) return;
  MV.live.src.forEach((s) => { try { s.stop(); } catch (e) { /* juz skonczyl */ } });
  MV.live.src = []; MV.live.t = 0;
}
function mvLiveDone(m) {
  if (!MV.live) return;
  clearTimeout(MV.hubT);
  const L = MV.live;
  L.done = true;
  const q = wakeStrip(m.q || '', MV.words);
  L.h.q = q || L.h.q; L.h.a = m.a || L.h.a || '';
  mvSaveChat(); mvRenderChat();
  const tok = MV.token;
  const left = L.t ? Math.max(0, (L.t - mvOutCtx().currentTime) * 1000) : 0;
  // bez glosu w telefonie (wylaczone czytanie) albo bez dzwieku: tekst czyta telefon jak zwykle
  if (!mbPrefs().tts || !L.src.length) {
    if (MV.why === 'follow' && MV_END.test(q)) { mvTone('end'); return mvIdle('Koniec rozmowy.'); }
    return mvSay(L.h.a, () => mvAfter(L.h.a, true));
  }
  setTimeout(() => {
    if (tok !== MV.token || MV.live !== L) return;
    MV.live = null;
    if (MV.why === 'follow' && MV_END.test(q)) { mvTone('end'); return mvIdle('Koniec rozmowy.'); }
    mvAfter(L.h.a, true);
  }, left + 150);
}

/* --- mikrofon i polaczenie z DomHubem ------------------------------------------------------------ */
function mvOutCtx() {          // dzwieki i glos Gemini Live: zwykla czestotliwosc urzadzenia (mikrofon ma osobny 16 kHz)
  if (!MV.toneCtx) MV.toneCtx = new AudioContext();
  if (MV.toneCtx.state === 'suspended') MV.toneCtx.resume().catch(() => {});
  return MV.toneCtx;
}
function mvAudio() {          // AudioContext tworzony od razu (jeszcze w dotknieciu), modul dzwieku doladowany potem
  if (MV.audioP) return MV.audioP;
  // 16 kHz od razu w przegladarce: jej resampler (filtr) jest lepszy niz usrednianie w module - czystszy dzwiek
  // dla rozpoznawania mowy. Gdy przegladarka nie pozwala (stary Firefox), zwykly kontekst i usrednianie.
  let ctx;
  try { ctx = MV.no16k ? new AudioContext() : new AudioContext({sampleRate: 16000}); } catch (e) { ctx = new AudioContext(); }
  MV.ctx = ctx;
  mvOutCtx();
  MV.audioP = (async () => {
    try {
      const v = ((document.querySelector('script[src*="panel2.js"]') || {}).src || '').split('?v=')[1] || '';
      await ctx.audioWorklet.addModule('/static/wake-worklet.js?v=' + v);
      MV.node = new AudioWorkletNode(ctx, 'domhub-pcm16');
      MV.node.port.onmessage = (e) => mvChunk(e.data);
    } catch (e) {                                      // starsza przegladarka: ScriptProcessor
      const sp = ctx.createScriptProcessor(4096, 1, 1), ratio = ctx.sampleRate / 16000;
      let pos = 0, acc = 0, n = 0, out = [];
      sp.onaudioprocess = (ev) => {
        const ch = ev.inputBuffer.getChannelData(0);
        for (let i = 0; i < ch.length; i++) {
          acc += ch[i]; n++; pos += 1;
          if (pos >= ratio) { pos -= ratio; const x = Math.max(-1, Math.min(1, acc / n)); out.push(x < 0 ? x * 32768 : x * 32767); acc = 0; n = 0; }
        }
        while (out.length >= 1600) { mvChunk(Int16Array.from(out.splice(0, 1600)).buffer); }
      };
      sp.connect(ctx.destination);                    // ScriptProcessor dziala tylko podlaczony (wyjscie to cisza)
      MV.node = sp;
    }
  })();
  return MV.audioP;
}
/* porcja 100 ms: poziom glosu (kolko przy "Mochi") i prog glosu - do DomHuba idzie dzwiek tylko, gdy ktos mowi
   (jak --vad w satelicie Wyoming), z 0,5 s zapasu przed i 1,2 s po, zeby Vosk uslyszal cale slowo i cisze za nim */
function mvChunk(buf) {
  const a = new Int16Array(buf);
  let sum = 0;
  for (let i = 0; i < a.length; i += 4) sum += a[i] * a[i];
  const rms = Math.sqrt(sum / Math.ceil(a.length / 4)) / 32768, v = MV.vad;
  const orb = $('mb-orb');
  if (orb) orb.style.setProperty('--lv', Math.min(1, rms * 14).toFixed(2));
  v.floor = rms < v.floor ? v.floor * 0.8 + rms * 0.2 : v.floor * 0.997 + rms * 0.003;
  const speech = rms > Math.max(v.floor * 2.5, 0.004);
  if (speech) v.hang = 12; else if (v.hang > 0) v.hang--;
  if (!MV.ws || MV.ws.readyState !== 1 || MV.ws.bufferedAmount > 64000) return;
  if (MV.mode === 'cmd') { MV.ws.send(buf); return; }
  if (MV.mode !== 'wake') return;
  if (v.hang > 0) {
    while (v.pre.length) MV.ws.send(v.pre.shift());
    MV.ws.send(buf);
  } else {
    v.pre.push(buf);
    if (v.pre.length > 5) v.pre.shift();
  }
}
async function mvWakeLock() {
  try { if (navigator.wakeLock && !MV.lock && !document.hidden) { MV.lock = await navigator.wakeLock.request('screen'); MV.lock.onrelease = () => { MV.lock = null; }; } } catch (e) { /* bez blokady ekranu */ }
}
function mvHold() {                 // nie wysylaj dzwieku (mikrofon zostaje)
  MV.mode = MV.mode === 'off' ? 'off' : 'hold';
  if (MV.ws && MV.ws.readyState === 1) MV.ws.send(JSON.stringify({op: 'pause'}));
}
function mvMicOff() {               // zwolnij mikrofon (Android nie daje go dwom naraz; w tle i tak odciety)
  mvHold();
  if (MV.src) { try { MV.src.disconnect(); } catch (e) { /* juz odlaczone */ } MV.src = null; }
  if (MV.stream) { MV.stream.getTracks().forEach((t) => t.stop()); MV.stream = null; }
}
function mvStreamDown() {
  mvMicOff();
  MV.mode = 'off'; MV.ready = false;
  if (MV.ws) { const ws = MV.ws; MV.ws = null; ws.close(); }
  if (MV.lock) { MV.lock.release().catch(() => {}); MV.lock = null; }
  const orb = $('mb-orb');
  if (orb) orb.style.setProperty('--lv', 0);
}
async function mvStreamUp() {       // mikrofon + polaczenie; 'tap', gdy przegladarka chce dotkniecia
  if (!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia)) throw new Error('nomic');
  await mvAudio();
  if (MV.ctx.state === 'suspended') await MV.ctx.resume().catch(() => {});
  if (MV.ctx.state === 'suspended') return 'tap';
  if (!MV.stream) {
    const st = await navigator.mediaDevices.getUserMedia({audio: {channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true}});
    if (MV.stream) st.getTracks().forEach((t) => t.stop());
    else {
      try { MV.src = MV.ctx.createMediaStreamSource(st); } catch (e) {
        if (MV.no16k || MV.ctx.sampleRate === 48000 || MV.ctx.sampleRate === 44100) throw e;
        // przegladarka nie laczy mikrofonu z kontekstem 16 kHz -> zwykly kontekst (modul sam zmniejszy czestotliwosc)
        MV.no16k = true; MV.audioP = null; try { MV.ctx.close(); } catch (e2) { /* juz zamkniety */ }
        await mvAudio();
        if (MV.ctx.state === 'suspended') await MV.ctx.resume().catch(() => {});
        MV.src = MV.ctx.createMediaStreamSource(st);
      }
      MV.stream = st; MV.src.connect(MV.node);
    }
  }
  if (!MV.ws) mvConnect();
  return 'ok';
}
function mvWsReady(ms) {
  return new Promise((res, rej) => {
    const t0 = Date.now();
    const tick = () => { if (MV.ready) res(); else if (Date.now() - t0 > (ms || 8000)) rej(new Error('Brak połączenia z DomHubem.')); else setTimeout(tick, 100); };
    tick();
  });
}
function mvMicError(e) {
  const denied = e && (e.name === 'NotAllowedError' || e.name === 'SecurityError');
  const nomic = e && e.message === 'nomic';
  toast(denied ? 'Bez zgody na mikrofon to nie zadziała (kłódka obok adresu → Uprawnienia → Mikrofon).'
    : nomic ? 'Ta przeglądarka nie daje dostępu do mikrofonu (potrzebne połączenie https).' : 'Mikrofon: ' + (e && e.message || e), 'err', true);
}
function mvReconnect() {            // nowa czulosc / sposob rozpoznawania -> nowe polaczenie z innymi ustawieniami
  if (!MV.ws) return;
  const ws = MV.ws; MV.ws = null; MV.ready = false; ws.close();
  if (MV.wanted && MV.state === 'idle') mvWakeResume();
}
function mvConnect() {
  const p = mbPrefs();
  const ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws/wake?level=' +
    encodeURIComponent(p.level) + '&stt=' + (p.stt === 'hub' || p.stt === 'gemini' ? p.stt : 'browser') + (p.home ? '&home=1' : ''));
  ws.binaryType = 'arraybuffer';
  MV.ws = ws; MV.ready = false;
  ws.onmessage = (ev) => {
    if (MV.ws !== ws) return;
    if (ev.data instanceof ArrayBuffer) return mvLivePlay(ev.data);      // glos odpowiedzi Gemini Live (PCM 24 kHz)
    let m = {};
    try { m = JSON.parse(ev.data); } catch (e) { return; }
    if (m.ev === 'ready') {
      MV.retry = 0; MV.ready = true; MV.words = m.words || [];
      if ((typeof m.gemini === 'boolean' && MV.gemini !== m.gemini) || MV.engine !== m.engine) { MV.gemini = m.gemini; MV.engine = m.engine; mvSttHelp(); }
      if (MV.mode !== 'cmd') ws.send(JSON.stringify({op: 'pause'}));
      if (MV.state === 'idle' && MV.wanted && !document.hidden) mvWakeResume();
    } else if (m.ev === 'wake') {
      if (MV.state !== 'idle') { ws.send(JSON.stringify({op: 'pause'})); return; }
      mvTone('wake');
      MV.tries = 0; MV.why = 'wake';
      if (m.listen) return mvHubListen('wake');      // DomHub rozpoznaje juz pytanie z tego samego strumienia
      mvHold();
      mvStatus('listening');
      setTimeout(() => { if (MV.state === 'listening' && !MV.rec) mvListen('wake'); }, 230);   // po sygnale, zeby go nie nagrac
    } else if (m.ev === 'dup') {
      mvFlash('„Hej Mochi” usłyszał też głośnik w domu — odpowiada on.', 4000);
    } else if (m.ev === 'partial') {
      if ((MV.mode === 'cmd' && MV.state === 'listening') || (MV.live && !MV.live.done)) {
        MV.partial = wakeStrip(m.text, MV.words);
        if (MV.live && !MV.live.done) { MV.live.h.q = MV.partial || '…'; mvRenderChat(); return; }
        $('mb-q').value = MV.partial; mvStatus('listening', MV.partial ? '„' + MV.partial + '”' : '');
      }
    } else if (m.ev === 'text') {
      if (MV.mode === 'cmd' || MV.state === 'listening') mvHubText(m.text || '');
    } else if (m.ev === 'answer') {
      if (MV.mode === 'cmd' || MV.state === 'listening') mvHubAnswer(m);
    } else if (m.ev === 'live_start') {              // Gemini Live: pytanie skonczone, odpowiedz zaraz poplynie
      clearTimeout(MV.hubT);
      MV.mode = 'hold';
      mvTone('done');
      mvStatus('thinking');
      const h = {q: MV.partial || '…', a: null};
      MV.live = {t: 0, src: [], h, done: false};
      MV.hist.push(h); MV.hist = MV.hist.slice(-6); mvRenderChat();
      MV.hubT = setTimeout(() => { if (MV.live && !MV.live.done && MV.state !== 'idle') { mvLiveStop(); mvTone('error'); mvIdle('Gemini nie odpowiedziało.'); } }, 25000);
    } else if (m.ev === 'live_out') {
      if (MV.live) { MV.live.h.a = m.text; mvRenderChat(); }
    } else if (m.ev === 'live_done') {
      mvLiveDone(m);
    } else if (m.ev === 'live_end') {
      if (MV.live && !MV.live.done && MV.state === 'thinking') { mvLiveStop(); mvIdle(m.why ? 'Rozmowa przerwana: ' + m.why : ''); }
    } else if (m.ev === 'error') {
      toast('Nasłuch: ' + m.error, 'err', true);
      if (MV.state === 'listening') { MV.mode = 'off'; mvIdle(); }
      mvWakeToggle(false);
      mvWakeLabel('niedostępny: ' + m.error);
    }
  };
  ws.onclose = () => {
    if (MV.ws !== ws) return;
    MV.ws = null; MV.ready = false;
    if (MV.mode === 'cmd' && MV.state === 'listening') { MV.mode = 'hold'; mvIdle('Przerwane połączenie z DomHubem.'); }
    if (!MV.wanted) return;
    MV.retry = Math.min((MV.retry || 0) + 1, 6);
    mvWakeLabel('brak połączenia z DomHubem — ponawiam…');
    setTimeout(() => { if (MV.wanted && !MV.ws) { mvConnect(); } }, 1000 * Math.pow(2, MV.retry - 1));
  };
}
async function mvWakeResume() {
  if (!MV.wanted || document.hidden || MV.state !== 'idle') return;
  mvWakeLock();
  try {
    const r = await mvStreamUp();
    if (r === 'tap') {                               // przegladarka chce dotkniecia przed wlaczeniem dzwieku
      mvWakeLabel('dotknij ekranu, aby wznowić nasłuch');
      document.addEventListener('pointerdown', () => mvWakeResume(), {once: true});
      return;
    }
    if (!MV.ready || !MV.wanted || MV.state !== 'idle') return;          // po "ready" wroci tutaj
    MV.vad.hang = 0; MV.vad.pre = [];
    MV.mode = 'wake';
    MV.ws.send(JSON.stringify({op: 'resume'}));
    mvWakeLabel(mvWaitLabel());
  } catch (e) {
    mvMicError(e);
    mvWakeToggle(false);
  }
}
function mvWakeToggle(on, auto) {
  if (on && !(navigator.mediaDevices && navigator.mediaDevices.getUserMedia)) { mvMicError(new Error('nomic')); on = false; }
  MV.wanted = !!on;
  if (!auto) mbSet('wake', MV.wanted);
  const b = $('mb-wake');
  if (b) { b.setAttribute('aria-pressed', String(MV.wanted)); b.querySelector('.switch').classList.toggle('on', MV.wanted); }
  if (MV.wanted) {
    if (!auto) {                      // dotkniecie odblokowuje dzwiek i mowe (pozniej bez dotkniecia)
      mvAudio();
      if (window.speechSynthesis) speechSynthesis.speak(new SpeechSynthesisUtterance(''));
    }
    mvWakeLabel('włączam…');
    mvWakeResume();
  } else {
    if (MV.state === 'idle' || MV.mode !== 'cmd') { MV.keep = false; mvStreamDown(); }
    if (MV.state === 'idle') mvStatus('idle');
  }
}

function renderMobile() {
  if (!S.mobile || !$('mb-dyn')) return;
  mvOnState(S.state);
  if (S.mbHold && Date.now() < S.mbHold) return;      // nie przerysowuj pod palcem przesuwajacym suwak
  const s = S.state || {}, w = s.weather, bulbs = byKind('bulb'), plugs = byKind('switch'), on = bulbs.some((e) => e.on);
  const ee = $('mb-eng');
  if (ee && document.activeElement !== ee && s.voice && s.voice.engine && s.voice.engine.engine) ee.value = s.voice.engine.engine;
  $('mb-wx').textContent = w ? w.icon + ' ' + w.temp + '°' : '';
  $('mb-conn').classList.toggle('ok', S.connected);
  let h = '<section class="mb-card"><h3>💡 Światła<span class="r">' + bulbs.filter((e) => e.on).length + ' z ' + bulbs.length + '</span></h3>';
  if (bulbs.length) {
    h += '<button class="big-btn sw-btn mb-master ' + (on ? 'is-on' : 'is-off') + '" data-a="mb-lights">' + (on ? '🌙 Zgaś wszystkie' : '💡 Zapal wszystkie') + '</button>';
    h += bulbs.map((e) => '<div class="mb-dev' + (e.online ? '' : ' offline') + '"><div class="mb-row"><span class="dev-ico' + (e.on ? ' on' : '') + '">' + I.bulb + '</span>' +
      '<span class="mb-name">' + esc(e.name) + '<small>' + esc(devStatus(e)) + '</small></span><button class="switch' + (e.on ? ' on' : '') + '" data-a="toggle" data-id="' +
      esc(e.id) + '" aria-label="Przełącz"></button></div>' +
      (e.on && e.brightness !== null && e.brightness !== undefined ? '<input type="range" class="mb-bri bri" min="1" max="100" value="' + e.brightness + '" data-a="bri" data-id="' + esc(e.id) +
        '" style="--v:' + e.brightness + '%" aria-label="Jasność">' : '') +
      '<div class="mb-presets">' + lightChips(e, []).map((p) => '<button class="chip" data-a="preset" data-p="' + esc(p.id) + '" data-t="' + esc(e.id) + '">' +
        p.e + ' ' + esc(p.n) + '</button>').join('') + '<button class="chip" data-a="dev-open" data-id="' + esc(e.id) + '">⚙ Ustawienia</button></div></div>').join('');
    h += '<div class="mb-presets">' + ['jasno', 'cieple', 'relaks', 'noc'].map(presetById).filter(Boolean).map((p) =>
      '<button class="chip" data-a="preset" data-p="' + p.id + '" data-t="bulbs">' + p.e + ' ' + esc(p.n) + '</button>').join('') + '</div>';
  } else h += '<p class="muted">Brak żarówek.</p>';
  h += '</section>';
  if (plugs.length) {
    h += '<section class="mb-card"><h3>🔌 Gniazdka<span class="r">' + plugs.filter((e) => e.on).length + ' włączonych</span></h3>' + plugs.map((e) =>
      '<div class="mb-dev' + (e.online ? '' : ' offline') + '"><div class="mb-row"><span class="dev-ico plug' + (e.on ? ' on' : '') + '">' + I.plug + '</span><span class="mb-name">' +
      esc(e.name) + '<small>' + esc(e.online ? (e.on ? 'włączone' : 'wyłączone') : offText(e)) + (e.power_w ? ' · ' + fmt(e.power_w, e.power_w < 10 ? 1 : 0) + ' W' : '') +
      '</small></span><button class="switch teal' + (e.on ? ' on' : '') + '" data-a="toggle" data-id="' + esc(e.id) + '" aria-label="Przełącz"></button></div></div>').join('') + '</section>';
  }
  const est = s.estimates || [];
  h += '<section class="mb-card"><h3>🧺 Bez czujnika<span class="r"><button class="btn small" data-a="est-open">⚙ Szacunki</button></span></h3>' +
    (est.length ? est.map(estRowHtml).join('') : '<p class="muted small">Pralka, zmywarka, router… — dodaj szacowane zużycie, a trafi do statystyk i arkusza.</p>') + '</section>';
  h += '<section class="mb-card"><button class="btn primary mb-add" data-a="add-dev">➕ Dodaj urządzenie</button>' +
    '<p class="muted small">' + (s.tuya_auto ? 'Sparuj nowe urządzenie w aplikacji Smart Life — pojawi się tu samo w ciągu ok. minuty.'
      : 'Najpierw raz połącz DomHub z aplikacją Smart Life — potem nowe urządzenia dodają się same.') + '</p></section>';
  if (s.energy) {
    const k = s.costs || {}, sm = S.summary || {};
    h += '<section class="mb-card"><h3>⚡ Prąd</h3><div class="mb-vals"><div><b>' + fmt(s.energy.power_w) + ' W</b><span>teraz</span></div>' +
      '<div><b>' + fmt(sm.today_kwh, 2) + ' kWh</b><span>dziś</span></div>' +
      (k.today ? '<div><b>' + zl(k.today.zl) + '</b><span>dziś</span></div><div><b>' + zl(k.month.zl) + '</b><span>ten miesiąc</span></div>' : '') + '</div></section>';
  }
  const tms = s.timers || [];
  if (tms.length) h += '<section class="mb-card"><h3>⏲️ Minutniki</h3>' + tms.map((t) => '<div class="mb-row"><span class="mb-name">' + esc(t.label) + '</span><b>' +
    '<span class="js-tm" data-rem="' + t.remaining + '" data-p="' + (t.paused ? 1 : 0) + '">' + mmss(t.remaining) + '</span></b><button class="btn small danger" data-a="tm" data-op="cancel" data-t="' + t.id + '">✕</button></div>').join('') + '</section>';
  $('mb-dyn').innerHTML = (typeof mobileTop3 === 'function' ? mobileTop3(s) : '') + h;
  if (typeof mobileCards3 === 'function') $('mb-dyn3').innerHTML = mobileCards3(s);
}

/* --- wlasne tryby swiatla i ustawienia domyslne zarowek ------------------------------------ */
/* Wlasne tryby (panel.json -> presets, id "u_...") dopisujemy do tablicy PRESETS z panel.js, wiec od razu dzialaja
   wszedzie: szybkie tryby w module swiatla, "Szybkie tryby", przycisk "Tryb swiatla", widok na telefon. */
function syncCustomPresets(p) {
  for (let i = PRESETS.length - 1; i >= 0; i--) if (String(PRESETS[i].id).startsWith('u_')) PRESETS.splice(i, 1);
  const off = PRESETS.findIndex((x) => x.id === 'off');
  const add = ((p && p.presets) || []).filter((x) => x && x.v);
  PRESETS.splice(off >= 0 ? off : PRESETS.length, 0, ...add);
}
const LIGHT_EMOJI = ['⭐', '💡', '☀️', '🕯️', '📖', '🛋️', '🎬', '🌙', '🌅', '🔥', '❄️', '❤️', '🌿', '💜', '🧘', '🍽️'];
function tempLabel(t) { return t <= 12 ? 'najcieplejsza' : t < 40 ? 'ciepła' : t < 60 ? 'neutralna' : t < 88 ? 'chłodna' : 'najzimniejsza'; }
function lightSummary(v) {
  if (!v) return 'jak ostatnio świeciła';
  return (v.brightness ? v.brightness + '% · ' : '') + (v.color ? 'kolor' : v.temp !== undefined && v.temp !== null ? 'barwa ' + tempLabel(v.temp) : '');
}
function sameLight(a, b) {
  return a && b && Number(a.brightness || 0) === Number(b.brightness || 0) &&
    String(a.color || '') === String(b.color || '') && (a.color ? true : Number(a.temp ?? -1) === Number(b.temp ?? -1));
}
const lightPresets = () => PRESETS.filter((p) => p.v && p.v.on !== false && (p.v.brightness || p.v.temp !== undefined || p.v.color));
async function savePanelPresets(list) {
  S.panel.presets = list;
  if (S.draft) S.draft.presets = clone(list);
  const res = await api('/api/panel', S.panel, 'PUT');
  if (res && res.ok && res.panel) S.panel.presets = res.panel.presets;
  syncCustomPresets(S.panel);
  renderBodies(true);
  return res;
}

async function openLightModes(msg) {
  S.popup = null;                       // okno urzadzenia nie moze nadpisac tego okna przy odswiezeniu
  const bulbs = byKind('bulb');
  const custom = (S.panel.presets || []);
  const opt = (e) => {
    const d = e.default, match = d ? lightPresets().filter((p) => !p.dev || p.dev === e.id).find((p) => sameLight(p.v, d)) : null;
    let o = '<option value="">— jak ostatnio świeciła —</option>' + lightPresets().filter((p) => !p.dev || p.dev === e.id).map((p) => '<option value="' + esc(p.id) + '"' +
      (match && match.id === p.id ? ' selected' : '') + '>' + esc(p.e + ' ' + p.n + ' (' + lightSummary(p.v) + ')') + '</option>').join('');
    if (d && !match) o += '<option value="__cur" selected>' + esc('Własne: ' + (d.name ? d.name + ' — ' : '') + lightSummary(d)) + '</option>';
    return o;
  };
  let h = (msg || '') + '<div class="info-box">Tryb to zapisane światło: jasność i barwa (albo kolor). Tutaj są tryby dla wszystkich żarówek; jedną żarówkę ' +
    '(jej domyślne i tryby tylko dla niej) ustawisz też przyciskiem ⚙ na jej module. Ustawienie domyślne żarówka dostaje przy każdym ' +
    'zapaleniu — z panelu, telefonu, głosem i minutnikiem.</div>';
  h += '<h4>Domyślnie po zapaleniu</h4>';
  h += bulbs.length ? '<div class="def-list">' + bulbs.map((e) => '<div class="def-row"><b>' + esc(e.name) + '</b><select data-defsel="' + esc(e.id) + '">' + opt(e) +
    '</select><label class="def-pow"><input type="checkbox" data-defpow="' + esc(e.id) + '"' + (e.default_power ? ' checked' : '') + '> także po włączeniu prądu przełącznikiem</label></div>').join('') + '</div>'
    : '<p class="muted">Brak żarówek.</p>';
  h += '<h4>Twoje tryby</h4><div class="my-modes">' + (custom.length ? custom.map((p) => '<div class="mm-row"><span class="e" style="background:' + esc(p.c) + '33">' + esc(p.e) +
    '</span><span class="mm-t"><b>' + esc(p.n) + '</b><small>' + esc(lightSummary(p.v)) + (p.dev ? ' · tylko ' + esc((resolve(p.dev) || {name: 'jednej żarówki'}).name) : '') + '</small></span>' +
    '<button class="btn small" data-mm-try="' + esc(p.id) + '">Wypróbuj</button><button class="btn small" data-mm-edit="' + esc(p.id) + '">Edytuj</button>' +
    '<button class="btn small danger" data-mm-del="' + esc(p.id) + '">Usuń</button></div>').join('') : '<p class="muted">Nie masz jeszcze własnych trybów.</p>') + '</div>';
  showModal('Tryby i domyślne światła', h, '<button class="btn" id="mm-new">+ Nowy tryb</button><span style="flex:1"></span>' +
    '<button class="btn" data-close>Zamknij</button><button class="btn primary" id="def-save">Zapisz domyślne</button>');
  $('mm-new').onclick = () => nav(openPresetEdit, null);
  $('modal-body').onclick = async (ev) => {
    const ed = ev.target.closest('[data-mm-edit]'), del = ev.target.closest('[data-mm-del]'), tr = ev.target.closest('[data-mm-try]');
    if (ed) return nav(openPresetEdit, custom.find((p) => p.id === ed.dataset.mmEdit));
    if (tr) { const p = presetById(tr.dataset.mmTry); if (p) (p.dev ? setDevice(p.dev, p.v) : setLights('bulbs', p.v)); return; }
    if (del) {
      const id = del.dataset.mmDel;
      return confirmBox('Usunąć tryb „' + ((custom.find((p) => p.id === id) || {}).n || '') + '”?', async () => {
        for (const pg of S.panel.pages) for (const m of pg.modules) if (Array.isArray(m.config.list)) m.config.list = m.config.list.filter((x) => x !== id);
        await savePanelPresets(custom.filter((p) => p.id !== id));
        openLightModes();
      });
    }
  };
  $('def-save').onclick = async () => {
    const body = {};
    document.querySelectorAll('[data-defsel]').forEach((sel) => {
      const id = sel.dataset.defsel, e = resolve(id), pow = document.querySelector('[data-defpow="' + CSS.escape(id) + '"]').checked;
      if (sel.value === '__cur') { body[id] = {default_power: pow}; return; }
      const p = sel.value ? presetById(sel.value) : null;
      body[id] = {default: p ? Object.assign({}, p.v, {name: p.n}) : null, default_power: pow};
      if (!e) delete body[id];
    });
    const res = await api('/api/devices/prefs', body, 'PUT');
    toast(res.ok ? 'Zapisano ustawienia domyślne' : 'Błąd: ' + (res.error || ''), res.ok ? '' : 'err');
    if (res.ok) closeModal();
    refresh();
  };
}

function openPresetEdit(p, opts = {}) {
  S.popup = null;                       // okno urzadzenia nie moze nadpisac tego okna przy odswiezeniu
  const isNew = !p, bulbs = byKind('bulb');
  const dev = p ? p.dev || '' : opts.dev || '', devE = dev ? resolve(dev) : null;   // tryb tylko tej zarowki
  const v = p ? Object.assign({}, p.v) : Object.assign({brightness: 100, temp: 0}, opts.v || {});
  let mode = v.color ? 'color' : 'white';
  const st = {n: p ? p.n : 'Mój tryb ' + ((S.panel.presets || []).length + 1), e: p ? p.e : '⭐', bri: v.brightness || 100, temp: v.temp ?? 0, color: v.color || '#ffb547'};
  const draw = () => {
    let h = '<div class="form">' +
      '<label for="pe-n">Nazwa</label><input type="text" id="pe-n" data-osk value="' + esc(st.n) + '" maxlength="24">' +
      '<label>Ikona</label><div class="pe-emoji">' + LIGHT_EMOJI.map((x) => '<button type="button" class="chip' + (x === st.e ? ' on' : '') + '" data-pe-e="' + x + '">' + x + '</button>').join('') + '</div>' +
      '<label>Rodzaj</label><div class="seg pe-mode"><button type="button" data-pe-m="white"' + (mode === 'white' ? ' class="on"' : '') + '>Biel (barwa)</button>' +
      '<button type="button" data-pe-m="color"' + (mode === 'color' ? ' class="on"' : '') + '>Kolor</button></div>' +
      '<label for="pe-bri">Jasność</label><div class="rng"><input type="range" class="bri" id="pe-bri" min="1" max="100" value="' + st.bri + '" style="--v:' + st.bri +
      '%"><output>' + st.bri + '%</output></div>';
    if (mode === 'white') h += '<label for="pe-tmp">Barwa</label><div class="rng"><input type="range" class="tmp" id="pe-tmp" min="0" max="100" value="' + st.temp +
      '"><output>' + tempLabel(st.temp) + '</output></div><span></span><div class="help">W lewo cieplej (żółte światło), w prawo zimniej (białe).</div>';
    else h += '<label>Kolor</label><div class="swatches pe-sw" style="--sw:6">' + SWATCHES.map((s) => '<button type="button" data-pe-c="' + s + '" style="background:' + s + '"' +
      (s === st.color ? ' class="cur"' : '') + '></button>').join('') + '</div>';
    h += (bulbs.length ? '<label for="pe-from">Weź z żarówki</label><div class="pe-from"><select id="pe-from"><option value="">— wybierz —</option>' +
      bulbs.map((e) => '<option value="' + esc(e.id) + '">' + esc(e.name + (e.on ? ' (' + lightSummary({brightness: e.brightness, temp: e.mode === 'colour' ? null : e.temp, color: e.mode === 'colour' ? e.color : null}) + ')' : ' (zgaszona)')) +
      '</option>').join('') + '</select></div>' : '') +
      (dev ? '<label>Gdzie</label><div class="help" style="margin:0">Tylko przy żarówce <b>' + esc(devE ? devE.name : dev) + '</b>: na jej module i w jej ustawieniach.</div>' +
        '<label for="pe-def">Domyślne</label><select id="pe-def"><option value="">— nie zmieniaj —</option><option value="' + esc(dev) + '">ustaw jako domyślne tej żarówki</option></select>'
      : '<label for="pe-show">Szybkie tryby</label><label class="chk"><input type="checkbox" id="pe-show"' + (isNew ? ' checked' : '') + '> pokaż w modułach światła i „Szybkie tryby”</label>' +
      '<label for="pe-def">Domyślne</label><select id="pe-def"><option value="">— nie zmieniaj —</option><option value="bulbs">ustaw jako domyślne dla wszystkich żarówek</option>' +
      bulbs.map((e) => '<option value="' + esc(e.id) + '">ustaw jako domyślne: ' + esc(e.name) + '</option>').join('') + '</select>') +
      '</div><div id="pe-msg"></div>' + oskHtml();
    showModal((isNew ? 'Nowy tryb' : 'Edytuj tryb') + ' światła' + (devE ? ' · ' + devE.name : ''), h, '<button class="btn" id="pe-try">💡 Wypróbuj</button><span style="flex:1"></span>' +
      '<button class="btn" data-close>Anuluj</button><button class="btn primary" id="pe-save">Zapisz tryb</button>');
    oskBind($('modal-body'), true);
    const body = $('modal-body');
    body.oninput = (ev) => {
      const el = ev.target;
      if (el.id === 'pe-bri') { st.bri = Number(el.value); el.style.setProperty('--v', el.value + '%'); el.nextElementSibling.textContent = el.value + '%'; }
      if (el.id === 'pe-tmp') { st.temp = Number(el.value); el.nextElementSibling.textContent = tempLabel(st.temp); }
      if (el.id === 'pe-n') st.n = el.value;
    };
    body.onclick = (ev) => {
      const e1 = ev.target.closest('[data-pe-e]'), m1 = ev.target.closest('[data-pe-m]'), c1 = ev.target.closest('[data-pe-c]');
      if (e1) { st.e = e1.dataset.peE; st.n = $('pe-n').value; draw(); }
      if (m1) { mode = m1.dataset.peM; st.n = $('pe-n').value; draw(); }
      if (c1) { st.color = c1.dataset.peC; st.n = $('pe-n').value; draw(); }
    };
    if ($('pe-from')) $('pe-from').onchange = () => {
      const e = resolve($('pe-from').value);
      if (!e) return;
      st.n = $('pe-n').value;
      if (e.brightness) st.bri = e.brightness;
      if (e.mode === 'colour' && e.color) { mode = 'color'; st.color = e.color; } else { mode = 'white'; if (e.temp !== null && e.temp !== undefined) st.temp = e.temp; }
      draw();
    };
    const value = () => mode === 'color' ? {on: true, brightness: st.bri, color: st.color} : {on: true, brightness: st.bri, temp: st.temp};
    const back = () => (S.nav.length > 1 ? navBack() : dev ? navRoot(openDevice, dev) : navRoot(openLightModes));
    $('pe-try').onclick = () => (dev ? setDevice(dev, value()) : setLights('bulbs', value()));
    $('pe-save').onclick = async () => {
      const name = $('pe-n').value.trim() || 'Mój tryb';
      const list = (S.panel.presets || []).slice();
      const id = p ? p.id : 'u_' + Date.now().toString(36);
      const item = {id, n: name, e: st.e, c: mode === 'color' ? st.color : '#ffb547', v: value()};
      if (dev) item.dev = dev;
      const i = list.findIndex((x) => x.id === id);
      if (i >= 0) list[i] = item; else list.push(item);
      if ($('pe-show') && $('pe-show').checked) {
        for (const pg of S.panel.pages) for (const m of pg.modules) {
          if ((m.type === 'light' || m.type === 'scenes') && Array.isArray(m.config.list) && !m.config.list.includes(id)) {
            const k = m.config.list.indexOf('off');
            if (k >= 0) m.config.list.splice(k, 0, id); else m.config.list.push(id);
          }
        }
      }
      const def = $('pe-def').value;
      const res = await savePanelPresets(list);
      if (!res || !res.ok) { $('pe-msg').innerHTML = '<div class="err-box">' + esc((res && res.error) || 'Błąd zapisu') + '</div>'; return; }
      if (def) {
        const ids = def === 'bulbs' ? bulbs.map((e) => e.id) : [def], body = {};
        ids.forEach((x) => { body[x] = {default: Object.assign({}, item.v, {name: item.n})}; });
        await api('/api/devices/prefs', body, 'PUT');
        await refresh();
      }
      toast('Zapisano tryb „' + name + '”' + (def ? ' i ustawiono jako domyślny' : ''));
      back();
    };
  };
  draw();
}

/* Okno urzadzenia (⚙ na module zarowki, przytrzymanie kafla): profil tego urzadzenia - domyslne swiatlo po zapaleniu,
   wlasne tryby tylko tej zarowki, nazwa i pokoj dla glosu, ochrona. Ogolne tryby (dla wszystkich) zostaja w
   ⚙ -> Tryby i domyslne swiatla. */
function curLight(e) { return {brightness: e.brightness, temp: e.mode === 'colour' ? null : e.temp, color: e.mode === 'colour' ? e.color : null}; }
function defaultOptions(e) {
  const d = e.default, all = lightPresets(), own = all.filter((p) => p.dev === e.id), gen = all.filter((p) => !p.dev);
  const match = d ? (own.concat(gen)).find((p) => sameLight(p.v, d)) : null;
  const o = (p) => '<option value="' + esc(p.id) + '"' + (match && match.id === p.id ? ' selected' : '') + '>' + esc(p.e + ' ' + p.n + ' (' + lightSummary(p.v) + ')') + '</option>';
  let h = '<option value="">— jak ostatnio świeciła —</option>';
  if (d && !match) h += '<option value="__keep" selected>' + esc('⭐ ' + (d.name ? d.name + ' — ' : 'Własne — ') + lightSummary(d)) + '</option>';
  if (e.on) h += '<option value="__now">' + esc('💡 Obecne światło: ' + lightSummary(curLight(e))) + '</option>';
  if (own.length) h += '<optgroup label="Tryby tej żarówki">' + own.map(o).join('') + '</optgroup>';
  h += '<optgroup label="Wszystkie tryby">' + gen.map(o).join('') + '</optgroup>';
  return h;
}
function deviceProfileHtml(e) {
  let h = '<div class="dev-prof" id="dev-prof">';
  if (e.kind === 'bulb') {
    const own = (S.panel.presets || []).filter((p) => p.dev === e.id);
    h += '<h4 class="sub">Domyślne tej żarówki</h4><div class="form">' +
      '<label for="dp-def">Po zapaleniu</label><select id="dp-def">' + defaultOptions(e) + '</select>' +
      '<span></span><label class="chk"><input type="checkbox" id="dp-pow"' + (e.default_power ? ' checked' : '') + '> także po włączeniu prądu (wyłącznikiem na ścianie)</label>' +
      '<div class="help">Żarówka dostaje to światło przy każdym zapaleniu: z panelu, telefonu, głosem i minutnikiem. Na module świeci jako „⭐ Domyślne”.</div></div>' +
      '<h4 class="sub">Tryby tej żarówki</h4><div class="my-modes">' + (own.length ? own.map((p) => '<div class="mm-row"><span class="e" style="background:' + esc(p.c) + '33">' + esc(p.e) +
        '</span><span class="mm-t"><b>' + esc(p.n) + '</b><small>' + esc(lightSummary(p.v)) + '</small></span>' +
        '<button class="btn small" data-dp-try="' + esc(p.id) + '">Wypróbuj</button><button class="btn small" data-dp-edit="' + esc(p.id) + '">Edytuj</button>' +
        '<button class="btn small danger" data-dp-del="' + esc(p.id) + '">Usuń</button></div>').join('')
        : '<p class="muted small">Brak — dodaj tryb, który ma być tylko przy tej żarówce (pokaże się na jej module, nie przy innych).</p>') +
      '<div class="def-btns"><button class="btn small" data-dp-new="1">＋ Nowy tryb dla tej żarówki</button>' +
      (e.on ? '<button class="btn small" data-dp-snap="1">⭐ Zapisz obecne światło jako tryb</button>' : '') + '</div></div>';
  }
  h += '<h4 class="sub">Nazwa i ochrona</h4><div class="form">' +
    '<label for="dp-name">Nazwa</label><input type="text" id="dp-name" data-osk value="' + esc(e.name) + '" maxlength="40">' +
    '<label for="dp-room">Pokój</label><input type="text" id="dp-room" data-osk value="' + esc(e.room || '') + '" placeholder="np. Pokój" maxlength="30">' +
    '<span></span><div class="help">Nazwą i pokojem mówisz do Mochi: „zgaś ' + esc((e.name || '').toLowerCase()) + '”, „zgaś światło w pokoju”.</div>' +
    '<label for="dp-prot">Ochrona</label><select id="dp-prot">' + PROTECT.map(([k, l]) => '<option value="' + k + '"' + (k === e.protect ? ' selected' : '') + '>' + esc(l) + '</option>').join('') + '</select>' +
    '<span></span><div class="help">„Pytaj” działa też głosem: Mochi najpierw zapyta „Czy na pewno…?” i przełączy dopiero po „tak”.</div></div>' + oskHtml() + '</div>';
  return h;
}
function deviceProfileFoot(e) {
  return (e.kind === 'bulb' ? '<button class="btn" id="dp-modes">💡 Wszystkie tryby…</button>' : '') + '<span style="flex:1"></span>' +
    '<button class="btn" data-close>Zamknij</button><button class="btn primary" id="dp-save">Zapisz</button>';
}
function deviceProfileBind(e) {
  const box = $('dev-prof');
  if (!box) return;
  oskBind(box, true);
  box.addEventListener('click', async (ev) => {
    const tr = ev.target.closest('[data-dp-try]'), ed = ev.target.closest('[data-dp-edit]'), del = ev.target.closest('[data-dp-del]');
    const nw = ev.target.closest('[data-dp-new]'), snap = ev.target.closest('[data-dp-snap]');
    if (tr) { const p = presetById(tr.dataset.dpTry); if (p) setDevice(e.id, p.v); return; }
    if (ed) return nav(openPresetEdit, (S.panel.presets || []).find((p) => p.id === ed.dataset.dpEdit), {dev: e.id});
    if (nw) return nav(openPresetEdit, null, {dev: e.id});
    if (snap) {
      const cur = resolve(e.id) || e;
      return nav(openPresetEdit, null, {dev: e.id, v: Object.assign({on: true}, cur.mode === 'colour' ? {brightness: cur.brightness, color: cur.color} : {brightness: cur.brightness, temp: cur.temp})});
    }
    if (del) {
      const id = del.dataset.dpDel, p = (S.panel.presets || []).find((x) => x.id === id);
      return confirmBox('Usunąć tryb „' + ((p || {}).n || '') + '”?', async () => {
        await savePanelPresets((S.panel.presets || []).filter((x) => x.id !== id));
        openDevice(e.id);
      });
    }
  });
  if ($('dp-modes')) $('dp-modes').onclick = () => nav(openLightModes);
  $('dp-save').onclick = async () => {
    const cur = resolve(e.id) || e, body = {name: $('dp-name').value.trim() || cur.name, room: $('dp-room').value.trim(), protect: $('dp-prot').value};
    if (cur.kind === 'bulb') {
      const v = $('dp-def').value;
      body.default_power = $('dp-pow').checked;
      if (v === '__now') body.default = Object.assign(curLight(cur), {name: 'Obecne'});
      else if (v !== '__keep') { const p = v ? presetById(v) : null; body.default = p ? Object.assign({}, p.v, {name: p.n}) : null; }
      if (body.default) delete body.default.on;
    }
    const res = await api('/api/devices/prefs', {[e.id]: body}, 'PUT');
    toast(res.ok ? 'Zapisano ustawienia: ' + body.name : 'Błąd zapisu: ' + (res.error || ''), res.ok ? '' : 'err');
    if (res.ok) { closeModal(); refresh(); }
  };
}

/* --- Dodawanie urzadzen: logowanie kodem QR z aplikacji Tuya (bez projektu iot.tuya.com) ------------------
   openTuya z panel.js zastapione: najpierw droga przez aplikacje (zalecana), sejf z projektem zostaje jako zapas. */
const QR_MAX_AUTO = 3;          // ile razy sam odswiezam wygasly kod QR, zanim poprosze o dotkniecie
let QR = null;                  // {timer, left, renew}
function qrStop() { if (QR) { clearInterval(QR.timer); clearTimeout(QR.poll); } QR = null; }
// Ekran DomHuba: kod QR logowania uruchomiony z telefonu (state.kiosk_qr) - pokaz go, po zalogowaniu/anulowaniu zamknij
let KQR = 0;
function kioskQr(s) {
  if (S.mobile || !S.who || !S.who.local) return;          // tylko ekran DomHuba (127.0.0.1)
  const q = s && s.kiosk_qr;
  if (q && q.ts !== KQR) {
    KQR = q.ts;
    if (S.asleep) wake(false);
    showModal('Zeskanuj kod telefonem', '<div class="qr-wrap" id="kqr"><div class="qr-img">' + (q.svg || '') + '</div><div class="qr-side">' +
      '<ol class="steps big"><li>W aplikacji <b>Smart Life</b> / <b>Tuya Smart</b> dotknij <b>+</b> (prawy górny róg) → <b>Skanuj</b>.</li>' +
      '<li>Zeskanuj ten kod i potwierdź <b>Zaloguj</b>.</li><li>Dalej prowadzi telefon.</li></ol></div></div>', '<button class="btn" data-close>Zamknij</button>');
  } else if (!q && KQR) {
    KQR = 0;
    if ($('kqr') && !$('modal').hidden) closeModal();
  }
}
async function openTuya() {
  qrStop();
  const st = await api('/api/tuya/cloud');
  if (!st.ok) return toast('Nie można wczytać ustawień: ' + (st.error || ''), 'err');
  if (st.app && st.app.logged) return tuyaAppView(st);
  if (S.mobile) return tuyaQrForm(st);               // telefon: zawsze najprostsza droga (kod QR na ekranie DomHuba)
  if (!st.configured) return tuyaStartChoice(st);
  tuyaSearchView(st, '<div class="info-box">💡 Prościej: <b>zaloguj się aplikacją Tuya kodem QR</b> — bez projektu na iot.tuya.com i bez hasła sejfu. ' +
    '<button class="btn small" id="tc-goqr">📱 Zaloguj kodem QR</button></div>');
  if ($('tc-goqr')) $('tc-goqr').onclick = () => tuyaQrForm(st);
}
function tuyaStartChoice(st) {
  let h = '<p class="lead">Jak DomHub ma pobierać klucze nowych urządzeń z chmury Tuya?</p>';
  h += '<div class="types tuya-src">' +
    '<button data-way="qr" class="rec"><span class="e">📱</span><span><b>Aplikacja Tuya — kod QR</b><span>Zalecane. Wpisujesz kod użytkownika z aplikacji i skanujesz kod QR telefonem. Bez konta developera i bez przedłużania okresu próbnego.</span></span></button>' +
    '<button data-way="vault"><span class="e">🔐</span><span><b>Projekt iot.tuya.com</b><span>Stara droga: Access ID i Secret z konta Tuya Developer, zaszyfrowane hasłem.</span></span></button>' +
    '</div>';
  showModal('Dodawanie urządzeń', h, '<button class="btn" data-close>Anuluj</button>');
  document.querySelector('#modal [data-way=qr]').onclick = () => tuyaQrForm(st);
  document.querySelector('#modal [data-way=vault]').onclick = () => tuyaChooseSource(st);
}
function tuyaQrForm(st, msg) {
  qrStop();
  let h = (msg || '') + '<div id="tuya-msg"></div>';
  h += '<ol class="steps big"><li>Otwórz na telefonie aplikację <b>Smart Life</b> albo <b>Tuya Smart</b> (tę, w której masz urządzenia).</li>' +
    '<li>Wejdź w <b>Ja</b> → <b>⚙</b> (prawy górny róg) → <b>Konto i bezpieczeństwo</b> → <b>Kod użytkownika</b> (na dole). Dotknij go, żeby skopiować.</li>' +
    '<li>Wpisz ten kod tutaj i dotknij <b>Pokaż kod QR</b>.</li></ol>';
  const phone = !!S.mobile;            // telefon: kod wklejasz tutaj, kod QR pokaze ekran DomHuba, skanujesz tym telefonem
  if (phone) h = (msg || '') + '<div id="tuya-msg"></div><p class="lead">Raz połącz DomHub z aplikacją, potem każde nowe urządzenie doda się samo.</p>' +
    '<ol class="steps big"><li>W aplikacji <b>Smart Life</b> / <b>Tuya Smart</b>: <b>Ja</b> → <b>⚙</b> → <b>Konto i bezpieczeństwo</b> → <b>Kod użytkownika</b> — dotknij, żeby skopiować.</li>' +
    '<li>Wklej kod poniżej i dotknij <b>Pokaż kod na DomHubie</b>.</li><li>Podejdź do ekranu DomHuba i zeskanuj kod tym telefonem.</li></ol>';
  h += '<div class="form"><label for="qr_code">Kod użytkownika</label><input type="text" id="qr_code"' + (phone ? '' : ' data-osk') +
    ' autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="np. a1B2c3"></div>' + (phone ? '' : oskHtml());
  if (!phone) h += '<div class="info-box small">Ta droga to logowanie, którego używa Home Assistant (oficjalny moduł Tuya od 2024 r.). ' +
    'Nie jest opisana przez Tuya dla innych programów, więc kiedyś może przestać działać — wtedy zostaje projekt iot.tuya.com. ' +
    'Sesja daje dostęp do urządzeń Twojego konta, dlatego leży tylko na tym Chromebooku (jak klucze urządzeń) i nie trafia na Dysk. ' +
    '„Wyloguj” w tym oknie ją unieważnia.</div>';
  showModal('Aplikacja Tuya — kod QR', h, '<button class="btn" id="qr-back">← Wstecz</button><span style="flex:1"></span>' +
    '<button class="btn" data-close>Anuluj</button><button class="btn primary osk-enter" id="qr-go">' + (phone ? 'Pokaż kod na DomHubie' : 'Pokaż kod QR') + '</button>');
  const body = $('modal-body');
  if (!phone) oskBind(body);
  if (phone) $('qr-back').hidden = true;
  $('qr-back').onclick = () => (st.configured ? openTuya() : tuyaStartChoice(st));
  $('qr-go').onclick = () => tuyaQrShow(st, $('qr_code').value.trim().replace(/\s+/g, ''), 0);
}
async function tuyaQrShow(st, code, renewed) {
  if (!code) { $('tuya-msg').innerHTML = tuyaError({error: 'Wpisz kod użytkownika z aplikacji.'}); return; }
  const btn = $('qr-go');
  if (btn) { btn.disabled = true; btn.textContent = 'Łączę…'; }
  const onKiosk = !!S.mobile;
  const res = await api('/api/tuya/app/start', {user_code: code, kiosk: onKiosk});
  if (!res.ok) {
    if (btn) { btn.disabled = false; btn.textContent = onKiosk ? 'Pokaż kod na DomHubie' : 'Pokaż kod QR'; }
    if ($('tuya-msg')) $('tuya-msg').innerHTML = tuyaError(res); else tuyaQrForm(st, tuyaError(res));
    return;
  }
  qrStop();
  let h = '<div class="qr-wrap"><div class="qr-img">' + (res.svg || '') + '</div><div class="qr-side">' +
    '<ol class="steps big"><li>W aplikacji dotknij <b>+</b> (prawy górny róg) → <b>Skanuj</b>.</li>' +
    '<li>Zeskanuj ten kod i potwierdź <b>Zaloguj</b> / <b>Autoryzuj</b>.</li><li>Gotowe — DomHub sam to zauważy.</li></ol>' +
    '<div class="qr-time" id="qr-time"></div><div id="tuya-msg"></div></div></div>';
  if (onKiosk) h = '<div class="ok-box">📺 <b>Kod QR jest teraz na ekranie DomHuba.</b></div><ol class="steps big">' +
    '<li>Podejdź do ekranu DomHuba.</li><li>W aplikacji dotknij <b>+</b> (prawy górny róg) → <b>Skanuj</b> i zeskanuj kod.</li>' +
    '<li>Potwierdź <b>Zaloguj</b> / <b>Autoryzuj</b>. Gotowe — ten telefon sam to zauważy.</li></ol><div class="qr-time" id="qr-time"></div><div id="tuya-msg"></div>';
  showModal('Zeskanuj kod w aplikacji Tuya', h, '<button class="btn" id="qr-back">← Wstecz</button><span style="flex:1"></span>' +
    '<button class="btn" id="qr-new">🔄 Nowy kod</button><button class="btn" id="qr-cancel">Anuluj</button>');
  QR = {left: res.seconds || 170, timer: null, poll: null};
  const tick = () => {
    if (!QR) return;
    QR.left -= 1;
    const t = $('qr-time');
    if (t) t.textContent = QR.left > 0 ? 'Kod ważny jeszcze ' + Math.floor(QR.left / 60) + ':' + String(QR.left % 60).padStart(2, '0') : 'Kod wygasł';
  };
  QR.timer = setInterval(tick, 1000);
  tick();
  const poll = async () => {
    if (!QR || $('modal').hidden) { qrStop(); api('/api/tuya/app/cancel', {}); return; }
    const p = await api('/api/tuya/app/poll');
    if (!QR) return;
    if (p.ok && p.state === 'ok') { qrStop(); return tuyaQrDone(p); }
    if (p.ok && p.state === 'expired') {
      qrStop();
      if (renewed < QR_MAX_AUTO) return tuyaQrShow(st, code, renewed + 1);       // sam pokazuje nowy kod
      return tuyaQrForm(st, '<div class="info-box">⌛ Kod QR wygasł. Dotknij <b>Pokaż kod QR</b>, gdy będziesz mieć telefon pod ręką.</div>');
    }
    if (!p.ok && $('tuya-msg')) $('tuya-msg').innerHTML = tuyaError(p);
    QR.poll = setTimeout(poll, 2500);
  };
  QR.poll = setTimeout(poll, 2500);
  $('qr-new').onclick = () => { qrStop(); tuyaQrShow(st, code, 0); };
  $('qr-back').onclick = () => { qrStop(); api('/api/tuya/app/cancel', {}); tuyaQrForm(st); };
  $('qr-cancel').onclick = () => { qrStop(); api('/api/tuya/app/cancel', {}); closeModal(); };
}
async function tuyaQrDone(p) {
  showModal('Aplikacja Tuya', '<div class="ok-box">✅ Zalogowano' + (p.user ? ' jako <b>' + esc(p.user) + '</b>' : '') + '. ' +
    '<b>Automatyczne dodawanie jest włączone.</b></div><div class="info-box busy">⏳ Pobieram listę urządzeń z konta i szukam ich w sieci domowej. To trwa do ok. 30 s…</div>', '');
  const res = await api('/api/tuya/sync', {password: ''});
  if (!res.ok) {
    const st = await api('/api/tuya/cloud');
    return tuyaAppView(st, tuyaError(res));
  }
  tuyaResult(res);
}
function tuyaAppView(st, banner) {
  const a = st.app || {}, ls = st.last_sync || {};
  let h = (banner || '') + '<div id="tuya-msg"></div>';
  h += a.auto ? '<div class="auto-on">✨ <b>Automatyczne dodawanie jest włączone</b></div>' : '<div class="info-box">Automatyczne dodawanie wyłączone — nowe urządzenia dodasz przyciskiem <b>Szukaj teraz</b>.</div>';
  h += '<ol class="steps big"><li><b>Sparuj</b> urządzenie w aplikacji na telefonie (jak zwykle).</li>' +
    (a.auto ? '<li><b>To wszystko.</b> W ciągu ok. minuty DomHub sam je znajdzie, doda kafelek i pokaże powiadomienie „Dodano: …”.</li>'
      : '<li>Dotknij <b>Szukaj teraz</b>.</li>') + '</ol>';
  h += '<div class="stat small"><div><span>Konto aplikacji</span><b>' + esc(a.user || 'zalogowane') + (a.server ? ' · ' + esc(a.server) : '') + '</b></div>' +
    '<div><span>Zalogowano</span><b>' + esc(fmtWhen(a.since)) + '</b></div>' +
    '<div><span>Ostatnie szukanie</span><b>' + (ls.at ? esc(fmtWhen(ls.at)) + ' · ' + (ls.added && ls.added.length ? 'dodano: ' + esc(ls.added.join(', ')) : 'bez nowych') : 'jeszcze nie') + '</b></div></div>';
  showModal('Dodawanie urządzeń', h, '<button class="btn" id="tc-out">Wyloguj</button><button class="btn" id="tc-autot">' +
    (a.auto ? 'Wyłącz automatyczne' : 'Włącz automatyczne') + '</button><span style="flex:1"></span>' +
    '<button class="btn" data-close>Zamknij</button><button class="btn primary" id="tc-sync">🔍 Szukaj teraz</button>');
  $('tc-autot').onclick = async () => {
    await api('/api/tuya/app/auto', {on: !a.auto});
    tuyaAppView(await api('/api/tuya/cloud'));
  };
  $('tc-out').onclick = () => confirmBox('Wylogować DomHub z aplikacji Tuya? Urządzenia zostaną, tylko nowych nie doda sam.', async () => {
    await api('/api/tuya/app/logout', {});
    openTuya();
  }, 'Wyloguj');
  $('tc-sync').onclick = async () => {
    const btn = $('tc-sync');
    btn.disabled = true; btn.textContent = 'Szukam…';
    $('tuya-msg').innerHTML = '<div class="info-box busy">⏳ Pytam chmurę Tuya o urządzenia i szukam ich w sieci domowej. To trwa do ok. 30 s…</div>';
    const res = await api('/api/tuya/sync', {password: ''});
    if (!res.ok) { btn.disabled = false; btn.textContent = '🔍 Szukaj teraz'; $('tuya-msg').innerHTML = tuyaError(res); return; }
    tuyaResult(res);
  };
}

/* --- obecnosc w domu: telefon w Wi-Fi, aktywne urzadzenia, harmonogram (app/presence.py) ------ */
const DAYS_PL = ['pn', 'wt', 'śr', 'cz', 'pt', 'sb', 'nd'];
function presenceLine() {
  const p = S.state && S.state.presence;
  if (!p || !p.configured) return 'ekran gaśnie, gdy nikogo nie ma (telefon w Wi-Fi)';
  if ((p.stale || []).length) return '⚠️ ' + p.stale.join(', ') + ': sprawdź Wi-Fi w telefonie';
  return p.home ? 'teraz: ktoś jest w domu' : 'teraz: nikogo nie ma, ekran wyłączony';
}
function presenceStatusHtml(st) {
  if (!st.configured) return '<div class="info-box">Wykrywanie jest wyłączone albo nie ma telefonu ani harmonogramu — ekran działa jak dotąd (wygaszacz, potem wyłączenie po czasie z „Ekran i wygaszacz”).</div>';
  const since = st.since ? new Date(st.since * 1000).toLocaleTimeString('pl-PL', {hour: '2-digit', minute: '2-digit'}) : '';
  const why = (st.home ? st.reasons : st.away_reasons) || [];
  const stale = (st.stale || []).length ? '<div class="err-box"><b>📱 ' + esc(st.stale.join(', ')) + ': nie widać od ponad doby, choć ktoś jest w domu.</b> ' +
    'Sprawdź, czy w telefonie jest włączone Wi-Fi (albo Bluetooth) i domowa sieć. Jeśli tak, telefon zmienił adres: usuń go z listy i wybierz ponownie. Do tego czasu nie decyduje o tym, czy ktoś jest.</div>' : '';
  return stale + '<div class="' + (st.home ? 'ok-box' : 'info-box') + '"><b>' + (st.home ? '🏠 Ktoś jest w domu' : '🚪 Nikogo nie ma') + '</b>' +
    (since ? ' od ' + since : '') + (why.length ? '<br>' + esc(why.join(' · ')) : '') + '</div>';
}
async function openPresence(msg) {
  const r = await api('/api/presence');
  if (!r || !r.ok) return toast('Nie można wczytać ustawień obecności', 'err');
  const P = S.pres = {phones: r.phones.map((p) => ({name: p.name, mac: p.mac, gap: p.gap})), schedule: clone(r.schedule || []),
    bt: (r.bt || []).map((p) => ({name: p.name, mac: p.mac, role: p.role, gap: p.gap}))};
  const ago = (ts) => {
    if (!ts) return 'jeszcze nie widziany';
    const m = Math.round((Date.now() / 1000 - ts) / 60);
    return m < 2 ? 'w sieci przed chwilą' : 'ostatnio ' + (m < 90 ? m + ' min temu' : new Date(ts * 1000).toLocaleString('pl-PL', {weekday: 'short', hour: '2-digit', minute: '2-digit'}));
  };
  const known = Object.fromEntries(r.phones.map((p) => [p.mac, p])), knownBt = Object.fromEntries((r.bt || []).map((p) => [p.mac, p]));
  let h = (msg || '') + presenceStatusHtml(r.state) +
    '<div class="form"><label for="pr-en">Wykrywaj, czy ktoś jest w domu</label><input type="checkbox" id="pr-en"' + (r.enabled ? ' checked' : '') + '></div>' +
    '<h4>📱 Telefon w Wi-Fi</h4><p class="muted">Telefon w domowej sieci = jesteś w domu. Telefony usypiają Wi-Fi, dlatego „poza domem” dopiero po kilkunastu minutach bez odpowiedzi.</p>' +
    '<div id="pr-phones"></div>' +
    '<div class="row-btns" style="display:flex;gap:10px;flex-wrap:wrap;margin:10px 0">' +
    (isKiosk() ? '' : '<button class="btn" id="pr-me" type="button">📱 To jest mój telefon</button>') +
    '<button class="btn" id="pr-scan" type="button">🔎 Wybierz z urządzeń w sieci</button></div><div id="pr-net"></div>' +
    '<div class="form"><label for="pr-name">Nazwa</label><input type="text" id="pr-name" data-osk placeholder="np. Mój telefon">' +
    '<label for="pr-mac">Adres MAC</label><input type="text" id="pr-mac" data-osk placeholder="np. a4:5e:60:12:34:56">' +
    '<span></span><button class="btn" id="pr-add" type="button">Dodaj telefon</button></div>' + oskHtml() + '<div class="form">' +
    '<label for="pr-away">Poza domem, gdy telefonu nie ma przez</label>' +
    numStepHtml({min: 3, max: 240, step: 1, unit: ' min', presets: [[10, '10 min'], [15, '15 min'], [30, '30 min'], [60, '1 h']]}, 'pr-away', r.away_minutes) + '</div>' +
    '<div class="info-box">W telefonie ustaw dla domowej sieci Wi-Fi <b>stały adres</b>: Android → Wi-Fi → sieć → Prywatność → „Użyj MAC urządzenia” albo stały losowy; iPhone → Wi-Fi → (i) → „Prywatny adres Wi-Fi”: „Stały” lub wyłączony. Inaczej telefon co jakiś czas zmieni adres i zniknie z listy. iPhone w uśpieniu bywa niewidoczny — wtedy wydłuż czas wyżej.</div>' +
    '<h4>🔵 Telefon lub zegarek przez Bluetooth</h4><p class="muted">Dobre uzupełnienie Wi-Fi: DomHub co minutę pyta telefon o tym adresie, czy jest w pobliżu (ok. 10 m, bez parowania). Działa też, gdy Wi-Fi w telefonie śpi.</p>' +
    '<div id="pr-bt"></div><div class="row-btns" style="display:flex;gap:10px;flex-wrap:wrap;margin:10px 0"><button class="btn" id="pr-btscan" type="button">🔎 Znajdź przez Bluetooth</button>' +
    '<button class="btn" id="pr-btadd" type="button">Dodaj wpisany niżej adres</button></div>' +
    '<div class="form"><label for="pr-btname">Nazwa</label><input type="text" id="pr-btname" data-osk placeholder="np. Mój telefon"><label for="pr-btmac">Adres Bluetooth</label><input type="text" id="pr-btmac" data-osk placeholder="np. A4:5E:60:12:34:56">' +
    '<div class="help">Android: Ustawienia → Informacje o telefonie → Informacje o stanie → Adres Bluetooth. Zegarek zostawiony w domu nie znaczy, że ktoś jest — liczy się tylko, gdy pojawi się po dłuższej przerwie.</div>' +
    '<label for="pr-whrs">Zegarek: znak powrotu po przerwie</label>' + numStepHtml({min: 1, max: 48, step: 1, unit: ' h', presets: [[2, '2 h'], [3, '3 h'], [6, '6 h']]}, 'pr-whrs', r.watch_hours) + '</div>' +
    '<h4>👋 Powitanie po powrocie</h4>' + (r.greet ? '<div class="form"><label for="pr-greet">Mochi wita: napis „Witaj w domu” i głos</label><input type="checkbox" id="pr-greet"' + (r.greet.enabled ? ' checked' : '') + '>' +
      (r.greet.minutes == null ? '' : '<label for="pr-gmin">Jak długo widać napis (dotknięcie zawsze go zamyka)</label>' + numStepHtml({min: 0, max: 360, step: 1, unit: ' min', presets: GREET_TIMES}, 'pr-gmin', r.greet.minutes)) + '</div>' : '') +
    '<p class="muted">Przy każdym telefonie i zegarku wybierasz, po jakiej przerwie powitać. Wrócisz wcześniej — nie ma powitania, a ekran czeka na dotyk. Wyjścia krótsze niż ' + r.away_minutes + ' min DomHub w ogóle pomija. ' +
    'Ten sam telefon w Wi-Fi i w Bluetooth ustaw tak samo. W ciszy nocnej jest sam napis, bez głosu.</p>' +
    '<h4>Co jeszcze znaczy „ktoś jest”</h4><div class="form">' +
    '<label for="pr-motion">Czujnik ruchu lub obecności' + ((r.motion_now || []).length ? ' (teraz: ' + esc(r.motion_now.join(', ')) + ')' : '') + '</label><input type="checkbox" id="pr-motion"' + (r.motion !== false ? ' checked' : '') + '>' +
    '<label for="pr-touch">Dotyk panelu lub „Hej Mochi” — ktoś jest przez</label>' +
    numStepHtml({min: 1, max: 240, step: 5, unit: ' min', presets: [[15, '15 min'], [30, '30 min'], [60, '1 h']]}, 'pr-touch', r.touch_minutes) +
    '<label for="pr-lights">Zapalone światło</label><input type="checkbox" id="pr-lights"' + (r.lights ? ' checked' : '') + '></div>' +
    (r.devices.length ? '<p class="muted">Urządzenie pobiera więcej niż próg (np. włączony komputer):</p><div class="pr-devs">' + r.devices.map((d) =>
      '<div class="inp-row"><label class="nm"><input type="checkbox" data-pd="' + esc(d.id) + '"' + (d.watts ? ' checked' : '') + '> <b style="display:inline">' + esc(d.name) + '</b>' +
      '<span> · teraz ' + (d.power_w == null ? '—' : Math.round(d.power_w) + ' W') + '</span></label>' +
      '<span class="muted">powyżej</span><input type="number" class="pr-w" data-pw="' + esc(d.id) + '" min="1" max="5000" value="' + (d.watts || 20) + '" style="width:80px"> W</div>').join('') + '</div>' : '') +
    '<h4>🗓️ Harmonogram: zwykle nikogo nie ma</h4><p class="muted">Np. praca pn–pt. Nazwy okna użyjesz w automatyzacjach („wracam z: Praca”). W tych godzinach ekran jest wyłączony, chyba że telefon jest w sieci, ktoś dotknie panelu albo działa wybrane urządzenie.</p>' +
    '<div id="pr-sched"></div><button class="btn" id="pr-sadd" type="button">➕ Dodaj godziny</button>' +
    '<h4>🖥️ Ekran</h4><div class="form">' +
    '<label for="pr-off">Gdy nikogo nie ma — ekran całkowicie wyłączony (bez wygaszacza i wiadomości)</label><input type="checkbox" id="pr-off"' + (r.screen.away_off !== false ? ' checked' : '') + '>' +
    '<label for="pr-arr">Gdy wracasz do domu</label><select id="pr-arr">' + [['saver', 'pokaż wygaszacz (zegar, wiadomości), potem wyłącz po czasie'], ['panel', 'włącz panel'], ['dark', 'nic — ekran czeka na dotyk']]
      .map(([k, l]) => '<option value="' + k + '"' + (r.screen.arrive === k ? ' selected' : '') + '>' + esc(l) + '</option>').join('') + '</select></div>' +
    '<div class="info-box">Bez nikogo w domu ekran nie świeci i nie przewija wiadomości. Wygaszacz przy obecności gaśnie po ' + (r.screen.saver_minutes || 0) + ' min (⚙ → Ekran i wygaszacz).</div>' +
    '<div class="info-box">Co ma się dziać po powrocie albo wyjściu (powitanie, światło…): <button class="btn small" type="button" id="pr-autos">⚡ Automatyzacje</button></div><div id="pr-msg"></div>';
  showModal('Obecność w domu', h, '<button class="btn" id="pr-check">↻ Sprawdź teraz</button><span style="flex:1"></span><button class="btn" data-close>Anuluj</button><button class="btn primary" id="pr-save">Zapisz</button>');
  bindSteppers($('modal-body'));
  oskBind($('modal-body'), true);
  $('pr-autos').onclick = () => nav(openAutos);
  const say = (cls, t) => { $('pr-msg').innerHTML = '<div class="' + cls + '">' + t + '</div>'; };
  // po jakiej nieobecnosci powitac: osobno dla kazdego telefonu i zegarka
  const gapSel = (list, i, p) => {
    const v = p.gap ?? (p.role === 'watch' ? 180 : 30), opts = [0, 15, 30, 45, 60, 120, 180, 360, 720];
    if (!opts.includes(v)) opts.push(v);
    return '<label class="pr-gap">👋 powitaj <select data-gap="' + list + ':' + i + '" aria-label="Po jakiej przerwie powitać: ' + esc(p.name) + '">' + opts.sort((a, b) => a - b).map((m) =>
      '<option value="' + m + '"' + (m === v ? ' selected' : '') + '>' + (!m ? 'zawsze' : 'po ' + (m < 60 || m % 60 ? m + ' min' : m / 60 + ' h')) + '</option>').join('') + '</select></label>';
  };
  const drawPhones = () => {
    $('pr-phones').innerHTML = P.phones.length ? P.phones.map((p, i) => {
      const k = known[p.mac];
      return '<div class="inp-row"><div class="nm"><b>' + (k && k.here ? '🟢 ' : '⚪ ') + esc(p.name) + '</b><span>' + esc(p.mac) + (k && k.ip ? ' · ' + esc(k.ip) : '') +
        ' · ' + esc(k ? ago(k.last) : 'nowy — sprawdzę po zapisaniu') + (k && k.random ? ' · adres prywatny' : '') + '</span></div>' +
        gapSel('phones', i, p) + '<button class="btn small danger" type="button" data-prdel="' + i + '">Usuń</button></div>';
    }).join('') : '<p class="muted">Brak telefonu — dodaj go niżej.</p>';
  };
  const addPhone = (name, mac) => {
    mac = String(mac || '').trim().toLowerCase().replace(/-/g, ':');
    if (!/^[0-9a-f]{2}(:[0-9a-f]{2}){5}$/.test(mac)) return say('err-box', 'Zły adres MAC: 6 par znaków 0–9 a–f, np. a4:5e:60:12:34:56.');
    if (P.phones.some((p) => p.mac === mac)) return say('info-box', 'Ten telefon już jest na liście.');
    if (P.phones.length >= 5) return say('err-box', 'Najwyżej 5 telefonów.');
    P.phones.push({name: (name || 'Telefon').slice(0, 30), mac});
    drawPhones();
    say('info-box', '✓ Dodano ' + esc(mac) + '. Pamiętaj o „Zapisz”.');
  };
  const drawSched = () => {
    $('pr-sched').innerHTML = P.schedule.map((rl, i) => '<div class="pr-rule" data-ri="' + i + '"><div class="checks">' +
      DAYS_PL.map((d, j) => '<label><input type="checkbox" data-rd="' + (j + 1) + '"' + (rl.days.includes(j + 1) ? ' checked' : '') + '>' + d + '</label>').join('') +
      '<button class="btn small danger" type="button" data-rdel="' + i + '">Usuń</button></div>' +
      '<input type="text" data-osk data-rn="' + i + '" value="' + esc(rl.name || '') + '" maxlength="24" placeholder="Nazwa, np. Praca, Trening" aria-label="Nazwa okna">' +
      '<div class="pr-times"><span class="muted">od</span>' + timeStepHtml('pr-s' + i, rl.start) + '<span class="muted">do</span>' + timeStepHtml('pr-e' + i, rl.end) + '</div></div>').join('') ||
      '<p class="muted">Brak — ekran zależy tylko od telefonu i dotyku.</p>';
    bindSteppers($('pr-sched'));
    oskBind($('modal-body'), true);
  };
  const drawBt = () => {
    $('pr-bt').innerHTML = P.bt.length ? P.bt.map((p, i) => {
      const k = knownBt[p.mac];
      return '<div class="inp-row"><div class="nm"><b>' + (k && k.here ? '🟢 ' : '⚪ ') + (p.role === 'watch' ? '⌚ ' : '📱 ') + esc(p.name) + '</b><span>' + esc(p.mac) + ' · ' +
        esc(k ? (k.result === 'error' ? 'Bluetooth DomHuba nie odpowiada' : k.last ? ago(k.last).replace('w sieci', 'w pobliżu') : 'jeszcze nie odpowiedział') : 'nowy — sprawdzę po zapisaniu') + '</span></div>' +
        gapSel('bt', i, p) + '<button class="btn small" type="button" data-btrole="' + i + '">' + (p.role === 'watch' ? 'to telefon' : 'to zegarek') + '</button><button class="btn small" type="button" data-bttest="' + i + '">Sprawdź</button>' +
        '<button class="btn small danger" type="button" data-btdel="' + i + '">Usuń</button></div>';
    }).join('') : '<p class="muted">Brak — możesz dodać telefon i zegarek.</p>';
  };
  const readSched = () => {
    document.querySelectorAll('.pr-rule').forEach((row) => {
      const i = Number(row.dataset.ri);
      P.schedule[i] = {days: [...row.querySelectorAll('[data-rd]')].filter((x) => x.checked).map((x) => Number(x.dataset.rd)),
        start: $('pr-s' + i).value, end: $('pr-e' + i).value, name: row.querySelector('[data-rn]').value.trim()};
    });
  };
  drawPhones(); drawSched(); drawBt();
  $('modal-body').onchange = (ev) => {
    const g = ev.target.closest('[data-gap]');
    if (g) { const [k, i] = g.dataset.gap.split(':'); P[k][Number(i)].gap = Number(g.value); }
  };
  $('modal-body').onclick = async (ev) => {
    const bt = ev.target.closest('[data-btdel],[data-btrole],[data-bttest]');
    if (bt) {
      const d = bt.dataset;
      if (d.btdel) P.bt.splice(Number(d.btdel), 1);
      else if (d.btrole) { const p = P.bt[Number(d.btrole)]; p.role = p.role === 'watch' ? 'phone' : 'watch'; p.gap = p.role === 'watch' ? 180 : 30; }
      else {
        bt.textContent = '⏳…';
        const t = await api('/api/bluetooth/test', {mac: P.bt[Number(d.bttest)].mac});
        toast(t.text || t.error || 'Błąd', t.ok ? '' : 'err');
      }
      return drawBt();
    }
    const d = ev.target.closest('[data-prdel]');
    if (d) { P.phones.splice(Number(d.dataset.prdel), 1); drawPhones(); return; }
    const rd = ev.target.closest('[data-rdel]');
    if (rd) { readSched(); P.schedule.splice(Number(rd.dataset.rdel), 1); drawSched(); return; }
    const pick = ev.target.closest('[data-pick]');
    if (pick) addPhone(pick.dataset.name || 'Telefon', pick.dataset.pick);
  };
  $('pr-btscan').onclick = () => nav(openScan, 'bt');
  $('pr-btadd').onclick = () => {
    const mac = $('pr-btmac').value.trim().toLowerCase().replace(/-/g, ':');
    if (!/^[0-9a-f]{2}(:[0-9a-f]{2}){5}$/.test(mac)) return say('err-box', 'Zły adres Bluetooth: 6 par znaków 0–9 a–f, np. A4:5E:60:12:34:56.');
    if (P.bt.some((p) => p.mac === mac)) return say('info-box', 'Ten adres już jest na liście.');
    P.bt.push({name: ($('pr-btname').value.trim() || 'Telefon').slice(0, 30), mac, role: /watch|zegar/i.test($('pr-btname').value) ? 'watch' : 'phone'});
    drawBt();
    say('info-box', '✓ Dodano ' + esc(mac) + '. Pamiętaj o „Zapisz”.');
  };
  $('pr-add').onclick = () => addPhone($('pr-name').value.trim(), $('pr-mac').value);
  $('pr-sadd').onclick = () => { readSched(); P.schedule.push({days: [1, 2, 3, 4, 5], start: '07:30', end: '16:00'}); drawSched(); };
  if ($('pr-me')) $('pr-me').onclick = async () => {
    say('info-box busy', '⏳ Sprawdzam ten telefon…');
    const w = await api('/api/presence/whoami');
    if (!w.ok) return say('err-box', esc(w.error || 'Nie udało się'));
    addPhone('Mój telefon', w.mac);
    if (w.random) say('info-box', '✓ Dodano ' + esc(w.mac) + ' (adres prywatny — ustaw go jako stały, patrz niżej). Pamiętaj o „Zapisz”.');
  };
  $('pr-scan').onclick = async () => {
    $('pr-net').innerHTML = '<div class="info-box busy">⏳ Szukam urządzeń w sieci (ok. 5 s)…</div>';
    const n = await api('/api/presence/network');
    if (!n.ok) { $('pr-net').innerHTML = '<div class="err-box">' + esc(n.error || 'Błąd') + '</div>'; return; }
    const list = n.devices.filter((x) => !x.tuya);
    $('pr-net').innerHTML = '<p class="muted">Dotknij swojego telefonu. Nie wiesz, który? Wyłącz w nim Wi-Fi, odśwież listę, włącz i odśwież znowu — nowy wpis to on. Telefony zwykle mają „adres prywatny”.</p>' +
      (list.length ? list.map((x) => '<div class="inp-row"><div class="nm"><b>' + esc(x.name || x.ip) + '</b><span>' + esc(x.ip) + ' · ' + esc(x.mac) +
        (x.random ? ' · adres prywatny (zwykle telefon)' : '') + '</span></div><button class="btn small" type="button" data-pick="' + esc(x.mac) + '" data-name="' +
        esc((x.name || 'Telefon').split('.')[0]) + '">Wybierz</button></div>').join('') : '<p class="muted">Nic nie znaleziono.</p>');
  };
  $('pr-check').onclick = async () => {
    say('info-box busy', '⏳ Sprawdzam (ok. 10 s)…');
    const c = await api('/api/presence/check', {});
    if (c.ok) { for (const p of c.phones) known[p.mac] = p; for (const p of c.bt || []) knownBt[p.mac] = p; drawPhones(); drawBt(); $('pr-msg').innerHTML = presenceStatusHtml(c.state); }
  };
  $('pr-save').onclick = async () => {
    readSched();
    const devices = [...document.querySelectorAll('[data-pd]')].filter((x) => x.checked)
      .map((x) => ({id: x.dataset.pd, watts: Number(document.querySelector('[data-pw="' + CSS.escape(x.dataset.pd) + '"]').value) || 20}));
    const body = {enabled: $('pr-en').checked, phones: P.phones, away_minutes: Number($('pr-away').value) || 15,
      touch_minutes: Number($('pr-touch').value) || 30, lights: $('pr-lights').checked, motion: $('pr-motion').checked, watch_hours: Number($('pr-whrs').value) || 3,
      bt_phones: P.bt.filter((p) => p.role !== 'watch'), bt_watches: P.bt.filter((p) => p.role === 'watch'), devices, schedule: P.schedule,
      screen: {away_off: $('pr-off').checked, arrive: $('pr-arr').value}};
    if ($('pr-greet')) body.greet = Object.assign({enabled: $('pr-greet').checked}, $('pr-gmin') ? {minutes: Number($('pr-gmin').value)} : {});
    if (body.schedule.some((x) => !x.days.length)) return say('err-box', 'W każdym wierszu harmonogramu zaznacz co najmniej jeden dzień.');
    const res = await api('/api/presence', body, 'PUT');
    if (!res.ok) return say('err-box', esc(res.error || 'Błąd zapisu'));
    closeModal();
    toast(res.state.configured ? (res.state.home ? 'Zapisano. Teraz: ktoś jest w domu' : 'Zapisano. Teraz: nikogo nie ma') : 'Zapisano. Wykrywanie obecności wyłączone');
    refresh();
  };
}

/* --- szybkie komendy: stala lista z uslugi (QUICK_COMMANDS w hub.py), w ⚙ i na telefonie -------- */
async function cmdList() {
  if (!S.cmds || !S.cmds.length) { const r = await api('/api/commands'); S.cmds = r && r.ok ? r.commands : []; }
  return S.cmds;
}
function cmdGridHtml(list, compact) {
  const groups = {};
  for (const c of list) (groups[c.group] = groups[c.group] || []).push(c);
  return Object.entries(groups).map(([g, cs]) => '<h4>' + esc(g) + '</h4><div class="cmd-grid' + (compact ? ' compact' : '') + '">' +
    cs.map((c) => '<button class="cmd-btn" type="button" data-cmd="' + esc(c.id) + '"><span class="e">' + c.icon + '</span><b>' + esc(c.name) + '</b>' +
      (compact ? '' : '<small>' + esc(c.desc) + '</small>') + '</button>').join('') + '</div>').join('');
}
async function openCommands() {
  const list = await cmdList();
  if (!list.length) return toast('Nie można wczytać komend', 'err');
  showModal('Komendy', '<p class="muted">Gotowe polecenia na Chromebooku — to samo co hubctl przez SSH, bez logowania. ' +
    'Działa tylko to, co jest na liście.</p>' + cmdGridHtml(list) +
    '<h4>Aktualizacja</h4><div class="cmd-grid"><button class="cmd-btn" type="button" id="cmd-upd"><span class="e">⬆️</span><b>Aktualizacja</b><small>sprawdź i zainstaluj nową wersję</small></button></div>',
  '<span style="flex:1"></span><button class="btn" data-close>Zamknij</button>');
  $('modal-body').onclick = (ev) => {
    const b = ev.target.closest('[data-cmd]');
    if (b) runCmd(b.dataset.cmd);
    else if (ev.target.closest('#cmd-upd')) openUpdates();
  };
}
async function runCmd(id) {
  await cmdList();
  const c = (S.cmds || []).find((x) => x.id === id);
  if (!c) return;
  const go = async () => {
    const tok = (S.cmdTok = (S.cmdTok || 0) + 1);
    const foot = (extra) => '<button class="btn" id="cmd-back" type="button">← Komendy</button>' + (extra || '') +
      '<span style="flex:1"></span><button class="btn" data-close>Zamknij</button>';
    showModal(c.icon + ' ' + c.name, '<div class="info-box busy">⏳ ' + esc(c.desc) + '…</div>', foot());
    $('cmd-back').onclick = openCommands;
    const r = await api('/api/commands/run', {id});
    if (tok !== S.cmdTok || $('modal').hidden) return;          // okno zamkniete albo inna komenda w miedzyczasie
    const out = r.ok ? r.output : '';
    $('modal-body').innerHTML = r.ok
      ? '<pre class="cmd-out" id="cmd-out">' + esc(out) + '</pre><p class="muted">' + esc(c.desc) + (r.code ? ' · kod wyjścia ' + r.code : '') +
        (r.seconds ? ' · ' + r.seconds + ' s' : '') + '</p>'
      : '<div class="err-box">' + esc(r.error || 'Nie udało się') + '</div>';
    $('modal-foot').innerHTML = foot((r.ok ? '<button class="btn" id="cmd-copy" type="button">📋 Kopiuj</button>' : '') +
      (c.id === 'restart' ? '' : '<button class="btn" id="cmd-again" type="button">↻ Jeszcze raz</button>'));
    $('cmd-back').onclick = openCommands;
    if ($('cmd-again')) $('cmd-again').onclick = () => runCmd(id);
    if ($('cmd-copy')) $('cmd-copy').onclick = async () => {
      try { await navigator.clipboard.writeText(out); toast('Skopiowano'); } catch (e) {
        const sel = window.getSelection(), rg = document.createRange();
        rg.selectNodeContents($('cmd-out')); sel.removeAllRanges(); sel.addRange(rg);
        toast('Zaznaczono — skopiuj z menu telefonu');
      }
    };
    const pre = $('cmd-out');
    if (pre && /logs|update_log/.test(id)) pre.scrollTop = pre.scrollHeight;     // najnowsze na dole
  };
  if (c.confirm) confirmBox(c.name + '?', go, 'Uruchom'); else go();
}
async function mbCommands() {
  const box = $('mb-cmds');
  if (!box) return;
  const list = await cmdList();
  box.innerHTML = list.length ? cmdGridHtml(list, true) : '<p class="muted">Nie można wczytać komend.</p>';
  box.onclick = (ev) => { const b = ev.target.closest('[data-cmd]'); if (b) { ev.stopPropagation(); runCmd(b.dataset.cmd); } };
}

/* --- pasek stanu (na dole ekranu DomHuba, u gory na telefonie) i okno "Stan systemu" --------------------------
   Dane: state.status z uslugi (app/status.py): internet i rodzaj sieci, urzadzenia Tuya, jak Mochi rozumie
   (Gemini / Vosk), kto nasluchuje "Hej Mochi", arkusz, system. Kolory: zielony dziala, zolty dziala gorzej albo
   zapasowo, czerwony nie dziala, szary wylaczone/nieustawione, niebieski wlasnie pracuje. Dotkniecie = szczegoly. */
const ST_LEVEL = {ok: 'działa', warn: 'działa słabiej, zapasowo albo czeka na Ciebie', bad: 'nie działa', off: 'wyłączone lub nieustawione', busy: 'właśnie pracuje'};
const ST_BADGE = {ok: 'działa', warn: 'uwaga', bad: 'nie działa', off: 'wyłączone', busy: 'pracuje'};
const ST_ICON = {
  net: (it) => (it.value || '').startsWith('kabel')
    ? '<svg viewBox="0 0 24 24"><rect x="4" y="9" width="16" height="9" rx="2"/><path d="M8 18v3M12 18v3M16 18v3M9 9V5h6v4"/></svg>'
    : wifiSvg(it._sig),
  dev: () => I.plug,
  voice: () => I.mic,
  listen: () => '<svg viewBox="0 0 24 24"><path d="M6 9a6 6 0 1 1 12 0c0 3-2 4-3 5.5S14 18 12 18.5 9 20 9 20"/><path d="M9.5 9.5a2.5 2.5 0 0 1 5 0"/></svg>',
  sheet: () => '<svg viewBox="0 0 24 24"><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M4 9h16M4 15h16M10 3v18"/></svg>',
  sys: () => '<svg viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/></svg>',
  hub: () => '<svg viewBox="0 0 24 24"><path d="M5 12.5a10 10 0 0 1 14 0M8.5 16a5 5 0 0 1 7 0"/><circle cx="12" cy="19.5" r="1.2"/></svg>',
  phone: () => '<svg viewBox="0 0 24 24"><rect x="7" y="2" width="10" height="20" rx="2.5"/><path d="M11 18h2"/></svg>',
};
const ST_GO = {assistant: () => openAssistant(), voice: () => openVoice(), tuya: () => openTuya(), devices: () => openProtect(),
  cmds: () => openCommands(), update: () => openUpdates(), screen: () => openScreen()};
const ST_GO_TXT = {assistant: 'Asystent i mowa', voice: 'Słowa budzące i mikrofon', tuya: 'Dodaj / napraw urządzenia',
  devices: 'Nazwy, pokoje i ochrona', cmds: 'Komendy i diagnostyka', update: 'Aktualizacje', screen: 'Ekran'};
function wifiSvg(sig) {        // luki Wi-Fi zapalone wedlug sily sygnalu
  const n = sig == null ? 3 : sig >= 65 ? 3 : sig >= 35 ? 2 : 1;
  const o = (k) => ' style="opacity:' + (k <= n ? 1 : 0.25) + '"';
  return '<svg viewBox="0 0 24 24"><path' + o(3) + ' d="M2.5 9a14 14 0 0 1 19 0"/><path' + o(2) + ' d="M5.5 12.5a9.5 9.5 0 0 1 13 0"/>' +
    '<path' + o(1) + ' d="M8.8 16a5 5 0 0 1 6.4 0"/><circle cx="12" cy="19.3" r="1.3" fill="currentColor"/></svg>';
}
/* Pozycje paska: najpierw polaczenie z usluga (bez niego reszta jest nieaktualna), na telefonie jeszcze nasluch telefonu. */
function statusItems() {
  const s = S.state || {}, st = s.status;
  const items = st && st.items ? st.items.map((x) => Object.assign({}, x)) : [];
  const net = items.find((x) => x.id === 'net');
  if (net) net._sig = ((s.health || {}).net || {}).signal;
  if (!S.connected) {
    items.forEach((x) => { x._stale = true; });
    items.unshift({id: 'hub', level: 'bad', label: 'DomHub', value: 'brak połączenia z usługą', short: 'brak połączenia',
      detail: 'Panel nie ma połączenia z usługą DomHub — wszystko poniżej może być nieaktualne. Panel sam łączy się ponownie co kilka sekund.',
      fix: S.mobile ? 'Sprawdź, czy telefon jest w sieci domowej (albo VPN). Gdy DomHub nie wraca: Komendy → Restart usługi przez SSH.'
        : 'Gdy to trwa dłużej niż minutę: przez SSH hubctl restart albo hubctl diag.'});
  }
  if (S.mobile && typeof MV !== 'undefined') {
    const ph = !MV.wanted ? {level: 'off', value: 'nasłuch wyłączony', fix: 'Karta Mochi niżej → włącz „Nasłuch „Hej Mochi””.'}
      : MV.ready ? {level: MV.state === 'idle' ? 'ok' : 'busy', value: MV.state === 'idle' ? 'słucha „Hej Mochi”' : (MV_TXT[MV.state] || 'pracuje').replace(/ \(.*/, '')}
      : {level: 'warn', value: 'łączę z DomHubem…', fix: 'Gdy to trwa: sprawdź Wi-Fi telefonu i zgodę na mikrofon (kłódka obok adresu).'};
    items.splice(items.findIndex((x) => x.id === 'listen') + 1 || items.length, 0, Object.assign({id: 'phone', label: 'Ten telefon',
      detail: 'Nasłuch na tym telefonie działa tylko przy otwartej stronie DomHuba (ekran włączony).'}, ph));
  }
  return items;
}
function statusSummary(items) {
  const probs = items.filter((x) => (x.level === 'bad' || x.level === 'warn') && x.id !== 'phone');
  const lvl = probs.some((x) => x.level === 'bad') ? 'bad' : probs.length ? 'warn' : 'ok';
  const txt = !S.connected ? 'Brak połączenia' : !probs.length ? 'Wszystko działa'
    : probs.length === 1 ? (probs[0].level === 'bad' ? 'Problem: ' : 'Uwaga: ') + probs[0].label
    : probs.length + (probs.length < 5 ? ' problemy' : ' problemów');
  return {lvl, txt, n: probs.length};
}
function chipHtml(x) {
  const ico = (ST_ICON[x.id] || ST_ICON.sys)(x);
  return '<button class="st-chip lv-' + x.level + (x._stale ? ' stale' : '') + '" data-st="' + esc(x.id) + '" title="' + esc(x.label + ': ' + x.value) + '">' +
    '<span class="st-ico">' + ico + '<i class="st-dot"></i></span><span class="st-txt"><small>' + esc(x.label) + '</small><b>' + esc(x.short || x.value) + '</b></span></button>';
}
function renderStatusBar() {
  const items = statusItems(), sum = statusSummary(items);
  const bar = S.mobile ? $('mb-status') : $('sbar');
  if (bar) {
    const shown = S.mobile ? items : items.filter((x) => x.id !== 'sys' || x.level !== 'ok');      // wersja tylko w szczegolach
    bar.innerHTML = '<button class="st-sum lv-' + sum.lvl + '" data-st="all"><i class="st-dot"></i><b>' + esc(sum.txt) + '</b></button>' +
      shown.map(chipHtml).join('') + (S.mobile ? '' : '<button class="st-more" data-st="all" aria-label="Szczegóły stanu">›</button>');
    if (!S.mobile) {                  // za ciasno: chowamy podpisy, zanim zaczniemy ucinac teksty
      const cut = () => [...bar.querySelectorAll('.st-txt b')].some((b) => b.scrollWidth > b.clientWidth + 1) || bar.scrollWidth > bar.clientWidth + 1;
      bar.classList.remove('compact', 'compact2');
      if (cut()) { bar.classList.add('compact'); if (cut()) bar.classList.add('compact2'); }
    }
  }
  const sv = $('sv-status');          // wygaszacz: tylko gdy cos nie dziala
  if (sv) {
    const bad = items.filter((x) => x.level === 'bad');
    sv.hidden = !bad.length;
    sv.innerHTML = bad.map((x) => '<div><i class="st-dot lv-bad"></i>' + esc(x.label) + ': ' + esc(x.value) + '</div>').join('');
  }
  if (!$('modal').hidden && S.nav.length && S.nav[S.nav.length - 1].fn === openStatus && S.navShown === 'top') openStatus(true);
}
function openStatus(refresh) {
  const items = statusItems(), sum = statusSummary(items), s = S.state || {}, st = s.status || {};
  const keep = refresh ? $('modal-body').scrollTop : 0;
  const head = '<div class="st-head lv-' + sum.lvl + '"><i class="st-dot"></i><div><b>' + esc(sum.txt) + '</b><span>' +
    (sum.n ? 'Dotknij przycisku przy pozycji, żeby od razu przejść do ustawień.' : 'Internet, urządzenia, Mochi i arkusz działają.') +
    (st.checked ? ' Sieć sprawdzona ' + esc(ago(st.checked)) + '.' : '') + '</span></div></div>';
  const order = {bad: 0, warn: 1, busy: 2, ok: 3, off: 4};
  const rows = items.slice().sort((a, b) => order[a.level] - order[b.level]).map((x) => '<div class="st-row lv-' + x.level + '">' +
    '<span class="st-ico">' + (ST_ICON[x.id] || ST_ICON.sys)(x) + '<i class="st-dot"></i></span><div class="st-body">' +
    '<div class="st-title"><b>' + esc(x.label) + '</b><span class="st-badge">' + esc(ST_LEVEL[x.level] || '') + '</span></div>' +
    '<div class="st-val">' + esc(x.value) + '</div>' + (x.detail ? '<p>' + esc(x.detail) + '</p>' : '') +
    (x.fix && x.level !== 'ok' ? '<p class="st-fix"><b>Co zrobić:</b> ' + esc(x.fix) + '</p>' : '') + '</div>' +
    (x.go && ST_GO[x.go] ? '<button class="btn small" data-go="' + esc(x.go) + '">' + esc(ST_GO_TXT[x.go]) + ' ›</button>' : '') + '</div>').join('');
  const legend = '<div class="st-legend">' + ['ok', 'warn', 'bad', 'off', 'busy'].map((l) => '<span class="lv-' + l + '"><i class="st-dot"></i>' + esc(ST_LEVEL[l]) + '</span>').join('') + '</div>';
  showModal('Stan systemu', head + '<div class="st-list">' + rows + '</div>' + legend,
    '<button class="btn" id="st-cmds">🩺 Diagnostyka</button><span class="grow"></span><button class="btn" id="st-check">↻ Sprawdź teraz</button><button class="btn primary" data-close>Gotowe</button>');
  $('modal-body').scrollTop = keep;
  $('modal-body').onclick = (ev) => { const b = ev.target.closest('[data-go]'); if (b && ST_GO[b.dataset.go]) nav(ST_GO[b.dataset.go]); };
  $('st-cmds').onclick = () => nav(openCommands);
  $('st-check').onclick = async () => {
    const b = $('st-check');
    b.disabled = true; b.textContent = 'Sprawdzam…';
    const r = await api('/api/health/check', {});
    if (r && r.status && S.state) { S.state.status = r.status; }
    toast(r && r.ok ? 'Sprawdzono: ' + statusSummary(statusItems()).txt.toLowerCase() : 'Nie udało się sprawdzić (brak połączenia z DomHubem)', r && r.ok ? '' : 'err');
    openStatus(true);
  };
}
function statusClick(ev) {
  const b = ev.target.closest('[data-st]');
  if (!b) return;
  ev.stopPropagation();
  navRoot(openStatus);
}
$('sbar').addEventListener('click', statusClick);
setInterval(() => { if (S.state) renderStatusBar(); }, 5000);   // "brak polaczenia" i czasy "x min temu" bez czekania na stan

/* --- obracanie ekranu (app/rotation.py): tryb, stale polozenie, nauka pozycji czujnika ----------------------- */
const ROT_LIST = [['normal', 'Prosto', 0], ['right', 'W prawo', 90], ['inverted', 'Do góry nogami', 180], ['left', 'W lewo', 270]];
const ROT_MODES = [
  ['auto_landscape', '🔄', 'Automatycznie — tylko poziomo', 'polecane',
    'Obrócisz DomHuba do góry nogami (namiot, zawias w drugą stronę) — obraz obróci się sam. Postawiony na boku zostaje poziomy, bo panel jest poziomy.'],
  ['auto', '📱', 'Automatycznie — także pionowo', '',
    'Jak wyżej, a postawiony na boku pokazuje obraz pionowo — wtedy panel przechodzi na widok prosty (jak na telefonie).'],
  ['fixed', '📌', 'Zawsze tak samo', '', 'Obraz zawsze w położeniu wybranym niżej. Czujnik nie ma znaczenia.'],
  ['off', '⛔', 'Nie obracaj', '', 'DomHub nie zmienia obrotu — zostaje to, co ustawiono w kiosk.env (ROTATE).']];
function rotGlyph(deg, on) {
  return '<span class="rot-g' + (on ? ' on' : '') + '"><span style="transform:rotate(' + deg + 'deg)"><i>↑</i></span></span>';
}
function rotLine() {
  const r = (S.state || {}).rotation || {};
  const m = (ROT_MODES.find((x) => x[0] === r.mode) || ROT_MODES[0])[2].replace('Automatycznie — ', 'auto, ');
  return m + ' · teraz: ' + ({normal: 'prosto', right: 'w prawo', inverted: 'do góry nogami', left: 'w lewo'}[r.current] || 'prosto');
}
function rotWhere(st) {
  if (!st.using) return {t: 'Nie znaleziono czujnika położenia', d: 'Automatyczne obracanie nie zadziała — wybierz „Zawsze tak samo” i położenie ręcznie.', lv: 'warn'};
  if (!st.accel) return {t: 'Czujnik nie odpowiada', d: 'Nie da się odczytać czujnika ' + st.using + '.', lv: 'bad'};
  const [x, y, z] = st.accel, g = Math.hypot(x, y, z) || 1;
  if (Math.hypot(x, y) < 0.45 * g) return {t: 'DomHub leży płasko', d: 'Czujnik nie wie, gdzie jest góra — obraz zostaje, jak jest.', lv: 'off'};
  const n = st.names || {};
  return {t: 'Czujnik: obraz powinien być „' + (n[st.sensor_rot] || st.sensor_rot || '?') + '”', lv: 'ok',
    d: 'Czujnik w ' + (st.sensor_location === 'lid' ? 'pokrywie (ekranie)' : (st.sensor_location || st.using)) + (st.calibrated ? ', nauczony na Twoich pozycjach.' : ', bez nauki (ustawienia fabryczne).')};
}
async function openRotation(msg) {
  const st = await api('/api/rotation');
  if (!st || st.ok === false) return toast('Nie można wczytać ustawień obracania', 'err');
  const w = rotWhere(st), n = st.names || {};
  const learned = Object.entries(st.calib || {});
  const body = (msg ? '<div class="info-box">' + esc(msg) + '</div>' : '') +
    '<div class="rot-now lv-' + w.lv + '" id="rot-now"><span class="st-ico"><i class="st-dot"></i></span><div><b>' + esc(w.t) + '</b><span>' + esc(w.d) +
    ' Obraz teraz: <b>' + esc(n[st.current] || st.current || '?') + '</b>.</span></div></div>' +
    (st.error ? '<div class="err-box">' + esc(st.error) + '</div>' : '') +
    '<h4 class="sub">Jak ma się zachowywać</h4><div class="engs">' + ROT_MODES.map(([id, e, t, b, d]) =>
      '<div class="eng' + (id === st.mode ? ' sel' : '') + '"><button type="button" class="eng-h" data-rmode="' + id + '"><span class="e">' + e + '</span><span class="eng-t"><b>' +
      esc(t) + (b ? ' <i class="badge">' + esc(b) + '</i>' : '') + '</b><small>' + esc(d) + '</small></span><span class="radio" aria-hidden="true"></span></button></div>').join('') + '</div>' +
    (st.mode === 'fixed'
      ? '<h4 class="sub">Położenie obrazu</h4><p class="muted">Dotknij obrazu, który wygląda prosto (strzałka wskazuje górę).</p>'
      : '<h4 class="sub">Obraz źle się obraca? Naucz DomHuba</h4><ol class="rot-steps"><li>Postaw DomHuba tak, jak ma stać.</li>' +
        '<li>Dotknij obrazu, który wygląda prosto — strzałka ↑ ma wskazywać górę. Ekran obróci się od razu.</li>' +
        '<li>Powtórz w drugiej pozycji (np. normalnie i do góry nogami) — wtedy DomHub obraca dobrze we wszystkich.</li></ol>') +
    '<div class="rot-pick">' + ROT_LIST.map(([r, t, deg]) => '<button type="button" data-rset="' + r + '">' + rotGlyph(deg, r === st.current) + '<b>' + esc(t) + '</b></button>').join('') + '</div>' +
    (st.mode !== 'fixed' ? '<p class="muted small">' + (learned.length ? 'Nauczone pozycje: ' + learned.length + ' z 4' + (st.mirror ? ' (czujnik zamontowany odwrotnie — uwzględnione)' : '') +
      '. <button class="btn small" id="rot-reset" type="button">Zapomnij naukę</button>' : 'Bez nauki DomHub używa ustawień fabrycznych czujnika.') + '</p>' : '') +
    '<h4 class="sub">Reaguj po</h4><div class="chips">' + [[1, '1 s'], [1.5, '1,5 s'], [3, '3 s'], [5, '5 s']].map(([v, t]) =>
      '<button class="chip' + (Number(st.delay) === v ? ' on' : '') + '" data-rdelay="' + v + '">' + t + '</button>').join('') + '</div>' +
    '<p class="muted small">Tyle DomHub czeka, aż przestaniesz go obracać, zanim obróci obraz. Dotyk obraca się razem z obrazem.' +
    (st.sensors && st.sensors.length > 1 ? ' Czujników: ' + st.sensors.length + ' — używany: ' + esc(st.using) + ' (' + esc(st.sensor_location || '?') + ').' : '') + '</p>';
  showModal('Obracanie ekranu', body, '<button class="btn primary" data-close>Gotowe</button>');
  const save = async (ch, note) => {
    const r = await api('/api/rotation', ch, 'PUT');
    if (!r.ok) return toast('Błąd: ' + (r.error || ''), 'err');
    if (note) toast(note);
    const y = $('modal-body').scrollTop;
    await openRotation();
    $('modal-body').scrollTop = y;                 // zostajemy w tym samym miejscu okna
  };
  $('modal-body').onclick = async (ev) => {
    const m = ev.target.closest('[data-rmode]'), s = ev.target.closest('[data-rset]'), d = ev.target.closest('[data-rdelay]');
    if (m) return save({mode: m.dataset.rmode}, 'Obracanie: ' + ROT_MODES.find((x) => x[0] === m.dataset.rmode)[2]);
    if (d) return save({delay: Number(d.dataset.rdelay)});
    if (ev.target.id === 'rot-reset') return save({calib_reset: true}, 'Zapomniano naukę obracania');
    if (s) {
      const r = await api('/api/rotation/set', {rot: s.dataset.rset});
      if (!r.ok) return toast('Nie udało się obrócić: ' + (r.error || 'brak ekranu X'), 'err');
      await openRotation(r.learned ? 'Zapamiętane: w tej pozycji obraz ' + (n[s.dataset.rset] || s.dataset.rset) + '. Obróć DomHuba w inną pozycję i sprawdź.' :
        st.mode === 'fixed' ? 'Obraz zawsze: ' + (n[s.dataset.rset] || s.dataset.rset) + '.' : 'Obrócono. (Czujnik leży płasko albo go nie ma — pozycja niezapamiętana.)');
    }
  };
  clearInterval(S.rotTimer);
  S.rotTimer = setInterval(async () => {      // na zywo: co pokazuje czujnik (bez przerysowania calego okna)
    if ($('modal').hidden || $('modal-title').textContent !== 'Obracanie ekranu') return clearInterval(S.rotTimer);
    const s2 = await api('/api/rotation');
    const el = $('rot-now');
    if (!s2 || !s2.ok || !el) return;
    const w2 = rotWhere(s2);
    el.className = 'rot-now lv-' + w2.lv;
    el.querySelector('div').innerHTML = '<b>' + esc(w2.t) + '</b><span>' + esc(w2.d) + ' Obraz teraz: <b>' + esc(n[s2.current] || s2.current || '?') + '</b>.</span>';
    $('modal-body').querySelectorAll('[data-rset]').forEach((b) => b.querySelector('.rot-g').classList.toggle('on', b.dataset.rset === s2.current));
  }, 1500);
}
/* kiosk postawiony pionowo (tryb "takze pionowo"): widok prosty; z powrotem poziomo - pelny panel */
(function rotationView() {
  if (!isKiosk() || viewPref()) return;
  const portrait = () => window.innerHeight > window.innerWidth * 1.1;
  let was = portrait();
  window.addEventListener('resize', () => {
    const now = portrait();
    if (now !== was) { was = now; setTimeout(() => location.reload(), 300); }
  });
})();
