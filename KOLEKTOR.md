# Kolektor zużycia prądu (energy.py)

## Jak działa

1. Co `poll_seconds` (domyślnie 20 s) usługa odczytuje wszystkie urządzenia. Panel i kolektor korzystają z tego samego odczytu.
2. Każde urządzenie z pomiarem mocy trafia od razu do SQLite (`/var/lib/domhub/energy.db`, tryb WAL). Jedna próbka to: czas, udany odczyt, moc W, napięcie V, prąd A i stan włączenia.
3. Z próbek liczone są przedziały godzinowe i `sheet_resolution_minutes`-minutowe. Energia to moc × czas do następnej próbki, ale najwyżej `max_gap_seconds` (domyślnie 3 × odczyt). Dłuższej luki nie zgadujemy: jest liczona jako brak pomiaru i widać ją w kolumnie „pomiar %”.
4. Co `send_minutes` zmienione przedziały idą do arkusza. Każdy wiersz ma numer rewizji. Wiersz uznajemy za wysłany dopiero po potwierdzeniu z arkusza, w którym liczba przyjętych wierszy musi się zgadzać. Po awarii internetu lub Google zaległe wiersze są dosyłane.
5. Retencja: `samples_keep_days = 0` oznacza, że próbki są trzymane bez limitu. Jeśli ustawisz limit, kasowane są tylko próbki z przedziałów potwierdzonych przez arkusz, zawsze pełnymi godzinami. Przedziały (godzinowe i 5-minutowe) zostają w bazie na zawsze.

## Dodawanie urządzeń

| Firma | Co zrobić | Potem |
|---|---|---|
| Tuya (gniazdko z pomiarem) | sparować w aplikacji Tuya, `hubctl tuya-wizard` | samo: wykrycie DPS mocy i skali z `devices.json` („mapping”), rejestracja, arkusz |
| Shelly (Gen1, Gen2+) | podłączyć do tej samej sieci | samo: wykrycie przez mDNS (albo adres w `[energy.shelly] hosts`) |
| Inna firma | nowy adapter w `app/domhub/energy/sources.py` (klasa z metodą `read()` zwracającą `Reading`) | reszta bez zmian |
| Bez czujnika (żarówka, pralka, router) | ⚙ → Szacowanie zużycia: moc żarówki albo urządzenie ręczne (stały pobór / kWh na użycie + Start) | samo: źródło `szacunek` (`app/domhub/energy/estimates.py`), nazwa z dopiskiem „(szacunek)” |

Identyfikator urządzenia jest stały: `tuya:<id>`, `shelly:<id>:<kanał>`, szacunki `szac:<id>` i `reczne:<id>` (`zrodlo` = `szacunek`). Zmiana nazwy nie psuje historii. Żeby pominąć urządzenie, dopisz jego ID do `ignore` w `[energy]`.

## Paczka wysyłana do Apps Script (POST JSON na `sheet_url`)

```json
{
  "secret": "...", "batch": "uuid", "sent_at": 1765400000, "timezone": "Europe/Warsaw",
  "resolution_min": 5, "min_size_s": 300,
  "reset": null,
  "devices": [{"id": "tuya:bf...", "nazwa": "LODÓWKA", "zrodlo": "tuya", "od": "2026-12-11 01:00", "ostatni_odczyt": "..."}],
  "hour_columns": ["ts","czas","id","nazwa","kwh","moc_sr_w","moc_max_w","praca_min","napiecie_sr_v","pomiar_proc"],
  "hour": [[1765400400, "2026-12-11 01:00", "tuya:bf...", "LODÓWKA", 0.085, 85.0, 90.5, 37.0, 230.4, 100.0]],
  "min_columns": ["ts","czas","id","moc_sr_w","moc_max_w","praca_min"],
  "min": [[1765400400, "2026-12-11 01:00", "tuya:bf...", 85.0, 90.5, 3.0]]
}
```

- Klucz wiersza to `id` + `ts` (epoka UTC). Ponowne wysłanie wiersza oznacza nadpisanie, nie dopisanie.
- `reset`, gdy niepusty, np. `{"hour_from": 0, "min_from": 0}`: przed zapisem usuń z arkusza wiersze z `ts >= hour_from` (zakładka Godziny) i `ts >= min_from` (zakładka 5 minut). Wysyłany po `hubctl sheet-rebuild` i po zmianie rozdzielczości.
- Wymagana odpowiedź: `{"ok": true, "batch": "<to samo>", "hour": <liczba przyjętych>, "min": <liczba przyjętych>}`. Każda inna odpowiedź oznacza, że wiersze nie są potwierdzone i zostaną wysłane ponownie.
- Otwarte przy projekcie arkusza: godzina zmiany czasu w październiku występuje dwa razy z tym samym czasem lokalnym. Dlatego kluczem jest `ts`, nie `czas`.

## Polecenia

- `hubctl energy`: urządzenia, moc teraz, stan bazy, dysku i arkusza
- `hubctl energy-send`: wyślij teraz
- `hubctl sheet-rebuild`: odbuduj arkusz z danych na Chromebooku
- API panelu: `/api/energy/status`, `/api/energy/samples?id=&from=&to=`, `/api/energy/buckets?id=&kind=m|h&from=&to=` (pod ekran „Prąd”)

## Stan testów (2026-12-11)

Przetestowane w środowisku Claude (`tests/test_energy.py`, 36 sprawdzeń; `tests/test_hub.py`):

- kWh przy stałej mocy;
- luki i pojedyncze błędy odczytu;
- podział energii na granicach przedziałów i moc maksymalna;
- brak dubli;
- zmiana rozdzielczości;
- źródło Tuya (DPS domyślne, skala z `mapping`, nadpisania, urządzenie offline);
- Shelly Gen1 i Gen2 na udawanym serwerze;
- wysyłka przez udawany Apps Script z przekierowaniem 302: paczki, awaria, dosyłanie, nowe urządzenie w trakcie pracy, retencja tylko po potwierdzeniu, odbudowa;
- cała usługa z podmienionym tinytuya i symulacją.

Wydajność w środowisku testowym: odbudowa 30 dni × 6 urządzeń trwa ok. 2 s, a baza zajmuje ok. 49 MB na 30 dni (ok. 0,6 GB/rok). Celeron N3150/N3160 będzie kilka razy wolniejszy.

**Potwierdzone na prawdziwym gniazdku Gosund SP6 (2026-12-11, odczyt z komputera w sieci domowej):**

- protokół Tuya 3.5, odczyt lokalny działa;
- DPS 19 = moc ze skalą 1 (W×10), 20 = napięcie (V×10), 18 = prąd (mA). Przykład z gniazdka KOMPUTER: 1636 → 163,6 W; 2412 → 241,2 V; 678 → 0,678 A.
- Wartości są spójne (V × A ≈ W). Ten odczyt jest w testach.

**Nieprzetestowane:**

- działanie `updatedps` na SP6 i odczyt z Chromebooka;
- prawdziwe Shelly i wykrywanie mDNS w domowej sieci;
- Apps Script, którego jeszcze nie ma;
- działanie na Chromebooku.
