/**
 * DomHub - panel arkusza "DomHub – zużycie prądu" (Google Apps Script).
 *
 * Gdzie: ten sam projekt Apps Script co odbior.gs -> Plik -> + -> Skrypt -> nazwa "panel" -> wklej caly plik.
 * Pierwsze uruchomienie: wybierz funkcje zbudujPanel -> Uruchom (zgoda na uprawnienia), potem
 *   Wdroz -> Zarzadzaj wdrozeniami -> olowek -> Nowa wersja.
 * Potem panel odbudowuje sie sam: po zmianie wersji skryptu i gdy DomHub przysle nowe urzadzenie.
 * Recznie: menu "DomHub" -> "Odbuduj panel".
 *
 * Jak to dziala: panelZadania_() sklada liste zadan spreadsheets.batchUpdate (Sheets API v4), a zbudujPanel()
 * wysyla je: region en_US -> zakladki, formuly i wyglad (jedno zapytanie, wszystko albo nic) -> wykresy -> pl_PL.
 * Te same zadania testuje tests/gas/test_gas.js; zostaly tez sprawdzone na zywym arkuszu z danymi przykladowymi.
 *
 * Zasada: skrypt nie liczy kosztow. Wszystkie liczby to formuly arkusza nad zakladkami
 * Godziny, 5 minut, Urzadzenia i Cennik. Nowe urzadzenie pojawia sie w formulach samo;
 * odbudowa poprawia tylko liczbe serii na wykresach.
 */
var PANEL_WERSJA = '2026-12-13a';

var P_TAB = {pulpit: 'Pulpit', stat: 'Statystyki', zest: 'Zestawienie', cennik: 'Cennik', obl: 'Obliczenia',
             urz: 'Urządzenia', godz: 'Godziny', min: '5 minut', info: 'Info'};
var P_ID = {pulpit: 7101, stat: 7102, zest: 7103, obl: 7104, cennik: 7105};
var P_STARE = ['Dni', 'Miesiące'];              // zakladki z pierwszej wersji arkusza, zastapione przez nowe
var P_WSZYSTKIE = 'Wszystkie urządzenia';
var P_OKRESY = ['Dzień', 'Tydzień', 'Miesiąc', 'Rok'];
var P_MIES = ['sty', 'lut', 'mar', 'kwi', 'maj', 'cze', 'lip', 'sie', 'wrz', 'paź', 'lis', 'gru'];
var P_MIES_M = ['styczeń', 'luty', 'marzec', 'kwiecień', 'maj', 'czerwiec', 'lipiec', 'sierpień', 'wrzesień',
                'październik', 'listopad', 'grudzień'];
var P_MIES_D = ['stycznia', 'lutego', 'marca', 'kwietnia', 'maja', 'czerwca', 'lipca', 'sierpnia', 'września',
                'października', 'listopada', 'grudnia'];
var P_DNI = ['pon', 'wt', 'śr', 'czw', 'pt', 'sob', 'nd'];

// Stawki taryfowe ENEA G11 na 2026 (z faktury Piotra, str. 2). Ceny netto; VAT osobno. Same stawki, bez danych z rachunku:
// repo jest publiczne, dlatego zuzycie i kwota faktury nie sa tu wpisane (pola sprawdzenia wypelnia sie w arkuszu).
var P_CENNIK_START = [['2026-01-01', 'ENEA Sprzedaż, G11', 0.5485, 0.2456, 0.0332, 0.0073, 0.0030, 0.23,
                       19.92, 7.45, 17.18, 0,
                       'Faktura ENEA (G11, 2026), str. 2. Akcyza jest w cenie energii. Abonament 0 zł (na fakturze 0,0000).']];

var P_KOL = {
  ink: '#0f172a', sub: '#64748b', line: '#e2e8f0', card: '#f8fafc', head: '#f1f5f9', white: '#ffffff',
  blue: '#2563eb', green: '#16a34a', amber: '#d97706', slate: '#475569', violet: '#7c3aed', teal: '#0d9488',
  input: '#fef9c3', pick: '#eff6ff', pickLine: '#93c5fd', band: '#0f172a', bandSub: '#94a3b8'
};
var P_FONT = 'Roboto';
var P_FMT = {
  zl: ['NUMBER', '#,##0.00" zł"'], kwh: ['NUMBER', '#,##0.00" kWh"'], kwh3: ['NUMBER', '#,##0.000'],
  w: ['NUMBER', '#,##0" W"'], h: ['NUMBER', '#,##0.0" h"'], proc: ['PERCENT', '0.0%'],
  zmiana: ['PERCENT', '+0.0%;-0.0%;0.0%'], cena: ['NUMBER', '0.0000" zł/kWh"'], stawka: ['NUMBER', '0.0000'],
  zlmc: ['NUMBER', '#,##0.00" zł/mc"'], data: ['DATE', 'd.mm.yyyy'], dzien: ['DATE', 'd.mm'],
  czas: ['DATE_TIME', 'd.mm.yyyy HH:mm'], godz: ['DATE_TIME', 'HH:mm'], liczba: ['NUMBER', '#,##0.00'],
  calk: ['NUMBER', '0'], kwhPop: ['NUMBER', '"poprzednio "#,##0.00" kWh"'], zlPop: ['NUMBER', '"poprzednio "#,##0.00" zł"'],
  pracy: ['NUMBER', '"czas pracy "#,##0.0" h"'], tekst: ['TEXT', '@']
};

// ---------------------------------------------------------------- uruchamianie (tylko Apps Script)

function onOpen() {
  try {
    SpreadsheetApp.getUi().createMenu('DomHub').addItem('Odbuduj panel', 'zbudujPanel').addToUi();
  } catch (e) { /* brak interfejsu, np. przy wywolaniu z doPost */ }
}

/** Menu i edytor: buduje albo odbudowuje panel. */
function zbudujPanel() {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  SpreadsheetApp.openById(ss.getId());          // wymusza pelny zakres "spreadsheets" dla tokenu Sheets API
  var stan = panelStan_(ss);
  var req = panelZadania_(stan);
  // Sheets API czyta formuly wedlug ustawien regionalnych arkusza z chwili zapytania (pl_PL: srednik, przecinek
  // dziesietny). Formuly sa pisane po angielsku, wiec na czas budowy arkusz dostaje en_US, potem pl_PL.
  // Sprawdzone na zywym arkuszu: zmiana w tym samym zapytaniu nie wystarcza, potrzebne sa osobne zapytania.
  // Wykresy osobno i po chwili: wykres dodany w tym samym zapytaniu co formuly, z ktorych czyta, traci serie
  // (zakres jest jeszcze pusty). Sprawdzone na zywym arkuszu. Odpowiedz API pokazuje, ile serii zostalo;
  // brakujace wykresy sa dodawane jeszcze raz.
  var wykresy = req.filter(function (q) { return q.addChart; });
  var reszta = req.filter(function (q) { return !q.addChart; });
  panelApi_(ss, [panelRegion_('en_US')]);
  try {
    panelApi_(ss, reszta);
    Utilities.sleep(3000);
    var braki = panelBrakiWykresow_(wykresy, panelApi_(ss, wykresy));
    for (var proba = 0; braki.length && proba < 2; proba++) {
      Utilities.sleep(5000);
      var ponownie = [];
      braki.forEach(function (b) {
        ponownie.push({deleteEmbeddedObject: {objectId: b.chartId}});
        ponownie.push(b.zadanie);
      });
      var odp = panelApi_(ss, ponownie);
      braki = panelBrakiWykresow_(braki.map(function (b) { return b.zadanie; }),
        {replies: (odp.replies || []).filter(function (r, i) { return i % 2 === 1; })});
    }
  } finally {
    panelApi_(ss, [panelRegion_('pl_PL')]);
  }
  PropertiesService.getScriptProperties().setProperty('PANEL_STAN', panelOdcisk_(stan));
  panelInfo_(ss, 'zbudowany ' + Utilities.formatDate(new Date(), 'Europe/Warsaw', 'yyyy-MM-dd HH:mm') + ', urządzeń: ' + stan.urz);
  try { ss.toast('Panel gotowy.', 'DomHub', 5); } catch (e) {}
  return req.length;
}

/** Wolane z doPost po zapisie danych: odbudowa po nowej wersji skryptu albo zmianie liczby urzadzen. */
function panelPoOdbiorze_(ss) {
  var stan = panelStan_(ss);
  var props = PropertiesService.getScriptProperties();
  if (props.getProperty('PANEL_STAN') === panelOdcisk_(stan)) return false;
  try {
    zbudujPanel();
    return true;
  } catch (e) {
    panelInfo_(ss, 'BŁĄD budowy panelu: ' + String(e && e.message || e).slice(0, 300));
    props.setProperty('PANEL_STAN', panelOdcisk_(stan));      // nie probuj przy kazdej paczce; menu "Odbuduj panel"
    return false;
  }
}

/** Wykresy, ktore wrocily z mniejsza liczba serii niz w zadaniu: [{chartId, zadanie}]. */
function panelBrakiWykresow_(zadania, odp) {
  var braki = [];
  (odp.replies || []).forEach(function (r, i) {
    if (!r || !r.addChart || !zadania[i]) return;
    var chciane = zadania[i].addChart.chart.spec, dostane = r.addChart.chart.spec || {};
    var n = function (s) { return s.basicChart ? (s.basicChart.series || []).length : (s.pieChart && s.pieChart.series ? 1 : 0); };
    if (n(dostane) < n(chciane)) braki.push({chartId: r.addChart.chart.chartId, zadanie: zadania[i]});
  });
  return braki;
}

