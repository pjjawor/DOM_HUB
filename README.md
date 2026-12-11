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
wget -qO- pjjawor.github.io/DOM_HUB/i | sudo sh
```

To samo dłużej (gdyby krótki adres nie działał):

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

Pod ⚙ są ustawienia (zapisują się w `config.toml` albo w układzie panelu):

| Pozycja | Co ustawisz |
|---|---|
| Wygląd | motyw: Grafit, Czerń OLED, Jasny, **Pixel art**, Neon, Pastel, Terminal; kolor akcentu; czcionka (m.in. Pixelify Sans, VT323, Press Start 2P, Nunito); rozmiar całego panelu; zaokrąglenie rogów. Każdy moduł ma też własny rozmiar tekstu, kolor i tło (✎ na module → Wygląd modułu). |
| Ekran i wygaszacz | jasność w dzień i w nocy, godziny nocy, czas do wygaszenia; wygaszacz: **zegar i wiadomości z Poznania**, duży zegar, zegar z Mochi albo czarny ekran |
| Dźwięk i powiadomienia | głośność z testem, odpowiedzi asystenta na głos, dźwięk minutnika, dźwięk powiadomień (domyślnie wyłączony), ciche godziny |
| Klawiatura i touchpad | wyłączenie klawiatury i touchpada, żeby obsługiwać tylko dotykiem (ekranu dotykowego nie da się wyłączyć) |
| Asystent | lokalne polecenia, Claude albo Gemini; przykłady poleceń |
| Urządzenia i ochrona | nazwa i pokój urządzenia (dla głosu: „zgaś światło w pokoju”), ochrona przed przypadkowym przełączeniem |

**Wygaszacz z wiadomościami:** po czasie bezczynności panel pokazuje zegar, pogodę i nagłówki ze zdjęciami (domyślnie epoznan.pl i Radio Poznań; kanały RSS zmienisz w `[news]`). Dotknięcie wiadomości otwiera artykuł na cały ekran: sam tekst i zdjęcia, bez reklam. „✕ Wróć” zamyka artykuł, a dotknięcie poza wiadomościami budzi panel. W nocy ekran się wyłącza (da się to zmienić). Te same wiadomości pokazuje moduł „Wiadomości”.

**Klawiatura w trybie tabletu:** Yoga 11e nie mówi Linuksowi, że ekran jest obrócony, więc klawiatura pod spodem dalej działa. W ⚙ → Klawiatura i touchpad wyłączysz ją (i touchpad) na stałe. Tryb „automatycznie” działa tylko, gdy Chromebook ma czujnik kąta zawiasu (sprawdzisz w tym samym oknie). Awaryjnie z komputera: `hubctl edit`, sekcja `[input]`.
Złotówki liczy tylko arkusz Google; panel pokazuje W i kWh.

Własna grafika Mochi: `hubctl mascot /folder` z plikami `idle`, `happy`, `listening`, `thinking`, `speaking`, `sleep` (`.png`, `.gif`, `.webp` albo `.svg`; wystarczy `idle`).

## Dostęp z komputera (i później z telefonu)

Panel da się otworzyć z komputera w sieci domowej:

```bash
hubctl remote-password   # hasło, min. 12 znaków
hubctl remote-on         # port 8443, HTTPS, własny certyfikat
```

Potem w przeglądarce `https://IP-CHROMEBOOKA:8443`. Kiosk na Chromebooku dalej działa bez hasła. Port zdalny ma logowanie, blokadę po złych hasłach, listę dozwolonych sieci i wylogowanie urządzeń (⚙ → Dostęp zdalny). Spoza domu: przez VPN (Tailscale albo WireGuard), bez otwierania portów na routerze. Ta część jest przygotowana, ale jeszcze niewłączona. Szczegóły: [docs/ZDALNY-DOSTEP.md](docs/ZDALNY-DOSTEP.md).

## Asystent głosowy

Polecenia rozumiane **lokalnie** (bez internetu, za darmo, od razu):

| Przykład | Co robi |
|---|---|
| „zgaś światło w pokoju”, „ustaw ciepłe światło na 40 procent”, „włącz tryb film”, „ustaw czerwone światło” | światła wg nazwy albo pokoju; gniazdka tylko wymienione z nazwy |
| „ile prądu zużyłem dzisiaj”, „ile teraz pobiera lodówka” | kWh i moc z bazy na Chromebooku |
| „ile w tym miesiącu kosztowała lodówka”, „ile pieniędzy zabrał piekarnik w tym tygodniu” | mówi „Chwileczkę, sprawdzam koszty w arkuszu” i pyta arkusz Google (złotówki liczy cennik w arkuszu) |
| „ustaw minutnik na 10 minut”, „co jest włączone”, „jaka jest pogoda” | minutnik, stan, pogoda |

Pytania, których lokalny parser nie rozumie, mogą trafić do modelu językowego:
- **Claude** (zalecane): `hubctl assistant-key` i wklejony klucz z console.anthropic.com. API jest płatne za użycie, osobno od abonamentu claude.ai. Domyślny model to Claude Haiku 5.5 (0,10 USD za milion tokenów wejścia i 0,50 USD za milion wyjścia); kilkadziesiąt pytań dziennie to grosze miesięcznie. Model sam wywołuje narzędzia: listę urządzeń, przełączanie (z poszanowaniem blokad), zużycie, koszty z arkusza i minutnik.
- **Gemini**: klucz w `[gemini]` (darmowy limit, ale dane z darmowego planu Google może wykorzystywać).
- Bez klucza działają tylko polecenia lokalne.

Gdy odpowiedź zajmuje dłużej niż ok. 2 s, asystent najpierw mówi „Chwileczkę, sprawdzam.”.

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
| `hubctl assistant-key` / `hubctl assistant-off` | klucz Claude API / tylko lokalne polecenia |
| `hubctl remote-password`, `remote-on`, `remote-off`, `remote-status`, `remote-token`, `remote-revoke` | dostęp z innych urządzeń |

## Testy

Przy każdym pushu GitHub Actions uruchamia testy kolektora (`tests/test_energy.py`), całej usługi z udawanymi gniazdkami (`tests/test_hub.py`), panelu przez API (`tests/test_panel.py`), aktualizacji z powrotem do poprzedniej wersji (`tests/test_update_runner.py`) i w prawdziwym Chrome (`tests/test_panel_ui.py`: klikanie, przesuwanie stron, edytor), Apps Script na atrapie arkusza oraz składni skryptów.

Podgląd panelu bez Chromebooka: `python -I tests/panel_demo.py`, potem http://127.0.0.1:18600 (udawane urządzenia i 7 dni historii prądu).

Na prawdziwym sprzęcie **jeszcze niesprawdzone**:
- instalator;
- nowy panel na ekranie dotykowym Chromebooka (sprawdzony w Chrome 1366×768 z symulowanym dotykiem);
- sterowanie kolorem i barwą żarówki ROOM LED;
- wyłączanie klawiatury i touchpada (xinput w kiosku) oraz czujnik kąta zawiasu;
- głośność (wpctl/amixer) i dźwięki;
- prawdziwe kanały RSS i czytnik na prawdziwych stronach (sprawdzone na atrapie; format epoznan.pl zgodny z prawdziwym kanałem);
- aktualizacja z panelu na Chromebooku (jednostki systemd i prawdziwy GitHub; sama logika sprawdzona testem);
- gniazdka Gosund SP6 (protokół Tuya 3.5);
- dźwięk;
- Shelly.
