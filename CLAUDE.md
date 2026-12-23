# DomHub - zasady pracy w tym repo

- Repo jest PUBLICZNE. Nigdy nie commituj sekretow: devices.json (klucze Tuya), config.toml, hasel Wi-Fi,
  klucza Gemini, sheet_secret. Sekrety zyja tylko na Chromebooku w /etc/domhub. Pilnuje tego .gitignore i CI.
- Kopia kluczy Tuya: pliki devices-*.json i sejf.json w folderze KLUCZE, pisane przez Apps Script osobnego arkusza
  "DomHub - klucze" (wlasny tajny klucz).
  Nigdy w glownym arkuszu z kosztami (ten bywa udostepniany i czyta go Claude). Claude nie czyta folderu KLUCZE.
- Stan projektu, decyzje i architektura: plik 00-ustalenia-projektu.md w projekcie claude.ai
  "DomHub - Chromebook i zuzycie pradu". Kontrakt paczki do Apps Script: KOLEKTOR.md.
- Dziennik projektu w repo: docs/ROADMAP.md (stan, zrobione wedlug dni, co czeka na Piotra, co nieprzetestowane, co dalej).
  Po kazdej wiekszej zmianie dopisz ja tam w tym samym commicie i zaktualizuj sekcje "Stan na ...". Bez danych osobowych.
- Zasady: Chromebook mierzy (parametry fizyczne), arkusz Google interpretuje (zlotowki). Bez dodatkowego serwera.
- Przed commitem: python -I tests/test_energy.py && python -I tests/test_hub.py && python -I tests/test_devices_sp6.py && python -I tests/test_panel.py && python -I tests/test_assistant.py && python -I tests/test_remote.py && python -I tests/test_tuya_cloud.py && python -I tests/test_tuya_app.py && python -I tests/test_voice.py && python -I tests/test_discovery.py && python -I tests/test_kiosk.py && python -I tests/test_extras.py && python -I tests/test_estimates.py && python -I tests/test_presence.py && python -I tests/test_commands.py && python -I tests/test_stt.py && python -I tests/test_engines.py && python -I tests/test_status.py && python -I tests/test_panel_ui.py && python -I tests/test_lan.py && python -I tests/test_bluetooth.py && python -I tests/test_automations.py && python -I tests/test_care.py && python -I tests/test_home_ui.py && sudo python3 -I tests/test_update_runner.py ; bash -n na skryptach.
  Te same testy uruchamia GitHub Actions (.github/workflows/testy.yml) przy kazdym pushu.
  Aktualizacja z panelu uruchamia je NA CHROMEBOOKU (update-runner.sh), wiec test nie moze czytac prawdziwych sciezek
  (/var/lib/domhub, /etc/domhub, modele Vosk/Piper): kazda sciezka z DEFAULTS uzyta w tescie musi byc podmieniona
  w configu testu (tests/panel_demo.py). Sprawdzenie: test przechodzi takze, gdy domyslne katalogi istnieja.
- Komunikaty i komentarze po polsku bez ogonkow w kodzie (konsola Chromebooka), interfejs panelu z ogonkami.
- Mow wprost, co jest przetestowane, a co nie (prawdziwy sprzet: Chromebook Lenovo Yoga 11e, gniazdka Gosund SP6 Tuya 3.5).
- Panel: uklad w /var/lib/domhub/panel.json (domyslny app/web/default_panel.json), modul = wpis w MODULES w app/web/panel.js.
  Podglad na udawanym sprzecie: python -I tests/panel_demo.py -> http://127.0.0.1:18600
- Aktualizacje: panel -> /var/lib/domhub/update.request -> domhub-update.path (root) -> update-runner.sh
  (testy na Chromebooku, instalacja, kontrola uslugi, powrot do poprzedniej wersji). Auto tylko z zielonym CI.
- Asystent: intents.py (lokalnie, za darmo) -> assistant.py (kWh z bazy, zl tylko z arkusza: akcja "koszt" w odbior.gs)
  -> opcjonalnie Claude API albo Gemini (darmowy limit) z tymi samymi narzedziami (assistant.TOOLS).
  Gemini: tresc modelu (thoughtSignature) wraca bez zmian, functionResponse z id wywolania. Klucze tylko w config.toml
  (hubctl assistant-key / hubctl gemini-key).