function panelApi_(ss, req) {
  if (!req.length) return {replies: []};
  // Usluga zaawansowana "Google Sheets API" (Uslugi + w edytorze): sama wlacza API w projekcie skryptu
  if (typeof Sheets !== 'undefined' && Sheets.Spreadsheets && Sheets.Spreadsheets.batchUpdate) {
    return Sheets.Spreadsheets.batchUpdate({requests: req}, ss.getId()) || {replies: []};
  }
  var resp = UrlFetchApp.fetch('https://sheets.googleapis.com/v4/spreadsheets/' + ss.getId() + ':batchUpdate', {
    method: 'post', contentType: 'application/json', muteHttpExceptions: true,
    headers: {Authorization: 'Bearer ' + ScriptApp.getOAuthToken()},
    payload: JSON.stringify({requests: req})
  });
  var kod = resp.getResponseCode(), tresc = resp.getContentText() || '';
  if (kod === 403 && tresc.indexOf('SERVICE_DISABLED') >= 0) {
    throw new Error('Sheets API jest wyłączone w projekcie skryptu. W edytorze Apps Script: po lewej „Usługi” (+) → ' +
      '„Google Sheets API” → Dodaj. Potem uruchom zbudujPanel jeszcze raz.');
  }
  if (kod !== 200) throw new Error('Sheets API ' + kod + ': ' + tresc.slice(0, 600));
  return JSON.parse(tresc || '{}');
}

/** Ustawienia regionalne arkusza (osobne zapytanie przed i po budowie, patrz zbudujPanel). */
function panelRegion_(locale) {
  return {updateSpreadsheetProperties: {properties: {locale: locale, timeZone: 'Europe/Warsaw'}, fields: 'locale,timeZone'}};
}

function panelOdcisk_(stan) {
  return PANEL_WERSJA + '|' + stan.urz;
}

function panelInfo_(ss, tekst) {
  var info = ss.getSheetByName(P_TAB.info);
  if (!info) return;
  if (info.getMaxRows() < 10) info.insertRowsAfter(info.getMaxRows(), 10 - info.getMaxRows());
  info.getRange(9, 1, 2, 2).setValues([['Panel (wersja skryptu)', PANEL_WERSJA], ['Panel', tekst]]);
}

/** Odczyt stanu arkusza potrzebny do zlozenia zadan. */
function panelStan_(ss) {
  var arkusze = {};
  ss.getSheets().forEach(function (s) {
    arkusze[s.getName()] = {id: s.getSheetId(), wiersze: s.getMaxRows(), kolumny: s.getMaxColumns()};
  });
  var c = ss.getSheetByName(P_TAB.cennik);
  var cennikMoj = !!c && c.getMaxColumns() >= 14 && c.getMaxRows() >= 5 &&
    String(c.getRange(4, 1).getValue()) === 'Obowiązuje od' && String(c.getRange(4, 9).getValue()) === 'Cena 1 kWh brutto';
  var wybor = {};
  var st = ss.getSheetByName(P_TAB.stat);
  if (st && st.getMaxRows() >= 5 && st.getMaxColumns() >= 9) {
    var w = st.getRange(5, 2).getValue(), o = st.getRange(5, 6).getValue(), d = st.getRange(5, 9).getValue();
    if (w) wybor.urz = String(w);
    if (o) wybor.okres = String(o);
    if (d instanceof Date) wybor.data = Math.round((Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) - Date.UTC(1899, 11, 30)) / 86400000);
  }
  var u = ss.getSheetByName(P_TAB.urz), n = 0;
  if (u && u.getMaxRows() >= 2) {
    u.getRange(2, 1, u.getMaxRows() - 1, 1).getValues().forEach(function (r) { if (r[0] !== '') n++; });
  }
  return {arkusze: arkusze, cennikMoj: cennikMoj, wybor: wybor, urz: n};
}

// ---------------------------------------------------------------- pomocnicze: zakresy, komorki, formaty

function pKol_(litery) {
  var n = 0;
  for (var i = 0; i < litery.length; i++) n = n * 26 + (litery.charCodeAt(i) - 64);
  return n - 1;
}
function pLit_(idx) {
  var s = '';
  idx += 1;
  while (idx > 0) { var m = (idx - 1) % 26; s = String.fromCharCode(65 + m) + s; idx = Math.floor((idx - 1) / 26); }
  return s;
}
/** 'B5:D7' / 'K1:O' / 'C:C' / 'B5' -> GridRange (0-based, koniec wylacznie). */
function pZ_(sid, a1) {
  var cz = a1.split(':');
  var p = function (s) { var m = /^([A-Z]*)(\d*)$/.exec(s); return {c: m[1] ? pKol_(m[1]) : null, r: m[2] ? Number(m[2]) - 1 : null}; };
  var a = p(cz[0]), b = cz.length > 1 ? p(cz[1]) : a;
  var g = {sheetId: sid};
  if (a.r !== null) g.startRowIndex = a.r;
  if (b.r !== null) g.endRowIndex = b.r + 1;
  if (a.c !== null) g.startColumnIndex = a.c;
  if (b.c !== null) g.endColumnIndex = b.c + 1;
  return g;
}
function pRgb_(hex) {
  var h = hex.replace('#', '');
  var k = function (i) { return Math.round(parseInt(h.slice(i, i + 2), 16) / 255 * 1000) / 1000; };
  return {rgbColor: {red: k(0), green: k(2), blue: k(4)}};
}
function pWart_(v) {
  if (v === null || v === undefined) return {};
  if (typeof v === 'number') return {userEnteredValue: {numberValue: v}};
  if (typeof v === 'boolean') return {userEnteredValue: {boolValue: v}};
  v = String(v);
  if (v.charAt(0) === '=') return {userEnteredValue: {formulaValue: v}};
  return {userEnteredValue: {stringValue: v}};
}
/** Wartosci i formuly od komorki startowej (wiersze tablicy 2D). */
function pWpisz_(sid, a1, wiersze) {
  var g = pZ_(sid, a1);
  return {updateCells: {start: {sheetId: sid, rowIndex: g.startRowIndex, columnIndex: g.startColumnIndex},
    rows: wiersze.map(function (r) { return {values: r.map(pWart_)}; }), fields: 'userEnteredValue'}};
}
/** Ta sama formula/wartosc w calym zakresie (formuly z ROW() dzialaja w kazdym wierszu tak samo). */
function pPowiel_(sid, a1, v) {
  return {repeatCell: {range: pZ_(sid, a1), cell: pWart_(v), fields: 'userEnteredValue'}};
}
/** CellFormat z prostych opcji; zwraca [format, lista pol bez przedrostka]. */
function pCF_(o) {
  var f = {}, pola = [];
  var tf = {};
  if (o.bold !== undefined) { tf.bold = o.bold; pola.push('textFormat.bold'); }
  if (o.italic !== undefined) { tf.italic = o.italic; pola.push('textFormat.italic'); }
  if (o.size) { tf.fontSize = o.size; pola.push('textFormat.fontSize'); }
  if (o.font) { tf.fontFamily = o.font; pola.push('textFormat.fontFamily'); }
  if (o.fg) { tf.foregroundColorStyle = pRgb_(o.fg); pola.push('textFormat.foregroundColorStyle'); }
  if (pola.length) f.textFormat = tf;
  if (o.bg) { f.backgroundColorStyle = pRgb_(o.bg); pola.push('backgroundColorStyle'); }
  if (o.align) { f.horizontalAlignment = o.align; pola.push('horizontalAlignment'); }
  if (o.valign) { f.verticalAlignment = o.valign; pola.push('verticalAlignment'); }
  if (o.wrap) { f.wrapStrategy = o.wrap; pola.push('wrapStrategy'); }
  if (o.num) { f.numberFormat = {type: P_FMT[o.num][0], pattern: P_FMT[o.num][1]}; pola.push('numberFormat'); }
  if (o.pad) { f.padding = o.pad; pola.push('padding'); }
  if (o.borders) { f.borders = o.borders; pola.push('borders'); }
  return [f, pola];
}
function pFormat_(sid, a1, o) {
  var cf = pCF_(o);
  return {repeatCell: {range: pZ_(sid, a1), cell: {userEnteredFormat: cf[0]},
    fields: cf[1].map(function (p) { return 'userEnteredFormat.' + p; }).join(',')}};
}
function pRamka_(sid, a1, o) {
  var r = {range: pZ_(sid, a1)};
  ['top', 'bottom', 'left', 'right', 'innerHorizontal', 'innerVertical'].forEach(function (k) {
    if (o[k]) r[k] = {style: o[k][1] || 'SOLID', colorStyle: pRgb_(o[k][0])};
  });
  return {updateBorders: r};
}
function pScal_(sid, a1) { return {mergeCells: {range: pZ_(sid, a1), mergeType: 'MERGE_ALL'}}; }
function pSzer_(sid, od, doK, px) {
  return {updateDimensionProperties: {range: {sheetId: sid, dimension: 'COLUMNS', startIndex: pKol_(od), endIndex: pKol_(doK) + 1},
    properties: {pixelSize: px}, fields: 'pixelSize'}};
}
function pWys_(sid, od, doW, px) {
  return {updateDimensionProperties: {range: {sheetId: sid, dimension: 'ROWS', startIndex: od - 1, endIndex: doW},
    properties: {pixelSize: px}, fields: 'pixelSize'}};
}
function pNotka_(sid, a1, tekst) {
  var g = pZ_(sid, a1);
  return {updateCells: {start: {sheetId: sid, rowIndex: g.startRowIndex, columnIndex: g.startColumnIndex},
    rows: [{values: [{note: tekst}]}], fields: 'note'}};
}
function pNowy_(sid, tytul, wiersze, kolumny, kolor, ukryjSiatke) {
  return {addSheet: {properties: {sheetId: sid, title: tytul, gridProperties: {rowCount: wiersze, columnCount: kolumny, hideGridlines: !!ukryjSiatke},
    tabColorStyle: pRgb_(kolor)}}};
}

