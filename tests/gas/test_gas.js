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

console.log(`\nWSZYSTKO OK: ${ok} sprawdzen`);
