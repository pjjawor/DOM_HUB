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

## Następne (propozycja kolejności)

1. **Mochi**: podmiana zastępczej postaci na prawdziwą maskotkę (pliki od Piotra, stany: spokój, radość, sen, słuchanie, mówienie).
2. **Moduł „Na teraz”** z regułami: długo włączony piekarnik, urządzenie offline, nietypowo wysokie stałe zużycie, brak wysyłki do arkusza.
3. **Harmonogramy**: o 23:00 przyciemnij światło, rano barwa zimna, w nocy tryb nocny panelu.
4. **Widoczność warunkowa** modułów (pora dnia, stan urządzenia).
5. **Ekran Miasto**: odjazdy tramwajów z najbliższego przystanku i jakość powietrza (Poznań); potrzebna nazwa przystanku.
6. **Muzyka**: radio internetowe na głośniku Bluetooth; Spotify Connect, jeśli jest Premium.
7. **Kopia ustawień panelu** w arkuszu „DomHub – klucze” razem z kluczami (jedna operacja przywracania po reinstalacji).
8. **Zigbee** (Zigbee2MQTT, odbiornik USB), gdy pojawią się urządzenia Zigbee.
9. **Ustawienia Wi-Fi z panelu** (wymaga NetworkManager; dziś Wi-Fi ustawia instalator Debiana).