/** Pasek tytulowy, podtytul i krój pisma calej zakladki. */
function pNaglowek_(sid, tytul, podtytul, ostKol, wierszy) {
  return [
    pFormat_(sid, 'A1:' + ostKol + wierszy, {font: P_FONT, fg: P_KOL.ink, valign: 'MIDDLE'}),
    pFormat_(sid, 'A1:' + ostKol + '2', {bg: P_KOL.band}),
    pWpisz_(sid, 'B1', [[tytul]]),
    pWpisz_(sid, 'B2', [[podtytul]]),
    pFormat_(sid, 'B1', {bold: true, size: 18, fg: P_KOL.white}),
    pFormat_(sid, 'B2', {size: 10, fg: P_KOL.bandSub}),
    pWys_(sid, 1, 1, 46), pWys_(sid, 2, 2, 26), pWys_(sid, 3, 3, 10)
  ];
}
function pSekcja_(sid, a1, tekst) {
  return [pWpisz_(sid, a1, [[tekst]]), pFormat_(sid, a1, {bold: true, size: 12, fg: P_KOL.ink})];
}
/**
 * Kafelek: 3 wiersze (etykieta, wartosc, dopisek) na 2 scalonych kolumnach.
 * k = {kol: 'B', wiersz: 4, etykieta, wartosc (formula), num, dopisek (tekst albo formula), dnum, kolor}
 */
function pKafel_(sid, k) {
  var c1 = k.kol, c2 = pLit_(pKol_(k.kol) + 1), w = k.wiersz;
  var blok = c1 + w + ':' + c2 + (w + 2);
  var komorka = function (v, o) {
    var c = pWart_(v);
    var cf = pCF_(o);
    c.userEnteredFormat = cf[0];
    return {values: [c]};
  };
  return [
    {mergeCells: {range: pZ_(sid, blok), mergeType: 'MERGE_ROWS'}},
    pFormat_(sid, blok, {bg: P_KOL.card, align: 'LEFT', pad: {left: 10, right: 6, top: 2, bottom: 2}}),
    {updateCells: {start: {sheetId: sid, rowIndex: w - 1, columnIndex: pKol_(c1)}, fields: 'userEnteredValue,userEnteredFormat.textFormat,userEnteredFormat.numberFormat',
      rows: [komorka(k.etykieta, {size: 9, bold: true, fg: P_KOL.sub, font: P_FONT}),
        komorka(k.wartosc, {size: 20, bold: true, fg: P_KOL.ink, font: P_FONT, num: k.num}),
        komorka(k.dopisek || '', {size: 9, bold: false, fg: P_KOL.sub, font: P_FONT, num: k.dnum || 'tekst'})]}},
    pRamka_(sid, c1 + w + ':' + c2 + w, {top: [k.kolor, 'SOLID_THICK']}),
    pRamka_(sid, blok, {left: [P_KOL.white, 'SOLID_THICK'], right: [P_KOL.white, 'SOLID_THICK']})];
}
/** Naglowek tabeli + cienkie linie. */
function pTabela_(sid, naglowekA1, cialoA1) {
  return [pFormat_(sid, naglowekA1, {bold: true, size: 9, bg: P_KOL.head, fg: P_KOL.slate, wrap: 'WRAP'}),
    pRamka_(sid, naglowekA1, {bottom: [P_KOL.line]}),
    pRamka_(sid, cialoA1, {innerHorizontal: [P_KOL.line], bottom: [P_KOL.line]})];
}

/**
 * Tabela o zmiennej liczbie wierszy (wynik SORT/FILTER): naglowek + delikatne pasy tylko na wypelnionych wierszach
 * (formatowanie warunkowe), zeby puste wiersze pod spodem nie wygladaly jak pusta tabela.
 */
function pTabelaDyn_(sid, naglowekA1, cialoA1, kolKlucz) {
  var g = pZ_(sid, cialoA1);
  var w0 = g.startRowIndex + 1;
  return [pFormat_(sid, naglowekA1, {bold: true, size: 9, bg: P_KOL.head, fg: P_KOL.slate, wrap: 'WRAP'}),
    pRamka_(sid, naglowekA1, {bottom: [P_KOL.line]}),
    {addConditionalFormatRule: {index: 0, rule: {ranges: [g], booleanRule: {
      condition: {type: 'CUSTOM_FORMULA', values: [{userEnteredValue: '=AND($' + kolKlucz + w0 + '<>"",ISEVEN(ROW()))'}]},
      format: {backgroundColorStyle: pRgb_(P_KOL.card)}}}}}];
}

// ---------------------------------------------------------------- wykresy

function pSpec_(tytul) {
  return {title: tytul, fontName: P_FONT, titleTextFormat: {fontFamily: P_FONT, fontSize: 12, bold: true, foregroundColorStyle: pRgb_(P_KOL.ink)},
    backgroundColorStyle: pRgb_(P_KOL.white)};
}
function pPoz_(sid, kotwica, w, h) {
  var g = pZ_(sid, kotwica);
  return {overlayPosition: {anchorCell: {sheetId: sid, rowIndex: g.startRowIndex, columnIndex: g.startColumnIndex},
    offsetXPixels: 0, offsetYPixels: 4, widthPixels: w, heightPixels: h}};
}
function pSeria_(sid, a1, os, typ, kolor) {
  var s = {series: {sourceRange: {sources: [pZ_(sid, a1)]}}, targetAxis: os};
  if (typ) s.type = typ;
  if (kolor) s.colorStyle = pRgb_(kolor);
  if (typ === 'LINE') s.lineStyle = {width: 3};
  return s;
}
/** Slupki kWh + linia zl na drugiej osi. */
function pWykresKombi_(sid, tytul, dziedzina, kwh, zl, kotwica, w, h) {
  var spec = pSpec_(tytul);
  spec.basicChart = {chartType: 'COMBO', legendPosition: 'BOTTOM_LEGEND', headerCount: 1,
    axis: [{position: 'BOTTOM_AXIS'}, {position: 'LEFT_AXIS', title: 'kWh'}, {position: 'RIGHT_AXIS', title: 'zł'}],
    domains: [{domain: {sourceRange: {sources: [pZ_(sid, dziedzina)]}}}],
    series: [pSeria_(sid, kwh, 'LEFT_AXIS', 'COLUMN', '#3b82f6'), pSeria_(sid, zl, 'RIGHT_AXIS', 'LINE', P_KOL.green)]};
  return {addChart: {chart: {spec: spec, position: pPoz_(sid, kotwica, w, h)}}};
}
function pWykresProsty_(sid, typ, tytul, dziedzina, serie, kolory, osY, kotwica, w, h, sklejony) {
  var spec = pSpec_(tytul);
  spec.basicChart = {chartType: typ, legendPosition: serie.length > 1 ? 'BOTTOM_LEGEND' : 'NO_LEGEND', headerCount: 1,
    axis: [{position: 'BOTTOM_AXIS'}, {position: 'LEFT_AXIS', title: osY}],
    domains: [{domain: {sourceRange: {sources: [pZ_(sid, dziedzina)]}}}],
    series: serie.map(function (a1, i) { return pSeria_(sid, a1, 'LEFT_AXIS', null, kolory ? kolory[i % kolory.length] : null); })};
  if (sklejony) spec.basicChart.stackedType = 'STACKED';
  if (typ === 'LINE') spec.basicChart.lineSmoothing = true;
  return {addChart: {chart: {spec: spec, position: pPoz_(sid, kotwica, w, h)}}};
}
function pWykresKolo_(sid, tytul, dziedzina, wartosci, kotwica, w, h) {
  var spec = pSpec_(tytul);
  spec.pieChart = {legendPosition: 'RIGHT_LEGEND', pieHole: 0.55,
    domain: {sourceRange: {sources: [pZ_(sid, dziedzina)]}}, series: {sourceRange: {sources: [pZ_(sid, wartosci)]}}};
  return {addChart: {chart: {spec: spec, position: pPoz_(sid, kotwica, w, h)}}};
}
var P_PALETA = ['#3b82f6', '#16a34a', '#f59e0b', '#8b5cf6', '#ef4444', '#06b6d4', '#ec4899', '#84cc16', '#64748b', '#f97316',
                '#14b8a6', '#a855f7'];

// ---------------------------------------------------------------- formuly

function pZakresy_() {
  var g = "'" + P_TAB.godz + "'!";
  return {E: g + '$E$2:$E', C: g + '$C$2:$C', L: g + '$L$2:$L', M: g + '$M$2:$M', N: g + '$N$2:$N', O: g + '$O$2:$O',
    G: g + '$G$2:$G', H: g + '$H$2:$H', A: g + '$A$2:$A', B: g + '$B$2:$B',
    U: "'" + P_TAB.urz + "'!", O5: "'" + P_TAB.min + "'!", OB: P_TAB.obl + '!', CN: P_TAB.cennik + '!'};
}
function pChoose_(idx, lista) {
  return 'CHOOSE(' + idx + ',' + lista.map(function (s) { return '"' + s + '"'; }).join(',') + ')';
}

// ---------------------------------------------------------------- zadania

/**
 * Lista zadan batchUpdate dla stanu arkusza (panelStan_). Czysta funkcja, bez wywolan Google.
 */
