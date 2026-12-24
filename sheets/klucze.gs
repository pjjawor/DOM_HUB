/**
 * DomHub - kopia kluczy lokalnych Tuya jako PLIKI w folderze KLUCZE (Google Apps Script, Web App).
 *
 * Gdzie: arkusz "DomHub – klucze" (lezy w folderze DOMHUB/KLUCZE) -> Rozszerzenia -> Apps Script -> wklej caly plik.
 *        Arkusz sluzy tylko jako miejsce dla skryptu; kopie leza obok niego, w tym samym folderze.
 * Tajny klucz: Ustawienia projektu -> Wlasciwosci skryptu -> DOMHUB_KEYS_SECRET
 *              = [keys] secret w /etc/domhub/config.toml. INNY niz klucz arkusza zuzycia.
 * Wdrozenie: Wdroz -> Nowe wdrozenie -> Aplikacja internetowa, wykonuj jako: Ja, dostep: Kazdy.
 *            Google poprosi o zgode na Dysk (skrypt pisze i czyta tylko w folderze, w ktorym lezy arkusz).
 *
 * Pliki w folderze:
 *   devices-RRRR-MM-DD_GGMMSS.json  kopie devices.json (format tinytuya wizard - dziala z hubctl import-devices
 *                                   i z tinytuya na Windowsie); trzymane KOPII_MAX najnowszych, starsze do kosza
 *   sejf.json                       dane projektu iot.tuya.com ZASZYFROWANE haslem Piotra (skrypt nie umie ich odczytac)
 *   *.txt (Twoj)                    akcja "sekrety" oddaje najnowszy, zeby DomHub raz zalozyl sejf; potem mozna usunac
 *
 *   ustawienia-RRRR-MM-DD_GGMMSS.json  uklad panelu, automatyzacje, nazwy, listy i ustawienia (bez kluczy i hasel);
 *                                   KOPII_MAX najnowszych (app/domhub/care/backup.py)
 *
 * Akcje (POST JSON z polem secret): save, load, sekrety, sejf_zapisz, sejf_wczytaj, ustawienia_zapisz, ustawienia_wczytaj.
 */
var WERSJA = '2026-12-23';
var KOPII_MAX = 10;
var PREFIKS = 'devices-';
var SEJF = 'sejf.json';
var USTAWIENIA = 'ustawienia-';
var TXT_MAX = 20000;

function doGet() {
  return json_({ok: true, usluga: 'DomHub klucze (pliki)', wersja: WERSJA});
}

