# DomHub: stan projektu, dziennik zmian i plan rozwoju

Ten plik jest dziennikiem projektu: co działa, co jest zrobione, co czeka na Piotra i co dalej. Aktualizowany przy każdej większej zmianie (zasada w `CLAUDE.md`). Szczegóły techniczne („jak to jest zbudowane”) są w `CLAUDE.md`, a pełna historia zmian w historii commitów na GitHubie.

## Stan na 2026-12-24

**Etap:** porządek w kodzie. Działanie i wygląd bez zmian, zmienił się podział na pliki.

**Zrobione 2026-12-24:**

- **Usługa:** `hub.py` (187 kB, jedna klasa z większością zachowań) rozdzielony na pakiet `app/domhub`: po jednym katalogu na temat, `Hub` tylko składa części. Adresy API w osobnych plikach. Kolektor prądu, reguły automatyzacji i „Na teraz” podzielone na dane, zapis i silnik.
- **Panel:** cztery pliki `panel*.js`, z których późniejsze podmieniały funkcje wcześniejszych, zastąpione modułami ES według tematów (`app/web/js`). Dwa arkusze stylów zastąpione 17 plikami tematycznymi (`app/web/css`). Usunięty martwy kod i powtórzenia (zapis plików, formatowanie godzin).
- **Wczytywanie:** pliki panelu mają wersję w adresie, więc przeglądarka trzyma je na stałe, a po aktualizacji pobiera nowe.

**Testy:** wszystkie zestawy z `CLAUDE.md`, które działają na Windows, oraz oba testy w Chrome. Stan z API na udawanym sprzęcie jak przed zmianą. Stary i nowy CSS porównane element po elemencie na 312 ekranach i po 240 kliknięciach: bez różnic (jedna znaleziona i poprawiona). Testy tylko dla Linuksa (kiosk, aktualizacja) sprawdza GitHub.

**Cena podziału:** pierwsze wczytanie panelu na komputerze spowolnionym 4 razy trwa 1,5 s zamiast 1,25 s, kolejne 0,6 s zamiast 0,5 s.

**Nieprzetestowane na prawdziwym sprzęcie:** nowa wersja na Chromebooku i na telefonie (instaluje się sama o 3:30 po zielonych testach na GitHubie). Punkty z 2026-12-23 niżej są aktualne.

## Poprzedni stan (2026-12-23)

**Etap:** „opieka nad domem”: ochrona baterii Chromebooka i wykrywanie braku prądu, kopia ustawień, moduł „Na teraz”, ostrzeżenia pogodowe IMGW, raport tygodniowy.

**Zrobione 2026-12-23:**

- **Ochrona baterii** (⚙ → Bateria i brak prądu): DomHub trzyma ją przy ok. 80% zamiast stale na 100% (bateria ma już 63% fabrycznej pojemności). Zapisuje też, kiedy nie było prądu i jak długo; gdy gniazdka nadal odpowiadają, uznaje to za odłączoną ładowarkę.
- **Kopia ustawień** (⚙ → Kopia ustawień): układ, automatyzacje, sceny, nazwy, listy i ustawienia, bez haseł i kluczy. Raz na dobę na Chromebooku, po wklejeniu nowego skryptu także na Dysku; pobieranie i przywracanie z panelu.
- **„Na teraz”**: lista liczona w usłudze (panel, telefon, pasek na dole, wygaszacz, głos „co wymaga uwagi”). Na stronie „Centrum” zajmuje miejsce drugiej pogody.
- **Ostrzeżenia IMGW** dla powiatu z ustawień; pytanie „czy są ostrzeżenia pogodowe”.
- **Raport tygodniowy** w poniedziałek od 6:00: kWh z pomiaru, złotówki z arkusza, porównanie tylko urządzeń mierzonych w obu tygodniach.

**Testy:** nowy `tests/test_care.py`, rozszerzone `test_home_ui` i `test_gas.js`. Wszystko na udawanym sprzęcie; prawdziwa była tylko odpowiedź IMGW.

- **Powitanie bez powtórek** (⚙ → Obecność w domu): przy każdym telefonie i zegarku przerwa, po której Mochi znowu wita (telefon 30 min, zegarek 3 h). Krótsze wyjście: bez powitania i bez włączania ekranu. „Witaj w domu” widać 5 minut (do zmiany) albo do dotknięcia, o każdej porze; w nocy przyciemnione, w ciszy nocnej bez głosu. Stare powitanie (po godzinie, tylko 7:00–22:30) samo przechodzi na nowe zasady. Zainstalowane na Chromebooku (`fd36fd5`): testy przeszły, stare powitanie przeszło na nowe zasady; prawdziwe wyjście i powrót jeszcze niesprawdzone.

**Czeka na Piotra:** punkty z 2026-12-22 niżej. (Aktualizacja i nowy `sheets/klucze.gs` w arkuszu „DomHub - klucze” zrobione 2026-12-23: wdrożenie w wersji 2, kopia ustawień zapisana na Dysku.)

**Sprawdzone na Chromebooku po aktualizacji do `81010bb` (2026-12-23):** jądro przyjmuje przełączenie na pracę z baterii, a ładowarka przy tym nie „znika”; raport za 14–20 grudnia powstał z prawdziwych pomiarów i z kwotami z arkusza; kopia zapisała się na Chromebooku bez haseł, a stary skrypt na Dysku został rozpoznany; IMGW odpowiada; 22 okna ustawień i 4 strony otwierają się bez błędów. Obecność przez Bluetooth: telefon z wyłączonym Wi-Fi odpowiada wbudowanej karcie bez parowania (pierwsza próba 1,2 s) i zmienia stan na „ktoś jest”. Zegarek z Wear OS, sparowany z telefonem, nie odpowiedział na 4 próby (telefon w tej samej minucie tak), więc nie został dodany.