function panelZadania_(stan) {
  var R = [];
  var z = pZakresy_();
  var A = stan.arkusze;
  var n = stan.urz;
  var wolneId = function (pref) {
    var zajete = {};
    Object.keys(A).forEach(function (k) { zajete[A[k].id] = true; });
    var id = pref;
    while (zajete[id]) id += 100;
    return id;
  };
  if (!A[P_TAB.godz] || !A[P_TAB.urz] || !A[P_TAB.min]) throw new Error('Brak zakladek Godziny, 5 minut albo Urządzenia');
  var sG = A[P_TAB.godz].id, sU = A[P_TAB.urz].id, s5 = A[P_TAB.min].id;

  // 1. usun stare zakladki panelu (same formuly; odbuduje je ponizej)
  [P_TAB.pulpit, P_TAB.stat, P_TAB.zest, P_TAB.obl].concat(P_STARE).forEach(function (t) {
    if (A[t]) R.push({deleteSheet: {sheetId: A[t].id}});
  });
  var zajete = {};
  Object.keys(A).forEach(function (k) {
    if ([P_TAB.pulpit, P_TAB.stat, P_TAB.zest, P_TAB.obl].concat(P_STARE).indexOf(k) < 0) zajete[A[k].id] = true;
  });
  var id = function (pref) { var i = pref; while (zajete[i]) i += 100; zajete[i] = true; return i; };
  var sP = id(P_ID.pulpit), sS = id(P_ID.stat), sZ = id(P_ID.zest), sO = id(P_ID.obl);

  // 2. Cennik: zostaw moj, cudzy przemianuj i zaloz nowy
  var sC, nowyCennik = false;
  if (A[P_TAB.cennik] && stan.cennikMoj) {
    sC = A[P_TAB.cennik].id;
  } else {
    if (A[P_TAB.cennik]) {
      var nazwa = 'Cennik (poprzedni)', i2 = 2;
      while (A[nazwa]) nazwa = 'Cennik (poprzedni ' + (i2++) + ')';
      R.push({updateSheetProperties: {properties: {sheetId: A[P_TAB.cennik].id, title: nazwa}, fields: 'title'}});
    }
    sC = id(P_ID.cennik);
    nowyCennik = true;
  }

  // 3. kolumny pomocnicze w danych
  if (A[P_TAB.godz].kolumny < 15) R.push({appendDimension: {sheetId: sG, dimension: 'COLUMNS', length: 15 - A[P_TAB.godz].kolumny}});
  if (A[P_TAB.urz].kolumny < 17) R.push({appendDimension: {sheetId: sU, dimension: 'COLUMNS', length: 17 - A[P_TAB.urz].kolumny}});

  // 4. nowe zakladki
  R.push(pNowy_(sP, P_TAB.pulpit, 95, 14, P_KOL.blue, true));
  R.push(pNowy_(sS, P_TAB.stat, 85, 14, P_KOL.violet, true));
  R.push(pNowy_(sZ, P_TAB.zest, 70, 60, P_KOL.teal, true));
  R.push(pNowy_(sO, P_TAB.obl, 330, 110, '#94a3b8', false));
  if (nowyCennik) R.push(pNowy_(sC, P_TAB.cennik, 40, 20, P_KOL.amber, false));

  if (nowyCennik) R = R.concat(pCennik_(sC));
  R = R.concat(pGodziny_(sG, z));
  R = R.concat(pUrzadzenia_(sU, z));
  R = R.concat(pObliczenia_(sO, z));
  R = R.concat(pPulpit_(sP, sO, z, n));
  R = R.concat(pStatystyki_(sS, sO, z, stan.wybor || {}));
  R = R.concat(pZestawienie_(sZ, z, n));

  // 5. kolejnosc zakladek
  var kolej = [[sP], [sS], [sZ], [sC], [sU], [sG], [s5], [sO]];
  if (A[P_TAB.info]) kolej.push([A[P_TAB.info].id]);
  kolej.forEach(function (k, i) {
    R.push({updateSheetProperties: {properties: {sheetId: k[0], index: i}, fields: 'index'}});
  });
  [sU, sG, s5].concat(A[P_TAB.info] ? [A[P_TAB.info].id] : []).forEach(function (s) {
    R.push({updateSheetProperties: {properties: {sheetId: s, tabColorStyle: pRgb_('#cbd5e1')}, fields: 'tabColorStyle'}});
  });
  return R;
}

function pCennik_(s) {
  var R = [];
  R.push(pWpisz_(s, 'A1', [['Cennik prądu'], ['Każdy wiersz to stawki obowiązujące od podanej daty. Nowa taryfa albo nowa faktura z innymi cenami: dopisz wiersz pod spodem, starych nie zmieniaj. Żółte pola wpisujesz z faktury (ceny netto), kolumny I i N liczą się same.']]));
  var nag = ['Obowiązuje od', 'Sprzedawca, taryfa', 'Energia czynna (zł/kWh)', 'Opłata zmienna sieciowa (zł/kWh)', 'Opłata jakościowa (zł/kWh)',
    'Opłata OZE (zł/kWh)', 'Opłata kogeneracyjna (zł/kWh)', 'VAT', 'Cena 1 kWh brutto', 'Opłata handlowa (zł/mc)',
    'Opłata stała sieciowa (zł/mc)', 'Opłata mocowa (zł/mc)', 'Opłata abonamentowa (zł/mc)', 'Opłaty stałe brutto (zł/mc)', 'Źródło'];
  R.push(pWpisz_(s, 'A4', [nag]));
  R.push(pWpisz_(s, 'I4', [['={"Cena 1 kWh brutto";ARRAYFORMULA(IF(A5:A="",,(C5:C+D5:D+E5:E+F5:F+G5:G)*(1+H5:H)))}']]));
  R.push(pWpisz_(s, 'N4', [['={"Opłaty stałe brutto (zł/mc)";ARRAYFORMULA(IF(A5:A="",,(J5:J+K5:K+L5:L+M5:M)*(1+H5:H)))}']]));
  P_CENNIK_START.forEach(function (w, i) {
    var d = w[0].split('-');
    R.push(pWpisz_(s, 'A' + (5 + i), [['=DATE(' + Number(d[0]) + ',' + Number(d[1]) + ',' + Number(d[2]) + ')', w[1], w[2], w[3], w[4], w[5], w[6], w[7]]]));
    R.push(pWpisz_(s, 'J' + (5 + i), [[w[8], w[9], w[10], w[11]]]));
    R.push(pWpisz_(s, 'O' + (5 + i), [[w[12]]]));
  });
  // sprawdzenie z faktura (wartosci z faktury, wynik liczy formula)
  // sprawdzenie z faktura: trzy zolte pola wpisujesz z rachunku, wynik liczy formula ze stawek obowiazujacych dzis
  R.push(pWpisz_(s, 'Q4', [['Sprawdzenie z fakturą', ''], ['Data końca okresu faktury', null], ['Zużycie z faktury (kWh)', null],
    ['Miesięcy opłat stałych', null],
    ['Wyliczone z cennika (brutto)', '=IF(OR(R6="",R7=""),"",R6*VLOOKUP(IF(R5="",TODAY(),R5),SORT(FILTER($A$5:$N,$A$5:$A<>""),1,TRUE),9,TRUE)+R7*VLOOKUP(IF(R5="",TODAY(),R5),SORT(FILTER($A$5:$N,$A$5:$A<>""),1,TRUE),14,TRUE))'],
    ['Na fakturze „Do zapłaty” (brutto)', null], ['Różnica', '=IF(OR(R8="",R9=""),"",R8-R9)']]));
  R.push(pNotka_(s, 'R6', 'Z faktury: „Ogółem zużycie” w kWh.'));
  R.push(pNotka_(s, 'R7', 'Z faktury: za ile miesięcy naliczono opłatę handlową i stałą (kolumna „Ilość m-cy”).'));
  R.push(pNotka_(s, 'R9', 'Z faktury: „Do zapłaty”. Różnica kilku groszy to zaokrąglenia na fakturze.'));
  R.push(pFormat_(s, 'R5:R7', {bg: P_KOL.input}));
  R.push(pFormat_(s, 'R9', {bg: P_KOL.input}));
  R.push(pFormat_(s, 'R5', {num: 'data'}));
  // wyglad
  R.push(pFormat_(s, 'A1:R40', {font: P_FONT, valign: 'MIDDLE'}));
  R.push(pFormat_(s, 'A1:O1', {bg: P_KOL.band}));
  R.push(pFormat_(s, 'A1', {bold: true, size: 16, fg: P_KOL.white}));
  R.push(pScal_(s, 'A2:O2'));
  R.push(pFormat_(s, 'A2', {size: 10, fg: P_KOL.sub, wrap: 'WRAP'}));
  R.push(pWys_(s, 1, 1, 40)); R.push(pWys_(s, 2, 2, 40)); R.push(pWys_(s, 4, 4, 54));
  R = R.concat(pTabela_(s, 'A4:O4', 'A5:O30'));
  R.push(pFormat_(s, 'A5:H30', {bg: P_KOL.input}));
  R.push(pFormat_(s, 'J5:M30', {bg: P_KOL.input}));
  R.push(pFormat_(s, 'I5:I30', {bg: P_KOL.head, bold: true, num: 'cena'}));
  R.push(pFormat_(s, 'N5:N30', {bg: P_KOL.head, bold: true, num: 'zlmc'}));
  R.push(pFormat_(s, 'A5:A30', {num: 'data'}));
  R.push(pFormat_(s, 'C5:G30', {num: 'stawka'}));
  R.push(pFormat_(s, 'H5:H30', {num: 'proc'}));
  R.push(pFormat_(s, 'J5:M30', {num: 'liczba'}));
  R.push(pFormat_(s, 'O5:O30', {size: 9, fg: P_KOL.sub}));
  R.push(pFormat_(s, 'Q4:R4', {bold: true, bg: P_KOL.head}));
  R.push(pFormat_(s, 'R8:R10', {num: 'zl'}));
  R.push(pFormat_(s, 'Q8:R8', {bold: true}));
  R.push(pRamka_(s, 'Q4:R10', {top: [P_KOL.line], bottom: [P_KOL.line], left: [P_KOL.line], right: [P_KOL.line], innerHorizontal: [P_KOL.line]}));
  R.push(pSzer_(s, 'A', 'A', 105)); R.push(pSzer_(s, 'B', 'B', 150)); R.push(pSzer_(s, 'C', 'N', 96));
  R.push(pSzer_(s, 'O', 'O', 360)); R.push(pSzer_(s, 'P', 'P', 20)); R.push(pSzer_(s, 'Q', 'Q', 190)); R.push(pSzer_(s, 'R', 'R', 120));
  R.push({updateSheetProperties: {properties: {sheetId: s, gridProperties: {frozenRowCount: 4}}, fields: 'gridProperties.frozenRowCount'}});
  return R;
}

