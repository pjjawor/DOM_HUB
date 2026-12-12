# Arkusze Google dla DomHub

Na Dysku Google, w folderze **PJ_AI_PROJECTS → DOMHUB**:

| Folder | Plik | Skrypt z tego repo | Tajny klucz (Właściwości skryptu) |
|---|---|---|---|
| `ARKUSZ` | **DomHub – zużycie prądu**: główny panel z kosztami | `sheets/odbior.gs` | `DOMHUB_SECRET` |
| `KLUCZE` | **DomHub – klucze**: arkusz tylko jako miejsce skryptu; kopie leżą obok jako pliki `devices-….json` i `sejf.json` | `sheets/klucze.gs` | `DOMHUB_KEYS_SECRET` (inny!) |

Arkusze są już utworzone, zakładki i formuły są gotowe. Do zrobienia zostaje wklejenie dwóch skryptów i ich wdrożenie (ok. 10 minut). Tego nie da się zrobić za Ciebie, bo Google wymaga zgody właściciela konta.

## Zakładki arkusza „DomHub – zużycie prądu”

| Zakładka | Zawartość | Kto wpisuje |
|---|---|---|
| Pulpit | ten i poprzedni miesiąc: kWh, koszt, opłaty stałe, średnia moc, prognoza; ranking urządzeń; stan (ostatnie dane, wiek stawek, zajęte komórki); wykres dzienny | formuły |
| Godziny | jeden wiersz na urządzenie i godzinę; kolumny K (stawka) i L (koszt) liczą formuły z Cennika | skrypt + formuły |
| 5 minut | przebieg mocy co 5 minut (moc średnia, maksymalna, czas pracy) | skrypt |
| Dni | suma dzienna (QUERY), źródło wykresu | formuła |
| Miesiące | miesiące × urządzenia oraz sumy miesięczne | formuły |
| Urządzenia | lista urządzeń; kWh i koszt w tym miesiącu | skrypt + formuły |
| Cennik | stawki z datą „Obowiązuje od”; **żółte pola do uzupełnienia z rachunku** | Ty |
| Info | opis, licznik zajętych komórek, czas ostatniego odbioru | skrypt |

Nowa stawka to nowy wiersz w Cenniku. Starych wierszy nie zmieniaj: każda godzina bierze stawkę obowiązującą w swoim dniu.

## Wdrożenie (raz)

Najwygodniej mieć obok otwartą sesję SSH z Chromebookiem. Uruchom tam:

```
hubctl sheet-setup
```

Polecenie wypisze dwa wygenerowane tajne klucze. Potem zapyta o dwa adresy i sprawdzi połączenie.

**1. Arkusz zużycia**
1. Otwórz **DomHub – zużycie prądu**, potem **Rozszerzenia → Apps Script**.
2. Skasuj przykładowy kod i wklej całą zawartość [`odbior.gs`](odbior.gs). Zapisz (Ctrl+S).
3. Kliknij **Ustawienia projektu** (zębatka) → **Właściwości skryptu** → **Dodaj właściwość**: nazwa `DOMHUB_SECRET`, wartość pierwszego klucza z `hubctl sheet-setup`.
4. Kliknij **Wdróż → Nowe wdrożenie** → typ **Aplikacja internetowa**: *Wykonuj jako: Ja*, *Kto ma dostęp: Każdy*. Wybierz **Wdróż**.
5. Google poprosi o autoryzację. Wybierz swoje konto. Na ekranie „Google nie zweryfikował tej aplikacji” kliknij **Zaawansowane → Przejdź do… (niebezpieczne)**. To Twój własny skrypt.
6. Skopiuj **adres aplikacji internetowej**, kończący się na `/exec`, i wklej go w `hubctl sheet-setup`.

**2. Arkusz kluczy:** to samo w **DomHub – klucze** z plikiem [`klucze.gs`](klucze.gs) i właściwością `DOMHUB_KEYS_SECRET` (drugi klucz). Przy pierwszym uruchomieniu Google poprosi też o zgodę na **dostęp do Dysku**. Skrypt pisze i czyta tylko w folderze, w którym leży arkusz (KLUCZE):
- `devices-RRRR-MM-DD_GGMMSS.json` – kopie kluczy w formacie tinytuya wizard, 10 najnowszych (starsze do kosza). Kopia robi się sama po `hubctl import-devices`, `hubctl tuya-wizard` i „Szukaj nowych” w panelu; ręcznie `hubctl keys-backup`, stan `hubctl keys-status`, przywrócenie po reinstalacji `hubctl keys-restore`.
- `sejf.json` – dane projektu Tuya zaszyfrowane Twoim hasłem (skrypt nie umie ich odczytać).
- najnowszy Twój plik `.txt` – czytany tylko raz, żeby założyć sejf (⚙ → Dodaj urządzenia); potem można go usunąć.

Arkusz zostaje pusty, służy tylko jako miejsce dla skryptu. Ręcznie wrzucony `devices.json` w tym folderze nie jest już potrzebny. Jeśli wkleiłeś wcześniejszą wersję skryptu, wklej nową i zrób **Wdróż → Zarządzaj wdrożeniami → Edytuj → Nowa wersja** (adres zostaje ten sam).

Po zapisaniu `hubctl sheet-setup` restartuje usługę. Pierwsze dane pojawią się w arkuszu po ok. 30 s, potem co 5 minut. Kopię kluczy zrób od razu: `hubctl keys-backup`.

**Dlaczego „Każdy”:** inaczej Chromebook musiałby logować się kontem Google. Adres bez tajnego klucza nic nie zapisze ani nie odczyta: skrypt odrzuca zapytanie bez poprawnego klucza.

**Po zmianie kodu skryptu:** wybierz **Wdróż → Zarządzaj wdrożeniami → (ołówek) → Wersja: Nowa wersja → Wdróż**. Adres zostaje ten sam. „Nowe wdrożenie” dałoby nowy adres.

## Sprawdzenie

- W przeglądarce otwórz adres `/exec`. Powinno się pojawić `{"ok":true,"usluga":"DomHub odbior",...}`.
- W edytorze Apps Script uruchom funkcję `test_`. Dopisze i usunie próbny wiersz z roku 2100.
- Na Chromebooku: `hubctl energy` (linia „Arkusz”) i `hubctl keys-status`.

## Testy

`tests/gas/test_gas.js` uruchamia oba skrypty na atrapie arkusza w Node. `tests/test_sheet_e2e.py` przepuszcza prawdziwy kolektor przez `odbior.gs`, robi kopię i przywrócenie kluczy przez `klucze.gs` i sprawdza `sheet-setup`. Oba testy chodzą w GitHub Actions.

**Nie przetestowano na prawdziwym Google:** zachowania na żywym arkuszu, limitów czasu Apps Script i autoryzacji. Atrapa odwzorowuje tylko używane metody.