**Naprawione przy okazji:** usługa przy zamykaniu czekała na otwarte panele dłużej niż 20 s, więc system ją zabijał, zanim zapisała dane (prawie każdy restart od 15 grudnia). Teraz najpierw zamyka połączenia (`Hub.on_shutdown`). Na Chromebooku (`a121d27`): restart z otwartym panelem 0,6 s, bez zabijania.

**Nieprzetestowane na prawdziwym sprzęcie:** doładowanie baterii od 75% (samo zatrzymanie przy 80% działa: po nocy 80%, `inhibit-charge`, prąd 0); prawdziwy brak prądu; przywrócenie kopii ustawień (z Chromebooka i z Dysku); prawdziwe ostrzeżenie dla Poznania.

## Poprzedni stan (2026-12-22)

**Etap:** duży przegląd całości i „dom działa sam”: automatyzacje z edytorem w panelu, sceny, powitanie po powrocie, urządzenia Shelly/WLED/Tasmota/WiZ, czujniki i Bluetooth, 12 nowych modułów, 7 stylów włączników, 9 motywów, gotowe strony. Naprawione błędy: lista niżej, w „Zrobione według dni”.

**Testy:** wszystkie testy z `CLAUDE.md` przechodzą lokalnie (nowe: `test_lan`, `test_bluetooth`, `test_automations`, `test_home_ui`) — na udawanym sprzęcie.

**Czeka na Piotra:** (1) zrobione 2026-12-23: próba Bluetooth telefonu i zegarka; (2) ⚙ → Obecność w domu: Wi-Fi w telefonie musi być włączone (od 2026-12-19 do 22 było wyłączone; po włączeniu telefon widoczny od razu) i/lub dodać adres Bluetooth telefonu, który działa także bez Wi-Fi; (3) ⚙ → Szukaj w domu, gdy pojawi się Shelly albo czujnik Bluetooth.

**Nieprzetestowane na prawdziwym sprzęcie (2026-12-22):**

- pytanie telefonu przez Bluetooth bez parowania (`bt_present`): czy konkretny telefon i zegarek odpowiadają, gdy ekran jest zgaszony;
- czujniki BTHome/ATC i głośnik Bluetooth na karcie w Yoga 11e; adapter USB ASUS BT540 (RTL8761CU) zależy od wersji jądra — `hubctl diag`, sekcja „Bluetooth”;
- prawdziwe Shelly, WLED, Tasmota, WiZ (formaty z dokumentacji producentów; w sieci nie ma żadnego);
- wyszukiwanie wersji protokołu i czujniki Tuya na prawdziwych urządzeniach;
- płynność nowych motywów na Celeronie (oceniona okiem).

**Sprawdzone na Chromebooku po aktualizacji do `3bc5d08` (2026-12-22):** `dbus-fast` zainstalowany, skan Bluetooth z panelu znalazł 11 urządzeń (w tym termometr Xiaomi LYWSD03MMC bez odczytów); strona „Centrum” ok. 11% rdzenia i 0,8 GB zajętej pamięci w całym systemie; próba „Witaj w domu”: napis i wpis w dzienniku są, mowa bez błędu (nie potwierdzone słuchem). Pytania o godzinę, pogodę, zużycie i koszty, minutnik, lista zakupów, wiadomości i odmowa zdalnego dostępu bez hasła (401) działają. Głos drogą telefonu (nagranie z Pipera zamiast człowieka): „Hej Mochi” wykryte, pytanie dobrze zapisane przez `gemini-transcribe-1` w 1,3 s, zwykła rozmowa nie budzi.

## Poprzedni stan (2026-12-18)

**Etap:** 2026-12-18 (druga tura): pasek stanu na dole panelu i automatyczne obracanie ekranu z nauką pozycji czujnika. DomHub działa na co dzień na Chromebooku (panel kiosk, światła i gniazdka Tuya, pomiar prądu, Mochi głosem przez telefon, dostęp z telefonu). 2026-12-18: głos przebudowany pod jakość rozpoznawania (cztery silniki do wyboru, model Google tylko do mowy, bramka ciszy, potwierdzanie głosem), porządek w ustawieniach (grupy, Wstecz, profil urządzenia). Mikrofon Chromebooka nie działa — cały głos idzie przez telefon.

**Testy:** wszystkie testy z `CLAUDE.md` przechodzą lokalnie (2026-12-18, nowy `tests/test_engines.py`). Testy działają na udawanym sprzęcie: atrapy gniazdek Tuya, chmury Tuya, Vosk, Gemini (generateContent i Live WebSocket), Google w przeglądarce i Apps Script. Nie mogą zależeć od tego, co jest zainstalowane na Chromebooku (modele mowy, `/etc/domhub`), bo aktualizacja z panelu uruchamia je właśnie tam.

### Czeka na Piotra (ręcznie)

0. **Obracanie ekranu (po aktualizacji):** ⚙ → Ekran → Obracanie ekranu. Postaw DomHuba normalnie i dotknij obrazu „Prosto”, potem do góry nogami i dotknij „Do góry nogami” (nauka). Gdy okno pisze „Nie znaleziono czujnika położenia” — wklej `hubctl diag`. Ratunek przez SSH: `hubctl rotate normal`.

1. **Aktualizacja DomHuba** (Ustawienia → Aktualizacje), potem odświeżenie panelu na telefonie.
2. **Głos:** ⚙ → Asystent i mowa — przeczytaj opisy silników i wybierz (domyślnie „Przepisanie + asystent”). Na telefonie „Jak Mochi rozumie” ustawia to samo. Gniazdka z ochroną „Pytaj” (domyślnie wszystkie) Mochi przełącza głosem dopiero po „tak” — urządzenia bez ryzyka (np. komputer) możesz ustawić na „Bez ochrony”.
3. **Mikrofon Chromebooka** nie działa: w ⚙ → Słowa budzące i mikrofon odznacz „Mikrofon DomHuba słucha” (oszczędza procesor; telefon dalej działa) albo podłącz mikrofon USB.
4. **Arkusz kosztów, nowy panel:** w arkuszu Rozszerzenia → Apps Script:
   1. wklej nowy `sheets/odbior.gs`;
   2. dodaj plik `panel` z `sheets/panel.gs`;
   3. po lewej **Usługi (+) → Google Sheets API → Dodaj** (bez tego błąd 403 SERVICE_DISABLED);
   4. uruchom `zbudujPanel` i zgódź się na uprawnienia;
   5. dopiero potem Wdróż → Nowa wersja.

   Opis: `sheets/README.md`.
