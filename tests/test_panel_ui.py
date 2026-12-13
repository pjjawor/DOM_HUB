"""Test panelu w prawdziwej przegladarce (Playwright + Chrome) na udawanym sprzecie z panel_demo.
Klika jak palec: przelaczanie, tryby swiatla, minutnik, przesuwanie stron, edytor siatki i zapis ukladu.
Bez Playwrighta albo Chrome test sie pomija (kod 0), zeby nie blokowac testow na Chromebooku."""
import asyncio, json, os, shutil, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from playwright.async_api import async_playwright
except ImportError:
    print("POMINIETO: brak modulu playwright (pip install playwright)")
    sys.exit(0)
CHROME = os.environ.get("CHROME") or shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
if not CHROME:
    print("POMINIETO: brak przegladarki Chrome/Chromium")
    sys.exit(0)

import panel_demo  # noqa: E402

N = 0
SHOTS = Path(os.environ.get("SHOTS", "")) if os.environ.get("SHOTS") else None


def ok(cond, msg):
    global N
    if not cond:
        raise AssertionError(msg)
    N += 1


async def main():
    h, runner, d = await panel_demo.start(18620, days=3)
    url = "http://127.0.0.1:18620/"
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        pg = await b.new_page(viewport={"width": 1366, "height": 768}, has_touch=True)
        errs = []
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(url)
        await pg.wait_for_selector(".mod .dev-tile")
        ok(await pg.locator("#pages button").count() == 3, "3 strony")
        ok(await pg.locator(".mod").count() == 10, "10 modulow na stronie Dom")
        ok(await pg.locator(".mochi").count() == 1, "Mochi")
        ok("ROOM LED" in await pg.inner_text(".mod[data-mid=d-light]"), "modul swiatla znalazl zarowke (auto:bulb:0)")

        await pg.click(".dev-tile[data-id=bf_test_odkurzacz]")
        await pg.wait_for_selector("#cf-yes")
        ok(panel_demo.STATE["bf_test_odkurzacz"]["1"] is False, "gniazdko czeka na potwierdzenie")
        ok("Włączyć ODKURZACZ?" in await pg.inner_text("#modal-body"), "pytanie o gniazdko")
        await pg.click("#cf-yes")
        await pg.wait_for_timeout(600)
        ok(panel_demo.STATE["bf_test_odkurzacz"]["1"] is True, "po potwierdzeniu wlacza gniazdko")
        await pg.click(".dev-tile[data-id=bf_test_room_led]")
        await pg.wait_for_timeout(600)
        ok(await pg.locator("#modal:not([hidden])").count() == 0, "zarowka bez pytania")

        # przytrzymanie kafla lodowki -> szybkie ustawienia -> blokada
        tile = await pg.locator(".dev-tile[data-id=bf_test_lodowka]").bounding_box()
        await pg.mouse.move(tile["x"] + 30, tile["y"] + 20)
        await pg.mouse.down()
        await pg.wait_for_timeout(800)
        await pg.mouse.up()
        await pg.wait_for_selector("#modal-body select[data-a=protect]")
        ok("stałe zużycie" in await pg.inner_text("#modal-body"), "szybkie ustawienia gniazdka z moca")
        fr = panel_demo.STATE["bf_test_lodowka"]["1"]
        ok(await pg.locator("#modal:not([hidden])").count() == 1 and fr == panel_demo.STATE["bf_test_lodowka"]["1"],
           "przytrzymanie nie przelacza")
        await pg.select_option("#modal-body select[data-a=protect]", "lock")
        await pg.wait_for_timeout(700)
        ok(json.loads((d / "device_prefs.json").read_text())["bf_test_lodowka"]["protect"] == "lock", "blokada zapisana")
        await pg.click("#modal [data-close]")
        await pg.click(".dev-tile[data-id=bf_test_lodowka]")
        await pg.wait_for_timeout(500)
        ok("zablokowane" in await pg.inner_text("#toast") and panel_demo.STATE["bf_test_lodowka"]["1"] == fr,
           "zablokowana lodowka sie nie przelacza")
        ok("🔒" in await pg.inner_text(".dev-tile[data-id=bf_test_lodowka]"), "klodka na kaflu")
        await pg.click(".mod[data-mid=d-scenes] [data-p=film]")
        await pg.wait_for_timeout(600)
        led = panel_demo.STATE["bf_test_room_led"]
        ok(led["21"] == "colour" and led["20"] is True, f"tryb Film: {led}")
        await pg.click(".mod[data-mid=d-light] [data-p=cieple]")
        await pg.wait_for_timeout(600)
        ok(led["21"] == "white" and led["23"] == 0, f"tryb Cieple: {led}")
        await pg.click(".mod[data-mid=d-timer] [data-min='5']")
        await pg.wait_for_selector(".tm-item", timeout=3000)
        ok("5 min" in await pg.inner_text(".mod[data-mid=d-timer]"), "minutnik na liscie")
        if SHOTS:
            await pg.screenshot(path=str(SHOTS / "ui-dom.png"))

        # przesuniecie palcem w lewo -> strona Prad
        await pg.mouse.move(700, 600)
        await pg.mouse.down()
        await pg.mouse.move(450, 605, steps=5)
        await pg.mouse.up()
        await pg.wait_for_timeout(1500)
        ok(await pg.inner_text("#pages button.on") == "Prąd", "przesuniecie zmienia strone")
        painted = await pg.evaluate("""() => { const c = document.querySelector('canvas[data-chart]');
            const g = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
            let n = 0; for (let i = 0; i < g.length; i += 4) if (g[i + 1] > 150 && g[i] < 120) n++; return n; }""")
        ok(painted > 200, f"wykres narysowany ({painted} px)")
        ok("LODÓWKA" in await pg.inner_text(".mod[data-mid=p-list]"), "ranking urzadzen")
        if SHOTS:
            await pg.screenshot(path=str(SHOTS / "ui-prad.png"))

        # edytor: usun przycisk, przesun minutnik o 3 kolumny, dodaj notatke, zapisz
        await pg.click("#pages [data-page='0']")
        await pg.click("#btn-edit")
        await pg.wait_for_selector("body.editing")
        await pg.click(".mod[data-mid=d-off] [data-tool=del]")
        await pg.click("#cf-yes")
        ok(await pg.locator(".mod[data-mid=d-off]").count() == 0, "usunieto modul")
        box = await pg.locator(".mod[data-mid=d-timer]").bounding_box()
        cell = (await pg.locator("#grid").bounding_box())["width"] / 12
        await pg.mouse.move(box["x"] + 60, box["y"] + 40)
        await pg.mouse.down()
        await pg.mouse.move(box["x"] + 60 + cell * 3, box["y"] + 40, steps=8)
        await pg.mouse.up()
        await pg.click("[data-edit=add]")
        await pg.click(".types [data-type=note]")
        await pg.fill("#f_text", "Mleko, chleb")
        await pg.click("#form-ok")
        if SHOTS:
            await pg.screenshot(path=str(SHOTS / "ui-edytor.png"))
        await pg.click("[data-edit=save]")
        await pg.wait_for_function("!document.body.classList.contains('editing')")
        saved = json.loads((d / "panel.json").read_text(encoding="utf-8"))
        mods = {m["id"]: m for m in saved["pages"][0]["modules"]}
        ok("d-off" not in mods and mods["d-timer"]["x"] == 8, f"zapisany uklad: {mods.get('d-timer')}")
        note = [m for m in mods.values() if m["type"] == "note"]
        ok(note and note[0]["config"]["text"] == "Mleko, chleb" and (note[0]["x"], note[0]["y"]) == (5, 6), note)
        ok("Mleko, chleb" in await pg.inner_text("#grid"), "notatka widoczna")

        # aktualizacje: powiadomienie, lista zmian, zlecenie
        ok(await pg.locator("#btn-update:visible").count() == 0, "bez aktualizacji brak przycisku")
        await pg.evaluate("fetch('/api/update/check', {method: 'POST'})")
        await pg.wait_for_selector("#btn-update:visible", timeout=5000)
        ok("Dostępna aktualizacja" in await pg.inner_text("#toast"), "powiadomienie o aktualizacji")
        await pg.click("#btn-update")
        await pg.wait_for_selector("#up-go")
        body = await pg.inner_text("#modal-body")
        ok("Poprawka wykresu" in body and "testy na GitHubie przeszły" in body, "lista zmian i wynik testow")
        if SHOTS:
            await pg.screenshot(path=str(SHOTS / "ui-aktualizacje.png"))
        await pg.click("#up-go")
        await pg.wait_for_timeout(800)
        ok((d / "update.request").read_text().strip() == panel_demo.NEW_SHA, "zlecono aktualizacje")
        ok("Aktualizuję" in await pg.inner_text("#btn-update"), "przycisk pokazuje trwajaca aktualizacje")
        (d / "update.request").unlink()
        await pg.click("#modal [data-close]")

        # wyglad: motyw pixel art
        await pg.click("#btn-settings")
        await pg.click("[data-m=look]")
        await pg.click("[data-theme=pixel]")
        await pg.wait_for_timeout(600)
        font = await pg.evaluate("getComputedStyle(document.querySelector('.dev-name')).fontFamily")
        ok(await pg.evaluate("document.body.dataset.theme") == "pixel" and "Pixelify" in font, f"motyw pixel: {font}")
        ok(json.loads((d / "panel.json").read_text())["theme"]["preset"] == "pixel", "motyw zapisany")
        ok(await pg.locator(".mochi.px").count() == 1, "Mochi w pixel arcie")
        if SHOTS:
            await pg.screenshot(path=str(SHOTS / "ui-pixel.png"))
        await pg.click("#modal [data-close]")

        # wygaszacz z wiadomosciami i czytnik
        await pg.evaluate("sleep()")
        await pg.wait_for_selector(".saver.show .news-hero", timeout=5000)
        ok("Nowy tramwaj" in await pg.inner_text("#sv-news"), "wiadomosci na wygaszaczu")
        await pg.click(".news-hero")
        await pg.wait_for_selector("#reader.show")
        await pg.wait_for_function("document.querySelector('#reader-inner').innerText.includes('linii 10 i 12')", timeout=5000)
        ok(await pg.locator(".saver.show").count() == 0, "czytnik zamyka wygaszacz")
        await pg.click("#reader-close")
        ok(await pg.locator("#reader.show").count() == 0, "powrot do panelu")
        await pg.evaluate("sleep()")
        await pg.mouse.click(200, 400)
        await pg.wait_for_timeout(400)
        ok(await pg.locator(".saver.show").count() == 0, "dotyk poza wiadomoscia budzi panel")

        # slajdy wygaszacza: pogoda z animacja i prad co kilka wiadomosci
        kinds = await pg.evaluate("Array.from({length: 7}, (_, i) => slideKind(i)).join(',')")
        ok(kinds == "news,news,news,news,weather,news,energy", kinds)
        await pg.evaluate("S.forceSlide = 'weather'; sleep()")
        await pg.wait_for_selector(".saver.show .wx-scene .wx-drop")
        ok("Lekki deszcz" in await pg.inner_text("#sv-news"), "slajd pogody z deszczem")
        await pg.evaluate("S.forceSlide = 'energy'; renderSaver()")
        await pg.wait_for_selector(".saver.show .en-card")
        ok("kWh dziś" in await pg.inner_text("#sv-news"), "slajd pradu")
        await pg.evaluate("S.forceSlide = null; wake()")

        # noc: wygaszacz = zgaszony ekran (bez przewijania slajdow); koniec nocy w trakcie -> z powrotem wygaszacz
        sc = h.cfg["screen"]
        sc.update(night_start="00:00", night_end="23:59", saver_night_off=True)   # (prawie) cala doba = noc
        await h.broadcast(); await pg.wait_for_timeout(300)
        await pg.evaluate("sleep()")
        await pg.wait_for_timeout(300)
        dbg = (await pg.evaluate("[S.sleepMode, S.state.screen.night, S.state.screen.saver_night_off, document.querySelector('#saver').className]"),
               h.backlight.mode, h.backlight.asleep)
        ok(await pg.evaluate("S.sleepMode") == "off" and await pg.locator(".saver.show.dark").count() == 1
           and h.backlight.mode == "dim" and h.backlight.asleep, ("noc: zgaszony ekran zamiast wygaszacza", dbg))
        sc.update(night_start="23:59", night_end="23:59")
        await h.broadcast(); await pg.wait_for_timeout(400)
        ok(await pg.evaluate("S.sleepMode") == "news" and await pg.locator(".saver.show.dark").count() == 0
           and await pg.locator(".saver.show").count() == 1, "koniec nocy: wraca wygaszacz z wiadomosciami")
        await pg.evaluate("wake()")

        # wygaszacz po czasie BEZ dotyku, choc stan z uslugi przychodzi co chwile (dawniej kazdy stan odkladal wygaszanie)
        sc["idle_seconds"] = 3
        await pg.evaluate("touched(); wake(false)")
        t0 = asyncio.get_running_loop().time()
        for _ in range(12):
            await h.broadcast()
            await pg.wait_for_timeout(500)
            if await pg.locator(".saver.show").count():
                break
        took = asyncio.get_running_loop().time() - t0
        ok(await pg.locator(".saver.show").count() == 1 and 2.5 < took < 5, ("wygaszacz ruszyl mimo aktualizacji stanu", took))
        await pg.mouse.click(200, 400)
        await pg.wait_for_timeout(400)
        ok(await pg.locator(".saver.show").count() == 0, "dotyk budzi")
        await pg.wait_for_timeout(1500)
        await h.broadcast(); await pg.wait_for_timeout(300)
        ok(await pg.locator(".saver.show").count() == 0, "dotyk liczy czas od nowa")
        await pg.click("#btn-settings")                 # zostawione okno ustawien nie trzyma ekranu
        await pg.wait_for_timeout(3600)
        ok(await pg.locator(".saver.show").count() == 1 and await pg.locator("#modal:not([hidden])").count() == 0,
           "otwarte okno nie blokuje wygaszacza")
        sc["idle_seconds"] = 0
        await pg.evaluate("wake()")
        await h.broadcast(); await pg.wait_for_timeout(300)

        # klawiatura i touchpad
        await pg.click("#btn-settings")
        await pg.click("[data-m=input]")
        await pg.wait_for_selector("[data-inp]")
        ok(await pg.locator("[data-inp]").count() == 2, "ekran dotykowy bez przelacznika")
        await pg.click("[data-inp='AT Translated Set 2 keyboard']")
        await pg.click("#inp-save")
        await pg.wait_for_timeout(600)
        ok(panel_demo.XINPUT["AT Translated Set 2 keyboard"][1] is False and panel_demo.XINPUT["Elan Touchpad"][1] is True,
           "klawiatura wylaczona z panelu")
        # wylaczona klawiatura (w xinput "floating slave") nie moze zniknac z ustawien - wlaczamy ja z powrotem
        await pg.click("#btn-settings")
        await pg.click("[data-m=input]")
        await pg.wait_for_selector("[data-inp]")
        ok(await pg.locator("[data-inp]").count() == 2 and await pg.locator("[data-inp='AT Translated Set 2 keyboard']").count() == 1,
           "wylaczona klawiatura dalej na liscie")
        await pg.click("[data-inp='AT Translated Set 2 keyboard']")
        await pg.click("#inp-save")
        await pg.wait_for_timeout(600)
        ok(panel_demo.XINPUT["AT Translated Set 2 keyboard"][1] is True, "klawiatura wlaczona z powrotem")

        await pg.click("#btn-settings")
        await pg.click("[data-m=screen]")
        await pg.wait_for_selector("#f_idle_seconds")
        await pg.fill("#f_saver_weather_every", "2")
        await pg.fill("#f_idle_seconds", "240")
        # duze przyciski pod palec: -/+ (krok 10 s), gotowe wartosci, godziny nocy
        st_b = await pg.locator(".step .st-b[data-for=f_idle_seconds]").first.bounding_box()
        ok(st_b["width"] >= 56 and st_b["height"] >= 52, ("przycisk -/+ wielkosci palca", st_b))
        await pg.locator(".st-b[data-for=f_idle_seconds][data-st='10']").tap()
        ok(await pg.input_value("#f_idle_seconds") == "250", "plus: +10 s")
        await pg.locator(".st-b[data-for=f_idle_seconds][data-st='-10']").tap()
        await pg.locator(".st-b[data-for=f_idle_seconds][data-st='-10']").tap()
        ok(await pg.input_value("#f_idle_seconds") == "230", "minus: -10 s")
        await pg.locator(".pv[data-for=f_idle_seconds][data-pv='300']").tap()
        ok(await pg.input_value("#f_idle_seconds") == "300" and await pg.locator(".pv.on[data-pv='300']").count() == 1, "gotowe: 5 min")
        await pg.locator(".st-b[data-for=f_brightness_day][data-st='5']").tap()
        bd = int(await pg.input_value("#f_brightness_day"))
        ok(bd % 5 == 0, ("jasnosc co 5%", bd))
        before = await pg.input_value("#f_night_start")
        await pg.locator(".tstep[data-time=f_night_start] [data-th='1']").tap()
        await pg.locator(".tstep[data-time=f_night_start] [data-tm='5']").tap()
        after = await pg.input_value("#f_night_start")
        bh, bm = map(int, before.split(":"))
        exp = (bh * 60 + bm + 60) // 5 * 5 + 5
        ok(after == f"{exp // 60 % 24:02d}:{exp % 60:02d}", ("godzina +1 h i +5 min", before, after))
        ok(await pg.inner_text(".tstep[data-time=f_night_start] .hh") == after[:2], "godzina na ekranie")
        await pg.locator(".st-b[data-for=f_saver_energy_every][data-st='1']").first.tap()
        await pg.click("#form-ok")
        await pg.wait_for_timeout(500)
        cfgt = (d / "config.toml").read_text(encoding="utf-8")
        ok("idle_seconds = 300" in cfgt and "saver_weather_every = 2" in cfgt and f'night_start = "{after}"' in cfgt,
           ("ustawienia zapisane", cfgt[:400]))

        # dodawanie urzadzen: sejf z pliku na Dysku, haslo z klawiatury ekranowej, szukanie
        async def osk_type(text):
            for ch in text:
                if ch == "-":
                    await pg.click("#osk [data-k=layer]")
                    await pg.click("#osk [data-k='-']")
                    await pg.click("#osk [data-k=layer]")
                else:
                    await pg.click(f"#osk [data-k='{ch}']")
        await pg.click("#btn-settings")
        await pg.click("[data-m=tuya]")
        await pg.wait_for_selector("[data-src=drive]")
        ok(await pg.locator(".tuya-src button:not([disabled])").count() == 3, "trzy zrodla danych chmury")
        if SHOTS: await pg.screenshot(path=str(SHOTS / "tuya-src.png"))
        await pg.click("[data-src=drive]")
        await pg.wait_for_selector("#osk .osk-row")
        await osk_type("dlugie-haslo")
        await pg.click("#osk [data-k=next]")
        ok(await pg.evaluate("document.activeElement.id !== 'tc_pw2' && S.oskTarget.id") == "tc_pw2", "dalej -> drugie pole")
        await osk_type("dlugie-haslo")
        ok(await pg.input_value("#tc_pw") == "dlugie-haslo" and await pg.input_value("#tc_pw2") == "dlugie-haslo",
           "haslo wpisane klawiatura ekranowa")
        await pg.click("[data-eye=tc_pw]")
        ok(await pg.get_attribute("#tc_pw", "type") == "text", "podglad hasla")
        if SHOTS: await pg.screenshot(path=str(SHOTS / "tuya-setup.png"))
        ok(await pg.is_checked("#tc_auto"), "automatyczne dodawanie domyslnie zaznaczone")
        await pg.click("#tc_auto")                 # najpierw sciezka z haslem (automat wlaczymy pozniej)
        await pg.click("#tc-save")
        await pg.wait_for_selector("#tc-sync")
        ok("Sejf zapisany (dane z pliku secrets.txt)" in await pg.inner_text("#modal-body"), "sejf zapisany z pliku")
        await pg.click("#tc-sync")
        await pg.wait_for_selector(".err-box")
        ok("Wpisz hasło" in await pg.inner_text("#tuya-msg"), "bez hasla nie szuka")
        await osk_type("zle-haslo-xx")
        await pg.click("#tc-sync")
        await pg.wait_for_function("document.querySelector('#tuya-msg').innerText.includes('Złe hasło')")
        # przegladarka loguje odpowiedz 403 (zle haslo) jako blad zasobu - to oczekiwane
        errs[:] = [e for e in errs if "status of 403" not in e]
        await pg.click("#osk [data-k=clear]")
        await osk_type("dlugie-haslo")
        await pg.click("#osk [data-k=next]")   # dalej na ostatnim polu = Szukaj
        await pg.wait_for_selector("#tc-prefs", timeout=20000)
        txt = await pg.inner_text("#modal-body")
        ok("Dodano 1" in txt and "Lampka nocna" in txt and "192.168.1.77" in txt, txt)
        if SHOTS: await pg.screenshot(path=str(SHOTS / "tuya-result.png"))
        await pg.click("[data-close]")
        await pg.wait_for_timeout(500)
        ok(h.devices.devices.get("bf_test_nowa_lampka") is not None, "nowa lampka w usludze")

        # wlaczenie automatycznego dodawania: haslo raz, potem bez hasla
        await pg.click("#btn-settings")
        await pg.click("[data-m=tuya]")
        await pg.wait_for_selector("#tc_auto")
        ok(not await pg.is_checked("#tc_auto"), "w widoku z haslem automat odznaczony")
        await pg.click("#tc_auto")
        await pg.click("#tc_pw")
        await osk_type("dlugie-haslo")
        await pg.click("#tc-sync")
        await pg.wait_for_selector("[data-close]")
        await pg.wait_for_timeout(300)
        ok(h.tuya.auto_ready(), "automat wlaczony haslem z panelu")
        await pg.click("#modal [data-close]")
        await h.broadcast(); await pg.wait_for_timeout(300)
        await pg.click("#btn-settings")
        ok("automatycznie po sparowaniu" in await pg.inner_text("[data-m=tuya]"), "menu: automatycznie")
        await pg.click("[data-m=tuya]")
        await pg.wait_for_selector("#tc-auto-off")
        txt = await pg.inner_text("#modal-body")
        ok("Automatyczne dodawanie jest włączone" in txt and await pg.locator("#tc_pw").count() == 0, "widok bez hasla")
        if SHOTS: await pg.screenshot(path=str(SHOTS / "tuya-auto.png"))
        await pg.click("#tc-sync")                 # "Szukaj teraz" bez hasla
        await pg.wait_for_selector("#modal-body .stat", timeout=20000)
        await pg.wait_for_timeout(300)
        ok("Wpisz hasło" not in await pg.inner_text("#modal-body") and "Urządzeń razem" in await pg.inner_text("#modal-body"),
           "szukanie teraz bez hasla")
        await pg.click("#modal [data-close]")
        await pg.click("#btn-settings")
        await pg.click("[data-m=tuya]")
        await pg.wait_for_selector("#tc-auto-off")
        await pg.click("#tc-auto-off")
        await pg.wait_for_selector("#tc_pw")
        ok(not h.tuya.auto_ready() and "wyłączone" in await pg.inner_text("#modal-body"), "wylaczenie automatu")
        await pg.click("#modal [data-close]")

        # asystent: wybor dostawcy kafelkami, brak klucza widoczny
        await pg.click("#btn-settings")
        if SHOTS: await pg.screenshot(path=str(SHOTS / "menu.png"))
        await pg.click("[data-m=assistant]")
        await pg.wait_for_selector("[data-prov=gemini]")
        ok("Brak klucza" in await pg.inner_text("[data-prov=gemini]"), "Gemini bez klucza oznaczone")
        await pg.click("[data-prov=local]")
        if SHOTS: await pg.screenshot(path=str(SHOTS / "assistant.png"))
        await pg.click("#as-save")
        await pg.wait_for_timeout(500)
        ok('provider = "local"' in (d / "config.toml").read_text(encoding="utf-8"), "dostawca zapisany")
        # glos: slowa budzace i sprzet
        await pg.click("#btn-settings")
        await pg.click("[data-m=voice]")
        await pg.wait_for_selector("[data-wake='hej mochi']")
        ok(await pg.is_checked("[data-wake='hej mochi']") and await pg.is_checked("[data-wake='hej domu']")
           and not await pg.is_checked("[data-wake='komputer']"), "domyslnie Hej Mochi i Hej domu")
        await pg.click("[data-wake='hej domu']")
        await pg.fill("#vo-own", "Hej Panelu")
        if SHOTS: await pg.screenshot(path=str(SHOTS / "voice.png"))
        await pg.click("#vo-save")
        await pg.wait_for_selector(".ok-box")
        cfgt = (d / "config.toml").read_text(encoding="utf-8")
        ok('wake_words = ["hej mochi", "hej panelu"]' in cfgt, cfgt[cfgt.find("wake_words"):][:60])
        ok(await pg.is_checked("[data-wake='hej panelu']"), "wlasne slowo widoczne po zapisie")
        await pg.click("[data-close]")
        ok(not errs, f"bledy w konsoli: {errs}")
        await b.close()
    await runner.cleanup()


asyncio.run(main())
print(f"TEST PANELU W PRZEGLADARCE OK: {N} sprawdzen")
