// Testy sheets/odbior.gs i sheets/klucze.gs na atrapie Apps Script. Uruchom: node tests/gas/test_gas.js
'use strict';
const path = require('path');
const assert = require('assert');
const {Sheet, loadGas, makeDrive} = require('./gas_mock');
const ROOT = path.resolve(__dirname, '..', '..');
let ok = 0;
const check = (c, m) => { assert.ok(c, m); ok++; console.log('  OK', m); };

function nowyArkusz() {
  const s = [new Sheet('Pulpit', 60, 12), new Sheet('Godziny', 2, 12), new Sheet('5 minut', 2, 6), new Sheet('Dni', 800, 3),
             new Sheet('Miesiące', 300, 10), new Sheet('Urządzenia', 30, 7), new Sheet('Cennik', 30, 6), new Sheet('Info', 30, 2)];
  return s;
}
const T0 = 1765400400;
const hour = (ts, id, kwh) => [ts, 'x', id, id.toUpperCase(), kwh, kwh * 1000, kwh * 1100, 60, 230, 100];
const min = (ts, id, w) => [ts, 'x', id, w, w + 5, 5];

console.log('odbior.gs');
let sheets = nowyArkusz();
let g = loadGas(path.join(ROOT, 'sheets/odbior.gs'), sheets, {DOMHUB_SECRET: 'tajne'});
const G = sheets[1], M = sheets[2], U = sheets[5], I = sheets[7];
check(g.post({secret: 'zle', hour: []}).ok === false, 'zly klucz odrzucony');
check(loadGas(path.join(ROOT, 'sheets/odbior.gs'), nowyArkusz(), {}).post({secret: 'x'}).error.includes('DOMHUB_SECRET'), 'brak klucza we wlasciwosciach -> czytelny blad');

let r = g.post({secret: 'tajne', batch: 'b1', hour: [hour(T0, 'tuya:a', 0.1), hour(T0, 'tuya:b', 0.2), hour(T0 + 3600, 'tuya:a', 0.3)],
                min: [min(T0, 'tuya:a', 100), min(T0 + 300, 'tuya:a', 110)],
                devices: [{id: 'tuya:a', nazwa: 'LODÓWKA', zrodlo: 'tuya', od: '2026-12-11 01:00', ostatni_odczyt: '2026-12-11 02:00'}]});
check(r.ok && r.batch === 'b1' && r.hour === 3 && r.min === 2, 'potwierdzenie z liczbami wierszy: ' + JSON.stringify(r));
check(G.rowsData(10).length === 3 && M.rowsData(6).length === 2, 'wiersze zapisane, arkusz sam sie powiekszyl');
check(G.get(2, 2) instanceof Date && G.get(2, 2).getTime() === T0 * 1000, 'kolumna Czas = data z ts (UTC)');
check(U.get(2, 1) === 'tuya:a' && U.get(2, 2) === 'LODÓWKA' && U.get(2, 4) instanceof Date, 'urzadzenie dopisane z datami');

r = g.post({secret: 'tajne', batch: 'b2', hour: [hour(T0 + 3600, 'tuya:a', 0.35), hour(T0 + 7200, 'tuya:b', 0.5)], min: [],
            devices: [{id: 'tuya:a', nazwa: 'LODÓWKA 2', zrodlo: 'tuya', od: '2026-12-11 01:00', ostatni_odczyt: '2026-12-11 03:00'}]});
const rows = G.rowsData(10);
check(rows.length === 4, 'ponowna wysylka nadpisuje zamiast dublowac (4 wiersze)');
check(rows.find(x => x[2] === 'tuya:a' && x[0] === T0 + 3600)[4] === 0.35, 'zaktualizowana wartosc 0.35');
check(U.get(2, 2) === 'LODÓWKA 2' && U.rowsData(5).length === 1, 'zmiana nazwy urzadzenia bez dubla');

