# Arkusze Google dla DomHub

Na Dysku Google, w folderze **PJ_AI_PROJECTS → DOMHUB**:

| Folder | Plik | Skrypt z tego repo | Tajny klucz (Właściwości skryptu) |
|---|---|---|---|
| `ARKUSZ` | **DomHub – zużycie prądu**: główny panel z kosztami | `sheets/odbior.gs` | `DOMHUB_SECRET` |
| `KLUCZE` | **DomHub – klucze**: arkusz tylko jako miejsce skryptu; kopie leżą obok jako pliki `devices-….json` i `sejf.json` | `sheets/klucze.gs` | `DOMHUB_KEYS_SECRET` (inny!) |

Arkusze są już utworzone, zakładki i formuły są gotowe. Do zrobienia zostaje wklejenie dwóch skryptów i ich wdrożenie (ok. 10 minut). Tego nie da się zrobić za Ciebie, bo Google wymaga zgody właściciela konta.

## Zakładki arkusza „DomHub – zużycie prądu”

Układ zakładek buduje skrypt [`panel.gs`](panel.gs). Wszystkie liczby to formuły arkusza, więc nowe urządzenie z DomHub pojawia się w listach i tabelach samo.

| Zakładka | Zawartość | Kto wpisuje |
|---|---|---|
| **Pulpit** | kafle: dziś, ten miesiąc, prognoza, poprzedni miesiąc, moc teraz, cena 1 kWh; wykresy: 30 dni (kWh i zł), udział urządzeń w kosztach, 12 miesięcy, dziś i wczoraj godzina po godzinie, 14 dni według urządzeń; ranking urządzeń w tym miesiącu | formuły |
| **Statystyki** | wybór urządzenia (lista, także „Wszystkie urządzenia”), okresu (dzień, tydzień, miesiąc, rok) i daty; kafle, wykres okresu (kWh i zł), moc co 5 minut w wybranym dniu, typowy dzień (30 dni), 12 miesięcy, tabela szczegółów | Ty wybierasz z list, resztę formuły |
| **Zestawienie** | miesiące × urządzenia (zł i kWh), lata × urządzenia, wykres kosztu miesięcznego według urządzeń | formuły |
| **Cennik** | stawki z faktury z datą „Obowiązuje od”: ceny netto za kWh, opłaty miesięczne, VAT; kolumny „Cena 1 kWh brutto” i „Opłaty stałe brutto” liczą się same; obok sprawdzenie z ostatnią fakturą | Ty (żółte pola) |
| Urządzenia | lista urządzeń (A–E skrypt odbioru) i podsumowania F–Q (dziś, miesiąc, poprzedni miesiąc, rok, od początku, średnia moc) | skrypt + formuły |
| Godziny | jeden wiersz na urządzenie i godzinę; K stawka i L koszt (z Cennika obowiązującego w danym dniu), M dzień, N godzina, O miesiąc (pomocnicze do sum) | skrypt + formuły |
| 5 minut | przebieg mocy co 5 minut | skrypt |
| Obliczenia | parametry okresów i dane pod wykresy; nic tu nie trzeba zmieniać | formuły |
| Info | licznik komórek, czas ostatniego odbioru, stan panelu (wiersze 9–10) | skrypt |

Nowa stawka to nowy wiersz w Cenniku. Starych wierszy nie zmieniaj: każda godzina bierze stawkę obowiązującą w swoim dniu. Koszt urządzenia to zmierzone kWh × cena 1 kWh brutto (energia + opłaty zmienne + VAT). Opłaty stałe z rachunku nie zależą od zużycia, więc Pulpit pokazuje je osobno.

Stary układ (zakładki Dni i Miesiące, poprzedni Pulpit) panel usuwa przy pierwszej budowie; wcześniejszy Cennik o innym układzie zostaje jako „Cennik (poprzedni)”.

### Panel: wgranie i aktualizacja

1. W **DomHub – zużycie prądu** otwórz **Rozszerzenia → Apps Script**.
2. Wklej nowy [`odbior.gs`](odbior.gs) w miejsce starego (wywołuje panel po odebraniu danych).
3. **Plik → + → Skrypt**, nazwa `panel`, wklej całe [`panel.gs`](panel.gs). Zapisz.
4. Po lewej **Usługi (+) → Google Sheets API → Dodaj**. To włącza Sheets API w projekcie skryptu; bez tego budowa kończy się błędem 403 „SERVICE_DISABLED”.
5. Na górze wybierz funkcję **zbudujPanel** i kliknij **Uruchom**. Google zapyta o zgodę (nowe uprawnienie: połączenie z Sheets API). Budowa trwa kilkanaście sekund.
6. Dopiero teraz **Wdróż → Zarządzaj wdrożeniami → ołówek → Nowa wersja → Wdróż**. Kolejność ma znaczenie: wdrożenie przed zgodą z punktu 5 zatrzymałoby odbiór danych do czasu jej udzielenia.

Potem panel przebudowuje się sam: po nowej wersji `panel.gs` i gdy DomHub przyśle nowe urządzenie (dochodzi seria na wykresach). Ręcznie: menu **DomHub → Odbuduj panel**. Twój wybór w Statystykach i Twoje wiersze Cennika zostają. Błąd budowy nie blokuje odbioru danych; jego opis jest w zakładce Info.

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
- `ustawienia-….json` – kopia układu panelu, automatyzacji, nazw i list, bez haseł i kluczy; 10 najnowszych (⚙ → Kopia ustawień). Wymaga skryptu w wersji 2026-12-23 lub nowszej.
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

`tests/gas/test_gas.js` uruchamia skrypty na atrapie arkusza w Node (dla `panel.gs`: granice zakresów, formuły, kolejność zapytań do Sheets API, ponowienie wykresów, wywołanie z odbioru). `tests/test_sheet_e2e.py` przepuszcza prawdziwy kolektor przez `odbior.gs`, robi kopię i przywrócenie kluczy przez `klucze.gs` i sprawdza `sheet-setup`. Oba testy chodzą w GitHub Actions.

**Panel sprawdzony na żywym arkuszu Google** z danymi przykładowymi (3 urządzenia, 2,5 miesiąca): te same zadania Sheets API co w `panel.gs`, wyniki formuł porównane z niezależnym wyliczeniem. Na żywym arkuszu wyszły trzy rzeczy, które skrypt obsługuje: formuły w zapytaniu API czytane są według ustawień regionalnych (stąd en_US na czas budowy), SUMIFS nie liczy w ARRAYFORMULA (stąd MAP), wykres dodany razem z formułami traci serie (stąd osobne zapytanie i ponowienie).

**Nie przetestowano na prawdziwym Google:** samego uruchomienia `panel.gs` w Apps Script (UrlFetchApp, token, zgoda), limitów czasu Apps Script i autoryzacji. Atrapa odwzorowuje tylko używane metody.