5. **Cennik w arkuszu:** opcjonalnie wpisz w żółte pola zużycie i kwotę z faktury, żeby sprawdzić stawki. Zapytaj ENEA, czy przedział opłaty mocowej pasuje do rocznego zużycia.
6. **Sprawdzić na prawdziwym sprzęcie:**
   - logowanie kodem QR z aplikacji Tuya;
   - silniki głosu na prawdziwym kluczu Gemini (lista niżej).
7. **Mochi:** pliki prawdziwej maskotki (stany: spokój, radość, sen, słuchanie, mówienie).

### Zrobione, ale nieprzetestowane na prawdziwym sprzęcie

- **Obracanie ekranu (2026-12-18):** czujnik działa (sprawdzone 2026-12-22); zostaje znak osi po nauce, dotyk po obrocie i widok prosty w pionie.
- **Pasek stanu (2026-12-18):** nazwa sieci z `iw`, siła sygnału z `/proc/net/wireless`, sprawdzanie internetu połączeniem z serwerem Gemini co 30 s (na atrapach w testach).

- **Silniki głosu (2026-12-18) na prawdziwym kluczu Gemini.** Formaty zapytań wzięte z dokumentacji Gemini API (grudzień 2026), sprawdzone tylko na atrapach serwera:
  - `gemini-transcribe-1`: nagranie w `inlineData` działa (sprawdzone 2026-12-22); zostaje `customVocabulary` i jakość dla polskiego;
  - „Jedno zapytanie”: czy model zawsze zaczyna od „Usłyszałam: …”;
  - Gemini Live: adres z `?key=`, `setupComplete`, ręczne `activityStart/End`, głos `Kore` po polsku, odtwarzanie PCM 24 kHz na telefonie, echo z głośnika telefonu, limit 20 rozmów dziennie;
  - bramka ciszy (próg -38/-52 dBFS) na prawdziwym mikrofonie telefonu; przycięcie nagrania za „Hej Mochi” (czasy słów z Vosk);
  - mikrofon telefonu w kontekście 16 kHz (Chrome na Androidzie), potwierdzenie „tak/nie” w prawdziwej rozmowie.
- Gemini do przepisywania mowy ogólnym modelem `gemini-3.1-flash-lite` (zapas), czas odpowiedzi.
- Nowe kończenie pytania (zapas 0,7 s, przedłużanie) na prawdziwym mikrofonie i telefonie.

- Wyłączanie wyświetlacza przez `xset dpms force off` na Yoga 11e: **obraz nie wrócił po dotyku** (2026-12-15), domyślnie wyłączone; pobór prądu w obu trybach.

- `sheets/panel.gs` na koncie Piotra. Formuły i wykresy sprawdzone na żywym arkuszu podglądowym z danymi przykładowymi, ale nie przez Apps Script na jego koncie.
- Logowanie kodem QR Tuya. Sprawdzone na udawanej chmurze; podpis nieporównany uruchomieniowo z oficjalnym SDK.
- Ekran startowy kiosku i nowy czas strażnika na prawdziwym Chromebooku (sprawdzone w Chrome z `--disable-gpu` i na atrapach w `test_kiosk`).
- Szacowanie zużycia na prawdziwym Chromebooku i w prawdziwym arkuszu (sprawdzone w testach na atrapach i w Chrome).
- Kod QR z telefonu na ekranie DomHuba z prawdziwą aplikacją Smart Life (sprawdzone na udawanej chmurze).
- Mochi na telefonie z prawdziwym rozpoznawaniem Google, rozpoznawaniem na telefonie (polski pakiet?) i prawdziwym Vosk na Chromebooku.
- Czułość słowa budzącego w domu (`[voice] wake_sensitivity`) i to, że w domu i na telefonie odpowiada tylko jedno urządzenie.

## Wnioski z przeglądu

| Wzorzec | Gdzie | Co bierzemy do DomHub |
|---|---|---|
| Siatka modułów z rozmiarem w kolumnach i wierszach, przeciąganie w trybie edycji | Home Assistant Sections, Homey Dashboards | edytor panelu: siatka 12×8, moduły z pozycją i rozmiarem, dodawanie z listy, ustawienia modułu |
| Kafel urządzenia z dołożonymi szybkimi kontrolkami (jasność, tryby) | Home Assistant tile card + features | moduł „Światło”: włącz/wyłącz, jasność, barwa, kolor, szybkie tryby w jednym kaflu |
| Widoczność warunkowa modułów | Home Assistant | później: moduł widoczny np. tylko w nocy albo gdy urządzenie pracuje |
| Panel czytelny z odległości ręki, ekran wybudzany i przyciemniany | poradniki paneli ściennych | duże cele dotyku (min. ok. 1 cm), ciemny motyw, wygaszanie i jasność dzień/noc (już jest) |
| „Centrum powiadomień”: dom mówi, co ważne, zamiast kazać szukać | dyskusje społeczności HA | moduł „Na teraz”: alarmy typu „piekarnik włączony od 2 h”, „lodówka nie odpowiada” |
| Stałe zużycie (always-on, standby) liczone z nocnych minimów | Sense, HomeWizard (0:00–6:00), Homey | moduł „Stałe zużycie”: suma minimalnej mocy urządzeń z ostatniej doby |
| Zużycie od początku miesiąca i prognoza | Sense | arkusz (koszty) + panel (kWh dziś, w tym miesiącu); Chromebook nie liczy złotówek |
| Oś czasu włączeń urządzeń | Sense | wykres mocy z próbek 20 s (moduł „Wykres”) |

## Zrobione w tej wersji

