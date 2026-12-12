// Udawany Web App Google: sheets/odbior.gs na atrapie arkusza, z przekierowaniem 302 jak prawdziwy Apps Script.
// node tests/gas/server.js PORT SECRET   ->  POST /exec, GET /dump
'use strict';
const http = require('http');
const path = require('path');
const {Sheet, loadGas, makeDrive} = require('./gas_mock');
const [port, secret] = [Number(process.argv[2] || 18765), process.argv[3] || 'tajne'];
const sheets = [new Sheet('Pulpit', 60, 12), new Sheet('Godziny', 2, 12), new Sheet('5 minut', 2, 6), new Sheet('Urządzenia', 30, 7), new Sheet('Info', 30, 2)];
const g = loadGas(path.resolve(__dirname, '..', '..', 'sheets/odbior.gs'), sheets, {DOMHUB_SECRET: secret});
const drive = makeDrive([['DomHub - klucze', 'x', 'application/vnd.google-apps.spreadsheet']]);
const k = loadGas(path.resolve(__dirname, '..', '..', 'sheets/klucze.gs'), [], {DOMHUB_KEYS_SECRET: secret + '-klucze'}, {DriveApp: drive.DriveApp});
const answers = new Map(); let n = 0;
http.createServer((req, res) => {
  let body = '';
  req.on('data', (c) => body += c);
  req.on('end', () => {
    if (req.method === 'POST' && (req.url.startsWith('/exec') || req.url.startsWith('/keys'))) {
      const id = String(++n);
      const app = req.url.startsWith('/keys') ? k : g;
      answers.set(id, JSON.stringify(app.post(JSON.parse(body))));
      res.writeHead(302, {Location: '/echo?id=' + id}); return res.end();
    }
    if (req.url.startsWith('/echo')) {
      res.writeHead(200, {'Content-Type': 'application/json'});
      return res.end(answers.get(new URL(req.url, 'http://x').searchParams.get('id')) || '{}');
    }
    if (req.url.startsWith('/dump')) {
      res.writeHead(200, {'Content-Type': 'application/json'});
      return res.end(JSON.stringify({godziny: sheets[1].rowsData(10), minuty: sheets[2].rowsData(6), urzadzenia: sheets[3].rowsData(5)}));
    }
    res.writeHead(404); res.end();
  });
}).listen(port, '127.0.0.1', () => console.log('ready ' + port));
