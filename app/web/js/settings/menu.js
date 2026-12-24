/* Menu ustawien. */
import {autoLine, openAutos, openScenes} from '../automations/list.js';
import {api} from '../core/api.js';
import {confirmBox, nav, navRoot, showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {ago} from '../core/format.js';
import {S} from '../core/state.js';
import {applyTheme} from '../core/theme.js';
import {toast} from '../core/toast.js';
import {nowItems} from '../home/now.js';
import {exitEdit} from '../panel/editor.js';
import {renderPage} from '../panel/render.js';
import {openAssistant} from './assistant.js';
import {openBackup} from './backup.js';
import {openBattery} from './battery.js';
import {openCommands} from './commands.js';
import {openEstimates} from './estimates.js';
import {openInputs} from './inputs.js';
import {openLightModes} from './light_modes.js';
import {openLook} from './look.js';
import {openNewsSources} from './news.js';
import {openNow} from './now.js';
import {openPresence, presenceLine} from './presence.js';
import {openProtect} from './protect.js';
import {openRemote} from './remote.js';
import {openReport} from './report.js';
import {openRotation, rotLine} from './rotation.js';
import {openScan} from './scan.js';
import {openScreen} from './screen.js';
import {openSensors} from './sensors.js';
import {openSound} from './sound.js';
import {openTuya} from './tuya.js';
import {openUpdates} from './updates.js';
import {openVoice} from './voice.js';
import {openWarnings} from './warnings.js';
import {openStatus, statusItems, statusSummary} from '../status/bar.js';

export const ENGINE_NAMES = {transcribe: 'przepisanie + asystent', audio: 'jedno zapytanie', live: 'rozmowa na żywo', local: 'tylko lokalnie'};

const WINDOWS = {
  tuya: openTuya, devices: openProtect, modes: openLightModes, scan: openScan, sensors: openSensors, est: openEstimates, report: openReport,
  autos: openAutos, myscenes: openScenes, assistant: openAssistant, voice: openVoice, sound: openSound,
  screen: openScreen, look: openLook, rotate: openRotation, news: openNewsSources, warnings: openWarnings, presence: openPresence, input: openInputs,
  status: openStatus, now: openNow, battery: openBattery, backup: openBackup, update: openUpdates, cmds: openCommands, remote: openRemote,
};

function openSettingsMenu() {
  const st = S.state || {}, u = st.update || {}, eng = (st.voice || {}).engine || {};
  const item = (m, e, t, d) => '<button data-m="' + m + '"><span class="e">' + e + '</span><b>' + esc(t) + '</b><span>' + esc(d) + '</span></button>';
  const grp = (t, items) => '<h4 class="sub menu-h">' + esc(t) + '</h4><div class="menu">' + items.join('') + '</div>';
  const engLine = (ENGINE_NAMES[eng.engine] || 'przepisanie + asystent') + (eng.engine && eng.now_phone && eng.now_phone !== eng.engine ? ' · teraz: ' + ENGINE_NAMES[eng.now_phone] : '');
  showModal('Ustawienia',
    grp('Urządzenia', [
      item('tuya', '➕', 'Dodaj urządzenia', (st.key_errors || []).length ? '⚠️ ' + st.key_errors.join(', ') + ': zły klucz' : (st.tuya_auto ? 'automatycznie po sparowaniu ✓' : 'nowe z aplikacji Tuya / Smart Life')),
      item('devices', '🔌', 'Nazwy, pokoje i ochrona', 'nazwy dla głosu, co pyta przed przełączeniem, co zablokowane'),
      item('modes', '💡', 'Tryby i domyślne światła', 'tryby dla wszystkich; jedną żarówkę ustawisz też ⚙ na jej module'),
      item('scan', '🔎', 'Szukaj w domu', 'Shelly, WLED, Tasmota, WiZ i Bluetooth: czujniki, głośnik, telefon'),
      item('sensors', '🌡️', 'Czujniki', (st.sensors || []).length ? (st.sensors || []).length + ' — temperatura, okna, ruch' : 'temperatura, okna, ruch, przyciski'),
      item('est', '≈', 'Szacowanie zużycia', 'żarówki i urządzenia bez czujnika (pralka, router…)'),
      item('report', '📊', 'Raport tygodniowy', st.report ? st.report.title + ': ' + Number(st.report.kwh).toFixed(1).replace('.', ',') + ' kWh' : 'ile prądu i co zużyło więcej')]) +
    grp('Dom działa sam', [
      item('autos', '⚡', 'Automatyzacje', autoLine()),
      item('myscenes', '🎭', 'Sceny', 'kilka akcji na jeden przycisk albo hasło: Dobranoc, Film, Wychodzę')]) +
    grp('Mochi — głos i asystent', [
      item('assistant', '🎙️', 'Asystent i mowa', 'jak Mochi rozumie: ' + engLine),
      item('voice', '🎤', 'Słowa budzące i mikrofon', (st.wake_words || []).length ? '„' + st.wake_words.join('”, „') + '”, mikrofon, głośnik' : 'słowo budzące, mikrofon USB'),
      item('sound', '🔊', 'Dźwięk i cisza nocna', 'głośność, dźwięki, godziny ciszy')]) +
    grp('Ekran', [
      item('screen', '🖥️', 'Ekran i wygaszacz', 'jasność, noc, wygaszacz, potem wyłączenie'),
      item('look', '🎨', 'Wygląd', 'motyw, czcionka, kolory, rozmiar'),
      item('rotate', '🔄', 'Obracanie ekranu', rotLine()),
      item('news', '📰', 'Wiadomości', 'źródła na wygaszaczu: Poznań, technologie, nauka, własne RSS'),
      item('warnings', '⛈️', 'Ostrzeżenia i czego pilnować', 'pogoda z IMGW, coś długo włączone'),
      item('presence', '🏠', 'Obecność w domu', presenceLine()),
      item('input', '⌨️', 'Klawiatura i touchpad', 'wyłącz, żeby obsługiwać tylko dotykiem')]) +
    grp('System', [
      item('status', '🩺', 'Stan systemu', statusSummary(statusItems()).txt + ' — internet, urządzenia, Mochi, arkusz'),
      item('now', '🔔', 'Na teraz', (() => { const n = nowItems().length; return n ? n + ' — co wymaga uwagi' : 'nic nie wymaga uwagi'; })()),
      item('battery', '🔋', 'Bateria i brak prądu', ((st.battery || {}).line) || 'ładowanie do 80%'),
      item('backup', '🗄️', 'Kopia ustawień', st.backup && st.backup.at ? 'ostatnia ' + ago(st.backup.at) + (st.backup.drive === 'ok' ? ', też na Dysku' : '') : 'układ, automatyzacje, nazwy, listy'),
      item('update', '⬆️', 'Aktualizacje', u.available ? 'dostępna nowa wersja' : 'wersja ' + (st.version || '?')),
      item('cmds', '🛠️', 'Komendy', 'stan, logi, diagnostyka, restart — bez SSH'),
      item('remote', '🌐', 'Dostęp zdalny', S.who && !S.who.local ? 'jesteś połączony zdalnie' : 'komputer i telefon w sieci domowej, VPN'),
      item('reset', '↩️', 'Przywróć domyślny układ panelu', 'usuwa Twój układ modułów (ustawienia zostają)')].concat(
      S.who && !S.who.local ? [item('logout', '🚪', 'Wyloguj', 'to urządzenie')] : [])), '');
  $('modal-body').onclick = async (ev) => {
    const b = ev.target.closest('[data-m]');
    if (!b) return;
    const m = b.dataset.m;
    const go = WINDOWS[m];
    if (go) return nav(go);
    if (m === 'logout') { await api('/api/logout', {}); location.href = '/login'; return; }
    if (m === 'reset') return confirmBox('Przywrócić domyślny układ panelu? Twoje moduły i strony zostaną zastąpione domyślnymi (ustawienia, tryby i urządzenia zostają).', async () => {
      const res = await api('/api/panel/reset', {});
      if (res.ok) { S.panel = res.panel; S.page = 0; applyTheme(); if (S.edit) exitEdit(false); else renderPage(); toast('Przywrócono domyślny panel'); }
    }, 'Przywróć');
  };
}

export function initSettings() {
  $('btn-settings').addEventListener('click', () => navRoot(openSettingsMenu));
  $('btn-update').addEventListener('click', () => openUpdates());
}