function doPost(e) {
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(30000)) return json_({ok: false, error: 'skrypt zajety'});
  try {
    var p = JSON.parse(e.postData.contents);
    var secret = PropertiesService.getScriptProperties().getProperty('DOMHUB_KEYS_SECRET');
    if (!secret) return json_({ok: false, error: 'brak DOMHUB_KEYS_SECRET we wlasciwosciach skryptu'});
    if (p.secret !== secret) return json_({ok: false, error: 'zly klucz'});
    var folder = folder_();
    if (p.action === 'save') return json_(zapisz_(folder, p.devices || []));
    if (p.action === 'load') return json_(wczytaj_(folder));
    if (p.action === 'sekrety') return json_(sekrety_(folder));
    if (p.action === 'sejf_zapisz') return json_(sejfZapisz_(folder, p.sejf));
    if (p.action === 'sejf_wczytaj') return json_(sejfWczytaj_(folder));
    if (p.action === 'ustawienia_zapisz') return json_(ustawieniaZapisz_(folder, p.dane));
    if (p.action === 'ustawienia_wczytaj') return json_(ustawieniaWczytaj_(folder));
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

/** Folder, w ktorym lezy arkusz (KLUCZE). */
function folder_() {
  var rodzice = DriveApp.getFileById(SpreadsheetApp.getActiveSpreadsheet().getId()).getParents();
  if (!rodzice.hasNext()) throw new Error('arkusz kluczy nie lezy w zadnym folderze');
  return rodzice.next();
}

/** Pliki z folderu (bez kosza) spelniajace warunek, od najnowszego. */
function pliki_(folder, warunek) {
  var out = [];
  var it = folder.getFiles();
  while (it.hasNext()) {
    var f = it.next();
    if (!f.isTrashed() && warunek(f)) out.push(f);
  }
  out.sort(function (a, b) { return b.getLastUpdated() - a.getLastUpdated() || (b.getName() > a.getName() ? 1 : -1); });
  return out;
}

function kopie_(folder) {
  return pliki_(folder, function (f) { return f.getName().indexOf(PREFIKS) === 0 && /\.json$/i.test(f.getName()); });
}

function zapisz_(folder, devices) {
  if (!devices.length) return {ok: false, error: 'pusta lista urzadzen'};
  var nazwa = PREFIKS + Utilities.formatDate(new Date(), 'Europe/Warsaw', 'yyyy-MM-dd_HHmmss') + '.json';
  folder.createFile(nazwa, JSON.stringify(devices, null, 4), 'application/json');
  var stare = kopie_(folder).slice(KOPII_MAX);
  stare.forEach(function (f) { f.setTrashed(true); });
  return {ok: true, backup: nazwa, devices: devices.length, usunieto: stare.length};
}

function wczytaj_(folder) {
  var k = kopie_(folder);
  if (!k.length) return {ok: false, error: 'brak kopii'};
  var devices = JSON.parse(k[0].getBlob().getDataAsString('UTF-8'));
  return {ok: true, backup: k[0].getName(), saved_at: String(k[0].getLastUpdated()), devices: devices};
}

/** Najnowszy plik .txt z folderu - jednorazowo do zalozenia sejfu. */
function sekrety_(folder) {
  var t = pliki_(folder, function (f) { return /\.txt$/i.test(f.getName()); });
  if (!t.length) return {ok: false, error: 'brak pliku .txt w folderze KLUCZE'};
  if (t[0].getSize() > TXT_MAX) return {ok: false, error: 'plik ' + t[0].getName() + ' jest za duzy'};
  return {ok: true, name: t[0].getName(), text: t[0].getBlob().getDataAsString('UTF-8')};
}

function sejfZapisz_(folder, sejf) {
  if (!sejf || typeof sejf !== 'object' || !sejf.ct || !sejf.salt || !sejf.nonce) {
    return {ok: false, error: 'niepoprawny sejf'};
  }
  var tresc = JSON.stringify(sejf, null, 2);
  var jest = pliki_(folder, function (f) { return f.getName() === SEJF; });
  if (jest.length) jest[0].setContent(tresc);   // Dysk trzyma poprzednie wersje pliku
  else folder.createFile(SEJF, tresc, 'application/json');
  return {ok: true};
}

function sejfWczytaj_(folder) {
  var jest = pliki_(folder, function (f) { return f.getName() === SEJF; });
  if (!jest.length) return {ok: false, error: 'brak sejf.json w folderze KLUCZE'};
  return {ok: true, saved_at: String(jest[0].getLastUpdated()), sejf: JSON.parse(jest[0].getBlob().getDataAsString('UTF-8'))};
}

/** Kopie ustawien DomHuba (bez sekretow), od najnowszej. */
function ustawienia_(folder) {
  return pliki_(folder, function (f) { return f.getName().indexOf(USTAWIENIA) === 0 && /\.json$/i.test(f.getName()); });
}

function ustawieniaZapisz_(folder, dane) {
  if (!dane || typeof dane !== 'object' || !dane.files) return {ok: false, error: 'pusta kopia ustawien'};
  var nazwa = USTAWIENIA + Utilities.formatDate(new Date(), 'Europe/Warsaw', 'yyyy-MM-dd_HHmmss') + '.json';
  folder.createFile(nazwa, JSON.stringify(dane, null, 1), 'application/json');
  var stare = ustawienia_(folder).slice(KOPII_MAX);
  stare.forEach(function (f) { f.setTrashed(true); });
  return {ok: true, backup: nazwa, usunieto: stare.length};
}

function ustawieniaWczytaj_(folder) {
  var k = ustawienia_(folder);
  if (!k.length) return {ok: false, error: 'brak kopii ustawien w folderze KLUCZE'};
  return {ok: true, backup: k[0].getName(), saved_at: String(k[0].getLastUpdated()), dane: JSON.parse(k[0].getBlob().getDataAsString('UTF-8'))};
}