/** Godziny: K stawka, L koszt (jak dotad) + M dzien, N godzina, O miesiac (liczby calkowite do SUMIFS). */
function pGodziny_(s, z) {
  var C = P_TAB.cennik + '!';
  return [
    {repeatCell: {range: {sheetId: s, startColumnIndex: 10, endColumnIndex: 15}, cell: {}, fields: 'userEnteredValue'}},
    pWpisz_(s, 'K1', [[
      '={"stawka zł/kWh";ARRAYFORMULA(IF(A2:A="",,IFERROR(VLOOKUP(INT(B2:B),SORT(FILTER(' + C + '$A$5:$I,' + C + '$A$5:$A<>""),1,TRUE),9,TRUE),"")))}',
      '={"koszt zł";ARRAYFORMULA(IF(A2:A="",,IF(K2:K="","",E2:E*K2:K)))}',
      '={"dzień";ARRAYFORMULA(IF(A2:A="",,INT(B2:B)))}',
      '={"godzina";ARRAYFORMULA(IF(A2:A="",,HOUR(B2:B)))}',
      '={"miesiąc";ARRAYFORMULA(IF(A2:A="",,YEAR(B2:B)*100+MONTH(B2:B)))}']]),
    pFormat_(s, 'A1:O1', {bold: true, bg: P_KOL.head, fg: P_KOL.slate}),
    pFormat_(s, 'K2:K', {num: 'stawka'}), pFormat_(s, 'L2:L', {num: 'liczba'}), pFormat_(s, 'M2:M', {num: 'data'}),
    pFormat_(s, 'N2:O', {num: 'calk'}),
    {updateSheetProperties: {properties: {sheetId: s, gridProperties: {frozenRowCount: 1}}, fields: 'gridProperties.frozenRowCount'}}
  ];
}

/** Urzadzenia: A-E pisze odbior.gs, F-Q to podsumowania (formuly tablicowe, nowe urzadzenie liczy sie samo). */
function pUrzadzenia_(s, z) {
  var OB = z.OB;
  // SUMIFS nie liczy w ARRAYFORMULA z tablica warunkow (na zywym arkuszu dawalo 0), dlatego MAP po wierszach.
  var f = function (naglowek, wnetrze) {
    if (wnetrze.indexOf('P2:P') >= 0) return '={"' + naglowek + '";ARRAYFORMULA(IF(A2:A="",,' + wnetrze + '))}';
    return '={"' + naglowek + '";MAP(A2:A,LAMBDA(id,IF(id="",,' + wnetrze + ')))}';
  };
  var sum = function (kol, warunki) { return 'SUMIFS(' + kol + ',' + z.C + ',id' + (warunki ? ',' + warunki : '') + ')'; };
  var rok = z.O + ',">="&(' + OB + '$B$14*100+1),' + z.O + ',"<="&(' + OB + '$B$14*100+12)';
  return [
    {repeatCell: {range: {sheetId: s, startColumnIndex: 5, endColumnIndex: 17}, cell: {}, fields: 'userEnteredValue'}},
    pWpisz_(s, 'F1', [[
      f('kWh dziś', sum(z.E, z.M + ',' + OB + '$B$3')),
      f('zł dziś', sum(z.L, z.M + ',' + OB + '$B$3')),
      f('kWh ten miesiąc', sum(z.E, z.O + ',' + OB + '$B$7')),
      f('zł ten miesiąc', sum(z.L, z.O + ',' + OB + '$B$7')),
      f('kWh poprzedni miesiąc', sum(z.E, z.O + ',' + OB + '$B$8')),
      f('zł poprzedni miesiąc', sum(z.L, z.O + ',' + OB + '$B$8')),
      f('kWh ten rok', sum(z.E, rok)),
      f('zł ten rok', sum(z.L, rok)),
      f('kWh od początku', sum(z.E)),
      f('zł od początku', sum(z.L)),
      f('godzin pomiaru w miesiącu', 'COUNTIFS(' + z.C + ',id,' + z.O + ',' + OB + '$B$7)'),
      f('średnia moc w miesiącu W', 'IF(P2:P=0,0,H2:H*1000/P2:P)')]]),
    pFormat_(s, 'A1:Q1', {bold: true, bg: P_KOL.head, fg: P_KOL.slate, wrap: 'WRAP'}),
    pFormat_(s, 'F2:O', {num: 'liczba'}), pFormat_(s, 'P2:Q', {num: 'calk'}),
    {updateSheetProperties: {properties: {sheetId: s, gridProperties: {frozenRowCount: 1}}, fields: 'gridProperties.frozenRowCount'}}
  ];
}

