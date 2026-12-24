/* Opis pol edytora automatyzacji (odpowiednik home/rules.py). */
import {ED} from './editor.js';
import {autoNow} from './list.js';
import {fmt} from '../core/format.js';
import {S} from '../core/state.js';
import {byKind, ents, lightTargets} from '../home/devices.js';
import {sensorsNow} from '../home/sensors.js';

export const GREET_TIMES = [[1, '1 min'], [5, '5 min'], [15, '15 min'], [30, '30 min'], [0, 'do dotknięcia']];
const DAYS_ALL = [1, 2, 3, 4, 5, 6, 7];
const forF = (l) => ({k: 'for', l: l || 'Od ilu minut (0 = od razu)', t: 'num', min: 0, max: 1440, step: 1, unit: ' min', presets: [[0, 'od razu'], [3, '3'], [10, '10'], [30, '30']]});
const A_DEV = () => [['bulbs', 'Dowolne światło']].concat(lightTargets().slice(1).filter((x) => x[0].startsWith('room:')), byKind('all').map((e) => [e.id, e.name]));
const A_METER = () => ents().filter((e) => e.kind !== 'bulb' || (e.power_w !== null && e.power_w !== undefined)).map((e) => [e.id, e.name + (e.power_w !== null && e.power_w !== undefined ? ' (teraz ' + fmt(e.power_w) + ' W)' : ' (bez pomiaru)')]);
const A_SENS = (btn) => () => sensorsNow().filter((x) => btn ? x.values.button !== undefined || !Object.keys(x.values).length : Object.keys(x.values).some((k) => k !== 'button')).map((x) => [x.id, x.name]);
export const OPS = [['above', 'powyżej'], ['below', 'poniżej']], ONOFF = [['on', 'włączone'], ['off', 'wyłączone']];
const WX = [['temp', 'Temperatura na dworze (°C)'], ['rain', 'Szansa deszczu dziś (%)'], ['wind', 'Wiatr (km/h)'], ['aqi', 'Zanieczyszczenie (AQI)']];
const SENS_F = [{k: 'id', l: 'Czujnik', t: 'sel', opts: A_SENS(false), re: 1}, {k: 'measure', t: 'measure', l: 'Co mierzy', re: 1}, {t: 'sval'}];
const MIN_F = (k, l, presets, max) => ({k, l, t: 'num', min: 1, max: max || 10080, step: 5, unit: ' min', presets});