- Edytor panelu (siatka 12×8, strony, przeciąganie, zmiana rozmiaru, ustawienia modułów, zapis na Chromebooku).
- Moduły: zegar, pogoda, światło (z barwą, kolorem i trybami), przełącznik, kolory, przycisk, wartość, kilka wartości, energia, wykres, minutnik, stoper, Mochi, głos, notatka, stan.
- Sterowanie barwą bieli i kolorem żarówki Tuya v2 (DPS 21/23/24).
- Minutniki po stronie usługi (działają po przeładowaniu panelu), z opcjonalną akcją na końcu, np. „wyłącz piekarnik za 30 min”.
- Podsumowanie energii: kWh dziś i w tym miesiącu, moc teraz, stałe zużycie.
- Ustawienia ekranu z panelu (jasność dzień/noc, godziny nocy, czas wygaszania).

## Zrobione 2026-12-11 (druga tura)

- Motywy (w tym Pixel art z pikselową Mochi), czcionki, rozmiar panelu i modułów, kolory, zaokrąglenia.
- Wygaszacz: zegar i wiadomości z Poznania ze zdjęciami, czytnik artykułów na cały ekran.
- Wyłączanie klawiatury i touchpada z panelu (ręcznie albo po kącie zawiasu, jeśli czujnik jest).
- Dźwięk: głośność, domyślnie cicho, ciche godziny, odpowiedzi asystenta na głos.
- Asystent: pokoje, kolory, tryby, minutniki, pytania o kWh i koszty (koszty z arkusza), „Chwileczkę, sprawdzam”, Claude z narzędziami.
- Moduł „Wiadomości”, nazwy i pokoje urządzeń w panelu.

## Zrobione 2026-12-12

- Dodawanie urządzeń Tuya z panelu bez konsoli: sejf (scrypt + AES-GCM) z danymi chmury, hasło przy każdym szukaniu (klawiatura ekranowa), skan sieci, scalanie `devices.json`, kopia w arkuszu kluczy, ostrzeżenie o złym kluczu (Err 914).
- Gemini z tymi samymi narzędziami co Claude (function calling, thoughtSignature, id odpowiedzi), kontekst z listą urządzeń, komunikat o wyczerpanym darmowym limicie.
- Słowo budzące „Hej Mochi” (polskie warianty ze słownika Vosk, kontrola, które frazy model słyszy), wybór słów w panelu.
- Mikrofon i głośnik USB: „Automatycznie” wybiera USB, test mikrofonu z oceną poziomu, test głośnika.

## Zrobione 2026-12-12 (druga tura)

- Kiosk: flagi Chromium w `kiosk.env` (np. `--disable-gpu` na biały ekran), jedno `--disable-features`.
- Kopia kluczy Tuya jako pliki w folderze KLUCZE (zamiast wierszy w arkuszu).
- Krótki instalator `docs/i`: komunikat na starcie, limity czasu, zapas przez IPv4.

## Zrobione 2026-12-13

- **Urządzenia Tuya po ID, nie po IP:** nowy adres po restarcie routera nie gubi urządzenia (nasłuch rozgłoszeń, zapytania do urządzeń 3.5).
- **Strażnik białego ekranu kiosku:** restart Chromium, potem wyczyszczenie pamięci podręcznej Chromium, potem restart X. Bez okienka tłumaczenia.
- **Wygaszacz i noc:**
  - wygaszacz liczy czas od ostatniego dotyku;
  - noc gasi ekran bez dotyku;
  - poprawki przycisków +/− i klawiatury.
- **Automatyczne dodawanie urządzeń Tuya:** sparuj w aplikacji Tuya, a kafelek pojawi się sam.
- **Nowe moduły:** zegary w stylach, zegary świata, kalendarz ze świętami, odliczanie, powietrze, prognoza godzinowa, słońce, ciekawostka, koszt prądu.
- **Koszt prądu w zł z arkusza** (dziś, miesiąc, prognoza), przycisk Zgaś/Zapal, zegar i Mochi na wygaszaczu, wybór źródeł wiadomości.
- **Widok prosty na telefon:** Mochi, urządzenia, prąd i koszty. Logowanie „Zapamiętaj” na rok od ostatniego użycia.
- **Domyślne światło dla każdej żarówki** (też po powrocie prądu) i własne nazwane tryby świateł.
- **Arkusz kosztów jako panel:** Pulpit, Statystyki z wyborem urządzenia i okresu, Zestawienie, Cennik ze stawkami ENEA G11 z faktury (tylko stawki, bez danych osobowych). Nowe urządzenie pojawia się samo.
- **Logowanie kodem QR z aplikacji Tuya** (jak Home Assistant): bez konta Tuya Developer i bez przedłużania okresu próbnego. Projekt iot.tuya.com zostaje jako zapas.
- **Naprawa panelu arkusza:** usługa Google Sheets API i czytelny komunikat przy błędzie 403.
- **Mochi na telefonie, pierwsza wersja:**
  - nasłuch „Hej Mochi” bez dotykania;
  - odpowiedzi czytane przez głośnik telefonu;
  - „Hej Mochi”/„emoji” ucinane z pytania;
  - jasna opcja „Mów też w domu”.

## Zrobione 2026-12-14

- **Mochi na telefonie, rozbudowa po przeglądzie Home Assistant, Google Assistant i Alexy:**
  - dalsza rozmowa przez 8 s bez „Hej Mochi” (gdy Mochi pyta, zawsze albo nigdy); „dziękuję” albo cisza kończy;
  - rozpoznawanie pytania przez Google, przez sam telefon albo prywatnie przez DomHub (wtedy działa „Hej Mochi, zgaś światło” jednym tchem);
  - gdy „Hej Mochi” usłyszy naraz dom i telefon, odpowiada tylko jedno urządzenie;
  - czułość słowa budzącego na telefonie i w domu;
  - telefon wysyła do DomHuba dźwięk tylko wtedy, gdy ktoś mówi;
  - sygnały i wibracje, rozmowa w dymkach, minutniki dzwonią też na telefonie, skrót „Zapytaj Mochi” z ikony.
