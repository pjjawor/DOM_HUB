# DomHub

Domowe centrum dowodzenia na starym Chromebooku (Lenovo ThinkPad Yoga 11e, Debian 13, bez pulpitu).

- **Panel dotykowy** na całym ekranie z **edytorem siatki** (12×8): moduły zegara, pogody, świateł (jasność, barwa, kolory, szybkie tryby), gniazdek z mocą, wykresów prądu, minutników, stopera, notatek i maskotki Mochi. Tuya sterowane lokalnie (bez chmury).
- **Pomiar prądu**: co 20 s moc ze wszystkich gniazdek z pomiarem, baza SQLite na Chromebooku, przedziały 5 min i godzinowe wysyłane do Arkusza Google ([KOLEKTOR.md](KOLEKTOR.md)).
- **Głos** (opcjonalnie): „hej domu…”, komendy po polsku (Vosk), mowa (Piper), rozmowa przez Gemini.
- **`hubctl`**: obsługa i diagnostyka z konsoli lub przez SSH.

## Instalacja

### 1. Pendrive z Debianem (na komputerze z Windows)

1. Pobierz **amd64 netinst** ze strony https://www.debian.org/distrib/netinst (np. `debian-13.8.0-amd64-netinst.iso`).
2. Nagraj obraz programem [Rufus](https://rufus.ie). Gdy Rufus zapyta o tryb, wybierz **ISO** (sprawdzone na tym Chromebooku; w trybie DD instalator zgłosił „Ustalenie nazwy kodowej wydania nie powiodło się”).
3. **Ważne dla tego Chromebooka (Braswell):** przy starcie instalatora zaznacz *Install*, naciśnij **e**, na końcu linii `linux …` za `---` dopisz `sdhci.debug_quirks2=4` i uruchom **Ctrl+X**. Bez tego dysk eMMC zawiesza się w trakcie instalacji („mmc0: Timeout waiting for hardware interrupt”, „debootstrap zakończył się błędem 1”). Parametr trafia też do zainstalowanego systemu.

### 2. Instalacja Debiana na Chromebooku (ok. 20-30 min, kasuje cały dysk)

1. Podłącz pendrive i zasilacz. Włącz Chromebooka i przy logo naciśnij **Esc**. W menu startowym wybierz pendrive.
2. Wybierz **Install**. Język, kraj i klawiatura: polskie.
3. Sieć: wybierz kartę Wi-Fi (`wlp…`), swoją sieć 2,4 GHz, WPA i wpisz hasło. To jedyne miejsce, gdzie podajesz hasło Wi-Fi.
4. Nazwa komputera: `domhub`. Domena: pusta.
5. **Hasło roota: zostaw puste** (dwa razy Enter). Wtedy Twoje konto dostaje `sudo`. Utwórz użytkownika, np. `piotr`, i nadaj mu hasło.
6. Partycjonowanie: **Guided - use entire disk** → dysk eMMC: instalator pokazuje go jako **„Karta MMC/SD #1”** (`mmcblk1`, ok. 16 GB). To normalne: eMMC to wbudowana „karta MMC”. Nie wybieraj pendrive'a ani małych `boot0/boot1` → **All files in one partition** → zatwierdź zapis zmian.
7. Mirror: Polska, `deb.debian.org`. Ankieta popularności: nie.
8. Wybór oprogramowania: **odznacz** „Debian desktop environment” i GNOME. **Zaznacz** „SSH server” i „standard system utilities”.
9. Jeśli instalator zapyta o GRUB, wybierz ten sam dysk eMMC (`mmcblk1`). Na koniec wyjmij pendrive i uruchom ponownie.

### 3. Jedna komenda

Zaloguj się na Chromebooku, albo przez SSH z komputera, co przydaje się przy uszkodzonej klawiaturze: `ssh piotr@ADRES`. Adres pokaże komenda `ip -br a` albo router. Potem wpisz:

```bash
sudo bash -c "$(wget -qO- https://raw.githubusercontent.com/pjjawor/DOM_HUB/main/bootstrap.sh)"
```

Skrypt:
1. sprawdzi internet;
2. pobierze kod z GitHuba do `/opt/domhub/src`;
3. zainstaluje pakiety, usługę i kiosk;
4. wyłączy usypianie, reakcję na zamknięcie klapy i oszczędzanie energii Wi-Fi;
5. włączy automatyczne poprawki bezpieczeństwa.

Na końcu: `sudo reboot`. Po restarcie Chromebook sam pokaże panel.

### 4. Klucze Tuya

Pobierz `devices.json` przez `py -m tinytuya wizard` na komputerze, a potem:

```bash
scp devices.json piotr@ADRES:/tmp/          # na komputerze
hubctl import-devices /tmp/devices.json      # na Chromebooku
```

## Aktualizacja

Z panelu, bez komend: gdy na GitHubie jest nowa wersja, u góry pojawia się przycisk **Aktualizacja** i powiadomienie. W oknie aktualizacji widać listę zmian i wynik testów; **Aktualizuj teraz** instaluje ją od razu. W tym samym oknie (albo ⚙ → Aktualizacje) włączasz **aktualizacje automatyczne** o wybranej godzinie, domyślnie 03:30.

Jak to działa:
1. Usługa co 6 h pyta GitHub o najnowszą wersję i wynik testów w GitHub Actions.
2. Automatycznie instalowana jest tylko wersja z zielonymi testami.
3. Przed instalacją Chromebook uruchamia testy nowej wersji u siebie; czerwone testy = zostaje stara wersja.
4. Po instalacji sprawdza, czy usługa wstała; jeśli nie, wraca do poprzedniej wersji.
5. Panel odświeża się sam. Log: `hubctl update-log`.

Ręcznie z konsoli (też gdy aktualizacja z panelu nie działa):

```bash
hubctl update
```

Komenda pobiera najnowszą wersję z GitHuba i instaluje ją ponownie. Konfiguracja, klucze i baza zostają.

## Ochrona urządzeń

Żeby nie wyłączyć niechcący lodówki albo komputera, każde urządzenie ma ochronę (⚙ → Urządzenia i ochrona albo przytrzymaj kafel urządzenia):

| Ochrona | Działanie | Domyślnie |
|---|---|---|
| Bez ochrony | dotknięcie przełącza | żarówki |
| Pytaj przed przełączeniem | okno „Wyłączyć LODÓWKA?” | gniazdka |
| Zablokowane | z panelu i głosem nie da się przełączyć, widać tylko stan i moc (🔒) | — |

„Zgaś światła” i tryby nigdy nie ruszają gniazdek. Zablokowane urządzenia pomija też „wszystkie”.

## Panel i edytor

Po instalacji panel ma trzy strony: **Dom**, **Prąd**, **Narzędzia**. Strony zmienia się dotknięciem nazwy u góry albo przesunięciem palcem.

Edycja: dotknij ✎ w prawym górnym rogu.
- przeciągnij moduł, żeby go przesunąć; róg w prawym dolnym rogu zmienia rozmiar;
- ✎ na module otwiera jego ustawienia (urządzenie, tryby, parametry), ⧉ kopiuje, ✕ usuwa;
- „+ Dodaj moduł”, „+ Strona”, zmiana nazwy i kolejności stron;
- **Zapisz** zapisuje układ na Chromebooku (`/var/lib/domhub/panel.json`).

| Moduł | Co pokazuje |
|---|---|
| Zegar, Pogoda | godzina i data; pogoda teraz i na 4 dni |
| Światło | żarówka: włącz, jasność, barwa bieli, kolory, szybkie tryby |
| Kolory, Szybkie tryby | kolor, barwa i tryby (Jasno, Ciepłe, Relaks, Film, Noc…) dla jednej lampy albo wszystkich |
| Urządzenia, Przełącznik | wybrane urządzenia albo wszystkie, z mocą w W; przytrzymanie kafla = szybkie ustawienia (jasność, kolor, ochrona, zużycie) |
| Przycisk | dowolna akcja: zgaś światła, przełącz, tryb, strona, minutnik, mowa |
| Wartość, Kilka wartości | moc teraz, kWh dziś i w miesiącu, stałe zużycie, temperatura… |
| Prąd teraz, Prąd: urządzenia, Wykres | podsumowanie, ranking i wykres mocy (1 h–30 dni) |
| Minutnik, Stoper | minutniki działają w usłudze, mogą na koniec wyłączyć urządzenie |
| Mochi, Głos, Notatka, Na teraz, Stan systemu | maskotka, mikrofon, własny tekst, co wymaga uwagi, diagnostyka |

Ustawienia ekranu (jasność dzień/noc, godziny nocy, wygaszanie) są pod ⚙ i zapisują się w `config.toml`.
Złotówki liczy tylko arkusz Google; panel pokazuje W i kWh.

Własna grafika Mochi: `hubctl mascot /folder` z plikami `idle`, `happy`, `listening`, `thinking`, `speaking`, `sleep` (`.png`, `.gif`, `.webp` albo `.svg`; wystarczy `idle`).

## Sekrety

Repozytorium jest publiczne, więc nie ma w nim żadnych haseł ani kluczy. Klucze Tuya, `config.toml` (Gemini, adres i klucz arkusza) oraz bazy leżą tylko na Chromebooku w `/etc/domhub` i `/var/lib/domhub`. Pilnują tego `.gitignore` i test w GitHub Actions.

## Najważniejsze polecenia

| Polecenie | Co robi |
|---|---|
| `hubctl status` | stan usługi, urządzeń, prądu |
| `hubctl energy` | urządzenia z pomiarem, moc teraz, stan arkusza |
| `hubctl edit` | edycja ustawień (`/etc/domhub/config.toml`) i restart |
| `hubctl diag` | pełna diagnostyka do wklejenia (klucze ukryte) |
| `hubctl update` / `hubctl version` | aktualizacja / wersja |
| `hubctl panel-reset` | domyślny układ panelu (Twój zostaje w `panel.json.bak`) |
| `hubctl mascot FOLDER` | własne grafiki Mochi |

## Testy

Przy każdym pushu GitHub Actions uruchamia testy kolektora (`tests/test_energy.py`), całej usługi z udawanymi gniazdkami (`tests/test_hub.py`), panelu przez API (`tests/test_panel.py`), aktualizacji z powrotem do poprzedniej wersji (`tests/test_update_runner.py`) i w prawdziwym Chrome (`tests/test_panel_ui.py`: klikanie, przesuwanie stron, edytor), Apps Script na atrapie arkusza oraz składni skryptów.

Podgląd panelu bez Chromebooka: `python -I tests/panel_demo.py`, potem http://127.0.0.1:18600 (udawane urządzenia i 7 dni historii prądu).

Na prawdziwym sprzęcie **jeszcze niesprawdzone**:
- instalator;
- nowy panel na ekranie dotykowym Chromebooka (sprawdzony w Chrome 1366×768 z symulowanym dotykiem);
- sterowanie kolorem i barwą żarówki ROOM LED;
- aktualizacja z panelu na Chromebooku (jednostki systemd i prawdziwy GitHub; sama logika sprawdzona testem);
- gniazdka Gosund SP6 (protokół Tuya 3.5);
- dźwięk;
- Shelly.