// pytanie asystenta o koszt: kolumny K (stawka) i L (koszt) to formuly w prawdziwym arkuszu; tu wpisane recznie
G.rowsData(12).forEach((row, i) => { const r = i + 2; const kwh = G.get(r, 5); G.set(r, 11, 0.98); G.set(r, 12, Math.round(kwh * 0.98 * 1e6) / 1e6); });
G.set(5, 11, ''); G.set(5, 12, '');               // ostatnia godzina bez stawki
r = g.post({secret: 'tajne', action: 'koszt', from: T0, to: T0 + 3 * 3600, ids: []});
check(r.ok && Math.abs(r.kwh - 1.15) < 1e-9 && Math.abs(r.zl - 0.64) < 1e-9 && r.godzin === 4 && r.bez_stawki === 1,
      'koszt wszystkich: ' + JSON.stringify(r));
r = g.post({secret: 'tajne', action: 'koszt', from: T0, to: T0 + 3600 * 2, ids: ['tuya:a']});
check(r.ok && Math.abs(r.kwh - 0.45) < 1e-9 && Math.abs(r.zl - 0.44) < 1e-9 && r.urzadzenia['tuya:a'], 'koszt jednego urzadzenia w zakresie');
r = g.post({secret: 'tajne', action: 'koszt', from: T0 + 99 * 3600, to: T0 + 100 * 3600, ids: []});
check(r.ok && r.kwh === 0 && r.godzin === 0, 'pusty zakres');
check(g.post({secret: 'zle', action: 'koszt', from: 0, to: 1}).ok === false, 'koszt tylko z kluczem');

r = g.post({secret: 'tajne', batch: 'b3', hour: [hour(T0 + 9000, 'tuya:a', 1), hour(T0 + 9000, 'tuya:a', 2)], min: []});
check(r.hour === 2 && G.rowsData(10).filter(x => x[0] === T0 + 9000).length === 1 &&
      G.rowsData(10).find(x => x[0] === T0 + 9000)[4] === 2, 'ten sam klucz dwa razy w paczce -> jeden wiersz, wygrywa ostatni');

// reset czesciowy (zmiana rozdzielczosci): usun 5 minut od T0+300
g.post({secret: 'tajne', batch: 'b4', hour: [], min: [min(T0 + 600, 'tuya:a', 120), min(T0 + 900, 'tuya:a', 130)]});
r = g.post({secret: 'tajne', batch: 'b5', reset: {min_from: T0 + 300}, hour: [], min: [min(T0 + 900, 'tuya:a', 999)]});
const mm = M.rowsData(6);
check(mm.length === 2 && mm[0][0] === T0 && mm[1][0] === T0 + 900 && mm[1][3] === 999, 'reset od ts: starsze zostaja, nowsze wymienione');

// reset pelny (sheet-rebuild)
r = g.post({secret: 'tajne', batch: 'b6', reset: {hour_from: 0, min_from: 0}, hour: [hour(T0, 'tuya:a', 0.1)], min: []});
check(r.ok && G.rowsData(10).length === 1 && M.rowsData(6).length === 0 && G.getMaxRows() >= 2, 'pelna odbudowa: arkusz wyczyszczony i zapelniony od nowa');

// duzo danych: aktualizacja swiezego wiersza przy 6000 wierszy
const duzo = []; for (let i = 0; i < 6000; i++) duzo.push(min(T0 + 300 * i, 'tuya:a', i));
g.post({secret: 'tajne', batch: 'b7', hour: [], min: duzo});
g.post({secret: 'tajne', batch: 'b8', hour: [], min: [min(T0 + 300 * 5999, 'tuya:a', -1)]});
check(M.rowsData(6).length === 6000 && M.get(6001, 4) === -1, '6000 wierszy, aktualizacja najnowszego w oknie bez dubla');
check(I.get(5, 2) === sheets.reduce((s, x) => s + x.rows * x.cols, 0) && I.get(7, 2), 'licznik zajetych komorek i wersja w Info');

