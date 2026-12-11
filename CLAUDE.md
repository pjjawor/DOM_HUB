# DomHub - zasady pracy w tym repo

- Repo jest PUBLICZNE. Nigdy nie commituj sekretow: devices.json (klucze Tuya), config.toml, hasel Wi-Fi,
  klucza Gemini, sheet_secret. Sekrety zyja tylko na Chromebooku w /etc/domhub. Pilnuje tego .gitignore i CI.
- Kopia kluczy Tuya: osobny arkusz Google "DomHub - klucze" z wlasnym Apps Script i wlasnym tajnym kluczem.
  Nigdy w glownym arkuszu z kosztami (ten bywa udostepniany i czyta go Claude). Claude nie czyta arkusza kluczy.
- Stan projektu, decyzje i architektura: plik 00-ustalenia-projektu.md w projekcie claude.ai
  "DomHub - Chromebook i zuzycie pradu". Kontrakt paczki do Apps Script: KOLEKTOR.md.
- Zasady: Chromebook mierzy (parametry fizyczne), arkusz Google interpretuje (zlotowki). Bez dodatkowego serwera.
- Przed commitem: python -I tests/test_energy.py && python -I tests/test_hub.py && python -I tests/test_devices_sp6.py && python -I tests/test_panel.py && python -I tests/test_assistant.py && python -I tests/test_remote.py && python -I tests/test_panel_ui.py && sudo python3 -I tests/test_update_runner.py ; bash -n na skryptach.
  Te same testy uruchamia GitHub Actions (.github/workflows/testy.yml) przy kazdym pushu.
- Komunikaty i komentarze po polsku bez ogonkow w kodzie (konsola Chromebooka), interfejs panelu z ogonkami.
- Mow wprost, co jest przetestowane, a co nie (prawdziwy sprzet: Chromebook Lenovo Yoga 11e, gniazdka Gosund SP6 Tuya 3.5).
- Panel: uklad w /var/lib/domhub/panel.json (domyslny app/web/default_panel.json), modul = wpis w MODULES w app/web/panel.js.
  Podglad na udawanym sprzecie: python -I tests/panel_demo.py -> http://127.0.0.1:18600
- Aktualizacje: panel -> /var/lib/domhub/update.request -> domhub-update.path (root) -> update-runner.sh
  (testy na Chromebooku, instalacja, kontrola uslugi, powrot do poprzedniej wersji). Auto tylko z zielonym CI.
- Asystent: intents.py (lokalnie, za darmo) -> assistant.py (kWh z bazy, zl tylko z arkusza: akcja "koszt" w odbior.gs)
  -> opcjonalnie Claude API z narzedziami (assistant.TOOLS). Klucz tylko w /etc/domhub/config.toml (hubctl assistant-key).
- Wyglad: motywy w panel.css (body[data-theme]), czcionki OFL w app/web/fonts; motyw zapisany w panel.json -> theme.
- Dostep zdalny: osobny port [remote] (8443, HTTPS, logowanie); kiosk 127.0.0.1:8080 bez hasla. O logowaniu decyduje
  port, nie IP. Haslo tylko jako skrot scrypt. Opis: docs/ZDALNY-DOSTEP.md. Krotka instalacja: docs/i (GitHub Pages).
