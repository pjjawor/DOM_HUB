/* Asystent i silnik mowy. */
import {refresh} from '../app/connection.js';
import {api} from '../core/api.js';
import {nav, showModal} from '../core/dialog.js';
import {$, esc} from '../core/dom.js';
import {toast} from '../core/toast.js';
import {ENGINE_NAMES} from './menu.js';
import {openVoice} from './voice.js';

const PROVIDERS = [
  ['auto', '✨', 'Automatycznie', 'Claude, gdy jest klucz; inaczej Gemini, gdy jest klucz; inaczej tylko lokalnie.'],
  ['gemini', '🔷', 'Gemini (Google)', 'Darmowy limit dzienny. Rozmowy, porady i te same narzędzia (światła, prąd, minutnik).'],
  ['claude', '🟠', 'Claude (Anthropic)', 'Płatne osobno za użycie (ok. 1–3 zł/mies.). Bardzo dobry polski. Nie przyjmuje nagrań — mowę przepisuje wtedy Gemini.'],
  ['local', '🏠', 'Bez asystenta', 'Tylko polecenia lokalne: światła, minutnik, prąd, koszty. Bez rozmów.'],
];

function engineCard(e, cur, st) {
  const list = (a) => '<ul>' + a.map((x) => '<li>' + esc(x) + '</li>').join('') + '</ul>';
  return '<div class="eng' + (e.id === cur ? ' sel' : '') + '" data-eng="' + e.id + '"><button type="button" class="eng-h" data-eng-pick="' + e.id + '">' +
    '<span class="e">' + e.icon + '</span><span class="eng-t"><b>' + esc(e.name) + (e.badge ? ' <i class="badge">' + esc(e.badge) + '</i>' : '') + '</b>' +
    '<small>' + esc(e.speed) + ' · ' + esc(e.where) + '</small></span><span class="radio" aria-hidden="true"></span></button>' +
    '<details class="eng-d"' + (e.id === cur ? ' open' : '') + '><summary>Jak to działa, zalety i wady</summary><p>' + esc(e.how) + '</p>' +
    '<div class="eng-pc"><div><b class="ok-t">Zalety</b>' + list(e.pros) + '</div><div><b class="warn-t">Wady</b>' + list(e.cons) + '</div></div>' +
    '<p class="eng-meta"><b>Szybkość:</b> ' + esc(e.speed) + '<br><b>Koszt:</b> ' + esc(e.cost) + '<br><b>Gdzie:</b> ' + esc(e.where) + '</p></details></div>';
}