console.log('klucze.gs (pliki w folderze KLUCZE)');
const D = makeDrive([['DomHub - klucze', 'x', 'application/vnd.google-apps.spreadsheet']]);
const k = loadGas(path.join(ROOT, 'sheets/klucze.gs'), [], {DOMHUB_KEYS_SECRET: 'inne'}, {DriveApp: D.DriveApp});
let n = 0; k.ctx.Utilities.formatDate = () => '2026-12-12_0100' + String(n++).padStart(2, '0');
check(k.post({secret: 'tajne', action: 'load'}).ok === false, 'klucz arkusza zuzycia nie otwiera kopii kluczy');
check(k.post({secret: 'inne', action: 'load'}).error === 'brak kopii', 'pusta kopia -> czytelny blad');
const devs = [{id: 'bf1', name: 'KOMPUTER', key: 'abc'}, {id: 'bf2', name: 'LODÓWKA', key: 'def'}];
let rk = k.post({secret: 'inne', action: 'save', devices: devs});
check(rk.ok && rk.devices === 2 && rk.backup === 'devices-2026-12-12_010000.json', rk);
const f1 = D.files.find((f) => f.name === rk.backup);
check(f1 && f1.mime === 'application/json' && JSON.parse(f1.content)[1].key === 'def' && f1.content.includes('\n    '),
  'plik devices-*.json w formacie wizarda (czytelny, do hubctl import-devices)');
let l = k.post({secret: 'inne', action: 'load'});
check(l.ok && l.devices.length === 2 && l.devices[1].key === 'def' && l.backup === rk.backup, 'odczyt najnowszej kopii');
check(k.post({secret: 'inne', action: 'save', devices: []}).ok === false, 'pusta lista nie nadpisuje kopii');
for (let i = 0; i < 12; i++) k.post({secret: 'inne', action: 'save', devices: [{id: 'bf' + i, name: 'X' + i, key: 'k'}]});
const live = D.files.filter((f) => f.name.startsWith('devices-') && !f.trashed);
l = k.post({secret: 'inne', action: 'load'});
check(live.length === 10 && D.files.filter((f) => f.trashed).length === 3 && l.devices[0].id === 'bf11',
  '10 najnowszych plików, starsze w koszu (do odzyskania), odczyt najnowszego');
check(!D.files[0].trashed, 'arkusz w folderze nietknięty');

// kopia ustawien (app/domhub/care/backup.py)
check(k.post({secret: 'inne', action: 'ustawienia_wczytaj'}).ok === false, 'brak kopii ustawien -> czytelny blad');
check(k.post({secret: 'inne', action: 'ustawienia_zapisz', dane: {}}).ok === false, 'pusta kopia ustawien odrzucona');
check(k.post({secret: 'zle', action: 'ustawienia_wczytaj'}).ok === false, 'ustawienia tylko z kluczem');
for (let i = 0; i < 12; i++) k.post({secret: 'inne', action: 'ustawienia_zapisz', dane: {files: {'lists.json': {n: i, t: 'żółw'}}, config: {}}});
l = k.post({secret: 'inne', action: 'ustawienia_wczytaj'});
check(l.ok && l.dane.files['lists.json'].n === 11 && l.dane.files['lists.json'].t === 'żółw' && D.files.filter((f) => f.name.startsWith('ustawienia-') && !f.trashed).length === 10,
  'kopia ustawien: najnowsza, 10 ostatnich');
check(k.post({secret: 'inne', action: 'load'}).devices[0].id === 'bf11', 'kopia kluczy nietknieta');

// plik .txt z danymi chmury i sejf.json
check(k.post({secret: 'inne', action: 'sekrety'}).ok === false, 'brak .txt -> czytelny blad');
D.folder.createFile('stary.txt', 'stare', 'text/plain');
D.folder.createFile('secrets.txt', 'Access ID: abc', 'text/plain');
let sx = k.post({secret: 'inne', action: 'sekrety'});
check(sx.ok && sx.name === 'secrets.txt' && sx.text === 'Access ID: abc', 'najnowszy .txt z folderu (nie kopie .json)');
check(k.post({secret: 'zle', action: 'sekrety'}).ok === false, 'sekrety tylko z kluczem');
check(k.post({secret: 'inne', action: 'sejf_wczytaj'}).ok === false, 'brak sejfu -> blad');
check(k.post({secret: 'inne', action: 'sejf_zapisz', sejf: {jawne: 'x'}}).ok === false, 'odrzuca blok bez szyfrogramu');
const sejf = {v: 1, salt: 'cw==', nonce: 'bg==', ct: 'Y3Q=', region: 'eu'};
check(k.post({secret: 'inne', action: 'sejf_zapisz', sejf}).ok, 'zapis sejf.json');
check(k.post({secret: 'inne', action: 'sejf_zapisz', sejf: Object.assign({}, sejf, {ct: 'Tk9XWQ=='})}).ok, 'nadpisanie sejfu');
sx = k.post({secret: 'inne', action: 'sejf_wczytaj'});
check(sx.ok && sx.sejf.ct === 'Tk9XWQ==' && D.files.filter((f) => f.name === 'sejf.json').length === 1,
  'jeden plik sejf.json z najnowszą zawartością');
