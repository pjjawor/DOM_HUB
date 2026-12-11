/**
 * DomHub - kopia kluczy lokalnych Tuya (Google Apps Script, Web App).
 *
 * Gdzie: arkusz "DomHub – klucze" (folder DOMHUB/KLUCZE) -> Rozszerzenia -> Apps Script -> wklej caly plik.
 * Tajny klucz: Ustawienia projektu -> Wlasciwosci skryptu -> DOMHUB_KEYS_SECRET
 *              = keys_secret w /etc/domhub/config.toml. INNY niz klucz arkusza zuzycia.
 * Wdrozenie: Wdroz -> Nowe wdrozenie -> Aplikacja internetowa, wykonuj jako: Ja, dostep: Kazdy.
 *
 * Kazda kopia to kilka wierszy (jeden na urzadzenie) z tym samym ID kopii.
 * Odczyt zwraca najnowsza kopie. Trzymane jest KOPII_MAX ostatnich kopii.
 */
var WERSJA = '2026-12-11';
var KOPII_MAX = 10;
var ARKUSZ = 'Kopie';

function doGet() {
  return json_({ok: true, usluga: 'DomHub klucze', wersja: WERSJA});
}

function doPost(e) {
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(30000)) return json_({ok: false, error: 'arkusz zajety'});
  try {
    var p = JSON.parse(e.postData.contents);
    var secret = PropertiesService.getScriptProperties().getProperty('DOMHUB_KEYS_SECRET');
    if (!secret) return json_({ok: false, error: 'brak DOMHUB_KEYS_SECRET we wlasciwosciach skryptu'});
    if (p.secret !== secret) return json_({ok: false, error: 'zly klucz'});
    var sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(ARKUSZ);
    if (p.action === 'save') return json_(zapisz_(sh, p.devices || []));
    if (p.action === 'load') return json_(wczytaj_(sh));
    return json_({ok: false, error: 'nieznana akcja: ' + p.action});
  } catch (err) {
    return json_({ok: false, error: String(err && err.message || err)});
  } finally {
    lock.releaseLock();
  }
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

function wiersze_(sh) {
  var ost = sh.getLastRow();
  return ost >= 2 ? sh.getRange(2, 1, ost - 1, 4).getValues() : [];
}

function zapisz_(sh, devices) {
  if (!devices.length) return {ok: false, error: 'pusta lista urzadzen'};
  var teraz = new Date();
  var id = Utilities.formatDate(teraz, 'Europe/Warsaw', 'yyyyMMdd-HHmmss');
  var nowe = devices.map(function (d) {
    return [teraz, id, d.name || d.id || '', JSON.stringify(d)];
  });
  var ost = Math.max(1, sh.getLastRow());
  var brak = ost + nowe.length - sh.getMaxRows();
  if (brak > 0) sh.insertRowsAfter(sh.getMaxRows(), brak);
  sh.getRange(ost + 1, 1, nowe.length, 4).setValues(nowe);
  // usun najstarsze kopie ponad limit
  var w = wiersze_(sh);
  var kopie = [];
  w.forEach(function (r) { if (kopie.indexOf(r[1]) < 0) kopie.push(r[1]); });
  if (kopie.length > KOPII_MAX) {
    var stare = kopie.slice(0, kopie.length - KOPII_MAX);
    var ile = w.filter(function (r) { return stare.indexOf(r[1]) >= 0; }).length;
    sh.deleteRows(2, ile);
  }
  return {ok: true, backup: id, devices: devices.length};
}

function wczytaj_(sh) {
  var w = wiersze_(sh);
  if (!w.length) return {ok: false, error: 'brak kopii'};
  var ostatnia = w[w.length - 1][1];
  var zapisano = w[w.length - 1][0];
  var devices = w.filter(function (r) { return r[1] === ostatnia; }).map(function (r) { return JSON.parse(r[3]); });
  return {ok: true, backup: ostatnia, saved_at: String(zapisano), devices: devices};
}