export async function openAssistant(msg) {
  const st = await api('/api/settings');
  if (!st.voice) return toast('Nie można wczytać ustawień', 'err');
  const a = st.assistant || {}, v = st.voice, vs = v.status || {}, stt = v.stt || {};
  let eng = v.engine, prov = a.provider, route = a.route || 'local_first';
  const opt = (list, cur) => list.map((x) => '<option value="' + esc(x.id) + '"' + (x.id === cur ? ' selected' : '') + '>' + esc(x.name + ' — ' + x.note) + '</option>').join('') +
    (list.some((x) => x.id === cur) ? '' : '<option value="' + esc(cur) + '" selected>' + esc(cur) + '</option>');
  const warn = [];
  if (!a.gemini_key && eng !== 'local') warn.push('Brak klucza Gemini — dopóki go nie wpiszesz (przez SSH: <b>hubctl gemini-key</b>, klucz z aistudio.google.com), Mochi działa tylko lokalnie.');
  if (vs.now_phone && vs.now_phone !== eng && a.gemini_key) warn.push('Teraz działa: <b>' + esc(ENGINE_NAMES[vs.now_phone]) + '</b>' +
    (vs.live_error ? ' — Gemini Live: ' + esc(vs.live_error) : stt.paused_s ? ' — Gemini chwilowo niedostępne (' + esc(stt.last_error || 'brak internetu albo limit') + '), wraca samo' : '') + '.');
  let h = (msg || '') + (warn.length ? '<div class="err-box">' + warn.join('<br>') + '</div>' : '') +
    '<h4 class="sub">Jak Mochi słucha i rozumie</h4><div class="engs">' + v.engines.map((e) => engineCard(e, eng, st)).join('') + '</div>' +
    '<div class="info-box">Bez internetu, po wyczerpaniu limitu albo przy błędzie Mochi sam przechodzi niżej (na żywo → jedno zapytanie → przepisanie → lokalnie) i wraca, gdy znowu się da. ' +
    'Nagranie bez mowy (sam szum) nie jest nigdzie wysyłane. Urządzenia z ochroną „Pytaj” Mochi przełącza dopiero po Twoim „tak”.</div>';
  h += '<h4 class="sub">Kto odpowiada na pytania</h4><div class="checks route-ch" id="as-routes">' + v.routes.map((r) =>
    '<label class="route-opt"><input type="radio" name="as-route" value="' + r.id + '"' + (route === r.id ? ' checked' : '') + '><span><b>' + esc(r.name) + '</b><small>' + esc(r.note) + '</small></span></label>').join('') +
    '</div><div class="help" id="as-route-h"></div>';
  h += '<h4 class="sub">Asystent (model)</h4><div class="types prov">' + PROVIDERS.map(([k, e, t, d]) => {
    const miss = (k === 'gemini' && !a.gemini_key) || (k === 'claude' && !a.claude_key);
    return '<button data-prov="' + k + '" class="' + (k === prov ? 'sel' : '') + '"><span class="e">' + e + '</span><span><b>' + esc(t) + '</b><span>' + esc(d) +
      (miss ? ' <i class="bad-t">Brak klucza.</i>' : '') + '</span></span></button>';
  }).join('') + '</div>';
  h += '<div class="form" style="margin-top:12px"><label for="as-gm">Model Gemini</label><select id="as-gm">' + opt(v.assistant_models, a.gemini_model) + '</select></div>';
  h += '<details class="adv"><summary>Zaawansowane: modele mowy i głos rozmowy na żywo</summary><div class="form">' +
    '<label for="as-stt">Przepisywanie mowy</label><select id="as-stt">' + opt(v.stt_models, v.stt_model) + '</select>' +
    '<label for="as-lm">Rozmowa na żywo</label><select id="as-lm">' + opt(v.live_models, v.live_model) + '</select>' +
    '<label for="as-lv">Głos na żywo</label><select id="as-lv">' + v.voices.map((x) => '<option' + (x === v.live_voice ? ' selected' : '') + '>' + esc(x) + '</option>').join('') + '</select>' +
    '<span></span><div class="help">Statystyka przepisywania: ' + (stt.gemini || 0) + ' przez Gemini, ' + (stt.vosk || 0) + ' zapasowo Vosk, ' + (stt.silence || 0) + ' bez mowy (nie wysłane)' +
    (stt.last_ms ? '; ostatnio ' + (stt.last_ms / 1000).toFixed(1) + ' s (' + esc(stt.last_model || '') + ')' : '') + (stt.last_error ? '; ostatni problem: ' + esc(stt.last_error) : '') + '.</div></div></details>';
  h += '<details class="adv"><summary>Przykłady poleceń</summary><h4 class="sub">Działa też bez internetu</h4><ul class="examples">' +
    ['zgaś światło w pokoju', 'ustaw ciepłe światło na 40 procent', 'włącz tryb film', 'wyłącz komputer', 'ile prądu zużyłem dzisiaj',
      'ile teraz pobiera lodówka', 'ile w tym miesiącu kosztowała lodówka', 'ustaw minutnik na 10 minut', 'co jest włączone', 'jaka jest pogoda']
      .map((x) => '<li>„' + x + '”</li>').join('') + '</ul>' +
    '<h4 class="sub">Z asystentem dodatkowo</h4><ul class="examples">' +
    ['co mogę zrobić na obiad z ziemniaków i jajek', 'czy lodówka w tym miesiącu zużyła więcej niż w zeszłym', 'które urządzenie najwięcej mnie kosztuje',
      'przygaś światło i nastaw minutnik na makaron', 'co ubrać przy tej pogodzie'].map((x) => '<li>„' + x + '”</li>').join('') + '</ul></details>' +
    '<div class="info-box">Gemini za darmo: Google może wykorzystać treść rozmów do ulepszania modeli — nie podawaj asystentowi haseł ani danych prywatnych. ' +
    'Klucze wpisujesz raz przez SSH: <b>hubctl gemini-key</b> albo <b>hubctl assistant-key</b> (Claude).</div>';
  showModal('Asystent i mowa', h, '<button class="btn" id="as-voice">🎤 Słowa budzące i mikrofon</button><span style="flex:1"></span>' +
    '<button class="btn" data-close>Zamknij</button><button class="btn primary" id="as-save">Zapisz</button>');
  const body = $('modal-body');
  const routeHelp = () => {
    $('as-route-h').textContent = eng === 'audio' || eng === 'live' ? 'Przy silniku „' + ENGINE_NAMES[eng] + '” zawsze odpowiada asystent; lokalnie tylko bez internetu.'
      : eng === 'local' ? 'Przy „Tylko lokalnie” odpowiada zawsze Chromebook.' : '';
    body.querySelectorAll('#as-routes input').forEach((x) => { x.disabled = eng !== 'transcribe'; });
  };
  routeHelp();
  body.querySelectorAll('[data-eng-pick]').forEach((b) => b.addEventListener('click', () => {
    eng = b.dataset.engPick;
    body.querySelectorAll('.eng').forEach((x) => { x.classList.toggle('sel', x.dataset.eng === eng); x.querySelector('details').open = x.dataset.eng === eng; });
    routeHelp();
  }));
  body.querySelectorAll('[data-prov]').forEach((b) => b.addEventListener('click', () => {
    prov = b.dataset.prov;
    body.querySelectorAll('[data-prov]').forEach((x) => x.classList.toggle('sel', x === b));
  }));
  $('as-voice').onclick = () => nav(openVoice);
  $('as-save').onclick = async () => {
    const rt = body.querySelector('[name=as-route]:checked');
    const r = await api('/api/settings', {assistant: {provider: prov, route: rt ? rt.value : route, gemini_model: $('as-gm').value},
      voice: {engine: eng, stt_model: $('as-stt').value, live_model: $('as-lm').value, live_voice: $('as-lv').value}}, 'PUT');
    if (!r.ok) return toast('Błąd: ' + (r.error || ''), 'err');
    refresh();
    openAssistant('<div class="ok-box">✅ Zapisano. ' + esc('Mochi rozumie teraz przez: „' + ENGINE_NAMES[r.voice.engine] + '”.') +
      (r.voice.engine === 'live' ? ' Rozmowa na żywo działa w widoku telefonu (nasłuch „Hej Mochi” albo 🎤).' : '') + '</div>');
  };
}
