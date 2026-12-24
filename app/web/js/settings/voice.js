/* Slowa budzace, mikrofon, glosnik. */
import {refresh} from '../app/connection.js';
import {api} from '../core/api.js';
import {nav, showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {oskBind, oskHtml} from '../core/keyboard.js';
import {toast} from '../core/toast.js';
import {openAssistant} from './assistant.js';
import {tuyaError} from './tuya.js';

const prettyWake = (w) => w.split(' ').map((x) => x.charAt(0).toUpperCase() + x.slice(1)).join(' ');

export async function openVoice(msg) {
  const v = await api('/api/voice');
  if (!v.ok) return toast('Nie można wczytać ustawień głosu', 'err');
  const words = v.wake_words.slice();
  const custom = words.filter((w) => !v.presets.includes(w));
  const wakeRow = (w) => {
    const on = words.includes(w), act = v.wake_active[w], miss = v.wake_missing.includes(w);
    const st = !v.running || !on ? '' : act ? '<span class="ok-t">✓ słyszę' + (act.length && act[0] !== w ? ' (rozpoznawane jako „' + esc(act.join('”, „')) + '”)' : '') + '</span>'
      : miss ? '<span class="bad-t">✗ tego słowa nie ma w słowniku rozpoznawania — wybierz inne</span>' : '';
    return '<label class="wake-row"><input type="checkbox" data-wake="' + esc(w) + '"' + (on ? ' checked' : '') + '><b>„' + esc(prettyWake(w)) + '”</b>' + st + '</label>';
  };
  const opt = (val, label, cur) => '<option value="' + esc(val) + '"' + (val === cur ? ' selected' : '') + '>' + esc(label) + '</option>';
  const micOpts = opt('auto', 'Automatycznie — USB, gdy podłączony', v.input_device) + opt('', 'Domyślny systemowy', v.input_device) +
    v.inputs.map((i) => opt(i.name, (i.usb ? '🎧 ' : '🎙 ') + i.name, v.input_device)).join('') +
    (v.input_device && v.input_device !== 'auto' && !v.inputs.some((i) => i.name === v.input_device) ? opt(v.input_device, v.input_device + ' (niepodłączony)', v.input_device) : '');
  const outOpts = opt('auto', 'Automatycznie — Bluetooth lub USB, gdy podłączony', v.output_device) +
    v.outputs.map((o) => opt(o.node, (o.usb ? '🔊 ' : '🔈 ') + o.name + (o.default ? ' (teraz gra)' : ''), v.output_device)).join('') +
    (v.output_device && v.output_device !== 'auto' && !v.outputs.some((o) => o.node === v.output_device) ? opt(v.output_device, v.output_device + ' (niepodłączony)', v.output_device) : '');
  let h = (msg || '') + '<div class="stat small" style="margin-top:0"><div><span>Mikrofon DomHuba</span><b class="' + (v.running ? 'ok-t">słucha' + (v.mic_in_use ? ' · ' + esc(v.mic_in_use) : '') : 'warn-t">' + (v.enabled ? 'nie działa: ' + esc(v.problem || '?') : 'wyłączony')) + '</b></div>' +
    '<div><span>Telefony z nasłuchem</span><b>' + (v.phones || 0) + '</b></div></div>';
  h += '<div class="form"><label for="vo-en">Mikrofon DomHuba słucha</label><input type="checkbox" id="vo-en"' + (v.enabled ? ' checked' : '') + '>' +
    '<div class="help">Wyłącz, gdy mikrofon Chromebooka nie działa albo nie jest potrzebny — oszczędza procesor. „Hej Mochi” z telefonu działa dalej (dźwięk z telefonu rozpoznaje DomHub).</div></div>';
  h += '<h4 class="sub">Słowa budzące (zaznacz 1–4)</h4><div class="wake-list">' + v.presets.map(wakeRow).join('') + custom.map(wakeRow).join('') + '</div>' +
    '<div class="form"><label for="vo-own">Własne</label><input type="text" id="vo-own" placeholder="np. hej panelu" data-osk></div>' + oskHtml();
  h += '<h4 class="sub">Sprzęt</h4><div class="form">' +
    '<label for="vo-mic">Mikrofon DomHuba</label><select id="vo-mic">' + micOpts + '</select>' +
    '<label for="vo-out">Głośnik DomHuba</label><select id="vo-out">' + outOpts + '</select>' +
    '<label for="vo-sec">Czas na polecenie</label><div class="rng"><input type="range" id="vo-sec" min="3" max="15" value="' + esc(v.listen_seconds) +
    '" oninput="this.nextElementSibling.textContent=this.value+\' s\'"><output>' + esc(v.listen_seconds) + ' s</output></div>' +
    '<label for="vo-sens">Czułość słowa budzącego</label><select id="vo-sens">' +
    [['high', 'Wysoka — reaguje najszybciej'], ['normal', 'Średnia — mniej fałszywych pobudek'], ['low', 'Niska — po słowie budzącym zrób krótką pauzę']]
      .map(([k, t]) => '<option value="' + k + '"' + ((v.wake_sensitivity || 'high') === k ? ' selected' : '') + '>' + t + '</option>').join('') + '</select>' +
    '<span></span><div class="help">Czas na polecenie: ile sekund Mochi czeka na pytanie po „Hej Mochi”, gdy nic nie mówisz (dłuższe pytanie nie jest ucinane). ' +
    'Czułość dotyczy mikrofonu DomHuba; czułość telefonu ustawiasz na telefonie (⚙️ Głos i rozmowa).</div></div>';
  h += '<div class="info-box">Jak Mochi rozumie pytania (Gemini Transcribe, jedno zapytanie, rozmowa na żywo, lokalnie) wybierasz w ' +
    '<button class="btn small" id="vo-asst">🎙️ Asystent i mowa</button></div>';
  h += '<div id="vo-test"></div><div class="info-box">Jak mówić: naturalnie, także jednym tchem — <b>„' + esc(prettyWake(words[0] || 'hej mochi')) + ', jakie jest teraz zużycie”</b>. ' +
    'Pytanie słychać od chwili przed słowem budzącym, krótka pauza w zdaniu go nie ucina. ' +
    'Bez słowa budzącego: dotknij Mochi albo przycisku mikrofonu. Mikrofon i głośnik USB działają od razu po podłączeniu, gdy wybrane jest „Automatycznie”.</div>';
  showModal('Słowa budzące i mikrofon', h, '<button class="btn" id="vo-mtest">🎙 Test mikrofonu</button><button class="btn" id="vo-stest">🔊 Test głośnika</button>' +
    '<span style="flex:1"></span><button class="btn" data-close>Zamknij</button><button class="btn primary" id="vo-save">Zapisz</button>');
  oskBind($('modal-body'), true);
  $('vo-asst').onclick = () => nav(openAssistant);
  $('vo-stest').onclick = async () => { await api('/api/sound/test', {}); await api('/api/say', {text: 'Cześć, tu Mochi. Słyszysz mnie dobrze?'}); };
  $('vo-mtest').onclick = async () => {
    const b = $('vo-mtest'); b.disabled = true; b.textContent = '🎙 Mów teraz… (3 s)';
    const r = await api('/api/voice/test-mic', {});
    b.disabled = false; b.textContent = '🎙 Test mikrofonu';
    $('vo-test').innerHTML = r.ok ? '<div class="' + (r.verdict.startsWith('Słychać dobrze') ? 'ok-box' : 'err-box') + '">' + esc(r.verdict) +
      ' <span class="dim">(' + esc(r.device) + ', szczyt ' + r.peak_db + ' dB) — nagranie zostało odtworzone.</span></div>' : tuyaError(r);
  };
  $('vo-save').onclick = async () => {
    const sel = [...document.querySelectorAll('#modal [data-wake]:checked')].map((x) => x.dataset.wake);
    const own = $('vo-own').value.trim();
    if (own) sel.push(own);
    if (!sel.length) { $('vo-test').innerHTML = tuyaError({error: 'Zaznacz przynajmniej jedno słowo budzące.'}); return; }
    const b = $('vo-save'); b.disabled = true; b.textContent = 'Zapisuję…';
    const r = await api('/api/voice', {enabled: $('vo-en').checked, wake_words: sel, input_device: $('vo-mic').value,
      output_device: $('vo-out').value, listen_seconds: Number($('vo-sec').value), wake_sensitivity: $('vo-sens').value}, 'PUT');
    if (!r.ok) { b.disabled = false; b.textContent = 'Zapisz'; $('vo-test').innerHTML = tuyaError(r); return; }
    refresh();
    openVoice('<div class="ok-box">✅ Zapisano.' + (r.running ? ' Nasłuch uruchomiony ponownie.' : '') + '</div>');
  };
}