/** Obliczenia: parametry okresow i bloki danych pod wykresy. */
function pObliczenia_(s, z) {
  var R = [];
  var C = P_TAB.cennik + '!', U = z.U, M5 = z.O5, ST = "'" + P_TAB.stat + "'!";
  var id = '$B$18';
  var sumE = function (war) { return 'SUMIFS(' + z.E + ',' + z.C + ',' + id + ',' + war + ')'; };
  var sumL = function (war) { return 'SUMIFS(' + z.L + ',' + z.C + ',' + id + ',' + war + ')'; };
  var okr = z.M + ',">="&$B$22,' + z.M + ',"<"&$B$23';
  var okrP = z.M + ',">="&$B$25,' + z.M + ',"<"&$B$22';
  R.push(pWpisz_(s, 'A1', [['Obliczenia dla zakładek Pulpit, Statystyki i Zestawienie. Tu nic nie trzeba zmieniać.']]));
  R.push(pWpisz_(s, 'A3', [
    ['Dziś', '=TODAY()'],
    ['Początek miesiąca', '=DATE(YEAR(B3),MONTH(B3),1)'],
    ['Początek następnego miesiąca', '=EDATE(B4,1)'],
    ['Początek poprzedniego miesiąca', '=EDATE(B4,-1)'],
    ['Klucz miesiąca (rrrrmm)', '=YEAR(B3)*100+MONTH(B3)'],
    ['Klucz poprzedniego miesiąca', '=YEAR(B6)*100+MONTH(B6)'],
    ['Część miesiąca, która minęła', '=MIN(1,MAX(0.001,(NOW()-B4)/(B5-B4)))'],
    ['Cena 1 kWh brutto (dziś)', '=IFERROR(VLOOKUP(B3,SORT(FILTER(' + C + '$A$5:$N,' + C + '$A$5:$A<>""),1,TRUE),9,TRUE),"")'],
    ['Opłaty stałe brutto zł/mc (dziś)', '=IFERROR(VLOOKUP(B3,SORT(FILTER(' + C + '$A$5:$N,' + C + '$A$5:$A<>""),1,TRUE),14,TRUE),"")'],
    ['Ostatnie dane', '=IF(COUNT(' + M5 + '$B$2:$B)=0,IF(COUNT(' + z.B + ')=0,"",MAX(' + z.B + ')),MAX(' + M5 + '$B$2:$B))'],
    ['Moc teraz W (suma, ostatnie 5 min)', '=IF(COUNT(' + M5 + '$A$2:$A)=0,0,SUMIFS(' + M5 + '$D$2:$D,' + M5 + '$A$2:$A,MAX(' + M5 + '$A$2:$A)))'],
    ['Rok', '=YEAR(B3)'],
    ['Prognoza na miesiąc zł', '=IFERROR(SUM(' + U + '$I$2:$I)/B9,0)'],
    [null, null],
    ['Wybrane urządzenie', '=IF(' + ST + '$B$5="","' + P_WSZYSTKIE + '",' + ST + '$B$5)'],
    ['ID (* = wszystkie)', '=IF(B17="' + P_WSZYSTKIE + '","*",IFERROR(INDEX(' + U + '$A$2:$A,MATCH(B17,' + U + '$B$2:$B,0)),"brak"))'],
    ['Okres', '=IF(' + ST + '$F$5="","Dzień",' + ST + '$F$5)'],
    ['Numer okresu', '=IFERROR(MATCH(B19,{"' + P_OKRESY.join('","') + '"},0),1)'],
    ['Data', '=IF(ISNUMBER(' + ST + '$I$5),INT(' + ST + '$I$5),B3)'],
    ['Początek okresu', '=CHOOSE(B20,B21,B21-WEEKDAY(B21,2)+1,DATE(YEAR(B21),MONTH(B21),1),DATE(YEAR(B21),1,1))'],
    ['Koniec okresu (bez)', '=CHOOSE(B20,B22+1,B22+7,EDATE(B22,1),EDATE(B22,12))'],
    ['Liczba słupków', '=CHOOSE(B20,24,7,B23-B22,12)'],
    ['Początek poprzedniego okresu', '=CHOOSE(B20,B22-1,B22-7,EDATE(B22,-1),EDATE(B22,-12))'],
    ['Opis okresu', '=CHOOSE(B20,DAY(B22)&" "&' + pChoose_('MONTH(B22)', P_MIES_D) + '&" "&YEAR(B22),' +
      '"tydzień "&DAY(B22)&"."&RIGHT("0"&MONTH(B22),2)&"–"&DAY(B23-1)&"."&RIGHT("0"&MONTH(B23-1),2)&"."&YEAR(B23-1),' +
      pChoose_('MONTH(B22)', P_MIES_M) + '&" "&YEAR(B22),"rok "&YEAR(B22))'],
    ['kWh w okresie', '=' + sumE(okr)],
    ['zł w okresie', '=' + sumL(okr)],
    ['kWh w poprzednim okresie', '=' + sumE(okrP)],
    ['zł w poprzednim okresie', '=' + sumL(okrP)],
    ['Godzin z pomiarem w okresie', '=IF(B18="*",IFERROR(COUNTUNIQUE(FILTER(' + z.A + ',' + z.M + '>=B22,' + z.M + '<B23)),0),COUNTIFS(' + z.C + ',B18,' + okr + '))'],
    ['Średnia moc W', '=IF(B31=0,0,B27*1000/B31)'],
    ['Najwyższa moc W', '=IFERROR(MAXIFS(' + z.G + ',' + z.C + ',B18,' + okr + '),0)'],
    ['Czas pracy h', '=SUMIFS(' + z.H + ',' + z.C + ',B18,' + okr + ')/60'],
    ['Udział w zużyciu wszystkich', '=IFERROR(B27/SUMIFS(' + z.E + ',' + okr + '),0)'],
    ['Zmiana kosztu vs poprzedni okres', '=IF(B30=0,"",B28/B30-1)'],
    ['Dni z pomiarem (ostatnie 30)', '=IFERROR(COUNTUNIQUE(FILTER(' + z.M + ',' + z.M + '>B21-30,' + z.M + '<=B21,(B18="*")+(' + z.C + '=B18))),0)'],
    ['Liczba urządzeń', '=IFERROR(ROWS(FILTER(' + U + '$A$2:$A,' + U + '$A$2:$A<>"")),0)']
  ]));
  // blok okresu (31 wierszy, ta sama formula w kazdym wierszu)
  var i = '(ROW()-16)';
  var dz = '($B$22+' + i + '-1)';
  R.push(pWpisz_(s, 'D16', [['Okres (surowe)', 'kWh', 'zł']]));
  R.push(pPowiel_(s, 'D17:D47', '=IF(' + i + '>$B$24,"",IF($B$20=1,(' + i + '-1)&":00",IF($B$20=2,' + pChoose_('WEEKDAY(' + dz + ',2)', P_DNI) +
    '&" "&DAY(' + dz + '),IF($B$20=3,DAY(' + dz + ')&"",' + pChoose_('MIN(' + i + ',12)', P_MIES) + '))))'));
  var blok = function (kol) {
    var s2 = function (war) { return 'SUMIFS(' + kol + ',' + z.C + ',$B$18,' + war + ')'; };
    return '=IF(' + i + '>$B$24,"",IF($B$20=1,' + s2(z.M + ',$B$22,' + z.N + ',' + i + '-1') + ',IF($B$20=4,' +
      s2(z.O + ',YEAR($B$22)*100+' + i) + ',' + s2(z.M + ',' + dz) + ')))';
  };
  R.push(pPowiel_(s, 'E17:E47', blok(z.E)));
  R.push(pPowiel_(s, 'F17:F47', blok(z.L)));
  R.push(pWpisz_(s, 'H16', [['Okres', 'kWh', 'zł']]));
  R.push(pWpisz_(s, 'H17', [['=IFERROR(FILTER(D17:F47,D17:D47<>""),"")']]));
  // moc co 5 minut w wybranym dniu. TO_PURE_NUMBER: z typem daty QUERY skleja caly dzien w jeden wiersz
  // (sprawdzone na zywym arkuszu, B*1 tez zostaje data).
  R.push(pWpisz_(s, 'L16', [['Godzina', 'Moc W']]));
  R.push(pWpisz_(s, 'L17', [['=IFERROR(QUERY(FILTER({TO_PURE_NUMBER(' + M5 + '$B$2:$B),' + M5 + '$D$2:$D},' + M5 + '$B$2:$B>=$B$21,' + M5 + '$B$2:$B<$B$21+1,($B$18="*")+(' +
    M5 + '$C$2:$C=$B$18)),"select Col1, sum(Col2) group by Col1 order by Col1 label sum(Col2) \'\'",0),"")']]));
  // typowy dzien (30 dni)
  R.push(pWpisz_(s, 'O16', [['Godzina', 'Średnia moc W']]));
  R.push(pPowiel_(s, 'O17:O40', '=(ROW()-17)&":00"'));
  R.push(pPowiel_(s, 'P17:P40', '=IF($B$37=0,0,1000*SUMIFS(' + z.E + ',' + z.C + ',$B$18,' + z.N + ',ROW()-17,' + z.M + ',">"&($B$21-30),' + z.M + ',"<="&$B$21)/$B$37)'));
  // 12 miesiecy wybranego urzadzenia
  var mies = function (kot) { return 'EDATE(DATE(YEAR(' + kot + '),MONTH(' + kot + '),1),ROW()-28)'; };
  R.push(pWpisz_(s, 'R16', [['Miesiąc', 'kWh', 'zł']]));
  R.push(pPowiel_(s, 'R17:R28', '=' + pChoose_('MONTH(' + mies('$B$21') + ')', P_MIES) + '&" "&RIGHT(YEAR(' + mies('$B$21') + '),2)'));
  R.push(pPowiel_(s, 'S17:S28', '=SUMIFS(' + z.E + ',' + z.C + ',$B$18,' + z.O + ',YEAR(' + mies('$B$21') + ')*100+MONTH(' + mies('$B$21') + '))'));
  R.push(pPowiel_(s, 'T17:T28', '=SUMIFS(' + z.L + ',' + z.C + ',$B$18,' + z.O + ',YEAR(' + mies('$B$21') + ')*100+MONTH(' + mies('$B$21') + '))'));
  // Pulpit: ostatnie 30 dni
  R.push(pWpisz_(s, 'V16', [['Dzień', 'kWh', 'zł']]));
  R.push(pPowiel_(s, 'V17:V46', '=$B$3-46+ROW()'));
  R.push(pPowiel_(s, 'W17:W46', '=SUMIFS(' + z.E + ',' + z.M + ',$B$3-46+ROW())'));
  R.push(pPowiel_(s, 'X17:X46', '=SUMIFS(' + z.L + ',' + z.M + ',$B$3-46+ROW())'));
  // Pulpit: 12 miesiecy
  R.push(pWpisz_(s, 'Z16', [['Miesiąc', 'kWh', 'zł', 'klucz']]));
  R.push(pPowiel_(s, 'Z17:Z28', '=' + pChoose_('MONTH(' + mies('$B$3') + ')', P_MIES) + '&" "&RIGHT(YEAR(' + mies('$B$3') + '),2)'));
  R.push(pPowiel_(s, 'AC17:AC28', '=YEAR(' + mies('$B$3') + ')*100+MONTH(' + mies('$B$3') + ')'));
  R.push(pPowiel_(s, 'AA17:AA28', '=SUMIFS(' + z.E + ',' + z.O + ',INDEX($AC$1:$AC$28,ROW()))'));
  R.push(pPowiel_(s, 'AB17:AB28', '=SUMIFS(' + z.L + ',' + z.O + ',INDEX($AC$1:$AC$28,ROW()))'));
  // Pulpit: dzis i wczoraj
  R.push(pWpisz_(s, 'AE16', [['Godzina', 'Dziś kWh', 'Wczoraj kWh']]));
  R.push(pPowiel_(s, 'AE17:AE40', '=(ROW()-17)&":00"'));
  R.push(pPowiel_(s, 'AF17:AF40', '=IF(ROW()-17>HOUR(NOW()),"",SUMIFS(' + z.E + ',' + z.M + ',$B$3,' + z.N + ',ROW()-17))'));
  R.push(pPowiel_(s, 'AG17:AG40', '=SUMIFS(' + z.E + ',' + z.M + ',$B$3-1,' + z.N + ',ROW()-17)'));
  // listy urzadzen
  R.push(pWpisz_(s, 'AI16', [['Lista wyboru', 'ID', 'Nazwa']]));
  R.push(pWpisz_(s, 'AI17', [['={"' + P_WSZYSTKIE + '";IFERROR(FILTER(' + U + '$B$2:$B,' + U + '$A$2:$A<>""),"")}',
    '=IFERROR(FILTER(' + U + '$A$2:$A,' + U + '$A$2:$A<>""),"")', '=IFERROR(FILTER(' + U + '$B$2:$B,' + U + '$A$2:$A<>""),"")']]));
  // Pulpit: 14 dni wedlug urzadzen (szerokosc = liczba urzadzen, rosnie sama)
  R.push(pWpisz_(s, 'AM16', [['Dzień', '=IF($B$38=0,"",TRANSPOSE(FILTER(' + U + '$B$2:$B,' + U + '$A$2:$A<>"")))']]));
  R.push(pPowiel_(s, 'AM17:AM30', '=$B$3-30+ROW()'));
  R.push(pWpisz_(s, 'AN17', [['=IF($B$38=0,"",MAKEARRAY(14,$B$38,LAMBDA(r,c,SUMIFS(' + z.E + ',' + z.C + ',INDEX($AJ$17:$AJ,c),' + z.M + ',INDEX($AM$17:$AM$30,r)))))']]));
  // wyglad
  R.push(pFormat_(s, 'A1:BZ330', {font: P_FONT, size: 9}));
  R.push(pFormat_(s, 'A1', {bold: true, size: 11}));
  R.push(pFormat_(s, 'A16:BZ16', {bold: true, bg: P_KOL.head}));
  R.push(pFormat_(s, 'B3:B6', {num: 'data'})); R.push(pFormat_(s, 'B9', {num: 'proc'})); R.push(pFormat_(s, 'B10', {num: 'cena'}));
  R.push(pFormat_(s, 'B11', {num: 'zlmc'})); R.push(pFormat_(s, 'B12', {num: 'czas'})); R.push(pFormat_(s, 'B21:B23', {num: 'data'}));
  R.push(pFormat_(s, 'B25', {num: 'data'})); R.push(pFormat_(s, 'B35:B36', {num: 'proc'}));
  R.push(pFormat_(s, 'L17:L320', {num: 'godz'})); R.push(pFormat_(s, 'V17:V46', {num: 'dzien'})); R.push(pFormat_(s, 'AM17:AM30', {num: 'dzien'}));
  R.push(pSzer_(s, 'A', 'A', 230)); R.push(pSzer_(s, 'B', 'B', 150));
  return R;
}

