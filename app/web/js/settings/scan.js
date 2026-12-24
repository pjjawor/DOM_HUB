/* Szukanie urzadzen w domu. */
import {refresh} from '../app/connection.js';
import {api, postOk} from '../core/api.js';
import {confirmBox, nav, navRoot, showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {F} from '../core/fields.js';
import {openForm} from '../core/form.js';
import {fmt, plN, whenTxt} from '../core/format.js';
import {toast} from '../core/toast.js';
import {MEAS} from '../home/sensors.js';
import {openTuya} from './tuya.js';

export async function openScan(only) {
  let r = await api('/api/scan');
  if (!r.ok) return toast(r.error || 'Nie można szukać', 'err');
  showModal('Szukaj w domu', '<div id="sn-msg"></div><div id="sn-body"></div>', '<button class="btn" id="sn-ip">Dodaj po adresie IP</button><span class="grow"></span><button class="btn" data-sn="bt" id="sn-bt">🔵 Bluetooth</button><button class="btn primary" id="sn-net">📶 Sieć</button>');
  const msg = (cls, t) => { if ($('sn-msg')) $('sn-msg').innerHTML = t ? '<div class="' + cls + '">' + esc(t) + '</div>' : ''; };
  const btn = (a, l, c, x) => '<button type="button" class="btn small ' + (c || '') + '" data-s-a="' + a + '" ' + x + '>' + l + '</button>';
  const row = (icon, name, desc, b) => '<div class="inp-row"><div class="nm"><b>' + icon + ' ' + esc(name) + '</b><span>' + desc + '</span></div>' + b + '</div>';
  const sig = (v) => v === null || v === undefined ? '' : ' · sygnał ' + (v > -60 ? 'mocny' : v > -80 ? 'średni' : 'słaby');
  const draw = () => {
    if (!$('sn-body')) return;
    const net = r.net, bt = r.bt, news = net.rows.filter((x) => x.state === 'new'), tuya = net.rows.filter((x) => x.state === 'tuya_new'), other = net.rows.filter((x) => x.state === 'info');
    let h = '';
    if (r.lan.length) h += '<h4 class="sub">Dodane urządzenia sieciowe</h4>' + r.lan.map((x) => row(x.online ? '🟢' : '⚪', x.name, esc(x.driver + ' ' + (x.model || '') + ' · ' + x.host + (x.online ? '' : ' · ' + (x.error || 'nie odpowiada'))), btn('lan-rm', 'Usuń', 'danger', 'data-id="' + esc(x.id) + '" data-n="' + esc(x.name) + '"'))).join('');
    if (only !== 'bt') {
      h += '<h4 class="sub">📶 Sieć domowa' + (net.at ? ' — ' + esc(whenTxt(net.at)) : '') + '</h4>' + (net.problem ? '<div class="err-box">' + esc(net.problem) + '</div>' : '');
      h += news.map((x) => row('💡', x.name, esc(x.desc + ' · ' + x.ip), btn('lan-add', '＋ Dodaj', 'primary', 'data-ip="' + esc(x.ip) + '" data-auth="' + (x.auth ? 1 : 0) + '" data-n="' + esc(x.name) + '"'))).join('') +
        tuya.map((x) => row('🔗', x.name, esc(x.desc + ' · ' + x.ip), btn('tuya', 'Dodaj Tuya', '', ''))).join('');
      if (net.at && !news.length && !tuya.length) h += '<p class="muted">Nic nowego do dodania. Shelly, WLED, Tasmota i WiZ muszą być włączone i w tej samej sieci Wi-Fi (WiZ: w aplikacji włącz „Allow local communication”).</p>';
      if (other.length) h += '<details class="sn-more"><summary>Pozostałe w sieci (' + other.length + ')</summary>' + other.map((x) => row(x.icon, x.name || x.ip, esc(x.desc + ' · ' + x.ip), '')).join('') + '</details>';
    }
    h += '<h4 class="sub">🔵 Bluetooth</h4>' + (bt.problem ? '<div class="info-box">' + esc(bt.problem) + '</div>' : '');
    const unnamed = bt.rows.filter((x) => !x.name && x.kind === 'other');
    h += bt.rows.filter((x) => !unnamed.includes(x)).map((x) => {
      const mine = r.phones[x.mac], d = 'data-mac="' + esc(x.mac) + '" data-n="' + esc(x.name) + '"', txt = Object.entries(x.values || {}).filter(([k]) => MEAS[k]).map(([k, v]) => MEAS[k].e + ' ' + (MEAS[k].yes ? (v ? MEAS[k].yes : MEAS[k].no) : k === 'button' ? 'przycisk' : fmt(v, MEAS[k].d) + ' ' + MEAS[k].u)).join(', ');
      let b = '';
      if (x.kind === 'sensor') b = x.encrypted ? '' : x.added ? '<span class="ok-t">dodany ✓</span>' : btn('ble-add', '＋ Dodaj czujnik', 'primary', d);
      else if (x.kind === 'audio') b = btn('audio', x.connected ? 'Rozłącz' : 'Połącz', x.connected ? '' : 'primary', d + ' data-op="' + (x.connected ? 'disconnect' : 'connect') + '"') + (x.paired ? btn('audio', 'Zapomnij', 'danger', d + ' data-op="forget"') : '');
      else if (x.kind === 'phone' || x.kind === 'watch' || (x.kind === 'other' && !x.random)) b = mine ? '<span class="ok-t">obecność ✓</span>' : btn('mine', x.kind === 'watch' ? 'To mój zegarek' : 'To mój telefon', '', d + ' data-k="' + (x.kind === 'watch' ? 'watch' : 'phone') + '"' + (x.random ? ' data-rnd="1"' : ''));
      return row(x.icon, mine || x.name || x.mac, esc(x.desc + sig(x.rssi) + (txt ? ' · ' + txt : '') + (x.encrypted ? ' · szyfrowany (nieobsługiwany)' : '')), b);
    }).join('');
    if (unnamed.length) h += '<p class="muted small">i ' + unnamed.length + ' ' + plN(unnamed.length, 'urządzenie', 'urządzenia', 'urządzeń') + ' bez nazwy (zwykle telefony i słuchawki sąsiadów).</p>';
    if (!bt.rows.length) h += '<p class="muted">Czujniki BTHome (Shelly BLU, Xiaomi z oprogramowaniem ATC/pvvx), głośniki i telefony. Telefon pokaże się, gdy otworzysz na nim ustawienia Bluetooth; głośnik — w trybie parowania.</p>';
    $('sn-body').innerHTML = h;
  };
  const scan = async (what) => {
    msg('info-box busy', what === 'net' ? '⏳ Szukam w sieci (ok. 10 s)…' : what === 'bt' ? '⏳ Szukam przez Bluetooth (ok. 12 s)…' : '⏳ Szukam w sieci i przez Bluetooth (ok. 12 s)…');
    const n = await api('/api/scan', {what});
    if (n.ok) r = n;
    msg('', ''); draw();
  };
  const add = async (ip, name, pw) => {
    msg('info-box busy', '⏳ Łączę z ' + ip + '…');
    const x = await api('/api/lan/add', {host: ip, password: pw || ''});
    if (x.need_password) return openForm('Hasło urządzenia', [F.text('pw', name || ip, 'hasło ustawione w Shelly; zapisane tylko na Chromebooku')], {pw: ''}, (v) => { navRoot(openScan); add(ip, name, v.pw); });
    if (!x.ok) return msg('err-box', x.error || 'Nie udało się dodać');
    toast('Dodano: ' + x.name); await refresh();
    r = await api('/api/scan'); msg('ok-box', 'Dodano „' + x.name + '”. Nazwę i pokój zmienisz, przytrzymując kafel.'); draw();
  };
  draw();
  $('sn-net').onclick = () => { only = ''; scan('net'); }; $('sn-bt').onclick = () => scan('bt');
  $('sn-ip').onclick = () => openForm('Adres urządzenia', [F.text('ip', 'Adres IP', 'np. 192.168.1.40 — znajdziesz go w aplikacji urządzenia albo w routerze')], {ip: ''}, (v) => { navRoot(openScan); setTimeout(() => add(v.ip.trim(), ''), 400); });
  $('modal-body').onclick = async (ev) => {
    const b = ev.target.closest('[data-s-a]');
    if (!b) return;
    const d = b.dataset, a = d.sA;
    if (a === 'tuya') return nav(openTuya);
    if (a === 'lan-add') return add(d.ip, d.n);
    if (a === 'lan-rm') return confirmBox('Usunąć „' + d.n + '” z DomHuba?', async () => { await postOk('/api/lan/remove', {id: d.id}, 'Usunięto'); navRoot(openScan); }, 'Usuń');
    if (a === 'ble-add') { await postOk('/api/sensors', {id: 'ble:' + d.mac, added: true, name: d.n || ''}, 'Dodano czujnik'); r = await api('/api/scan'); return draw(); }
    if (a === 'audio') {
      msg('info-box busy', d.op === 'connect' ? '⏳ Łączę z głośnikiem (do 30 s)…' : '⏳…');
      const x = await api('/api/bluetooth/audio', {mac: d.mac, op: d.op});
      r = await api('/api/scan'); draw();
      return msg(x.ok === false ? 'err-box' : 'ok-box', x.ok === false ? x.error : d.op === 'connect' ? 'Połączono. Jeśli Mochi mówi dalej z laptopa, wybierz głośnik w ⚙ → Dźwięk i cisza nocna.' : 'Gotowe.');
    }
    if (a === 'mine') {
      if (d.rnd) return msg('err-box', 'Ten adres jest losowy i zmieni się po kilkunastu minutach. Weź stały adres Bluetooth z ustawień telefonu (Informacje o telefonie) i wpisz go w ⚙ → Obecność w domu.');
      const p = await api('/api/presence'), k = d.k === 'watch' ? 'bt_watches' : 'bt_phones';
      const list = (p.bt || []).filter((x) => x.role === d.k).map((x) => ({name: x.name, mac: x.mac})).concat([{name: d.n || (d.k === 'watch' ? 'Zegarek' : 'Telefon'), mac: d.mac}]);
      msg('info-box busy', '⏳ Sprawdzam, czy odpowiada bez parowania…');
      const t = await api('/api/bluetooth/test', {mac: d.mac}), s = await api('/api/presence', {[k]: list}, 'PUT');
      r = await api('/api/scan'); draw();
      return msg(s.ok && t.ok ? 'ok-box' : 'err-box', s.ok ? 'Dodano do wykrywania obecności. ' + (t.text || t.error || '') : s.error);
    }
  };
  if (!r.net.busy && Date.now() / 1000 - (r.net.at || 0) > 300) scan(only === 'bt' ? 'bt' : 'all');
}
