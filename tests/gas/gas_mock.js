// Minimalna atrapa Google Apps Script (SpreadsheetApp, LockService, PropertiesService, ContentService,
// Utilities, Logger) do testow sheets/*.gs w Node. Odwzorowuje tylko metody uzywane przez skrypty.
'use strict';
const fs = require('fs');
const vm = require('vm');

class Range {
  constructor(sheet, r, c, nr = 1, nc = 1) { Object.assign(this, {sheet, r, c, nr, nc}); }
  _check() {
    if (this.r < 1 || this.c < 1 || this.r + this.nr - 1 > this.sheet.rows || this.c + this.nc - 1 > this.sheet.cols)
      throw new Error(`Zakres poza arkuszem ${this.sheet.name}: r${this.r} c${this.c} ${this.nr}x${this.nc} (arkusz ${this.sheet.rows}x${this.sheet.cols})`);
  }
  getValues() { this._check(); const out = []; for (let i = 0; i < this.nr; i++) { const row = []; for (let j = 0; j < this.nc; j++) row.push(this.sheet.get(this.r + i, this.c + j)); out.push(row); } return out; }
  getValue() { return this.getValues()[0][0]; }
  setValues(v) {
    this._check();
    if (v.length !== this.nr || v.some(r => r.length !== this.nc)) throw new Error(`setValues: wymiary ${v.length}x${v[0] && v[0].length} != ${this.nr}x${this.nc}`);
    v.forEach((row, i) => row.forEach((x, j) => this.sheet.set(this.r + i, this.c + j, x)));
    return this;
  }
  clearContent() { this._check(); for (let i = 0; i < this.nr; i++) for (let j = 0; j < this.nc; j++) this.sheet.set(this.r + i, this.c + j, ''); return this; }
  sort(col) {
    const rows = this.getValues();
    const k = col - this.c;
    rows.sort((a, b) => (a[k] === '' ? Infinity : Number(a[k])) - (b[k] === '' ? Infinity : Number(b[k])));
    this.setValues(rows); return this;
  }
  getRow() { return this.r; }
  getNextDataCell(dir) {
    if (dir !== 'UP') throw new Error('tylko UP');
    for (let i = this.r - 1; i >= 1; i--) if (this.sheet.get(i, this.c) !== '') return new Range(this.sheet, i, this.c);
    return new Range(this.sheet, 1, this.c);
  }
}

class Sheet {
  constructor(name, rows, cols) { Object.assign(this, {name, rows, cols}); this.data = new Map(); this.calls = 0; }
  key(r, c) { return r + ':' + c; }
  get(r, c) { const v = this.data.get(this.key(r, c)); return v === undefined ? '' : v; }
  set(r, c, v) { if (v === '' || v === null || v === undefined) this.data.delete(this.key(r, c)); else this.data.set(this.key(r, c), v); }
  getRange(r, c, nr, nc) { this.calls++; return new Range(this, r, c, nr || 1, nc || 1); }
  getName() { return this.name; }
  getSheetId() { return this.id !== undefined ? this.id : 100 + this.name.length; }
  getMaxRows() { return this.rows; }
  getMaxColumns() { return this.cols; }
  getLastRow() { let m = 0; for (const k of this.data.keys()) m = Math.max(m, Number(k.split(':')[0])); return m; }
  insertRowsAfter(after, n) {
    const moved = new Map();
    for (const [k, v] of this.data) { const [r, c] = k.split(':').map(Number); moved.set(this.key(r > after ? r + n : r, c), v); }
    this.data = moved; this.rows += n;
  }
  deleteRows(start, n) {
    if (this.rows - n < 2) throw new Error('Nie mozna usunac wszystkich niezamrozonych wierszy');
    const moved = new Map();
    for (const [k, v] of this.data) { const [r, c] = k.split(':').map(Number); if (r < start) moved.set(k, v); else if (r >= start + n) moved.set(this.key(r - n, c), v); }
    this.data = moved; this.rows -= n;
  }
  rowsData(width) { const out = []; for (let r = 2; r <= this.rows; r++) { const row = []; let any = false; for (let c = 1; c <= width; c++) { const v = this.get(r, c); row.push(v); if (v !== '') any = true; } if (any) out.push(row); } return out; }
}

function loadGas(file, sheets, props, extra) {
  const files = Array.isArray(file) ? file : [file];
  const ss = {
    sheets,
    getId: () => 'ss1',
    getSheetByName: (n) => sheets.find(s => s.name === n) || null,
    getSheets: () => sheets,
    insertSheet: (n) => { const sh = new Sheet(n, 1000, 26); sheets.push(sh); return sh; },
  };
  const ctx = {
    SpreadsheetApp: {getActiveSpreadsheet: () => ss, Direction: {UP: 'UP'}},
    LockService: {getScriptLock: () => ({tryLock: () => true, releaseLock: () => {}})},
    PropertiesService: {getScriptProperties: () => ({getProperty: (k) => props[k] || null, setProperty: (k, v) => { props[k] = String(v); }})},
    ContentService: {MimeType: {JSON: 'json'}, createTextOutput: (t) => ({text: t, setMimeType() { return this; }})},
    Utilities: {
      parseDate: (s, tz, fmt) => { const m = /^(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2})$/.exec(s); if (!m) throw new Error('zly format'); return new Date(`${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}:00`); },
      formatDate: (d, tz, fmt) => d.toISOString().replace(/[-:T]/g, '').slice(0, 15).replace(/^(\d{8})(\d{6}).*/, '$1-$2'),
    },
    Logger: {log: () => {}},
    MimeType: {PLAIN_TEXT: 'text/plain'},
    Date, JSON, Math, Number, String, Object, Array,
  };
  Object.assign(ctx, extra || {});
  vm.createContext(ctx);
  files.forEach((f) => vm.runInContext(fs.readFileSync(f, 'utf8'), ctx, {filename: f}));
  return {ctx, ss, post: (body) => JSON.parse(ctx.doPost({postData: {contents: JSON.stringify(body)}}).text)};
}

// Atrapa Dysku: jeden folder (ten, w ktorym lezy arkusz), pliki w pamieci, czas rosnie o 1 s na zmiane.
function makeDrive(initial) {
  let clock = Date.parse('2026-12-12T00:00:00Z');
  const files = [];
  const mk = (name, content, mime) => {
    const f = {name, content: String(content), mime: mime || 'text/plain', updated: new Date(clock += 1000), trashed: false,
      getName() { return this.name; }, getMimeType() { return this.mime; }, isTrashed() { return this.trashed; },
      getLastUpdated() { return this.updated; }, getSize() { return Buffer.byteLength(this.content); },
      getBlob() { const c = this.content; return {getDataAsString: () => c}; },
      setContent(c) { this.content = String(c); this.updated = new Date(clock += 1000); return this; },
      setTrashed(t) { this.trashed = !!t; return this; }};
    files.push(f); return f;
  };
  (initial || []).forEach(([n, c, m]) => mk(n, c, m));
  const folder = {
    getFiles() { let i = 0; const list = files.slice(); return {hasNext: () => i < list.length, next: () => list[i++]}; },
    createFile: mk,
  };
  const DriveApp = {getFileById: () => ({getParents: () => { let i = 0; return {hasNext: () => i < 1, next: () => { i++; return folder; }}; }})};
  return {DriveApp, files, folder};
}

module.exports = {Sheet, loadGas, makeDrive};