function pPulpit_(s, sO, z, n) {
  var R = [];
  var OB = z.OB, U = z.U;
  R = R.concat(pNaglowek_(s, 'Zużycie prądu', 'Pomiar z gniazdek DomHub. Koszt = zmierzone kWh × cena 1 kWh z zakładki Cennik.', 'N', 95));
  R.push(pWpisz_(s, 'J2', [['Ostatnie dane:', null, '=' + OB + 'B12']]));
  R.push(pScal_(s, 'J2:K2')); R.push(pScal_(s, 'L2:M2'));
  R.push(pFormat_(s, 'J2', {align: 'RIGHT', size: 10, fg: P_KOL.bandSub}));
  R.push(pFormat_(s, 'L2', {bold: true, size: 10, fg: P_KOL.white, num: 'czas'}));
  R.push(pSzer_(s, 'A', 'A', 24)); R.push(pSzer_(s, 'B', 'B', 190)); R.push(pSzer_(s, 'C', 'M', 100)); R.push(pSzer_(s, 'N', 'N', 24));
  var kafle = [
    {kol: 'B', etykieta: 'DZIŚ', wartosc: '=SUM(' + U + '$G$2:$G)', num: 'zl', dopisek: '=SUM(' + U + '$F$2:$F)', dnum: 'kwh', kolor: P_KOL.blue},
    {kol: 'D', etykieta: 'TEN MIESIĄC', wartosc: '=SUM(' + U + '$I$2:$I)', num: 'zl', dopisek: '=SUM(' + U + '$H$2:$H)', dnum: 'kwh', kolor: P_KOL.green},
    {kol: 'F', etykieta: 'PROGNOZA NA MIESIĄC', wartosc: '=' + OB + 'B15', num: 'zl', dopisek: 'przy obecnym tempie', kolor: P_KOL.amber},
    {kol: 'H', etykieta: 'POPRZEDNI MIESIĄC', wartosc: '=SUM(' + U + '$K$2:$K)', num: 'zl', dopisek: '=SUM(' + U + '$J$2:$J)', dnum: 'kwh', kolor: P_KOL.slate},
    {kol: 'J', etykieta: 'MOC TERAZ', wartosc: '=' + OB + 'B13', num: 'w', dopisek: 'suma wszystkich gniazdek', kolor: P_KOL.violet},
    {kol: 'L', etykieta: 'CENA 1 kWh', wartosc: '=' + OB + 'B10', num: 'cena', dopisek: '=' + OB + 'B11', dnum: 'zlmc', kolor: P_KOL.teal}
  ];
  kafle.forEach(function (k) { k.wiersz = 4; R = R.concat(pKafel_(s, k)); });
  R.push(pWys_(s, 5, 5, 40));
  R.push(pWpisz_(s, 'B7', [['Opłaty stałe z rachunku (handlowa, sieciowa, mocowa) nie zależą od zużycia, dlatego nie ma ich w kosztach urządzeń. Kafel „Cena 1 kWh” pokazuje je pod ceną.']]));
  R.push(pFormat_(s, 'B7', {italic: true, size: 9, fg: P_KOL.sub}));
  // wykresy gorne
  R = R.concat(pSekcja_(s, 'B9', 'Ostatnie 30 dni'));
  R = R.concat(pSekcja_(s, 'H9', 'Udział urządzeń w kosztach tego miesiąca'));
  R.push(pWykresKombi_(sO, 'Zużycie i koszt dzień po dniu', 'V16:V46', 'W16:W46', 'X16:X46', 'B10', 600, 310));
  // ranking (tabela na pulpicie jest zrodlem wykresu kolowego)
  R = R.concat(pSekcja_(s, 'B26', 'Urządzenia w tym miesiącu'));
  R.push(pWpisz_(s, 'B27', [['Urządzenie', 'kWh', 'Koszt', 'Udział', 'Średnia moc', 'Poprzedni miesiąc', 'Udział (wykres)']]));
  R.push(pWpisz_(s, 'B28', [['=IFERROR(SORT(FILTER({' + U + '$B$2:$B,' + U + '$H$2:$H,' + U + '$I$2:$I,' + U + '$H$2:$H/MAX(0.000001,SUM(' + U + '$H$2:$H)),' +
    U + '$Q$2:$Q,' + U + '$K$2:$K},' + U + '$A$2:$A<>""),3,FALSE),"")']]));
  R.push(pPowiel_(s, 'H28:H52', '=IF(OR(B28="",E28=""),"",SPARKLINE(E28,{"charttype","bar";"max",1;"color1","#3b82f6"}))'));
  R = R.concat(pTabelaDyn_(s, 'B27:H27', 'B28:H52', 'B'));
  R.push(pFormat_(s, 'B28:B52', {bold: true}));
  R.push(pFormat_(s, 'C28:C52', {num: 'kwh'})); R.push(pFormat_(s, 'D28:D52', {num: 'zl', bold: true}));
  R.push(pFormat_(s, 'E28:E52', {num: 'proc'})); R.push(pFormat_(s, 'F28:F52', {num: 'w'})); R.push(pFormat_(s, 'G28:G52', {num: 'zl', fg: P_KOL.sub}));
  R.push(pFormat_(s, 'C27:G52', {align: 'RIGHT'}));
  R.push(pWykresKolo_(s, 'Koszt w tym miesiącu', 'B28:B52', 'D28:D52', 'H10', 600, 310));
  // wykresy dolne
  R = R.concat(pSekcja_(s, 'B54', 'Ostatnie 12 miesięcy'));
  R = R.concat(pSekcja_(s, 'H54', 'Dziś i wczoraj, godzina po godzinie'));
  R.push(pWykresKombi_(sO, 'Zużycie i koszt miesiąc po miesiącu', 'Z16:Z28', 'AA16:AA28', 'AB16:AB28', 'B55', 600, 310));
  R.push(pWykresProsty_(sO, 'LINE', 'Zużycie w każdej godzinie (kWh)', 'AE16:AE40', ['AF16:AF40', 'AG16:AG40'], ['#3b82f6', '#94a3b8'], 'kWh', 'H55', 600, 310));
  if (n > 0) {
    R = R.concat(pSekcja_(s, 'B72', 'Ostatnie 14 dni według urządzeń'));
    var serie = [];
    for (var k = 0; k < n; k++) { var c = pLit_(pKol_('AN') + k); serie.push(c + '16:' + c + '30'); }
    R.push(pWykresProsty_(sO, 'COLUMN', 'Zużycie dzienne (kWh) według urządzeń', 'AM16:AM30', serie, P_PALETA, 'kWh', 'B73', 1240, 330, true));
  }
  return pPrzenies_(R, sO, s);
}

/** Wykresy ze zrodlem w Obliczeniach maja stac na innej zakladce: kotwica musi wskazywac zakladke docelowa. */
function pPrzenies_(R, zrodlo, cel) {
  R.forEach(function (q) {
    if (q.addChart) {
      var a = q.addChart.chart.position.overlayPosition.anchorCell;
      if (a.sheetId === zrodlo) a.sheetId = cel;
    }
  });
  return R;
}

