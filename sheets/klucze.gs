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
 *
 * Sejf (od 2026-12-11): zakladka "Sejf" trzyma ZASZYFROWANE haslem Piotra dane projektu iot.tuya.com
 * (Access ID/Secret). Skrypt nie zna hasla i nie umie ich odczytac - tylko przechowuje blok.
 * Akcja "sekrety" oddaje Chromebookowi tresc najnowszego pliku .txt z folderu, w ktorym lezy ten arkusz
 * (KLUCZE), zeby raz zalozyc sejf. Wymaga zgody na dostep do Dysku przy wdrozeniu (DriveApp).
 * Po zalozeniu sejfu plik .txt mozna usunac z Dysku.
 */
var WERSJA = '2026-12-11b';
var SEJF = 'Sejf';
var TXT_MAX = 20000;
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
    if (p.action === 'sekrety') return json_(sekrety_());
    if (p.action === 'sejf_zapisz') return json_(sejfZapisz_(p.sejf));
    if (p.action === 'sejf_wczytaj') return json_(sejfWczytaj_());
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

/** Najnowszy plik .txt z folderu (folderow), w ktorym lezy arkusz. */
function sekrety_() {
  var plik = SpreadsheetApp.getActiveSpreadsheet().getId();
  var rodzice = DriveApp.getFileById(plik).getParents();
  var naj = null;
  while (rodzice.hasNext()) {
    var pliki = rodzice.next().getFiles();
    while (pliki.hasNext()) {
      var f = pliki.next();
      var txt = f.getMimeType() === MimeType.PLAIN_TEXT || /\.txt$/i.test(f.getName());
      if (txt && !f.isTrashed() && (!naj || f.getLastUpdated() > naj.getLastUpdated())) naj = f;
    }
  }
  if (!naj) return {ok: false, error: 'brak pliku .txt w folderze arkusza kluczy'};
  if (naj.getSize() > TXT_MAX) return {ok: false, error: 'plik ' + naj.getName() + ' jest za duzy'};
  return {ok: true, name: naj.getName(), text: naj.getBlob().getDataAsString('UTF-8')};
}

function sejfArkusz_() {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var sh = ss.getSheetByName(SEJF);
  if (!sh) {
    sh = ss.insertSheet(SEJF);
    sh.getRange(1, 1, 1, 2).setValues([['zapisano', 'sejf (zaszyfrowany haslem, nie da sie go odczytac bez hasla)']]);
  }
  return sh;
}

function sejfZapisz_(sejf) {
  if (!sejf || typeof sejf !== 'object' || !sejf.ct || !sejf.salt || !sejf.nonce) {
    return {ok: false, error: 'niepoprawny sejf'};
  }
  sejfArkusz_().getRange(2, 1, 1, 2).setValues([[new Date(), JSON.stringify(sejf)]]);
  return {ok: true};
}

function sejfWczytaj_() {
  var sh = sejfArkusz_();
  if (sh.getLastRow() < 2) return {ok: false, error: 'brak sejfu w arkuszu'};
  var w = sh.getRange(2, 1, 1, 2).getValues()[0];
  return {ok: true, saved_at: String(w[0]), sejf: JSON.parse(w[1])};
}