- intents.question: pytanie o stan ("czy X jest wlaczony") -> kind "state"/"status", zdania o przelaczaniu, ktore nie sa poleceniem -> model.
  Obecnosc ("czy ktos jest w domu") -> kind "presence" -> HomeMixin.presence_text (tez w llm_context).
- Glos: slowa budzace w wake.py (Mochi -> polskie warianty ze slownika Vosk, fraza z brakujacym slowem nie wchodzi do
  gramatyki); mikrofon/glosnik w audio.py ("auto" = USB, gdy podlaczony; glosnik przez wpctl set-default).
- Nowe urzadzenia Tuya: tuya_cloud.py - sejf (scrypt + AES-GCM) z Access ID/Secret, haslo wpisywane przy kazdym
  szukaniu (klawiatura ekranowa w panelu), kopia sejf.json i devices-*.json w folderze KLUCZE. Plik .txt z Dysku tylko do
  zalozenia sejfu (akcja "sekrety" w klucze.gs). Claude nie czyta tego pliku ani folderu KLUCZE.
  Opcja "Dodawaj automatycznie" (wybor Piotra, domyslnie zaznaczona przy zakladaniu sejfu): dane chmury dodatkowo w
  tuya_cloud_auto.json obok sejfu (600). Wtedy Hub.auto_add: nieznane ID w rozgloszeniach albo zly klucz (914) -> sync bez
  hasla (najwyzej co 2 min, to samo ID co 6 h, blad chmury raz na dobe) -> kafelek + powiadomienie "Dodano: ...".
- Wyglad: motywy w panel.css (body[data-theme]), czcionki OFL w app/web/fonts; motyw zapisany w panel.json -> theme.
- Dostep zdalny: osobny port [remote] (8443, HTTPS, logowanie); kiosk 127.0.0.1:8080 bez hasla. O logowaniu decyduje
  port, nie IP. Haslo tylko jako skrot scrypt. Opis: docs/ZDALNY-DOSTEP.md. Krotka instalacja: docs/i (GitHub Pages).
- Urzadzenia Tuya po ID, nie po IP: discovery.py slucha rozgloszen (UDP 6666/6667/7000, SO_REUSEPORT jak tinytuya scanner),
  co 60 s (co 10 s, gdy ktos nie odpowiada) wysyla zapytanie "from: app" dla 3.5. Nowy adres -> Hub._adopt (od razu odczyt)
  -> devices.json (tylko ip/version, klucze bez zmian). Adres w devices.json to tylko podpowiedz na start.