function pStatystyki_(s, sO, z, wybor) {
  var R = [];
  var OB = z.OB;
  R = R.concat(pNaglowek_(s, 'Statystyki urządzenia', 'Wybierz urządzenie, okres i datę (pusta data = dziś). Wykresy i liczby zmienią się same.', 'N', 85));
  R.push(pSzer_(s, 'A', 'A', 24)); R.push(pSzer_(s, 'B', 'B', 190)); R.push(pSzer_(s, 'C', 'M', 100)); R.push(pSzer_(s, 'N', 'N', 24));
  R.push(pWpisz_(s, 'B4', [['Urządzenie', null, null, null, 'Okres', null, null, 'Data', null, 'Wybrany okres']]));
  R.push(pFormat_(s, 'B4:M4', {size: 9, bold: true, fg: P_KOL.sub}));
  R.push(pScal_(s, 'B5:D5')); R.push(pScal_(s, 'F5:G5')); R.push(pScal_(s, 'I5:J5')); R.push(pScal_(s, 'K5:M5'));
  R.push(pWpisz_(s, 'B5', [[wybor.urz || P_WSZYSTKIE]]));
  R.push(pWpisz_(s, 'F5', [[wybor.okres || 'Dzień']]));
  if (wybor.data) R.push(pWpisz_(s, 'I5', [[wybor.data]]));
  R.push(pWpisz_(s, 'K5', [['=' + OB + 'B26&" · "&' + OB + 'B17']]));
  ['B5:D5', 'F5:G5', 'I5:J5'].forEach(function (a) {
    R.push(pFormat_(s, a, {bg: P_KOL.pick, bold: true, size: 11, pad: {left: 8}}));
    R.push(pRamka_(s, a, {top: [P_KOL.pickLine], bottom: [P_KOL.pickLine], left: [P_KOL.pickLine], right: [P_KOL.pickLine]}));
  });
  R.push(pFormat_(s, 'I5:J5', {num: 'data', align: 'LEFT'}));
  R.push(pFormat_(s, 'K5', {bold: true, size: 11, fg: P_KOL.violet}));
  R.push(pWys_(s, 5, 5, 34));
  R.push({setDataValidation: {range: pZ_(s, 'B5'), rule: {condition: {type: 'ONE_OF_RANGE', values: [{userEnteredValue: '=' + OB + '$AI$17:$AI$200'}]},
    strict: true, showCustomUi: true, inputMessage: 'Wybierz urządzenie z listy'}}});
  R.push({setDataValidation: {range: pZ_(s, 'F5'), rule: {condition: {type: 'ONE_OF_LIST', values: P_OKRESY.map(function (o) { return {userEnteredValue: o}; })},
    strict: true, showCustomUi: true}}});
  R.push({setDataValidation: {range: pZ_(s, 'I5'), rule: {condition: {type: 'DATE_IS_VALID'}, strict: true,
    inputMessage: 'Dwuklik otwiera kalendarz. Usuń datę, żeby wrócić do dziś.'}}});
  var kafle = [
    {kol: 'B', etykieta: 'ZUŻYCIE', wartosc: '=' + OB + 'B27', num: 'kwh', dopisek: '=' + OB + 'B29', dnum: 'kwhPop', kolor: P_KOL.blue},
    {kol: 'D', etykieta: 'KOSZT', wartosc: '=' + OB + 'B28', num: 'zl', dopisek: '=' + OB + 'B30', dnum: 'zlPop', kolor: P_KOL.green},
    {kol: 'F', etykieta: 'ZMIANA KOSZTU', wartosc: '=' + OB + 'B36', num: 'zmiana', dopisek: 'względem poprzedniego okresu', kolor: P_KOL.amber},
    {kol: 'H', etykieta: 'ŚREDNIA MOC', wartosc: '=' + OB + 'B32', num: 'w', dopisek: 'gdy był pomiar', kolor: P_KOL.violet},
    {kol: 'J', etykieta: 'NAJWYŻSZA MOC', wartosc: '=' + OB + 'B33', num: 'w', dopisek: '=IF(' + OB + 'B18="*","najwyższa z urządzeń","w szczycie godziny")', kolor: P_KOL.slate},
    {kol: 'L', etykieta: 'UDZIAŁ W ZUŻYCIU', wartosc: '=' + OB + 'B35', num: 'proc', dopisek: '=' + OB + 'B34', dnum: 'pracy', kolor: P_KOL.teal}
  ];
  kafle.forEach(function (k) { k.wiersz = 7; R = R.concat(pKafel_(s, k)); });
  R.push(pWys_(s, 8, 8, 40));
  R = R.concat(pSekcja_(s, 'B11', 'Zużycie i koszt w wybranym okresie'));
  R.push(pWykresKombi_(sO, 'Zużycie (kWh) i koszt (zł)', 'H16:H47', 'I16:I47', 'J16:J47', 'B12', 1240, 320));
  R = R.concat(pSekcja_(s, 'B29', 'Moc w wybranym dniu (co 5 minut)'));
  R = R.concat(pSekcja_(s, 'H29', 'Typowy dzień: średnia moc o każdej godzinie'));
  R.push(pWykresProsty_(sO, 'LINE', 'Moc (W)', 'L16:L320', ['M16:M320'], [P_KOL.violet], 'W', 'B30', 600, 300));
  R.push(pWykresProsty_(sO, 'COLUMN', 'Średnia moc (W), ostatnie 30 dni do wybranej daty', 'O16:O40', ['P16:P40'], [P_KOL.teal], 'W', 'H30', 600, 300));
  R = R.concat(pSekcja_(s, 'B46', 'Ostatnie 12 miesięcy'));
  R = R.concat(pSekcja_(s, 'H46', 'Szczegóły wybranego okresu'));
  R.push(pWykresKombi_(sO, 'Zużycie i koszt miesiąc po miesiącu', 'R16:R28', 'S16:S28', 'T16:T28', 'B47', 600, 300));
  R.push(pWpisz_(s, 'H47', [['Okres', 'kWh', 'Koszt'], ['=ARRAYFORMULA(' + OB + 'H17:J47)']]));
  R = R.concat(pTabelaDyn_(s, 'H47:J47', 'H48:J78', 'H'));
  R.push(pFormat_(s, 'I48:I78', {num: 'kwh3'})); R.push(pFormat_(s, 'J48:J78', {num: 'zl'})); R.push(pFormat_(s, 'I47:J78', {align: 'RIGHT'}));
  return pPrzenies_(R, sO, s);
}

function pZestawienie_(s, z, n) {
  var R = [];
  var OB = z.OB;
  // linie i formaty tylko na kolumnach urzadzen, ktore sa (odbudowa po nowym urzadzeniu je poszerza)
  var KK = pLit_(pKol_('D') + Math.max(n, 1) - 1);
  R = R.concat(pNaglowek_(s, 'Zestawienie', 'Miesiące, lata i urządzenia obok siebie. Kolumna nowego urządzenia dopisuje się sama.', 'BH', 70));
  R.push(pSzer_(s, 'A', 'A', 24)); R.push(pSzer_(s, 'B', 'B', 150)); R.push(pSzer_(s, 'C', 'BH', 112));
  var naglowki = '=IF(' + OB + '$B$38=0,"",TRANSPOSE(' + OB + '$AK$17:INDEX(' + OB + '$AK$17:$AK,' + OB + '$B$38)))';
  var macierz = function (kol, wiersze, klucz) {
    return '=IF(' + OB + '$B$38=0,"",MAKEARRAY(' + wiersze + ',' + OB + '$B$38,LAMBDA(r,c,SUMIFS(' + kol + ',' + z.C + ',INDEX(' + OB + '$AJ$17:$AJ,c),' + klucz + '))))';
  };
  var sumaKol = function (od, doW) {
    return '=IF(' + OB + '$B$38=0,"",MAKEARRAY(1,' + OB + '$B$38,LAMBDA(r,c,SUM(INDEX(D' + od + ':BH' + doW + ',0,c)))))';
  };
  var tabelaMies = function (w0, tytul, kolSum, kolRazem, num) {
    var out = pSekcja_(s, 'B' + w0, tytul);
    var h = w0 + 1, a = w0 + 2, b = w0 + 13, t = w0 + 14;
    out.push(pWpisz_(s, 'B' + h, [['Miesiąc', 'Razem', naglowki]]));
    out.push(pWpisz_(s, 'B' + a, [['=ARRAYFORMULA(' + OB + 'Z17:Z28)', '=ARRAYFORMULA(' + OB + kolRazem + '17:' + kolRazem + '28)',
      macierz(kolSum, 12, z.O + ',INDEX(' + OB + '$AC$17:$AC$28,r)')]]));
    out.push(pWpisz_(s, 'B' + t, [['Razem (12 mies.)', '=SUM(C' + a + ':C' + b + ')', sumaKol(a, b)]]));
    out = out.concat(pTabela_(s, 'B' + h + ':' + KK + h, 'B' + a + ':' + KK + b));
    out.push(pFormat_(s, 'C' + a + ':' + KK + t, {num: num, align: 'RIGHT'}));
    out.push(pFormat_(s, 'C' + h + ':' + KK + h, {align: 'RIGHT'}));
    out.push(pFormat_(s, 'B' + t + ':' + KK + t, {bold: true, bg: P_KOL.head}));
    out.push(pFormat_(s, 'C' + a + ':C' + b, {bold: true}));
    out.push({addConditionalFormatRule: {index: 0, rule: {ranges: [pZ_(s, 'D' + a + ':BH' + b)], gradientRule: {
      minpoint: {colorStyle: pRgb_('#ffffff'), type: 'MIN'}, maxpoint: {colorStyle: pRgb_('#bfdbfe'), type: 'MAX'}}}}});
    return out;
  };
  R = R.concat(tabelaMies(4, 'Koszt w ostatnich 12 miesiącach (zł)', z.L, 'AB', 'zl'));
  R = R.concat(tabelaMies(21, 'Zużycie w ostatnich 12 miesiącach (kWh)', z.E, 'AA', 'liczba'));
  // lata
  R = R.concat(pSekcja_(s, 'B38', 'Koszt w poszczególnych latach (zł)'));
  var lata = 'MIN(10,YEAR(TODAY())-IFERROR(YEAR(MIN(' + z.B + ')),YEAR(TODAY()))+1)';
  R.push(pWpisz_(s, 'B39', [['Rok', 'Razem', naglowki]]));
  R.push(pWpisz_(s, 'B40', [['=SEQUENCE(' + lata + ',1,YEAR(TODAY())-' + lata + '+1)',
    '=MAKEARRAY(' + lata + ',1,LAMBDA(r,c,SUMIFS(' + z.L + ',' + z.O + ',">="&(INDEX(B40:B49,r)*100+1),' + z.O + ',"<="&(INDEX(B40:B49,r)*100+12))))',
    '=IF(' + OB + '$B$38=0,"",MAKEARRAY(' + lata + ',' + OB + '$B$38,LAMBDA(r,c,SUMIFS(' + z.L + ',' + z.C + ',INDEX(' + OB + '$AJ$17:$AJ,c),' + z.O +
      ',">="&(INDEX(B40:B49,r)*100+1),' + z.O + ',"<="&(INDEX(B40:B49,r)*100+12)))))']]));
  R = R.concat(pTabela_(s, 'B39:' + KK + '39', 'B40:' + KK + '49'));
  R.push(pFormat_(s, 'B40:B49', {num: 'calk', align: 'LEFT', bold: true}));
  R.push(pFormat_(s, 'C40:' + KK + '49', {num: 'zl', align: 'RIGHT'}));
  R.push(pFormat_(s, 'C39:' + KK + '39', {align: 'RIGHT'}));
  R.push(pFormat_(s, 'C40:C49', {bold: true}));
  if (n > 0) {
    R = R.concat(pSekcja_(s, 'B52', 'Koszt miesięczny według urządzeń'));
    var serie = [];
    for (var k = 0; k < n; k++) { var c = pLit_(pKol_('D') + k); serie.push(c + '5:' + c + '17'); }
    R.push(pWykresProsty_(s, 'COLUMN', 'Koszt (zł) według urządzeń', 'B5:B17', serie, P_PALETA, 'zł', 'B53', 1240, 340, true));
  }
  R.push({updateSheetProperties: {properties: {sheetId: s, gridProperties: {frozenColumnCount: 3}}, fields: 'gridProperties.frozenColumnCount'}});
  return R;
}