check(k.post({secret: 'inne', action: 'load'}).devices[0].id === 'bf11', 'sejf i .txt nie mylą się z kopiami kluczy');

console.log('panel.gs (zadania Sheets API, budowa, odbudowa)');
function sprawdzZadania(stan, req) {
  // rozmiary zakladek po kolei, jak je widzi API: usuniete, dodane, dopisane kolumny
  const rozm = {};
  Object.keys(stan.arkusze).forEach((n) => { const a = stan.arkusze[n]; rozm[a.id] = {w: a.wiersze, k: a.kolumny, nazwa: n}; });
  const bledy = [];
  const zakres = (g, gdzie) => {
    const r = rozm[g.sheetId];
    if (!r) { bledy.push(gdzie + ': nieznana zakladka ' + g.sheetId); return; }
    if ((g.endRowIndex || 0) > r.w || (g.endColumnIndex || 0) > r.k || (g.startRowIndex || 0) >= r.w || (g.startColumnIndex || 0) >= r.k)
      bledy.push(gdzie + ': poza arkuszem ' + r.nazwa + ' ' + JSON.stringify(g) + ' (' + r.w + 'x' + r.k + ')');
  };
  const formuly = [];
  const zbierz = (o) => { if (o && typeof o === 'object') { if (o.formulaValue) formuly.push(o.formulaValue); Object.values(o).forEach(zbierz); } };
  req.forEach((q, i) => {
    const typ = Object.keys(q)[0], v = q[typ], gdzie = '#' + i + ' ' + typ;
    if (typ === 'deleteSheet') delete rozm[v.sheetId];
    else if (typ === 'addSheet') rozm[v.properties.sheetId] = {w: v.properties.gridProperties.rowCount, k: v.properties.gridProperties.columnCount, nazwa: v.properties.title};
    else if (typ === 'appendDimension') rozm[v.sheetId].k += v.length;
    else if (typ === 'updateSpreadsheetProperties') bledy.push(gdzie + ': region tylko w osobnym zapytaniu');
    else if (typ === 'updateCells') {
      const r = rozm[v.start.sheetId];
      if (!r) bledy.push(gdzie + ': nieznana zakladka');
      else {
        const szer = Math.max.apply(null, v.rows.map((x) => x.values.length));
        if (v.start.rowIndex + v.rows.length > r.w || v.start.columnIndex + szer > r.k) bledy.push(gdzie + ': poza arkuszem ' + r.nazwa);
      }
    } else if (v.range) zakres(v.range, gdzie);
    else if (typ === 'addConditionalFormatRule') v.rule.ranges.forEach((g) => zakres(g, gdzie));
    else if (typ === 'addChart') {
      zakres(v.chart.position.overlayPosition.anchorCell.sheetId !== undefined ?
        {sheetId: v.chart.position.overlayPosition.anchorCell.sheetId, startRowIndex: v.chart.position.overlayPosition.anchorCell.rowIndex,
         startColumnIndex: v.chart.position.overlayPosition.anchorCell.columnIndex} : {}, gdzie + ' kotwica');
      JSON.stringify(v.chart.spec).replace(/\{"sheetId":\d+[^}]*\}/g, (m) => { zakres(JSON.parse(m), gdzie + ' zrodlo'); return m; });
    }
    zbierz(q);
    if (v && typeof v.fields === 'string' && /[()]/.test(v.fields)) bledy.push(gdzie + ': nawias w fields');
  });
  const nazwy = new Set(Object.values(rozm).map((r) => r.nazwa));
  formuly.forEach((f) => {
    let d = 0, cyt = false;
    for (const ch of f) { if (ch === '"') cyt = !cyt; if (!cyt) { if (ch === '(' || ch === '{') d++; if (ch === ')' || ch === '}') d--; } }
    if (d !== 0 || cyt) bledy.push('nawiasy/cudzyslowy: ' + f.slice(0, 120));
    for (const m of f.matchAll(/'([^']+)'!/g)) if (!nazwy.has(m[1])) bledy.push('zakladka w formule: ' + m[1]);
    for (const m of f.matchAll(/(?<![\w'])([A-Za-zĄ-ż]+)!\$?[A-Z]/g)) if (!nazwy.has(m[1])) bledy.push('zakladka w formule: ' + m[1]);
  });
  return {bledy, rozm, formuly};
}
const STARY = {arkusze: {'Pulpit': {id: 0, wiersze: 60, kolumny: 12}, 'Godziny': {id: 11, wiersze: 2, kolumny: 12},
  '5 minut': {id: 12, wiersze: 2, kolumny: 6}, 'Dni': {id: 13, wiersze: 800, kolumny: 3}, 'Miesiące': {id: 14, wiersze: 300, kolumny: 10},
  'Urządzenia': {id: 15, wiersze: 30, kolumny: 7}, 'Cennik': {id: 16, wiersze: 30, kolumny: 6}, 'Info': {id: 17, wiersze: 30, kolumny: 2}},
  cennikMoj: false, wybor: {}, urz: 3};
const pg = loadGas([path.join(ROOT, 'sheets/odbior.gs'), path.join(ROOT, 'sheets/panel.gs')], nowyArkusz(), {DOMHUB_SECRET: 'tajne'});
let zad = pg.ctx.panelZadania_(STARY);
let wynik = sprawdzZadania(STARY, zad);
check(wynik.bledy.length === 0, 'zadania dla starego arkusza: zakresy w granicach, formuly i zakladki poprawne ' + wynik.bledy.slice(0, 5).join(' | '));
check(['Pulpit', 'Dni', 'Miesiące'].every((n) => zad.some((q) => q.deleteSheet && q.deleteSheet.sheetId === STARY.arkusze[n].id)),
  'stare zakladki Pulpit, Dni, Miesiace usuniete');
check(zad.some((q) => q.updateSheetProperties && q.updateSheetProperties.properties.title === 'Cennik (poprzedni)') &&
  zad.some((q) => q.addSheet && q.addSheet.properties.title === 'Cennik'), 'cudzy Cennik zostaje jako "Cennik (poprzedni)", nowy ze stawkami z faktury');
const cen = JSON.stringify(zad.filter((q) => q.updateCells && q.updateCells.start.sheetId === 7105));
check([0.5485, 0.2456, 0.0332, 0.0073, 0.003, 19.92, 7.45, 17.18].every((x) => cen.includes(':' + x + '}')), 'stawki z faktury w cenniku');
check(!/376|496|04\.09/.test(JSON.stringify(zad)), 'w publicznym repo bez zuzycia i kwoty z rachunku');
check(zad.filter((q) => q.addChart).length === 10, 'wykresy: 5 na Pulpicie, 4 w Statystykach, 1 w Zestawieniu');
check(zad.some((q) => q.addChart && q.addChart.chart.spec.basicChart && q.addChart.chart.spec.basicChart.series.length === 3 &&
  q.addChart.chart.spec.basicChart.stackedType === 'STACKED'), 'wykres skumulowany ma serie dla 3 urzadzen');
check(wynik.formuly.some((f) => f.includes('MAP(A2:A,LAMBDA(id')) && !wynik.formuly.some((f) => /ARRAYFORMULA\([^)]*SUMIFS/.test(f)),
  'sumy urzadzen przez MAP (SUMIFS nie liczy w ARRAYFORMULA)');
check(wynik.formuly.some((f) => f.includes('TO_PURE_NUMBER(')), 'moc co 5 minut grupowana po liczbie, nie po dacie');
const MOJ = JSON.parse(JSON.stringify(STARY));
delete MOJ.arkusze['Dni']; delete MOJ.arkusze['Miesiące'];
Object.assign(MOJ.arkusze, {'Pulpit': {id: 7101, wiersze: 95, kolumny: 14}, 'Statystyki': {id: 7102, wiersze: 85, kolumny: 14},
  'Zestawienie': {id: 7103, wiersze: 70, kolumny: 60}, 'Obliczenia': {id: 7104, wiersze: 330, kolumny: 110},
  'Cennik': {id: 7105, wiersze: 40, kolumny: 20}, 'Cennik (poprzedni)': {id: 16, wiersze: 30, kolumny: 6}});
MOJ.arkusze['Godziny'].kolumny = 15; MOJ.arkusze['Urządzenia'].kolumny = 17;
MOJ.cennikMoj = true; MOJ.urz = 5; MOJ.wybor = {urz: 'PRALKA', okres: 'Tydzień', data: 46360};
zad = pg.ctx.panelZadania_(MOJ);
wynik = sprawdzZadania(MOJ, zad);
check(wynik.bledy.length === 0, 'odbudowa: bez bledow ' + wynik.bledy.slice(0, 5).join(' | '));
check(!zad.some((q) => q.addSheet && q.addSheet.properties.title === 'Cennik') && !zad.some((q) => q.deleteSheet && q.deleteSheet.sheetId === 7105),
  'odbudowa nie rusza wlasnego Cennika (Twoje wiersze zostaja)');
check(!zad.some((q) => q.appendDimension), 'kolumny pomocnicze juz sa: bez dopisywania');
const wyb = JSON.stringify(zad.filter((q) => q.updateCells && q.updateCells.start.sheetId === 7102 && q.updateCells.start.rowIndex === 4));
check(wyb.includes('PRALKA') && wyb.includes('Tydzień') && wyb.includes('46360'), 'wybor urzadzenia, okresu i daty zachowany');
check(zad.some((q) => q.addChart && q.addChart.chart.spec.basicChart && q.addChart.chart.spec.basicChart.series.length === 5), '5 urzadzen = 5 serii');
check(!pg.ctx.panelZadania_(Object.assign({}, MOJ, {urz: 0})).some((q) => q.addChart && q.addChart.chart.spec.basicChart &&
  q.addChart.chart.spec.basicChart.stackedType), 'bez urzadzen nie ma pustych wykresow skumulowanych');

// budowa przez Sheets API: kolejnosc zapytan, wykresy osobno, ponowienie wykresu bez serii
const wywolania = [];
let zepsuj = 0;
const fetch = (url, o) => {
  const body = JSON.parse(o.payload);
  wywolania.push(body.requests);
  if (zepsuj && wywolania.length === zepsuj) return {getResponseCode: () => 400, getContentText: () => '{"error":"zly"}'};
  const replies = body.requests.map((q, i) => {
    if (!q.addChart) return {};
    const spec = JSON.parse(JSON.stringify(q.addChart.chart.spec));
    if (wywolania.length === 3 && i === 0 && spec.basicChart) spec.basicChart.series = [];   // pierwszy wykres bez serii
    return {addChart: {chart: {chartId: 1000 + i, spec: spec}}};
  });
  return {getResponseCode: () => 200, getContentText: () => JSON.stringify({replies})};
};
Object.assign(pg.ctx, {UrlFetchApp: {fetch}, ScriptApp: {getOAuthToken: () => 't'}});
pg.ctx.SpreadsheetApp.openById = () => pg.ss;
pg.ctx.Utilities.sleep = () => {};
const PS = pg.ss.sheets;
PS.forEach((s, i) => { s.id = 20 + i; });
const props = {};
pg.ctx.PropertiesService.getScriptProperties = () => ({getProperty: (k) => props[k] || null, setProperty: (k, v) => { props[k] = String(v); }});
props.DOMHUB_SECRET = 'tajne';
pg.ss.getSheetByName('Urządzenia').set(2, 1, 'tuya:a');
pg.ctx.zbudujPanel();
check(wywolania.length === 5, 'zapytania: region, zakladki, wykresy, ponowienie, region (' + wywolania.length + ')');
check(wywolania[0][0].updateSpreadsheetProperties.properties.locale === 'en_US' &&
  wywolania[4][0].updateSpreadsheetProperties.properties.locale === 'pl_PL', 'formuly czytane po angielsku, na koniec pl_PL');
check(!wywolania[1].some((q) => q.addChart) && wywolania[2].every((q) => q.addChart), 'wykresy w osobnym zapytaniu po formulach');
check(wywolania[3].length === 2 && wywolania[3][0].deleteEmbeddedObject.objectId === 1000 && wywolania[3][1].addChart, 'wykres bez serii dodany jeszcze raz');
check(props.PANEL_STAN && props.PANEL_STAN.endsWith('|1') && String(pg.ss.getSheetByName('Info').get(10, 2)).startsWith('zbudowany'),
  'odcisk panelu zapisany, informacja w Info');
// odbior danych: ta sama wersja i liczba urzadzen -> bez przebudowy; nowe urzadzenie -> przebudowa
wywolania.length = 0;
let rr = pg.post({secret: 'tajne', batch: 'p1', hour: [], min: [], devices: [{id: 'tuya:a', nazwa: 'A'}]});
check(rr.ok && wywolania.length === 0, 'paczka bez nowego urzadzenia nie przebudowuje panelu');
rr = pg.post({secret: 'tajne', batch: 'p2', hour: [], min: [], devices: [{id: 'tuya:b', nazwa: 'B'}]});
check(rr.ok && wywolania.length >= 4 && props.PANEL_STAN.endsWith('|2'), 'nowe urzadzenie -> panel przebudowany sam');
// blad API: dane i tak potwierdzone, region przywrocony, blad w Info, bez petli
wywolania.length = 0; zepsuj = 2;
rr = pg.post({secret: 'tajne', batch: 'p3', hour: [], min: [], devices: [{id: 'tuya:c', nazwa: 'C'}]});
check(rr.ok && rr.batch === 'p3', 'blad panelu nie blokuje potwierdzenia danych');
check(wywolania.length === 3 && wywolania[2][0].updateSpreadsheetProperties.properties.locale === 'pl_PL', 'po bledzie region wraca na pl_PL');
check(String(pg.ss.getSheetByName('Info').get(10, 2)).startsWith('BŁĄD') && props.PANEL_STAN.endsWith('|3'), 'blad zapisany w Info, bez ponawiania przy kazdej paczce');
wywolania.length = 0; zepsuj = 0;
pg.post({secret: 'tajne', batch: 'p4', hour: [], min: [], devices: []});
check(wywolania.length === 0, 'kolejna paczka nie probuje znowu (menu "Odbuduj panel")');

// API wylaczone w projekcie skryptu: zrozumiala instrukcja zamiast surowego bledu 403
pg.ctx.UrlFetchApp = {fetch: () => ({getResponseCode: () => 403,
  getContentText: () => '{"error":{"code":403,"status":"PERMISSION_DENIED","details":[{"reason":"SERVICE_DISABLED"}]}}'})};
let komunikat = '';
try { pg.ctx.panelApi_(pg.ss, [{}]); } catch (e) { komunikat = String(e.message); }
check(komunikat.includes('Usługi') && komunikat.includes('Google Sheets API') && komunikat.includes('zbudujPanel'), 'SERVICE_DISABLED -> instrukcja wlaczenia uslugi');
// usluga zaawansowana Sheets (gdy dodana): te same zapytania, bez UrlFetch
const przezUsluge = [];
pg.ctx.UrlFetchApp = {fetch: () => { throw new Error('UrlFetch nie powinien byc uzyty'); }};
pg.ctx.Sheets = {Spreadsheets: {batchUpdate: (body, id) => {
  przezUsluge.push([id, body.requests]);
  return {replies: body.requests.map((q, i) => q.addChart ? {addChart: {chart: {chartId: 2000 + i, spec: q.addChart.chart.spec}}} : {})};
}}};
props.PANEL_STAN = '';
pg.ctx.zbudujPanel();
check(przezUsluge.length === 4 && przezUsluge[0][0] === pg.ss.getId() &&
  przezUsluge[3][1][0].updateSpreadsheetProperties.properties.locale === 'pl_PL' &&
  String(pg.ss.getSheetByName('Info').get(10, 2)).startsWith('zbudowany'), 'budowa przez usluge Sheets: region, zakladki, wykresy, region');
delete pg.ctx.Sheets;

console.log(`\nWSZYSTKO OK: ${ok} sprawdzen`);
