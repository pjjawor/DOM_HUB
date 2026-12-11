/**
 * DomHub - odbior danych zuzycia pradu z Chromebooka (Google Apps Script, Web App).
 *
 * Gdzie: arkusz "DomHub – zużycie prądu" -> Rozszerzenia -> Apps Script -> wklej caly plik.
 * Tajny klucz: Ustawienia projektu (zebatka) -> Wlasciwosci skryptu -> DOMHUB_SECRET
 *              = ta sama wartosc co sheet_secret w /etc/domhub/config.toml. Nie wpisuj go w kod.
 * Wdrozenie: Wdroz -> Nowe wdrozenie -> Aplikacja internetowa, wykonuj jako: Ja, dostep: Kazdy.
 *            Adres konczacy sie na /exec wpisz jako sheet_url w config.toml.
 *
 * Kontrakt paczki: KOLEKTOR.md w repo pjjawor/DOM_HUB.
 * Skrypt tylko przyjmuje dane. Koszty i podsumowania licza formuly arkusza.
 */
var WERSJA = '2026-12-11';
var OKNO = 4000;            // ile ostatnich wierszy przeszukiwac przy nadpisywaniu (aktualizacje dotycza swiezych przedzialow)
var ARKUSZ_GODZINY = 'Godziny';
var ARKUSZ_MIN = '5 minut';
var ARKUSZ_URZ = 'Urządzenia';
var ARKUSZ_INFO = 'Info';
var STREFA = 'Europe/Warsaw';

function doGet() {
  return json_({ok: true, usluga: 'DomHub odbior', wersja: WERSJA});
}

function doPost(e) {
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(60000)) return json_({ok: false, error: 'arkusz zajety, sprobuj pozniej'});
  try {
    var p = JSON.parse(e.postData.contents);
    var secret = PropertiesService.getScriptProperties().getProperty('DOMHUB_SECRET');
    if (!secret) return json_({ok: false, error: 'brak DOMHUB_SECRET we wlasciwosciach skryptu'});
    if (p.secret !== secret) return json_({ok: false, error: 'zly klucz'});
    var ss = SpreadsheetApp.getActiveSpreadsheet();
    var godziny = ss.getSheetByName(ARKUSZ_GODZINY);
    var minuty = ss.getSheetByName(ARKUSZ_MIN);
    if (p.reset) {
      if (p.reset.hour_from !== undefined && p.reset.hour_from !== null) usunOd_(godziny, p.reset.hour_from, 10);
      if (p.reset.min_from !== undefined && p.reset.min_from !== null) usunOd_(minuty, p.reset.min_from, 6);
    }
    var nh = zapisz_(godziny, (p.hour || []).map(function (r) {
      return [r[0], data_(r[0]), r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9]];
    }));
    var nm = zapisz_(minuty, (p.min || []).map(function (r) {
      return [r[0], data_(r[0]), r[2], r[3], r[4], r[5]];
    }));
    urzadzenia_(ss.getSheetByName(ARKUSZ_URZ), p.devices || []);
    info_(ss);
    return json_({ok: true, batch: p.batch, hour: nh, min: nm});
  } catch (err) {
    return json_({ok: false, error: String(err && err.message || err)});
  } finally {
    lock.releaseLock();
  }
}

