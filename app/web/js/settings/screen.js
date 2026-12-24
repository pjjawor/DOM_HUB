/* Ekran i wygaszacz. */
import {refresh} from '../app/connection.js';
import {api} from '../core/api.js';
import {closeModal, nav} from '../core/dialog.js';
import {$} from '../core/dom.js';
import {F} from '../core/fields.js';
import {openForm} from '../core/form.js';
import {toast} from '../core/toast.js';
import {MOCHI_TOPICS} from '../saver/mochi.js';
import {sleep} from '../saver/screen.js';
import {openPresence} from './presence.js';

export async function openScreen() {
  const st = await api('/api/settings');
  if (!st.screen) return toast('Nie można wczytać ustawień', 'err');
  const fields = [F.head('Ekran'), Object.assign(F.num('brightness_day', 'Jasność w dzień', 5, 100), {step: 5, unit: '%'}),
    Object.assign(F.num('brightness_night', 'Jasność w nocy', 0, 100, '0 = w nocy ekran zgaszony także po dotknięciu — lepiej 5–15%'), {step: 5, unit: '%'}),
    {k: 'night_start', l: 'Noc od', t: 'time'}, {k: 'night_end', l: 'Noc do', t: 'time'},
    Object.assign(F.num('idle_seconds', 'Wygaszacz po', 0, 3600, 'Bez dotyku przez tyle sekund włącza się wygaszacz (w nocy: zgaszony ekran). Dotyk albo „Hej Mochi” budzi.'),
      {step: 10, unit: 's', presets: [[0, 'nigdy'], [30, '30 s'], [60, '1 min'], [120, '2 min'], [300, '5 min'], [900, '15 min']]}),
    F.head('Wygaszacz'), F.sel('saver', 'Na wygaszaczu', [['news', 'Zegar i wiadomości'], ['clock', 'Duży zegar'], ['mochi', 'Zegar i Mochi'], ['off', 'Wyłącz ekran']]),
    Object.assign(F.num('saver_minutes', 'Wygaszacz działa przez', 0, 240, 'Potem ekran wyłącza się całkowicie i czeka na dotyk (albo „Hej Mochi”). 0 = wygaszacz do dotknięcia, jak dawniej.'),
      {step: 1, unit: ' min', presets: [[0, 'do dotyku'], [2, '2 min'], [5, '5 min'], [10, '10 min'], [30, '30 min'], [60, '1 h']]}),
    {k: 'saver_brightness', l: 'Jasność wygaszacza', t: 'range', min: 5, max: 100, step: 5, unit: '%'},
    F.check('saver_night_off', 'W nocy wyłączaj ekran zamiast wygaszacza'),
    F.sel('off_method', 'Wyłączony ekran to', [['backlight', 'podświetlenie na 0 (sprawdzone)'], ['display_off', 'wyłączony wyświetlacz – eksperymentalnie']],
      'Wyłączony wyświetlacz bierze trochę mniej prądu, ale na Yoga 11e obraz potrafi nie wrócić po dotknięciu. Ratunek przez SSH: hubctl screen-on.'),
    F.head('Zegar na wygaszaczu'),
    F.sel('saver_clock_style', 'Styl zegara', [['bold', 'Pogrubiony (najczytelniejszy)'], ['pixel', 'Pikselowy'], ['thin', 'Cienki'],
      ['digital', 'Wyświetlacz LCD'], ['analog', 'Wskazówkowy']]),
    Object.assign(F.num('saver_clock_size', 'Wielkość cyfr', 60, 320), {step: 10, unit: 'px', presets: [[110, 'mały'], [150, 'średni'], [200, 'duży'], [260, 'bardzo duży']]}),
    F.sel('saver_clock_color', 'Kolor zegara', [['#ffffff', 'Biały'], ['#e8edf5', 'Jasnoszary'], ['#ffb547', 'Bursztyn'], ['#ffd25e', 'Żółty'],
      ['#34d3a6', 'Mięta'], ['#6aa8ff', 'Niebieski'], ['#ff8fb3', 'Róż'], ['#ff5a3c', 'Czerwony (nie razi w nocy)']]),
    F.check('saver_clock_seconds', 'Sekundy'), F.check('saver_date', 'Data pod zegarem'), F.check('saver_weather', 'Pogoda pod zegarem'),
    F.head('Mochi na wygaszaczu'),
    F.num('saver_mochi_every', 'Mochi przychodzi co ile slajdów', 0, 30, '0 = nigdy. Mochi przeskakuje przez ekran i mówi coś przez jeden slajd.'),
    F.multi('saver_mochi_topics', 'O czym mówi', MOCHI_TOPICS),
    F.head('Slajdy wygaszacza (tryb „Zegar i wiadomości”)'),
    {k: 'saver_seconds', l: 'Czas jednego slajdu', t: 'range', min: 5, max: 60, step: 1, unit: ' s',
      help: 'Tyle sekund widać każdy slajd (wiadomość, pogodę, prąd, wizytę Mochi).'},
    F.check('saver_news', 'Wiadomości (źródła: ⚙ → Wiadomości)'),
    F.num('saver_weather_every', 'Pogoda z animacją co ile slajdów', 0, 30, '0 = nigdy; bez wiadomości slajdy pogody i prądu idą na zmianę'),
    F.num('saver_energy_every', 'Zużycie prądu co ile slajdów', 0, 30, '0 = nigdy')];
  openForm('Ekran i wygaszacz', fields, st.screen, async (v) => {
    const res = await api('/api/settings', {screen: v}, 'PUT');
    toast(res.ok ? 'Zapisano ustawienia' : 'Błąd: ' + (res.error || ''), res.ok ? '' : 'err');
    refresh();
  }, '<button class="btn" id="sv-preview">▶ Podgląd wygaszacza</button><button class="btn" id="sv-presence">🏠 Obecność w domu</button><span style="flex:1"></span>');
  $('sv-preview').onclick = () => { closeModal(); sleep(); };
  $('sv-presence').onclick = () => nav(openPresence);
}