- **Ten plik stał się dziennikiem projektu** (stan, zadania dla Piotra, nieprzetestowane rzeczy).
- **Poprawka: aktualizacja z panelu zatrzymywała się na teście dostępu zdalnego.** Testy (`tests/panel_demo.py`) brały domyślną ścieżkę modelu Vosk, a na Chromebooku jest tam prawdziwy model. `test_remote` czekał na niego 5 s, `test_voice` dostawał „gotowe” zamiast „brak modelu”. Teraz testy mają własne, puste ścieżki modelu i głosu, więc nie zależą od tego, co jest zainstalowane. Przy okazji uszkodzony model daje na telefonie czytelny błąd zamiast zerwanego połączenia (nowe sprawdzenie w `test_voice`).

- **Wolny start i zacinanie panelu:**
  - zamiast czarnego, a potem białego ekranu od razu ciemny ekran startowy z licznikiem („Czekam na usługę DomHub… 12 s”); Chromium startuje bez czekania na usługę i sam przechodzi do panelu (`kiosk/splash.html`, po 90 s podpowiedź `hubctl diag`);
  - strażnik daje panelowi 90 s zamiast 45 s (zimny start Chromium z eMMC po restarcie); wcześniej mógł zabić Chromium w trakcie wczytywania, stąd znowu czarny i biały ekran;
  - testy i instalacja podczas aktualizacji z najniższym priorytetem (`nice -n 19`, `ionice -c 3`), żeby panel się nie zacinał;
  - `hubctl diag` pokazuje czas startu systemu, najwolniejsze usługi, wpisy strażnika kiosku i procesy obciążające procesor.

- **Mochi na telefonie z Androidem nie słyszał pytania po „Hej Mochi”:** Chrome na Androidzie nie obsługuje rozpoznawania mowy z przekazanego strumienia (`start(ścieżka)`), więc słuchał zwykłego mikrofonu zajętego przez nasłuch i dostawał ciszę. Teraz na Androidzie mikrofon jest zwalniany przed pytaniem, a w innych przeglądarkach cisza ze strumienia daje jedną próbę na zwykłym mikrofonie (test w przeglądarce: oba przypadki).

- **Dodawanie urządzeń prościej:**
  - panel: przycisk „＋ Dodaj” w module „Urządzenia” (pusty moduł ma duży przycisk zamiast komendy `hubctl`), „Dodaj urządzenia” na górze menu ⚙;
  - telefon: przycisk „➕ Dodaj urządzenie” w widoku prostym. Jednorazowe połączenie z aplikacją Tuya: kod użytkownika wklejasz na telefonie, kod QR pokazuje ekran DomHuba (`state.kiosk_qr`), skanujesz go tym samym telefonem; potem nowe urządzenia sparowane w Smart Life dodają się same;
  - telefon: powiadomienia u góry, bez przypiętego komunikatu o aktualizacji (zasłaniał przyciski okien).

- **Szacowanie zużycia urządzeń bez czujnika** (`app/estimates.py`, ⚙ → Szacowanie zużycia, moduł „Bez czujnika”, karta na telefonie):
  - żarówki: moc znamionowa × jasność (kolor ×0,6, wyłączona w aplikacji 0,5 W, wyłączona na ścianie 0 W); domyślnie włączone, moc z nazwy produktu (np. „14W”) albo 10 W, do zmiany;
  - gniazdka bez licznika: wpisana moc, gdy włączone;
  - urządzenia ręczne: stały pobór (W × godzin dziennie) albo „na użycie” (kWh na jedno użycie, Start/Stop w panelu i na telefonie), podpowiedzi typowych wartości;
  - w statystykach i arkuszu jako osobne urządzenia z dopiskiem „(szacunek)”, źródło `szacunek`; zmiana mocy i wyłączenie działają od teraz, historia zostaje.

## Zrobione 2026-12-15

- **Ekran nie świeci do pustego mieszkania** (życzenie Piotra: wygaszacz przez kilka minut, potem całkiem ciemno):
  - wygaszacz działa przez ustawiany czas (domyślnie 10 min, ⚙ → Ekran i wygaszacz), potem ekran wyłącza się całkowicie i czeka na dotyk albo „Hej Mochi”;
  - wyłączony ekran to wyłączony wyświetlacz (`xset dpms force off`: matryca i podświetlenie), a nie tylko podświetlenie na 0; do wyboru „tylko podświetlenie”, gdyby na sprzęcie były kłopoty z budzeniem;
  - wyłączony ekran nie przewija slajdów i nie rysuje zegara.