/** Data w strefie arkusza z ts (sekundy UTC). */
function data_(ts) {
  return new Date(Number(ts) * 1000);
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

/** Numer ostatniego wiersza z danymi w kolumnie A (1 = tylko naglowek). */
function ostatni_(sh) {
  var max = sh.getMaxRows();
  var dol = sh.getRange(max, 1);
  if (dol.getValue() !== '') return max;
  var r = dol.getNextDataCell(SpreadsheetApp.Direction.UP).getRow();
  return Math.max(1, r);
}

/**
 * Wstawia lub nadpisuje wiersze. Klucz = ID urzadzenia (kolumna C) + ts (kolumna A).
 * Zwraca liczbe przyjetych wierszy (= tyle, ile przyszlo).
 */
function zapisz_(sh, rows) {
  if (!rows.length) return 0;
  var szer = rows[0].length;
  var ost = ostatni_(sh);
  var gdzie = {};
  if (ost >= 2) {
    var od = Math.max(2, ost - OKNO + 1);
    var stare = sh.getRange(od, 1, ost - od + 1, 3).getValues();
    for (var i = 0; i < stare.length; i++) {
      if (stare[i][0] !== '') gdzie[stare[i][2] + '|' + stare[i][0]] = od + i;
    }
  }
  var nowe = [];
  var nowePoz = {};
  rows.forEach(function (r) {
    var k = r[2] + '|' + r[0];
    if (gdzie[k]) {
      sh.getRange(gdzie[k], 1, 1, szer).setValues([r]);
    } else if (nowePoz[k] !== undefined) {
      nowe[nowePoz[k]] = r;               // ten sam klucz dwa razy w paczce: wygrywa ostatni
    } else {
      nowePoz[k] = nowe.length;
      nowe.push(r);
    }
  });
  if (nowe.length) {
    var brak = ost + nowe.length - sh.getMaxRows();
    if (brak > 0) sh.insertRowsAfter(sh.getMaxRows(), brak);
    sh.getRange(ost + 1, 1, nowe.length, szer).setValues(nowe);
  }
  return rows.length;
}

/** Usuwa wiersze z ts >= od (0 = wszystkie dane). Zostawia naglowek i jeden pusty wiersz. */
function usunOd_(sh, od, szer) {
  var ost = ostatni_(sh);
  if (ost < 2) return;
  var start = 2;
  if (Number(od) > 0) {
    sh.getRange(2, 1, ost - 1, szer).sort(1);
    var lo = 2, hi = ost + 1;                // pierwszy wiersz z ts >= od (wyszukiwanie binarne)
    while (lo < hi) {
      var mid = Math.floor((lo + hi) / 2);
      if (Number(sh.getRange(mid, 1).getValue()) >= Number(od)) hi = mid; else lo = mid + 1;
    }
    start = lo;
    if (start > ost) return;
  }
  sh.getRange(start, 1, ost - start + 1, szer).clearContent();
  var max = sh.getMaxRows();
  var pierwszyDoUsuniecia = Math.max(start, 2) + (start === 2 ? 1 : 0);
  if (max >= pierwszyDoUsuniecia) sh.deleteRows(pierwszyDoUsuniecia, max - pierwszyDoUsuniecia + 1);
}

function dataLokalna_(s) {
  if (!s) return '';
  try {
    return Utilities.parseDate(String(s), STREFA, 'yyyy-MM-dd HH:mm');
  } catch (e) {
    return String(s);
  }
}

/** Lista urzadzen: dopisuje nowe, aktualizuje nazwe i daty istniejacych (kolumny A-E). */
function urzadzenia_(sh, devices) {
  if (!devices.length) return;
  var ost = ostatni_(sh);
  var ids = ost >= 2 ? sh.getRange(2, 1, ost - 1, 1).getValues().map(function (r) { return r[0]; }) : [];
  var nowe = [];
  devices.forEach(function (d) {
    var wiersz = [d.id, d.nazwa || d.id, d.zrodlo || '', dataLokalna_(d.od), dataLokalna_(d.ostatni_odczyt)];
    var i = ids.indexOf(d.id);
    if (i >= 0) sh.getRange(i + 2, 1, 1, 5).setValues([wiersz]);
    else { nowe.push(wiersz); ids.push(d.id); }
  });
  if (nowe.length) {
    var brak = ost + nowe.length - sh.getMaxRows();
    if (brak > 0) sh.insertRowsAfter(sh.getMaxRows(), brak);
    sh.getRange(ost + 1, 1, nowe.length, 5).setValues(nowe);
  }
}

/** Licznik zajetych komorek (limit Google 20 mln na plik) i czas odbioru. */
function info_(ss) {
  var info = ss.getSheetByName(ARKUSZ_INFO);
  if (!info) return;
  var suma = 0;
  ss.getSheets().forEach(function (s) { suma += s.getMaxRows() * s.getMaxColumns(); });
  info.getRange(5, 2, 3, 1).setValues([[suma], [new Date()], [WERSJA]]);
}

/** Test z edytora: Uruchom -> test_ (dopisze i usunie probny wiersz). */
function test_() {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var sh = ss.getSheetByName(ARKUSZ_GODZINY);
  var ts = 4102444800;        // 2100-01-01: probny wiersz nie miesza sie z prawdziwymi danymi
  zapisz_(sh, [[ts, data_(ts), 'test:probny', 'TEST', 0.1, 100, 120, 60, 230, 100]]);
  Logger.log('Wiersz probny dopisany: ' + ostatni_(sh));
  usunOd_(sh, ts, 10);
  info_(ss);
  Logger.log('Wiersz probny usuniety, OK');
}