- Kiosk: straznik bialego ekranu w kiosk-session.sh pyta /api/kiosk (polaczenie WebSocket panelu z 127.0.0.1); brak panelu
  -> restart Chromium, po 2 porazkach czyszczenie cache, po 4 restart X. Polityka Chromium: kiosk/chromium-policy.json
  (bez tlumaczenia). Aktualizacja ze zmienionym kiosk-session.sh sama restartuje X.
  Start: Chromium od razu z kiosk/splash.html (/opt/domhub/kiosk-splash.html#URL), ktory czeka na usluge i przechodzi
  do panelu; straznik 90 s. update-runner: testy i install.sh przez nice -n 19 + ionice -c 3.
- Wygaszacz liczy od ostatniego dotyku (S.lastInput), nie od aktualizacji stanu. Noc: usluga (Hub.screen_loop, screen_dim)
  gasi ekran i przelacza jasnosc dzien/noc bez dotyku.
- Ekran: dotyk -> panel; po idle_seconds wygaszacz (sleep, /api/screen dim); po saver_minutes goDark() (/api/screen sleep):
  podswietlenie 0; off_method "display_off" (eksperymentalnie) dodatkowo `xset dpms force off` (Hub.display_power).
  Domyslnie "backlight": na Yoga 11e po DPMS obraz nie wrocil po dotyku (2026-12-15). Stare "dpms" = backlight.
  Ratunek przez SSH: hubctl screen-on.
  Wlaczenie: `xset dpms force on` i `xset -dpms` (force off wlacza DPMS z domyslnymi 600 s). Kiosk startuje z `xset dpms 0 0 0`.
  S.dark = wylaczony do dotyku: zmiana nocy/dnia go nie budzi. Testy: xset i podswietlenie na atrapie w panel_demo
  (h.xset_calls), bo aktualizacja z panelu uruchamia testy na prawdziwym Chromebooku.
- Obecnosc (app/presence.py, [presence], ⚙ -> Obecnosc w domu): telefon w ARP (pakiet UDP na port 9 -> jadro pyta ARP ->
  `ip -j neigh` REACHABLE; bez roota), dotyk/glos (touch_minutes), urzadzenia ponad prog W, zapalone swiatlo, harmonogram.
  "Nikogo" tylko z dowodem (telefon niewidoczny away_minutes albo harmonogram) i bez sygnalu obecnosci. Hub.presence_loop co
  30 s -> presence_changed: away_off -> screen_sleep; powrot: arrive saver|panel|dark. Panel: presenceScreen() w onState.
  Atrapa tablicy ARP: panel_demo.FakeNeighbors (testy nie szturchaja prawdziwej sieci).
  Telefon niewidziany > 24 h mimo dotyku/glosu (Presence.stale) = wylaczone Wi-Fi albo zly adres, nie dowod nieobecnosci (state.presence.stale ->
  ostrzezenie w panelu). Urzadzenie ponad progiem liczy sie jeszcze DEVICE_HOLD (10 min) po spadku mocy.
- panel2.js (laduje sie po panel.js, uzywa jego funkcji): nowe moduly (zegary w stylach i wskazowkowy, zegary swiata,
  kalendarz ze swietami PL, odliczanie, powietrze, prognoza godzinowa, slonce, ciekawostka, koszt pradu), przycisk
  lights_toggle (Zgas/Zapal w jednym miejscu; migratePanel zmienia stary domyslny przycisk), wybor modulow w kategoriach,
  zrodla wiadomosci, zegar i Mochi na wygaszaczu (saverStep co N slajdow), widok prosty na telefon (zdalnie, waski ekran;
  ?view=simple|full, localStorage domhub.view).
- Koszty w zl: Hub.cost_loop co 30 min pyta arkusz akcja "koszt" (bez zmian w Apps Script) o dzis/miesiac/poprzedni;
  prognoza = miesiac / ulamek miesiaca. Stan: state.costs.
- Pobieranie z limitem w aiohttp: nie content.read(n) (oddaje tylko pierwszy kawalek), tylko iter_chunked az do limitu.
- Wiadomosci: news.CATALOG (sprawdzone kanaly), w config.toml [news] sources = [id] i custom = ["Nazwa|URL"];
  domyslnie Poznan + technologie (news.DEFAULT_SOURCES). news.merged_config przenosi stara liste feeds i raz dopisuje
  TECH_DEFAULT do zapisanych sources (tech_added = true; zapis z panelu tez je ustawia). Grupy na zmiane (interleave),
  filtr przykrych (hide_sad, SAD_WORDS + sad_words; poczatki wyrazow, kilka tylko jako caly wyraz). Na dysku nic nie zostaje (pamiec), cache Chromium ograniczony do 100 MB.
- Logowanie zdalne: sesja "Zapamietaj" 365 dni od OSTATNIEGO uzycia (Sessions.check przedluza, middleware odnawia
  ciasteczko), SameSite=Lax, /login sam przechodzi do panelu, gdy zalogowany.
- Domyslne swiatlo: prefs[id].default (jasnosc/barwa/kolor) stosowane, gdy zarowka zapala sie samym "on" ze stanu off
  (DeviceManager.defaults); default_power -> takze po powrocie pradu (check_back/device_back). Wlasne tryby: panel.json
  -> presets (id "u_...", clean_presets), menu "Tryby i domyslne swiatla" w panel2.js (openLightModes/openPresetEdit).
- Arkusz kosztow: uklad zakladek buduje sheets/panel.gs (Pulpit, Statystyki, Zestawienie, Cennik, Obliczenia; Godziny K-O,
  Urzadzenia F-Q) zadaniami Sheets API przez UrlFetchApp. Formuly po angielsku: na czas budowy region en_US (API czyta
  formuly wedlug regionu!), wykresy osobnym zapytaniem po formulach (inaczej gubia serie), SUMIFS w MAP, nie w ARRAYFORMULA.
  Odbudowa sama po zmianie PANEL_WERSJA albo liczby urzadzen (odbior.gs -> panelPoOdbiorze_). Stawki startowe z faktury
  ENEA G11 w P_CENNIK_START. Test: node tests/gas/test_gas.js (granice zakresow, formuly, kolejnosc zapytan).
- Logowanie kodem QR z aplikacji Tuya (bez projektu iot.tuya.com): app/tuya_app.py - jak integracja Tuya w Home Assistant
  (client id HA_..., schema haauthorize, apigw.iotbing.com; podpis i AES-GCM przeniesione z tuya-device-sharing-sdk).
  Sesja w tuya_app.json obok sejfu (600, nigdy na Dysk). TuyaCloud.sync bez hasla uzywa jej najpierw, przy bledzie
  zapasowo projekt z tuya_cloud_auto.json. Kod QR jako SVG z app/qrcodegen.py (Nayuki, MIT). Panel: openTuya w panel2.js
  (najpierw wybor drogi, QR wazny ok. 3 min, sam odswieza 3 razy). Test: tests/test_tuya_app.py (fake_tuya_app.py).
- Mochi na telefonie (widok prosty, panel2.js mv*; wzor: satelity Wyoming / Assist w HA, Google, Alexa): nasluch "Hej Mochi"
  = mikrofon -> app/web/wake-worklet.js (PCM 16 kHz) -> prog glosu mvChunk (cisza nie idzie, 0,5 s przed / 1,2 s po) ->
  WebSocket /ws/wake?level=&stt= -> Hub.phone_wake (speech.StreamWake + WakeGate: czulosc high/normal/low jak trigger level;
  model z nasluchu w domu albo zaladowany osobno) -> "wake" / "dup" (Hub.claim_wake: dom i telefon naraz -> odpowiada pierwszy,
  okno 1,5 s; VoiceListener.allow_wake) -> pytanie: Google albo processLocally (Web Speech, start(track) gdy sie da) albo
  DomHub (stt=hub: StreamWake.listen/feed_command, "partial"/"text", op "listen" dla dalszej rozmowy) -> /api/command ->
  odpowiedz (speechSynthesis albo /api/tts) -> dalsza rozmowa 8 s (follow: question/always/never, "dziekuje" konczy) albo
  "resume". Sygnaly mvTone, historia w sessionStorage, minutnik z state.flash dzwoni tez na telefonie, skrot PWA ?ask=1.
  wake.strip_wake (i wakeStrip w JS) ucina "Hej Mochi"/"emoji". Ustawienia telefonu w localStorage domhub.mb, czulosc w domu:
  [voice] wake_sensitivity (domyslnie high = jak dawniej). Dziala tylko przy otwartej stronie (przegladarka).
- Szacowanie zuzycia (app/estimates.py, /var/lib/domhub/estimates.json): kolejne zrodlo kolektora (EstimateSource, source
  "szacunek"). Tuya bez pomiaru: szac:<id encji> (zarowka: moc znamionowa x jasnosc, kolor x0,6, off 0,5 W, offline 0 W;
  domyslnie wlaczone dla zarowek, moc z product_name np. "14W", inaczej 10 W; gniazdko bez licznika dopiero po wpisaniu W).
  Reczne: reczne:<slug> - "const" (W x godzin/24) albo "use" (kWh na uzycie rozlozone na czas trwania po Start).
  Nazwa w bazie i arkuszu z dopiskiem " (szacunek)". Wylaczenie/usuniecie = brak nowych probek, historia zostaje.
  API /api/estimates (+ /device, /manual, /manual/delete, /run), state.estimates; UI: openEstimates w panel2.js
  (⚙ -> Szacowanie zuzycia), modul "Bez czujnika", karta na telefonie. Test: tests/test_estimates.py.
- Szybkie komendy (⚙ -> Komendy, telefon: karta "Komendy"): stala lista QUICK_COMMANDS w hub.py (polecenia jako lista
  argumentow, bez powloki), /api/commands i /api/commands/run; zdalnie tylko po zalogowaniu. Jedna naraz, limit 120 s,
  bez ANSI. Restart uslugi: najpierw odpowiedz, potem systemctl --user restart (w tescie atrapa "true").
- Glos, pytanie po slowie budzacym (dom i telefon w trybie DomHub/Gemini): speech.Utterance zbiera tekst Vosk i nagranie.
  Poczatek: dzwiek sprzed wykrycia (PRE_SECONDS 2 s; PRE_FINAL_SECONDS 6 s, gdy slowo budzace potwierdzil wynik koncowy,
  czyli po calym zdaniu). Koniec: wynik Vosk + GRACE 0,7 s ciszy (pauza w zdaniu laczy czesci), termin przesuwa sie,
  dopoki ktos mowi (najwyzej 20 s). Tekst: wake.cut_through ucina wszystko do ostatniego jednoznacznego wolania
  (rozmowa/telewizor przed "Hej Mochi"). Dawniej sleep 0,25 s + oproznienie kolejki ucinaly poczatek pytania.
- Silniki glosu (app/voice_engines.py - opisy, zalety, wady, koszt do panelu; [voice] engine transcribe|audio|live|local;
  UI: ⚙ -> Asystent i mowa, na telefonie "Jak Mochi rozumie"). Hub.engine_now(source) schodzi nizej, gdy wybrany nie moze:
  live -> audio (glosnik w domu, blad Live: live_block_until 5 min) -> transcribe (Claude, blad: audio_block_until 1 min)
  -> local (brak klucza, stt.block_until). Czeka potwierdzenie -> zawsze tekst (transcribe/local). Stary stt = "vosk" = local.
  * transcribe (app/transcribe.py): gemini-transcribe-1 (generateContent, sam dzwiek inlineData + generationConfig.
    audioTranscriptionConfig {languageCodes ["pl-PL"], mode VERBATIM, customVocabulary = transcribe.vocabulary: slowa budzace,
    "Mochi", nazwy urzadzen i pokoi}); odpowiedz parts[].audioTranscription.text. 400 z "vocabulary" -> bez slownika (vocab_ok);
    400/404 modelu -> ogolny model [gemini] model z poleceniem PROMPT na godzine (alt_until). clean() usuwa "yyy/eee".
  * audio: LLM.ask_audio - nagranie + narzedzia w jednym generateContent (assistant.AUDIO_INSTR); pierwsza linia odpowiedzi
    "Usłyszałam: ..." -> split_heard; historia zapisuje tekst, nie nagranie. Telefon dostaje {"ev":"answer","q","a"}.
  * live (app/live.py): LiveSession - WebSocket BidiGenerateContent (?key=), setup: responseModalities AUDIO, speechConfig
    (voiceName [voice] live_voice, pl-PL), tools BLOCKING, automaticActivityDetection.disabled (koniec wypowiedzi wykrywa Vosk:
    activityStart/activityEnd), input/outputAudioTranscription (pl-PL + slownik; odrzucone -> druga proba bez). Jedna sesja na
    cala rozmowe (dalsza rozmowa = nowe activityStart), zamykana po live.IDLE_CLOSE s ciszy. Telefon: live_start, ramki binarne
    PCM 24 kHz (mvLivePlay, osobny AudioContext), live_out, live_done, live_end. Tylko /ws/wake?stt=gemini.
  * Bramka glosu app/vad.py (energia ramek 30 ms): gdy Vosk nic nie uslyszal i nie ma mowy, nagranie nie idzie do zadnego modelu
    (2026-12-17 Gemini "uslyszalo" "wlacz odkurzacz" z ciszy po odpowiedzi).
  * Przyciecie nagrania: speech.Utterance zbiera slowa z czasami (rec.SetWords) -> wake.call_end -> audio() zaczyna sie 0,12 s
    przed koncem ostatniego jednoznacznego wolania (rozmowa/telewizor sprzed "Hej Mochi" nie trafia do modelu).
  * Telefon: mikrofon w AudioContext 16 kHz (resampler przegladarki zamiast usredniania; zapasowo zwykly kontekst, MV.no16k).
- Potwierdzenie glosem (ochrona "Pytaj", domyslna dla gniazdek): Hub._needs_confirm (tylko wlacz/wylacz zmieniajace stan) ->
  _ask_confirm: Hub.pending (45 s) i pytanie "Czy na pewno ...?" (lokalnie odpowiedz, modelowi wynik narzedzia
  wymaga_potwierdzenia). Nastepna wypowiedz: Hub.YES -> _do_pending, Hub.NO -> anuluj, inne polecenie -> pending przepada.
  Live: drugie wywolanie narzedzia wykona sie tylko, gdy ostatnie slowa uzytkownika (inputTranscription, Hub.last_user) po
  pytaniu to "tak" (live_tool czeka do 1,5 s na transkrypcje). Zablokowane ("lock") nie przelacza sie wcale.
- Asystent [assistant] route: local_first (parser lokalny, reszta model) | llm_only (wszystko model: Hub.llm_first;
  LLM.last_failed -> polecenie lokalnie, gdy model nie odpowiada). UI: ⚙ -> Asystent i mowa -> "Kto odpowiada" (dotyczy silnika
  transcribe; audio/live zawsze model). Model Gemini asystenta: [gemini] model (lista voice_engines.ASSISTANT_MODELS).
- Okna ustawien: nav()/navRoot()/navBack() w panel.js - stos ekranow, przycisk ← w naglowku. Okno pokazane bez nav() jest
  "chwilowe" (potwierdzenie, log) - Wstecz wraca pod nie; ten sam tytul = odswiezenie ekranu. "Zastosuj" w formularzu
  ustawien wraca do listy. Menu ⚙ w grupach (Urzadzenia, Mochi, Ekran, System); "Odswiez urzadzenia" jest w "Nazwy, pokoje
  i ochrona". Domyslny uklad panelu zachowuje wlasne tryby i motyw.
- Profil urzadzenia (⚙ na module zarowki, przytrzymanie kafla, telefon "⚙ Ustawienia"): openDevice = czesc zywa #dev-live
  (odswiezana ze stanu) + deviceProfileHtml w panel2.js (domyslne po zapaleniu z listy trybow albo "obecne swiatlo", wlasne
  tryby tylko tej zarowki - presets[].dev, nazwa, pokoj, ochrona; jeden przycisk Zapisz). lightChips: "⭐ Domyslne" i tryby
  tej zarowki na poczatku chipow modulu; tryby innej zarowki nie trafiaja do jej modulu ani do "Szybkich trybow".
- Pasek stanu (app/status.py -> state.status, panel2.js renderStatusBar/openStatus; #sbar na dole, #mb-status na telefonie):
  pozycje net/dev/voice/listen/sheet/sys z level ok|warn|bad|off|busy, value (okno), short (pasek), detail, fix, go (ekran ustawien).
  Siec: app/health.py (trasa domyslna z /proc/net/route, Wi-Fi z /sys/class/net/X/wireless, sygnal /proc/net/wireless, SSID `iw`,
  internet: TCP do generativelanguage.googleapis.com:443, zapasowo 1.1.1.1:443 -> ok|dns|down; co 30 s, POST /api/health/check;
  ze stanu ok schodzi dopiero po drugiej nieudanej probie, Health.RETRY 3 s).
  Zapasowy silnik glosu z powodem: status.engine_reason. Wyjatek w status.build nie psuje state (status = None).
  Testy: atrapy /sys i /proc w panel_demo.fake_net (NET), tests/test_status.py.
- Obracanie ekranu (app/rotation.py, /var/lib/domhub/rotation.json, ⚙ -> Ekran -> Obracanie ekranu, hubctl rotate):
  czujnik iio z location=lid, raw_position 0..3 (kierunek grawitacji w plaszczyznie ekranu, plasko/przekatna = bez zmiany,
  opoznienie delay), obrot = (znak*raw + przesuniecie) mod 4 dopasowane do nauki calib {raw: obrot} (fit; remis = nowsza probka).
  Tryby auto_landscape (domyslny; na boku zostaje poziomo) | auto (pion -> widok prosty: mobileWanted na kiosku) | fixed | off.
  xrandr --rotate + xinput map-to-output (dotyk); co 15 s sprawdzenie (restart X). Testy: panel_demo.fake_rotation (ROT), bez X.
- Dzwiek w testach: panel_demo podmienia audio.list_inputs (atrapa, chyba ze test ma wlasna atrape sounddevice), audio._run
  (pw-dump/wpctl) i h.apply_volume - na Chromebooku prawdziwy PortAudio zawiesil test aktualizacji (2026-12-19).
  W usludze lista mikrofonow przez audio.list_inputs_async (watek demon, limit 4 s). update-runner: test pod
  `timeout -s ABRT 600` + `-X faulthandler` (stos w logu przy zawieszeniu), PYTHONUNBUFFERED.
- Automatyzacje i sceny (app/automations.py, /var/lib/domhub/automations.json, UI: panel3.js openAutos/openScenes/openEditor):
  regula = when (wyzwalacze, wystarczy jeden) + if (warunki, match all|any, kazdy moze miec "not") + do (akcje po kolei) + cooldown.
  Nowy rodzaj pola: clean_* + describe* w automations.py ORAZ wpis w SPEC w panel3.js (test_home_ui rysuje i czyta kazdy).
  Wyzwalacz to chwila zmiany: stan zastany po starcie nic nie uruchamia. Zapetlenie (12/min) wylacza regule. Dziennik mowi,
  dlaczego regula NIE ruszyla. Engine nie zna Hub: uzywa metod z home.HomeMixin (w tescie atrapa Home z przestawianym zegarem).
- app/home.py (HomeMixin + add_routes): powitanie (state.banner, dotyk po 3 s je chowa), polecenia dla ekranu (state.kiosk_cmd: wake|
  saver|off|page; panel wykonuje je raz, nie po wczytaniu strony), state.spoken (mowa na telefonie), listy zakupy/zadania,
  "za 10 minut..." (schedule/after_on -> Timers z akcja {"type":"set"}). Zle zapytanie API -> 400 (hub.safe_api), nigdy 500.
- Timers zapisuja sie w timers.json; spozniona akcja "wylacz" wykonuje sie po starcie (do 12 h), "wlacz" tylko do 10 min.
- Czujniki (app/sensors.py): jedna lista miar MEASURES dla Tuya/Shelly/BLE; kopia nazw w MEAS w panel3.js. Czujnik Tuya
  (SENSOR_CATEGORIES w hub.py) nie jest przelacznikiem.
- Tuya: jeden zgubiony pakiet != offline (2 nieudane odczyty; polecenie ponawiane raz). Zla wersja protokolu -> sama szuka
  3.5/3.4/3.3/3.1 (najwyzej co 10 min). Wartosc nieswieza (fresh = False) nie trafia do pomiarow.
- Urzadzenia LAN bez chmury (app/lan_devices.py: Shelly Gen1-4, WLED, Tasmota, WiZ; app/scanner.py: mDNS, SSDP, WiZ UDP, ARP, port 80):
  lan_devices.json (hasla Shelly tylko tam), klucz to MAC, nowy adres IP znajduje sie sam. [lan] auto_add = ["shelly"].
  Shelly jest tez w kolektorze pradu (energy.py) - merge_readings laczy oba zrodla, zeby nie liczyc dwa razy.
- Bluetooth (app/bluetooth.py): BlueZ przez dbus-fast (skan, BTHome v2, ATC/pvvx, parowanie glosnika); obecnosc telefonu bez parowania:
  bt_present = polaczenie L2CAP PSM 1 (odmowa = telefon jest, "error" = nie wiadomo, nigdy dowod nieobecnosci). Nasluch BLE w tle
  tylko, gdy dodano czujnik. Kilka kart: [bluetooth] adapter, a gdy sie nie wlacza - nastepna. Zegarek zostawiony w domu nic nie
  znaczy: liczy sie pojawienie po watch_hours. Test: prawdziwy dbus-daemon z udawanym BlueZ (bez dbus-fast czesc sie pomija).
- Obecnosc: okna harmonogramu maja nazwy ("1-5 08:00-16:00|Praca" -> wyzwalacz "powrot z: Praca"); stan w presence.json, wiec
  restart w czasie nieobecnosci nie daje falszywego powitania. Prawdziwych godzin i adresow nie wpisuj do repo (publiczne).
- Powitanie po powrocie: przerwa osobno dla kazdego telefonu/zegarka ([presence] greet_gap = ["mac|min"], domyslnie GREET_GAP: telefon 30, zegarek 180).
  Presence.arrive_gap (ten sam telefon w Wi-Fi i BT: dluzsza z przerw) -> last_away.gap_ok; za krotko -> state.presence.quiet: bez powitania
  i bez wlaczania ekranu. Wyzwalacz "arrive" z "gap": true slucha tej przerwy (inne maja wlasne min_away). Napis: akcja banner, minutes
  (BANNER_MINUTES 5, 0 = do dotkniecia), dotyk gdziekolwiek zamyka (greetDismiss), w nocy napis zapala przyciemniony wygaszacz na swoj czas.
  Okno "Obecnosc w domu" zmienia regule WELCOME_ID przez greet_info/greet_save. Glos w ciszy nocnej milczy jak dawniej.
- Opieka nad domem (app/care.py = petle, "Na teraz" i API; panel4.js = okna; test: tests/test_care.py na atrapach /sys, IMGW i Dysku):
  * battery.py: jadro przelacza ladowanie przez charge_behaviour (ponad limit force-discharge, w pasmie 5% inhibit-charge, nizej auto).
    Prawo zapisu daje root: domhub-battery.service (kiosk/battery-perms.sh). Zapis tylko przy armed = True (ustawia hub.main), zeby test na
    Chromebooku nie ruszal baterii; release() przy zamykaniu i ExecStopPost w domhub.service przywracaja ladowanie. Brak pradu = AC offline
    2 odczyty i gniazdka nie odpowiadaja (odpowiadaja = tylko odlaczona ladowarka); power.json.
  * imgw.py: danepubliczne.imgw.pl, kod powiatu w [alerts] teryt ("auto" = wedlug city). W panelu musi zostac podpis zrodla (IMGW-PIB).
  * attention.py: state.now.items {id, level, icon, title, text, go}; id stale, dopoki trwa sprawa ("Wiem" chowa ja do konca).
    Nowa sprawa = wpis w CareMixin.now_sources + ewentualnie okno w NOW_GO (panel4.js); tell = jedno powiadomienie na ekranie.
  * report.py: pelny tydzien pn-nd, porownanie tylko urzadzen mierzonych >= 80% czasu w obu tygodniach, zl tylko z arkusza; reports.json.
  * backup.py: FILES + SECTIONS bez sekretow (SECRET); codziennie do backups/ (14) i na Dysk (klucze.gs: ustawienia_zapisz/_wczytaj;
    stary skrypt -> drive = "old_script"). Nowy plik ustawien w /var/lib/domhub dopisz do FILES. Przywrocenie najpierw zapisuje obecny stan.
- panel3.js/panel3.css (laduja sie po panel2.js): nowe moduly, style wlacznikow (theme.sw, modul switches), motywy, tla (theme.bg), motyw
  nocny (theme.night), gotowe strony PAGE_TPL, migratePanel3 (panel.mig: jednorazowo strona "Centrum"). Akcje dotyku: ACT3.
  Celeron: bez ciaglych animacji i duzych rozmyc (Mochi w spoczynku stoi, mochiBlink co 20 s: ciagly ruch bral 40% rdzenia); pod wygaszaczem animacje stoja (coverSync: body.covered / body.screen-off). Pola tekstowe tylko w oknach (moduly przerysowuja sie co stan), z data-osk.
