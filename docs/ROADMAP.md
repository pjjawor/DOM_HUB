# DomHub: plan rozwoju

Przegląd z 2026-12-11. Wzorce: Home Assistant (widok Sections, karty z szybkimi kontrolkami), panele ścienne na tabletach (Fully Kiosk), monitory energii (Sense, HomeWizard, Homey Energy).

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

## Następne (propozycja kolejności)

1. **Mochi**: podmiana zastępczej postaci na prawdziwą maskotkę (pliki od Piotra, stany: spokój, radość, sen, słuchanie, mówienie).
2. **Lepsze rozpoznawanie mowy:** Vosk mały model PL myli słowa; do sprawdzenia whisper.cpp (model tiny/base) na Celeronie: czas vs jakość. Słowo budzące: jeśli warianty „Mochi” w Vosk będą zawodne, do rozważenia openWakeWord z własnym modelem (trening poza Chromebookiem).
2a. **Polecenie zaraz po słowie budzącym** („Hej Mochi, zgaś światło” jednym tchem) - dziś trzeba poczekać na sygnał.
3. **Moduł „Na teraz”** z regułami: długo włączony piekarnik, urządzenie offline, nietypowo wysokie stałe zużycie, brak wysyłki do arkusza.
4. **Harmonogramy**: o 23:00 przyciemnij światło, rano barwa zimna, w nocy tryb nocny panelu.
5. **Widoczność warunkowa** modułów (pora dnia, stan urządzenia).
6. **Ekran Miasto**: odjazdy tramwajów z najbliższego przystanku i jakość powietrza (Poznań); potrzebna nazwa przystanku.
7. **Muzyka**: radio internetowe na głośniku Bluetooth; Spotify Connect, jeśli jest Premium.
8. **Kopia ustawień panelu** w arkuszu „DomHub – klucze” razem z kluczami (jedna operacja przywracania po reinstalacji).
9. **Zigbee** (Zigbee2MQTT, odbiornik USB), gdy pojawią się urządzenia Zigbee.
10. **Ustawienia Wi-Fi z panelu** (wymaga NetworkManager; dziś Wi-Fi ustawia instalator Debiana).
