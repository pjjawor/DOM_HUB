/* Rejestr modulow i ich kategorie w oknie "Dodaj modul". Nowy modul: wpis w pliku tematu (modules/time.js...) i tutaj w MODULE_CATS. */

export const MODULES = {};

export const MODULE_CATS = [
  ['time', '🕐 Czas', ['clock', 'worldclock', 'calendar', 'countdown', 'timer', 'stopwatch', 'dates']],
  ['home', '💡 Światła i urządzenia', ['button', 'light', 'scenes', 'color', 'devices', 'switch',
    'room', 'switches', 'myscenes', 'autos', 'dimmer', 'sensors', 'presence']],
  ['energy', '⚡ Prąd i koszty', ['cost', 'energy', 'energylist', 'estimates', 'chart', 'value', 'values', 'gauge', 'report']],
  ['weather', '⛅ Pogoda i powietrze', ['weather', 'hourly', 'air', 'sun']],
  ['info', '📰 Informacje', ['news', 'fact', 'alerts', 'status', 'greeting', 'todo', 'qr']],
  ['other', '🍡 Mochi i reszta', ['mascot', 'voice', 'note']],
];
