/* Rozmowa: pytanie, odpowiedz, dalsza rozmowa. */
import {api} from '../../core/api.js';
import {$} from '../../core/dom.js';
import {toast} from '../../core/toast.js';
import {MV_END, wakeStrip} from './phrases.js';
import {mbPrefs} from './prefs.js';
import {mvSay, mvStopSpeaking} from './speak.js';
import {MV, mvFlash, mvRenderChat, mvSaveChat, mvStatus, SRClass} from './state.js';
import {mvHold, mvMicError, mvMicOff, mvStreamDown, mvStreamUp, mvWakeResume, mvWsReady} from './stream.js';
import {mvTone} from './tones.js';

export function mvIdle(msg) {              // koniec rozmowy: nasluch albo zwolnienie mikrofonu
  clearTimeout(MV.hubT);
  MV.why = '';
  if (msg) mvFlash(msg); else mvStatus('idle');
  if (MV.wanted) mvWakeResume();
  else if (MV.keep || MV.ws || MV.stream) { MV.keep = false; mvStreamDown(); }   // pytanie bez nasluchu: mikrofon zwolniony
}

export function mvAfter(reply, voice) {    // po odpowiedzi: dalsza rozmowa bez "Hej Mochi" (Google: ok. 8 s) albo nasluch
  const f = mbPrefs().follow;
  if (voice && (f === 'always' || (f === 'question' && /\?["”»)\s]*$/.test(reply || '')))) return mvCapture('follow');
  mvIdle();
}

export async function mvAsk(raw, opts = {}) {
  if (!String(raw || '').trim()) return;
  const text = wakeStrip(raw, MV.words);
  if (!text) { $('mb-q').value = ''; return mvCapture('again'); }      // samo "Hej Mochi" -> slucham pytania
  if (opts.voice && MV.why === 'follow' && MV_END.test(text)) { $('mb-q').value = ''; mvTone('end'); return mvIdle('Koniec rozmowy.'); }
  mvStatus('thinking');
  const h = {q: text, a: null};
  MV.hist.push(h); MV.hist = MV.hist.slice(-6); mvRenderChat();
  $('mb-q').value = '';
  const r = await api('/api/command', {text, speak: mbPrefs().home});
  h.a = (r && r.reply) || (r && r.error) || 'Brak odpowiedzi';
  mvSaveChat(); mvRenderChat();
  mvSay(r && r.reply, () => mvAfter(r && r.reply, !!opts.voice));
}

export function mvCapture(why) {           // why: tap | wake | again | follow
  if (why !== 'again') MV.tries = 0;
  MV.why = why === 'again' ? (MV.why || 'tap') : why;
  mvStopSpeaking();
  if (['hub', 'gemini'].includes(mbPrefs().stt)) return mvHubListen(why);
  return mvListen(why);
}

export function mvStopListening() {        // drugie dotkniecie mikrofonu: koniec mowienia teraz
  MV.tries = 9;
  if (MV.rec) { try { MV.rec.stop(); } catch (e) { /* juz stoi */ } return; }
  if (MV.mode === 'cmd') {           // DomHub: to, co juz slychac, jest pytaniem
    mvHold();
    const q = MV.partial;
    MV.partial = '';
    if (q) { mvTone('done'); mvAsk(q, {voice: true}); } else mvIdle();
  }
}

/* pytanie przez rozpoznawanie mowy przegladarki (Google albo na telefonie) */
export function mvListen(why, noTrack) {   // noTrack: zwykly mikrofon zamiast naszego strumienia
  const SR = SRClass();
  if (!SR) { toast('Ta przeglądarka nie rozpoznaje mowy — wybierz „DomHub” w ustawieniach albo wpisz pytanie.', 'err'); return mvIdle(); }
  const rec = new SR();
  MV.rec = rec;
  rec.lang = 'pl-PL'; rec.interimResults = true; rec.continuous = false; rec.maxAlternatives = 1;
  if (mbPrefs().stt === 'local') { try { rec.processLocally = true; } catch (e) { /* starsza przegladarka */ } }
  let heard = '', err = '', usedTrack = false;
  const stopT = why === 'follow' ? setTimeout(() => { try { rec.stop(); } catch (e) { /* juz stoi */ } }, 8000) : null;
  rec.onstart = () => mvStatus('listening', why === 'follow' ? 'Słucham dalej… (powiedz „dziękuję”, żeby skończyć)' : '');
  rec.onresult = (e) => {          // caly tekst od nowa (wyniki koncowe i tymczasowe po kolei), bez dopisywania
    let all = '';
    for (let k = 0; k < e.results.length; k++) all += e.results[k][0].transcript + ' ';
    heard = all.trim();
    const q = wakeStrip(heard, MV.words);
    $('mb-q').value = q;
    mvStatus('listening', q ? '„' + q + '”' : 'Słucham…');
  };
  rec.onerror = (e) => { err = e.error || 'błąd'; };
  rec.onend = () => {
    clearTimeout(stopT);
    if (MV.rec !== rec) return;
    MV.rec = null;
    if (usedTrack && !heard && ['audio-capture', 'not-allowed', 'service-not-allowed', 'aborted'].includes(err)) {
      MV.trackOk = false;           // ta przegladarka nie slucha z naszego strumienia -> zwalniamy mikrofon jak dawniej
      try { localStorage.setItem('domhub.srtrack', '0'); } catch (e) { /* bez zapisu */ }
      return mvListen(why);
    }
    // przegladarka przyjela nasz strumien, ale nic z niego nie uslyszala: ta sama proba raz na zwyklym mikrofonie
    if (usedTrack && !heard && err === 'no-speech' && why !== 'follow') return mvListen(why, true);
    const q = wakeStrip(heard, MV.words);       // Android potrafi skonczyc bez wyniku koncowego
    if (q) { MV.tries = 0; mvTone('done'); return mvAsk(q, {voice: true}); }
    // samo "Hej Mochi" (albo krotka cisza zaraz po nim) -> slucham dalej, najwyzej 2 razy
    if (why !== 'follow' && MV.tries < 2 && (heard || ((why === 'wake' || why === 'again') && err === 'no-speech'))) { MV.tries++; return mvListen('again', noTrack); }
    MV.tries = 0;
    const msg = {'not-allowed': 'Przeglądarka nie ma zgody na mikrofon (ikona kłódki obok adresu → Uprawnienia).',
      'service-not-allowed': 'Rozpoznawanie mowy jest wyłączone w przeglądarce.', 'network': 'Rozpoznawanie mowy Google potrzebuje internetu — możesz wybrać „DomHub” w ustawieniach.',
      'language-not-supported': 'Telefon nie ma polskiego pakietu mowy — wybierz Google albo DomHub.', 'audio-capture': 'Mikrofon jest zajęty przez inną aplikację.'}[err];
    if (msg) { toast(msg, 'err', true); mvTone('error'); return mvIdle(); }
    if (why === 'follow') { mvTone('end'); return mvIdle(); }          // cisza po odpowiedzi = koniec rozmowy
    if (err !== 'aborted' && (why !== 'tap' || err === 'no-speech')) { mvTone('error'); return mvIdle('Nie usłyszałem pytania.'); }
    mvIdle();
  };
  // Chrome na Androidzie nie obsluguje start(sciezka): po cichu slucha zwyklego mikrofonu, a ten trzyma nasluch "Hej Mochi"
  // -> cisza i "Nie uslyszalem pytania". Tam zawsze najpierw zwalniamy mikrofon (jak w pierwszej wersji).
  const android = /Android/i.test(navigator.userAgent || '');
  const tr = !noTrack && !android && MV.trackOk && MV.stream ? MV.stream.getAudioTracks()[0] : null;
  try {
    if (tr && tr.readyState === 'live') { mvHold(); usedTrack = true; rec.start(tr); }   // ten sam mikrofon, bez przerwy
    else { mvMicOff(); rec.start(); }
  } catch (e) {
    try { usedTrack = false; mvMicOff(); rec.start(); } catch (e2) { MV.rec = null; mvIdle(); }
  }
}

/* pytanie rozpoznawane na DomHubie: dalej ten sam strumien dzwieku, bez Google */
export async function mvHubListen(why) {
  if (why !== 'wake') {
    MV.keep = MV.keep || !MV.wanted;
    mvStatus('listening', MV.ready ? '' : 'Łączę z DomHubem…');
    try {
      if (await mvStreamUp() === 'tap') { toast('Dotknij ekranu jeszcze raz, żeby włączyć mikrofon.'); return mvIdle(); }
      await mvWsReady();
    } catch (e) { mvMicError(e); return mvIdle(); }
    MV.ws.send(JSON.stringify({op: 'listen', seconds: why === 'follow' ? 8 : undefined}));
    if (why !== 'again') mvTone('wake');
  }
  MV.mode = 'cmd'; MV.partial = '';
  mvStatus('listening', why === 'follow' ? 'Słucham dalej… (powiedz „dziękuję”, żeby skończyć)' : '');
  clearTimeout(MV.hubT);
  MV.hubT = setTimeout(() => { if (MV.state === 'listening' && MV.mode === 'cmd') { mvHold(); mvTone('error'); mvIdle('DomHub nie odpowiedział.'); } }, 25000);
}

export function mvHubText(text) {
  clearTimeout(MV.hubT);
  if (MV.state !== 'listening') return;
  MV.mode = 'hold'; MV.partial = '';
  const q = wakeStrip(text, MV.words);
  if (q) { mvTone('done'); return mvAsk(q, {voice: true}); }
  if (MV.why === 'follow') { mvTone('end'); return mvIdle(); }
  mvTone('error');
  mvIdle('Nie usłyszałem pytania.');
}

/* silnik "Jedno zapytanie": DomHub odsyla od razu i to, co uslyszal, i odpowiedz */
export function mvHubAnswer(m) {
  clearTimeout(MV.hubT);
  MV.mode = 'hold'; MV.partial = '';
  const q = wakeStrip(m.q || '', MV.words);
  if (!q && !m.a) {
    if (MV.why === 'follow') { mvTone('end'); return mvIdle(); }
    mvTone('error');
    return mvIdle('Nie usłyszałem pytania.');
  }
  mvTone('done');
  const h = {q: q || '🎙 (nagranie)', a: m.a || ''};
  MV.hist.push(h); MV.hist = MV.hist.slice(-6); mvSaveChat(); mvRenderChat();
  $('mb-q').value = '';
  if (MV.why === 'follow' && MV_END.test(q)) { mvTone('end'); return mvIdle('Koniec rozmowy.'); }
  mvStatus('speaking');
  mvSay(m.a, () => mvAfter(m.a, true));
}