- **Obecność w domu** (`app/presence.py`, ⚙ → Obecność w domu): telefon w domowym Wi-Fi (tablica ARP, bez roota i bez aplikacji na telefonie), dotyk panelu i głos, wybrane urządzenia z poborem ponad próg (np. komputer), opcjonalnie zapalone światło, harmonogram „zwykle mnie nie ma”. Gdy nikogo nie ma: ekran wyłączony od razu, bez wygaszacza. Powrót: wygaszacz, panel albo dalej ciemno. Telefon wybiera się z listy urządzeń w sieci albo przyciskiem „To jest mój telefon” na telefonie.
- **Wiadomości nie tylko przykre:** domyślnie także nowinki technologiczne (Spider's Web, GeekWeek, CHIP; w katalogu też AntyWeb, Telepolis, benchmark.pl, Sekurak, Nauka w Polsce, Urania). Zapisane wcześniej źródła dostają je raz, potem decyduje wybór w panelu. Grupy idą na zmianę (Poznań, technologie). Filtr przykrych wiadomości (wypadki, przestępstwa, tragedie, wojny) domyślnie włączony, z własnymi słowami.
- **Poprawka tego samego dnia:** na Chromebooku po wyłączeniu wyświetlacza przez DPMS obraz nie wrócił po dotyku (panel reagował, ekran czarny). Domyślnie znowu tylko podświetlenie na 0; wyłączony wyświetlacz to opcja „eksperymentalnie”, po włączeniu jasność ustawiana ponownie. Ratunek: `hubctl screen-on`. Przyczyna do ustalenia (`xset q`, jasność w `/sys/class/backlight`).
- Testy: `tests/test_presence.py` (82 sprawdzenia), przeglądarka +15. Testy nie gaszą prawdziwego ekranu ani nie szturchają sieci (atrapy w `panel_demo`).

## Zrobione 2026-12-16

- **Szybkie komendy** w ⚙ → Komendy i na telefonie (karta „Komendy”): stan, logi, diagnostyka, prąd, Tuya, wersja, log aktualizacji, włącz ekran, restart ekranu i usługi, wysyłka do arkusza, czas pracy, dysk, pamięć, temperatura i Wi-Fi, adresy. Tylko stała lista (bez dowolnej powłoki), zdalnie po zalogowaniu. Do SSH z telefonu: Termius albo ConnectBot z kluczem.
- **Rozpoznawanie mowy „DomHub + Gemini” (wybór Piotra: ma działać niezawodnie):** nagranie pytania przepisuje Gemini, zawsze z zapasem Vosk (brak internetu, limit, błąd, za długo). Telefon domyślnie w tym trybie (tryb Google w przeglądarce gubił początek pytania: przełączenie mikrofonu na Androidzie trwa ok. 1 s). Zabezpieczenia na naturalną mowę: początek z dźwięku sprzed wykrycia (2 s, 6 s przy niskiej czułości), pauza w zdaniu nie ucina pytania (0,7 s zapasu), długie pytanie do 20 s, rozmowa/telewizor przed „Hej Mochi” ucinane, szum nie staje się pytaniem.
- **Tryb „wszystko model”** (⚙ → Asystent → Kto odpowiada): Gemini odpowiada na wszystko, także światła i zużycie; bez internetu polecenia wykonuje Chromebook.
- **Głos: pytanie jednym tchem po „Hej Mochi” traciło początek** (zostawało np. samo „zużycie”). Po wykryciu słowa budzącego usługa robiła przerwę i wyrzucała nagrany dźwięk. Teraz pytanie rozpoznaje się od ok. 2 s przed wykryciem, a słowo budzące jest odcinane z tekstu (dom i telefon w trybie „DomHub”). Ograniczenie zostaje: mały polski model Vosk myli ok. 17–18% słów.
- Ekran: domyślnie znowu tylko podświetlenie (DPMS na Yoga 11e nie wracał), `hubctl screen-on`, potwierdzenie połączenia z aplikacją Tuya, `hubctl tuya-status`.

## Zrobione 2026-12-18

- **Diagnoza (log 2026-12-17):** „włącz odkurzacz” bez słowa budzącego to dalsza rozmowa po odpowiedzi z „?”: telefon słuchał jeszcze 8 s, Gemini dostało ciszę i listę urządzeń w poleceniu i „usłyszało” polecenie; ochrona „Pytaj” działała tylko w panelu, nie głosem. Słabe rozpoznawanie: ogólny model z poleceniem, do 6 s dźwięku sprzed „Hej Mochi” (rozmowa, telewizor), mikrofon telefonu zmniejszany do 16 kHz uśrednianiem.
- **Cztery silniki do wyboru** (⚙ → Asystent i mowa, opis działania, zalety, wady, szybkość, koszt; telefon: „Jak Mochi rozumie”): Przepisanie + asystent (`gemini-transcribe-1`, pl-PL, słownik nazw urządzeń; polecane), Jedno zapytanie (nagranie prosto do asystenta), Rozmowa na żywo (Gemini Live, głos Gemini, tylko telefon, eksperymentalne), Tylko lokalnie. Bez internetu / po limicie / przy błędzie silnik sam schodzi niżej i wraca.
- **Bramka ciszy:** nagranie bez mowy (sam szum) nie idzie do żadnego modelu. **Przycięcie nagrania** tuż za „Hej Mochi” (czasy słów z Vosk). **Potwierdzanie głosem:** urządzenia z ochroną „Pytaj” Mochi przełącza dopiero po „tak” (lokalnie, przez model i w Gemini Live).
- Telefon: mikrofon w kontekście audio 16 kHz (filtr przeglądarki zamiast uśredniania), odpowiedź „Jednego zapytania” od razu z DomHuba, głos Gemini Live odtwarzany w trakcie generowania.
- **Ustawienia:** grupy (Urządzenia, Mochi — głos i asystent, Ekran, System), strzałka ← Wstecz między oknami, „Zastosuj” wraca do listy, krótsze i jaśniejsze opisy, godzina aktualizacji na dotyk (bez AM/PM), klawiatura ekranowa dopiero po dotknięciu pola, „Domyślny układ panelu” nie kasuje już trybów i motywu.
- **Profil urządzenia** (⚙ na module żarówki, przytrzymanie kafla, telefon „⚙ Ustawienia”): domyślne światło po zapaleniu wybrane z listy trybów albo „obecne światło”, tryby tylko tej żarówki, nazwa, pokój i ochrona w jednym oknie. Na module: „⭐ Domyślne” i tryby tej żarówki na początku.
- Mikrofon DomHuba: panel pokazuje, gdy od 3 min nic nie słyszy („mów przez telefon albo podłącz mikrofon USB”). `hubctl diag`: silnik, telefony, Live, czekające potwierdzenie.

## Zrobione 2026-12-18 (druga tura): pasek stanu, obracanie ekranu

- **Pasek stanu na dole ekranu DomHuba** (na telefonie pod nagłówkiem), zawsze widoczny, kolory: zielony działa, żółty działa słabiej / zapasowo, czerwony nie działa, szary wyłączone, niebieski właśnie pracuje. Pozycje: **Internet** (Wi-Fi z siłą sygnału albo kabel, brak internetu, błąd DNS, słaby sygnał), **Urządzenia** (Tuya ile odpowiada, zły klucz), **Mochi** (czym rozumie teraz: Gemini albo Vosk lokalnie, a gdy zapasowo — powód: brak klucza, brak internetu, przerwa po błędzie), **Nasłuch** (telefon / mikrofon DomHuba / nikt), **Arkusz** (kiedy wysłano, błąd), **System** (nowa wersja, błąd aktualizacji). Brak połączenia z usługą: czerwone „DomHub” i reszta wyszarzona. Na wygaszaczu tylko to, co nie działa. Dotknięcie = okno **Stan systemu**: każda pozycja z opisem, „Co zrobić” i przyciskiem do właściwych ustawień, „Sprawdź teraz”, „Diagnostyka”, legenda kolorów. Za ciasno → podpisy chowają się, zanim teksty zostałyby ucięte. Moduł „Stan systemu” pokazuje to samo.
- **Obracanie ekranu** (⚙ → Ekran → Obracanie ekranu, `hubctl rotate`): czujnik przyspieszenia w pokrywie (`/sys/bus/iio`, jak iio-sensor-proxy), tryby: automatycznie tylko poziomo (polecane; namiot, zawias w drugą stronę), automatycznie także pionowo (pion = widok prosty), zawsze tak samo, nie obracaj. **Nauka:** stawiasz DomHuba i dotykasz obrazu, który wygląda prosto — jedna pozycja ustawia przesunięcie, dwie sąsiednie także czujnik zamontowany lustrzanie. Opóźnienie 1–5 s, dotyk obraca się z obrazem (`xinput map-to-output`), obrót przywracany po restarcie ekranu. `hubctl diag` pokazuje czujniki i odczyty.
- Głos: koniec pytania także wtedy, gdy Vosk nie kończy zdania w hałasie (tekst stoi, a od 1,5 s w dźwięku nie ma głosu) — wcześniej mogło czekać do 20 s.
- Porządki: długie nazwy urządzeń w całości (moc w drugiej linii), aktywny minutnik widać zawsze, wersja plików panelu uwzględnia `panel2.js` (przeglądarka nie trzyma starej wersji), „Stan systemu” w ⚙ → System.

## Zrobione 2026-12-19

- **Aktualizacja do paska stanu zatrzymana na Chromebooku:** testy zawieszały się (raz `test_assistant`, raz `test_engines`) i po 900 s były zabijane. Przyczyna: test pytał o listę mikrofonów prawdziwy PortAudio (na GitHubie go nie ma, więc tam przechodziło), a pętla głośnika co 30 s wołała prawdziwe `pw-dump`/`wpctl`. Teraz testy mają atrapę dźwięku, lista mikrofonów w usłudze ma limit 4 s (zawieszony PortAudio nie zatrzymuje panelu), głośność ma limit 8 s. `update-runner.sh`: zawieszony test po 600 s dostaje SIGABRT i w logu jest stos wywołań (miejsce zawieszenia), wyjście testów bez bufora, komunikat „zawiesił się”.

## Zrobione 2026-12-22

**Naprawione błędy**

- Głos: „nie włączaj światła” włączało światło; „godzinę i 20 minut” = 20 godzin, „2 godziny 30 minut” = 2 godziny, „półtorej godziny” = godzina; „za 10 minut zgaś” i „o 22:30 wyłącz” działały od razu; „włącz na 15 minut” nigdy nie gasło; „jasność na 40 procent” zmieniała też barwę; „światło w kuchni” trafiało w gniazdko o podobnej nazwie; „wyłącz światło i komputer” wyłączało tylko komputer.
- Minutniki (także „wyłącz za 30 minut”) ginęły po restarcie i aktualizacji — zapisują się na dysku, spóźnione wyłączenie wykonuje się po starcie. Aktywny minutnik wysyłał cały stan do paneli co sekundę — teraz co 10 s.
- Jeden zgubiony pakiet pokazywał urządzenie Tuya jako „brak prądu?” i gubił polecenie. Zła wersja protokołu w `devices.json` nie naprawiała się sama.
- Złe zapytania do API dawały błąd 500 (56 przypadków) — teraz 400 z opisem. Shelly po zmianie adresu mogło zapisać błędny odczyt. Pytanie o prąd żarówki zwracało zero. Ikona słońca w nocy.
- Panel: dotyk urządzenia, które nie odpowiada, nic nie mówił; przy wielu stronach zakładki były ucięte; formularze bez klawiatury ekranowej; możliwy wyścig przy starcie panelu; minutniki na telefonie nie odliczały; po czytaniu artykułu ekran mógł zgasnąć.
- Dwa testy używały prawdziwego `/var/lib/domhub`.
- Wiadomości: kanały RSS i strony artykułów pobierały się ucięte (tylko pierwszy kawałek odpowiedzi), stąd ok. 600 ostrzeżeń „zly XML” na dobę i brak wiadomości m.in. z CHIP, AntyWeb i Telepolis. Teraz pobierają się w całości (do 3 MB). Zauważone w logu na Chromebooku.

**Poprawki po sprawdzeniu na prawdziwym Chromebooku (przez SSH, wersja `aa98013`)**

- Obecność: telefon z wyłączonym Wi-Fi (albo ze zmienionym adresem) był bez końca „dowodem”, że nikogo nie ma, więc ekran gasł przy domownikach, a „Witaj w domu” witałoby kogoś, kto nie wychodził. Teraz telefon niewidziany od ponad doby, mimo dotyku panelu albo rozmowy z Mochi, nie decyduje o obecności, a panel prosi o sprawdzenie telefonu.
- Obecność: moc komputera skacząca wokół progu przełączała „ktoś jest / nikogo” po kilkanaście razy dziennie. Urządzenie liczy się jeszcze 10 min po spadku poniżej progu.
- Panel: animacje (Mochi, pogoda) działały pod wygaszaczem i przy zgaszonym ekranie; Chromium i Xorg brały wtedy razem ok. 50% rdzenia. Teraz stoją (na komputerze: 4,2% → 1,4% rdzenia przy tym samym układzie; na Chromebooku do zmierzenia po aktualizacji).
- Pasek stanu: jeden zgubiony pakiet pokazywał „błąd DNS” na 30 s (kilka razy dziennie). Teraz druga próba po 3 s.
- Bluetooth: przy stałym nasłuchu czujników lista urządzeń z okolicy rosła bez końca (adresy losowe). Teraz najwyżej 200.
- Aktualizacja z panelu: testy zostawiały katalogi w `/tmp`, czyli w pamięci RAM (170 sztuk, 59 MB). Teraz mają własny katalog, usuwany po testach, także nieudanych.
- Instalator: przy wolnym internecie `dbus-fast` się nie zainstalował (pip próbował raz), więc po aktualizacji do `3463c0e` skan i czujniki Bluetooth nie działały. Teraz trzy próby z dłuższym limitem, a panel podaje czytelny powód.
- Mochi stoi w spoczynku i mruga co 20 s, a rusza się tylko, gdy słucha, myśli, mówi albo się cieszy. Ciągły ruch zabierał ok. 40% rdzenia (strona „Dom”: 53% z ruchem, 11% bez).
- Głos: Vosk zapisał „Hej Mochi” jako „hej mafii”; takie wołanie też jest teraz ucinane (DomHub i telefon).
- Pytania to nie polecenia: „czy komputer jest wyłączony” albo „zapomniałem wyłączyć piekarnik” przełączało urządzenie (gniazdka po „czy na pewno?”, żarówkę od razu). Teraz na pytanie o stan Mochi odpowiada, a reszta idzie do modelu.
- „Czy ktoś jest w domu”: Mochi zgadywała po włączonych urządzeniach. Teraz odpowiada z wykrywania obecności, a model dostaje tę informację w kontekście.
- Ekran włączony ze zdalnego panelu nie liczy się jako dotyk w domu.

**Zmierzone po aktualizacji do `3463c0e`:** zgaszony ekran: Chromium i Xorg ok. 13% rdzenia (było 50–58%); usługa bez nasłuchu mikrofonu ok. 3% (było 16%); wiadomości bez błędów; „Szukaj w domu” z panelu: 13 adresów.

**Sprawdzone na prawdziwym sprzęcie:** wbudowana karta Bluetooth (Intel 8087:0a2a) działa i skanuje (`bluetoothctl`, 8 urządzeń w 15 s); „Szukaj w domu” (sam skaner, bez panelu): 12 urządzeń w 5 s, telewizor przez mDNS i router przez SSDP rozpoznane; czujnik obrotu z nauką działa.

**Nowe**

- **Automatyzacje**: 15 rodzajów „kiedy”, 10 warunków (każdy można odwrócić), 11 akcji, 14 gotowych przykładów, próba, dziennik z powodem pominięcia, ochrona przed zapętleniem. Domyślnie włączone „Witaj w domu”.
- **Sceny** z hasłem głosowym; polecenia na później; listy zakupów i zadań (panel, telefon, głos).
- **Szukaj w domu**: Shelly Gen1–4 (także z hasłem), WLED, Tasmota, WiZ; Chromecasty, telewizory i router rozpoznawane z nazwy; czujniki BTHome i ATC, głośnik Bluetooth, telefon i zegarek do obecności.
- **Panel**: moduły Pokój, Tablica włączników, Sceny, Automatyzacje, Czujniki, Kto w domu, Lista zakupów / zadań, Wskaźnik, Powitanie, Ściemniacz, Kod QR, Ważne daty; style włączników; motywy Las, Ocean, Zachód słońca, Polarny, Kawaii goth, Papier, Cyberpunk, Święta, Wysoki kontrast; tła; motyw nocny; gotowe strony; nowa strona „Centrum” (dodaje się raz, można ją usunąć).

## Następne (propozycja kolejności)

1. **Mochi**: podmiana zastępczej postaci na prawdziwą maskotkę (pliki od Piotra, stany: spokój, radość, sen, słuchanie, mówienie).
2. **Rozpoznawanie mowy po wgraniu:** porównać na prawdziwym telefonie silniki (dokładność, czas). Gdy Gemini Live sprawdzi się, rozważyć strumieniowe przepisywanie `gemini-transcribe-live-1` (podgląd słów na bieżąco). Bez internetu Vosk mały model PL myli słowa; do sprawdzenia whisper.cpp (tiny/base) na Celeronie. Słowo budzące: jeśli warianty „Mochi” w Vosk będą zawodne, openWakeWord z własnym modelem.
2a. **Polecenie zaraz po słowie budzącym** („Hej Mochi, zgaś światło” jednym tchem): na telefonie działa w trybie „DomHub” (2026-12-14). Do zrobienia na głośniku w domu.
2b. **Mochi na telefonie w tle** (przy zablokowanym ekranie): przeglądarka na to nie pozwala; wymagałoby osobnej aplikacji na Androida z własnym słowem budzącym (jak aplikacja Home Assistant).
3. ~~**Moduł „Na teraz”** z regułami~~ — zrobione 2026-12-23.
4. Harmonogramy świateł i motyw nocny: zrobione 2026-12-22 (automatyzacje, ⚙ → Wygląd). Zostaje kopia automatyzacji razem z ustawieniami (punkt 8).
5. **Widoczność warunkowa** modułów (pora dnia, stan urządzenia).
6. **Ekran Miasto**: odjazdy tramwajów z najbliższego przystanku i jakość powietrza (Poznań); potrzebna nazwa przystanku.
7. **Muzyka**: radio internetowe na głośniku Bluetooth; Spotify Connect, jeśli jest Premium.
8. **Kopia ustawień panelu** w arkuszu „DomHub – klucze” razem z kluczami (jedna operacja przywracania po reinstalacji).
9. **Zigbee** (Zigbee2MQTT, odbiornik USB), gdy pojawią się urządzenia Zigbee.
10. **Ustawienia Wi-Fi z panelu** (wymaga NetworkManager; dziś Wi-Fi ustawia instalator Debiana).
