/* Ustawienia glosu tego telefonu (localStorage). */

/* Mochi na telefonie: nasluch "Hej Mochi", rozmowa glosem, odpowiedz z glosnika telefonu
   Wzorowane na Home Assistant (satelity Wyoming / Assist na Androidzie), Google Assistant i Alexie:
   - nasluch: mikrofon -> wake-worklet.js (PCM 16 kHz) -> prog glosu (VAD, z zapasem 0,5 s) -> WebSocket /ws/wake ->
     DomHub (Vosk, te same slowa i czulosc jak "trigger level") -> {"ev":"wake"} albo {"ev":"dup"} (odpowiada glosnik w domu)
   - pytanie: Google (Web Speech), na telefonie (processLocally) albo DomHub (dalej ten sam strumien, ?stt=hub)
   - odpowiedz: glos telefonu albo glos Mochi z /api/tts; potem "dalsza rozmowa" (8 s jak w Google) albo powrot do nasluchu
   - sygnaly: start/koniec sluchania, blad, minutnik (jak dzwieki Voice PE). */
const MB_DEF = {tts: true, voice: 'auto', home: false, wake: false, follow: 'question', stt: 'gemini', level: 'normal', sounds: true, timers: true};

export function mbPrefs() {
  try { return Object.assign({}, MB_DEF, JSON.parse(localStorage.getItem('domhub.mb') || '{}')); } catch (e) { return Object.assign({}, MB_DEF); }
}

export function mbSet(k, v) {
  const p = mbPrefs(); p[k] = v;
  try { localStorage.setItem('domhub.mb', JSON.stringify(p)); } catch (e) { /* prywatne okno */ }
  return p;
}