export const SPEC = {
  when: {
    arrive: {e: '🏠', n: 'Ktoś wraca do domu', d: {min_away: 0, window: '', gap: true}, need: 'presence', f: [{k: 'gap', l: 'Tylko po przerwie ustawionej przy telefonie (⚙ → Obecność w domu)', t: 'check'}, {k: 'min_away', l: 'Tylko gdy nikogo nie było co najmniej', t: 'num', min: 0, max: 10080, step: 5, unit: ' min', presets: [[0, 'zawsze'], [20, '20 min'], [60, '1 h'], [180, '3 h']]},
      {k: 'window', l: 'Powrót z', t: 'sel', opts: () => [['', 'dowolnego wyjścia']].concat((ED.windows || []).map((w) => [w, w]))}]},
    leave: {e: '🚪', n: 'Wszyscy wyszli', d: {}, need: 'presence', f: []},
    time: {e: '⏰', n: 'O godzinie', d: {at: '18:00', days: DAYS_ALL}, f: [{k: 'at', l: 'Godzina', t: 'time'}, {k: 'days', l: 'Dni', t: 'days'}]},
    sun: {e: '🌇', n: 'Wschód lub zachód słońca', d: {event: 'sunset', offset: 0, days: DAYS_ALL}, f: [{k: 'event', l: 'Kiedy', t: 'sel', opts: [['sunset', 'zachód słońca'], ['sunrise', 'wschód słońca']]},
      {k: 'offset', l: 'Przesunięcie (minus = wcześniej)', t: 'num', min: -240, max: 240, step: 5, unit: ' min', presets: [[-30, '−30'], [0, '0'], [30, '+30'], [60, '+60']]}, {k: 'days', l: 'Dni', t: 'days'}]},
    touch: {e: '👆', n: 'Pierwszy dotyk ekranu', d: {idle: 180}, f: [MIN_F('idle', 'Po przerwie dłuższej niż', [[30, '30 min'], [60, '1 h'], [180, '3 h'], [360, '6 h']], 1440)]},
    voice: {e: '🎙️', n: 'Hasło do Mochi', d: {phrase: ''}, f: [{k: 'phrase', l: 'Gdy powiesz', t: 'text', ph: 'np. idę spać'}]},
    device: {e: '💡', n: 'Urządzenie włączone / wyłączone', d: {id: '', to: 'on', for: 0}, f: [{k: 'id', l: 'Urządzenie', t: 'sel', opts: A_DEV}, {k: 'to', l: 'Stan', t: 'sel', opts: ONOFF}, forF()]},
    finished: {e: '🧺', n: 'Urządzenie skończyło pracę', d: {id: '', watts: 10, for: 3}, f: [{k: 'id', l: 'Gniazdko', t: 'sel', opts: A_METER}, {k: 'watts', l: 'Skończyło, gdy pobiera mniej niż', t: 'num', min: 1, max: 5000, step: 1, unit: ' W', presets: [[5, '5 W'], [10, '10 W'], [30, '30 W']]}, Object.assign(forF('Przez co najmniej'), {min: 1, presets: [[2, '2'], [3, '3'], [5, '5'], [10, '10']]})]},
    power: {e: '⚡', n: 'Pobór prądu', d: {id: '', op: 'above', watts: 100, for: 5}, f: [{k: 'id', l: 'Gniazdko', t: 'sel', opts: A_METER}, {k: 'op', l: 'Pobiera', t: 'sel', opts: OPS}, {k: 'watts', l: 'Moc', t: 'num', min: 0, max: 20000, step: 5, unit: ' W'}, forF('Od ilu minut')]},
    offline: {e: '📵', n: 'Urządzenie nie odpowiada', d: {id: '', for: 10}, f: [{k: 'id', l: 'Urządzenie', t: 'sel', opts: () => byKind('all').map((e) => [e.id, e.name])}, Object.assign(forF('Od ilu minut'), {min: 1, presets: [[5, '5'], [10, '10'], [30, '30']]})]},
    sensor: {e: '🌡️', n: 'Czujnik', d: {id: '', measure: '', op: 'above', value: 0, for: 0}, need: 'sensor', f: SENS_F.concat([forF()])},
    button: {e: '🔘', n: 'Przycisk Bluetooth', d: {id: '', event: 'press'}, need: 'sensor', f: [{k: 'id', l: 'Przycisk', t: 'sel', opts: A_SENS(true)}, {k: 'event', l: 'Naciśnięcie', t: 'sel', opts: [['press', 'pojedyncze'], ['double', 'podwójne'], ['triple', 'potrójne'], ['long', 'długie']]}]},
    weather: {e: '⛅', n: 'Pogoda', d: {key: 'temp', op: 'below', value: 0}, f: [{k: 'key', l: 'Co', t: 'sel', opts: WX}, {k: 'op', l: 'Gdy', t: 'sel', opts: OPS}, {k: 'value', l: 'Wartość', t: 'num', min: -50, max: 500, step: 1}]},
    interval: {e: '🔁', n: 'Co jakiś czas', d: {minutes: 60}, f: [MIN_F('minutes', 'Co ile', [[15, '15 min'], [30, '30 min'], [60, '1 h'], [120, '2 h']], 1440)]},
    start: {e: '🖥️', n: 'Start DomHuba', d: {}, f: []},
  },
  if: {
    hours: {e: '🕐', n: 'Godziny', d: {from: '07:00', to: '22:30'}, f: [{k: 'from', l: 'Od', t: 'time'}, {k: 'to', l: 'Do', t: 'time'}]},
    days: {e: '📅', n: 'Dni tygodnia', d: {days: [1, 2, 3, 4, 5]}, f: [{k: 'days', l: 'Dni', t: 'days'}]},
    elapsed: {e: '⏳', n: 'Minęło trochę czasu', d: {of: 'run', op: 'more', minutes: 120}, f: [{k: 'of', l: 'Od', t: 'sel', opts: [['run', 'ostatniego uruchomienia tej reguły'], ['touch', 'ostatniego dotyku ekranu'], ['arrive', 'ostatniego powrotu do domu'], ['leave', 'ostatniego wyjścia'], ['start', 'startu DomHuba']]},
      {k: 'op', l: 'Minęło', t: 'sel', opts: [['more', 'więcej niż'], ['less', 'mniej niż']]}, MIN_F('minutes', 'Ile', [[30, '30 min'], [60, '1 h'], [180, '3 h'], [720, '12 h']], 43200)]},
    away_for: {e: '🚶', n: 'Jak długo nikogo nie było', d: {op: 'more', minutes: 180}, need: 'presence', f: [{k: 'op', l: 'Nieobecność', t: 'sel', opts: [['more', 'dłuższa niż'], ['less', 'krótsza niż']]}, MIN_F('minutes', 'Ile', [[30, '30 min'], [60, '1 h'], [180, '3 h'], [480, '8 h']], 43200)]},
    dark: {e: '🌙', n: 'Jest ciemno (po zachodzie)', d: {}, f: []},
    presence: {e: '🏠', n: 'Ktoś jest / nikogo nie ma', d: {is: 'home'}, need: 'presence', f: [{k: 'is', l: 'W domu', t: 'sel', opts: [['home', 'ktoś jest'], ['away', 'nikogo nie ma']]}]},
    device: {e: '💡', n: 'Stan urządzenia', d: {id: '', is: 'on'}, f: [{k: 'id', l: 'Urządzenie', t: 'sel', opts: A_DEV}, {k: 'is', l: 'Jest', t: 'sel', opts: ONOFF}]},
    power: {e: '⚡', n: 'Pobór prądu', d: {id: '', op: 'above', watts: 20}, f: [{k: 'id', l: 'Gniazdko', t: 'sel', opts: A_METER}, {k: 'op', l: 'Pobiera', t: 'sel', opts: OPS}, {k: 'watts', l: 'Moc', t: 'num', min: 0, max: 20000, step: 5, unit: ' W'}]},
    sensor: {e: '🌡️', n: 'Czujnik', d: {id: '', measure: '', op: 'above', value: 0}, need: 'sensor', f: SENS_F},
    weather: {e: '⛅', n: 'Pogoda', d: {key: 'rain', op: 'above', value: 60}, f: [{k: 'key', l: 'Co', t: 'sel', opts: WX}, {k: 'op', l: 'Gdy', t: 'sel', opts: OPS}, {k: 'value', l: 'Wartość', t: 'num', min: -50, max: 500, step: 1}]},
  },
  do: {
    light: {e: '💡', n: 'Światło', d: {target: 'bulbs', op: 'on', brightness: 70, temp: 10}, f: [{k: 'target', l: 'Które', t: 'sel', opts: () => lightTargets()}, {k: 'op', l: 'Co zrobić', t: 'sel', re: 1, opts: [['on', 'zapal / ustaw'], ['off', 'zgaś'], ['toggle', 'przełącz']]},
      {k: 'brightness', l: 'Jasność', t: 'num', min: 1, max: 100, step: 5, unit: '%', opt: 1, presets: [[5, '5%'], [30, '30%'], [70, '70%'], [100, '100%']], show: (x) => x.op === 'on'}, {t: 'look', l: 'Barwa', show: (x) => x.op === 'on'}]},
    say: {e: '🗣️', n: 'Mochi mówi', d: {text: '', where: 'home'}, f: [{k: 'text', l: 'Co powiedzieć', t: 'text', ph: 'np. Witaj w domu!', vars: 1}, {k: 'where', l: 'Gdzie', t: 'sel', opts: [['home', 'w domu (głośnik DomHuba)'], ['phone', 'na telefonie (otwarty panel)'], ['both', 'w domu i na telefonie']]}, {k: 'loud', l: 'Mów także w ciszy nocnej', t: 'check'}]},
    banner: {e: '👋', n: 'Napis pod zegarem', d: {title: 'Witaj w domu!', text: '', minutes: 5}, f: [{k: 'title', l: 'Duży napis', t: 'text', vars: 1}, {k: 'text', l: 'Pod spodem', t: 'text', vars: 1},
      {k: 'minutes', l: 'Jak długo (dotknięcie zawsze zamyka)', t: 'num', min: 0, max: 360, step: 1, unit: ' min', presets: GREET_TIMES}]},
    scene: {e: '🎭', n: 'Uruchom scenę', d: {id: ''}, f: [{k: 'id', l: 'Scena', t: 'sel', opts: () => autoNow().scenes.map((x) => [x.id, x.icon + ' ' + x.name])}]},
    device: {e: '🔌', n: 'Gniazdko / urządzenie', d: {id: '', op: 'off'}, f: [{k: 'id', l: 'Urządzenie', t: 'sel', opts: () => byKind('all').filter((e) => e.protect !== 'lock').map((e) => [e.id, e.name])}, {k: 'op', l: 'Co zrobić', t: 'sel', opts: [['on', 'włącz'], ['off', 'wyłącz'], ['toggle', 'przełącz']]}]},
    notify: {e: '🔔', n: 'Powiadomienie w panelu', d: {text: ''}, f: [{k: 'text', l: 'Treść', t: 'text', vars: 1}]},
    screen: {e: '🖥️', n: 'Ekran DomHuba', d: {op: 'wake'}, f: [{k: 'op', l: 'Co zrobić', t: 'sel', opts: [['wake', 'włącz i pokaż panel'], ['saver', 'pokaż wygaszacz'], ['off', 'wyłącz ekran']]}]},
    page: {e: '📄', n: 'Otwórz stronę panelu', d: {page: 1}, f: [{k: 'page', l: 'Strona', t: 'sel', num: 1, opts: () => S.panel.pages.map((p, i) => [String(i + 1), p.title])}]},
    wait: {e: '⏸️', n: 'Odczekaj', d: {seconds: 60}, f: [{k: 'seconds', l: 'Ile', t: 'num', min: 1, max: 7200, step: 5, unit: ' s', presets: [[10, '10 s'], [60, '1 min'], [300, '5 min'], [1800, '30 min']]}]},
    timer: {e: '⏲️', n: 'Uruchom minutnik', d: {minutes: 10, label: ''}, f: [MIN_F('minutes', 'Na ile', [[5, '5'], [10, '10'], [30, '30'], [60, '60']], 1440), {k: 'label', l: 'Nazwa', t: 'text'}]},
    command: {e: '💬', n: 'Polecenie jak do Mochi', d: {text: ''}, f: [{k: 'text', l: 'Polecenie', t: 'text', ph: 'np. ustaw światło na 30 procent'}]},
  },
};

export const LOOKS = [['', 'bez zmian'], ['t:0', 'bardzo ciepła'], ['t:10', 'ciepła'], ['t:50', 'neutralna'], ['t:90', 'zimna'], ['c:#ff5a00', '🟠 pomarańczowy'], ['c:#ff2d2d', '🔴 czerwony'], ['c:#ff2d92', '🩷 różowy'], ['c:#b14dff', '🟣 fioletowy'],
  ['c:#3a4dff', '🔵 niebieski'], ['c:#00c7be', '🩵 turkusowy'], ['c:#2fd16b', '🟢 zielony']];

export const lookOf = (x) => x.color ? 'c:' + x.color : x.temp !== undefined && x.temp !== null ? 't:' + (x.temp <= 4 ? 0 : x.temp <= 30 ? 10 : x.temp <= 74 ? 50 : 90) : '';
export const RULE_ICONS = ['⚙️', '🏠', '👋', '💡', '🌙', '☀️', '⏰', '🌇', '🧺', '🔥', '🧊', '🖥️', '🚪', '🪟', '🔘', '☂️', '🎬', '🎮', '💪', '☕', '🛏️', '🎵', '❤️', '🎄'];
