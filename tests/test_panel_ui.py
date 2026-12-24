"""Test panelu w prawdziwej przegladarce (Playwright + Chrome) na udawanym sprzecie z panel_demo.
Klika jak palec: przelaczanie, tryby swiatla, minutnik, przesuwanie stron, edytor siatki i zapis ukladu.
Bez Playwrighta albo Chrome test sie pomija (kod 0), zeby nie blokowac testow na Chromebooku."""
import asyncio
import types
import json, os, shutil, sys, time
from datetime import datetime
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


# Rozpoznawanie i synteza mowy w telefonie (Google) - atrapy sterowane z testu (window.__srScript)
PHONE_VOICE_MOCK = """
window.__said = []; window.__sr = []; window.__srScript = []; window.__srTrack = [];
class FakeSR {
  constructor() { window.__sr.push(this); }
  start(track) {
    window.__srTrack.push(!!track);
    const sc = window.__srScript.shift() || {r: [], e: 'no-speech'};
    setTimeout(() => {
      this.onstart && this.onstart();
      setTimeout(() => {
        if (sc.r.length) {
          const res = sc.r.map(([t, f]) => Object.assign([{transcript: t}], {isFinal: f}));
          this.onresult && this.onresult({results: res});
        }
        if (sc.e) this.onerror && this.onerror({error: sc.e});
        setTimeout(() => this.onend && this.onend(), 30);
      }, 80);
    }, 30);
  }
  stop() {} abort() {}
}
window.SpeechRecognition = window.webkitSpeechRecognition = FakeSR;
Object.defineProperty(window, 'speechSynthesis', {value: {
  speak(u) { if (u.text) { window.__said.push(u.text); setTimeout(() => u.onend && u.onend(), 60); } },
  cancel() {}, getVoices() { return [{lang: 'pl-PL', name: 'Polski'}]; }, onvoiceschanged: null}});
"""


async def setLightsOn(h, on):
    for e in h.devices.entities():
        if e["kind"] == "bulb":
            await h.devices.set(e["id"], on=on)


async def main():
    h, runner, d = await panel_demo.start(18620, days=3)
    url = "http://127.0.0.1:18620/"
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME, args=["--no-sandbox", "--use-fake-ui-for-media-stream",
                                                                   "--use-fake-device-for-media-stream"])
        pg = await b.new_page(viewport={"width": 1366, "height": 768}, has_touch=True)

        async def settings_menu():
            """⚙ od nowa: po "Zastosuj" ekran ustawien wraca do listy (Wstecz), wiec najpierw zamykamy okno."""
            await pg.evaluate("if (!document.getElementById('modal').hidden) closeModal()")
            await pg.click("#btn-settings")
        errs = []
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await panel_demo.open_panel(pg, url)
        await pg.wait_for_selector(".mod .dev-tile")
        ok(await pg.locator("#pages button").count() == 4, "4 strony (Dom, Centrum, Prad, Narzedzia)")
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
        await pg.wait_for_selector("#dp-prot")
        ok("stałe zużycie" in await pg.inner_text("#modal-body"), "szybkie ustawienia gniazdka z moca")
        fr = panel_demo.STATE["bf_test_lodowka"]["1"]
        ok(await pg.locator("#modal:not([hidden])").count() == 1 and fr == panel_demo.STATE["bf_test_lodowka"]["1"],
           "przytrzymanie nie przelacza")
        ok(await pg.input_value("#dp-name") == "LODÓWKA", "nazwa w oknie urzadzenia")
        await pg.select_option("#dp-prot", "lock")
        await pg.click("#dp-save")
        await pg.wait_for_timeout(700)
        ok(json.loads((d / "device_prefs.json").read_text())["bf_test_lodowka"]["protect"] == "lock", "blokada zapisana")
        ok(await pg.locator("#modal:not([hidden])").count() == 0, "zapis zamyka okno urzadzenia")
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
        # w miejscu bez przyciskow (zegar) - przycisk pod palcem nie przesuwa strony
        await pg.mouse.move(400, 130)
        await pg.mouse.down()
        await pg.mouse.move(150, 135, steps=5)
        await pg.mouse.up()
        await pg.wait_for_timeout(1500)
        ok(await pg.inner_text("#pages button.on") == "Centrum", "przesuniecie zmienia strone")
        await pg.click("#pages [data-page='2']")
        await pg.wait_for_timeout(1200)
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
        await settings_menu()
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
               h.screen.backlight.mode, h.screen.backlight.asleep)
        ok(await pg.evaluate("S.sleepMode") == "off" and await pg.locator(".saver.show.dark").count() == 1
           and h.screen.backlight.mode == "dim" and h.screen.backlight.asleep, ("noc: zgaszony ekran zamiast wygaszacza", dbg))
        run = "document.getAnimations().filter(a => a.playState === 'running' && a.effect.getTiming().iterations === Infinity).length"
        ok(await pg.evaluate(run) == 0, "zgaszony ekran: zadna animacja nie dziala w tle")
        sc.update(night_start="23:59", night_end="23:59")
        await h.broadcast(); await pg.wait_for_timeout(400)
        ok(await pg.evaluate("[...document.querySelectorAll('.stage *')].flatMap(e => e.getAnimations()).filter(a => a.playState === 'running').length") == 0,
           "wygaszacz: animacje zaslonietego panelu stoja")
        ok(await pg.evaluate("S.sleepMode") == "news" and await pg.locator(".saver.show.dark").count() == 0
           and await pg.locator(".saver.show").count() == 1, "koniec nocy: wraca wygaszacz z wiadomosciami")
        await pg.evaluate("wake()")
        await pg.wait_for_timeout(100)
        ok(await pg.evaluate("document.body.classList.contains('covered') || document.body.classList.contains('screen-off')") is False, "po dotyku animacje znow dzialaja")

        # Mochi stoi w spoczynku (ciagly ruch bral ok. 40% rdzenia Chromebooka), rusza sie przy reakcji, mruga raz na 20 s
        mochi = """(px) => { const box = document.createElement('div'); box.innerHTML = px ? MOCHI_PIXEL : MOCHI_SVG; document.body.appendChild(box);
          const el = box.firstChild, n = (s) => { el.dataset.s = s; return el.getAnimations({subtree: true}).filter((a) => a.effect.getTiming().iterations === Infinity).length; };
          const r = {}; for (const s of ['idle', 'sleep', 'happy', 'listening', 'thinking', 'speaking']) r[s] = n(s);
          el.dataset.s = 'idle'; mochiBlink(); r.blink = el.classList.contains('blinks');
          return new Promise((done) => setTimeout(() => { r.after = el.classList.contains('blinks'); box.remove(); done(r); }, 500)); }"""
        for px in (False, True):
            r = await pg.evaluate(mochi, px)
            ok(r["idle"] == r["sleep"] == r["happy"] == 0 and min(r["listening"], r["thinking"], r["speaking"]) >= 1, ("Mochi rusza sie tylko przy reakcji", px, r))
            ok(r["blink"] and not r["after"], ("mrugniecie jest krotkie", px, r))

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

        # wygaszacz przez saver_minutes, potem ekran calkowicie wylaczony (DPMS na atrapie), dotyk budzi
        sc["saver_minutes"] = 0.03                     # ok. 1,8 s
        sc["off_method"] = "display_off"
        await h.broadcast(); await pg.wait_for_timeout(300)
        h.xset_calls.clear()
        await pg.evaluate("sleep()")
        await pg.wait_for_timeout(600)
        ok(await pg.locator(".saver.show").count() == 1 and h.screen.backlight.mode == "dim", "najpierw wygaszacz")
        await pg.wait_for_timeout(2000)
        ok(await pg.locator(".saver.show.dark.blank").count() == 1 and await pg.evaluate("S.dark") and h.screen.backlight.mode == "off"
           and h.xset_calls == ["dpms force off"], ("po czasie wygaszacza ekran wylaczony", h.screen.backlight.mode, h.xset_calls))
        await h.broadcast(); await pg.wait_for_timeout(300)
        ok(await pg.locator(".saver.show.blank").count() == 1, "aktualizacja stanu nie wlacza wygaszacza z powrotem")
        await pg.mouse.click(200, 400)
        await pg.wait_for_timeout(400)
        ok(await pg.locator(".saver.show").count() == 0 and h.screen.backlight.mode == "on" and h.xset_calls[-2:] == ["dpms force on", "-dpms"],
           ("dotyk budzi wylaczony ekran", h.xset_calls))
        sc["saver_minutes"] = 10

        # obecnosc: telefon znika -> ekran wylaczony; wraca -> wygaszacz
        nb = h.presence.nb
        nb.rows = [{"ip": "192.168.1.20", "mac": "da:a1:19:00:00:01", "state": "REACHABLE"}]
        h.cfg["presence"]["phones"] = ["Pixel|da:a1:19:00:00:01"]
        await h.occupancy.tick(); await h.broadcast(); await pg.wait_for_timeout(300)
        ok(await pg.locator(".saver.show").count() == 0 and h.presence.state["home"], "telefon w sieci: panel dziala")
        h.presence.seen["da:a1:19:00:00:01"]["ts"] = time.time() - 20 * 60
        h.presence.last_touch = 0
        nb.rows[0]["state"] = "FAILED"
        await h.occupancy.tick(); await pg.wait_for_timeout(500)
        ok(await pg.locator(".saver.show.blank").count() == 1 and h.screen.backlight.mode == "off", "wyjscie z domu: ekran wylaczony od razu")
        await pg.evaluate("sleep()")              # nawet wygaszacz z licznika nie zapala ekranu
        await pg.wait_for_timeout(300)
        ok(await pg.evaluate("S.sleepMode") == "off" and h.screen.backlight.mode == "off", "przy nieobecnosci wygaszacz = wylaczony ekran")
        nb.rows[0]["state"] = "REACHABLE"
        await h.occupancy.tick(); await pg.wait_for_timeout(500)
        ok(await pg.locator(".saver.show").count() == 1 and await pg.locator(".saver.show.dark").count() == 0
           and h.screen.backlight.mode == "dim", "powrot: wygaszacz z wiadomosciami")
        await pg.evaluate("wake()")
        await pg.wait_for_timeout(200)

        # okno "Obecnosc w domu": wybor telefonu z sieci, harmonogram, zapis
        nb.rows.append({"ip": "192.168.1.31", "mac": "6e:11:22:33:44:55", "state": "REACHABLE"})
        await settings_menu()
        await pg.click("[data-m=presence]")
        await pg.wait_for_selector("#pr-save")
        ok("Ktoś jest w domu" in await pg.inner_text("#modal-body"), "stan obecnosci w oknie")
        await pg.click("#pr-scan")
        await pg.wait_for_selector("[data-pick='6e:11:22:33:44:55']")
        await pg.click("[data-pick='6e:11:22:33:44:55']")
        ok(await pg.locator("[data-prdel]").count() == 2, "drugi telefon dodany z listy")
        await pg.click("#pr-sadd")
        await pg.wait_for_selector(".pr-rule")
        await pg.click(".pr-rule [data-rd='5']")          # odznacz piatek
        await pg.click("#pr-save")
        await pg.wait_for_timeout(500)
        pc = h.cfg["presence"]
        ok(len(pc["phones"]) == 2 and pc["schedule"] == ["1-4 07:30-16:00"], ("zapis z okna obecnosci", pc["phones"], pc["schedule"]))
        h.cfg["presence"].update(phones=[], schedule=[])
        h.presence.evaluate(); await h.broadcast(); await pg.wait_for_timeout(300)

        # wiadomosci: filtr przykrych w oknie zrodel
        await settings_menu()
        await pg.click("[data-m=news]")
        await pg.wait_for_selector("#ns-sad")
        ok(await pg.is_checked("#ns-sad") and await pg.is_checked("[data-src=spidersweb]"), "domyslnie: bez przykrych, z technologiami")
        await pg.fill("#ns-words", "remont, utrudnienia")
        await pg.click("#ns-save")
        await pg.wait_for_timeout(500)
        ok(h.cfg["news"]["sad_words"] == ["remont", "utrudnienia"] and h.cfg["news"]["hide_sad"] is True, h.cfg["news"].get("sad_words"))

        # szybkie komendy w ⚙
        await settings_menu()
        await pg.click("[data-m=cmds]")
        await pg.wait_for_selector("[data-cmd=disk]")
        await pg.click("[data-cmd=disk]")
        await pg.wait_for_selector("#cmd-out")
        ok("Filesystem" in await pg.inner_text("#cmd-out") or "System plików" in await pg.inner_text("#cmd-out"), "komenda z panelu: df")
        await pg.click("#modal-foot [data-close]")

        # klawiatura i touchpad
        await settings_menu()
        await pg.click("[data-m=input]")
        await pg.wait_for_selector("[data-inp]")
        ok(await pg.locator("[data-inp]").count() == 2, "ekran dotykowy bez przelacznika")
        await pg.click("[data-inp='AT Translated Set 2 keyboard']")
        await pg.click("#inp-save")
        await pg.wait_for_timeout(600)
        ok(panel_demo.XINPUT["AT Translated Set 2 keyboard"][1] is False and panel_demo.XINPUT["Elan Touchpad"][1] is True,
           "klawiatura wylaczona z panelu")
        # wylaczona klawiatura (w xinput "floating slave") nie moze zniknac z ustawien - wlaczamy ja z powrotem
        await settings_menu()
        await pg.click("[data-m=input]")
        await pg.wait_for_selector("[data-inp]")
        ok(await pg.locator("[data-inp]").count() == 2 and await pg.locator("[data-inp='AT Translated Set 2 keyboard']").count() == 1,
           "wylaczona klawiatura dalej na liscie")
        await pg.click("[data-inp='AT Translated Set 2 keyboard']")
        await pg.click("#inp-save")
        await pg.wait_for_timeout(600)
        ok(panel_demo.XINPUT["AT Translated Set 2 keyboard"][1] is True, "klawiatura wlaczona z powrotem")

        await settings_menu()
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
        await settings_menu()
        await pg.click("[data-m=tuya]")
        await pg.wait_for_selector("[data-way=qr]")
        ok("Zalecane" in await pg.inner_text("[data-way=qr]"), "najpierw wybor drogi: aplikacja (zalecana) albo projekt")
        await pg.click("[data-way=vault]")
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
        await settings_menu()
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
        await settings_menu()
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
        await settings_menu()
        await pg.click("[data-m=tuya]")
        await pg.wait_for_selector("#tc-auto-off")
        await pg.click("#tc-auto-off")
        await pg.wait_for_selector("#tc_pw")
        ok(not h.tuya.auto_ready() and "wyłączone" in await pg.inner_text("#modal-body"), "wylaczenie automatu")
        await pg.click("#modal [data-close]")

        # logowanie kodem QR z aplikacji (udawana chmura Tuya), potem szukanie bez hasla
        from fake_tuya_app import FakeTuyaCloud
        fake = FakeTuyaCloud()
        h.tuya.app.http = fake
        await settings_menu()
        await pg.click("[data-m=tuya]")
        await pg.wait_for_selector("#tc-goqr")
        await pg.click("#tc-goqr")
        await pg.wait_for_selector("#qr_code")
        ok("Kod użytkownika" in await pg.inner_text("#modal-body"), "instrukcja: gdzie jest kod uzytkownika")
        await pg.click("#qr-go")
        await pg.wait_for_selector("#tuya-msg .err-box")
        ok("Wpisz kod" in await pg.inner_text("#tuya-msg"), "bez kodu nie startuje")
        await pg.fill("#qr_code", "zlyKOD99")
        await pg.click("#qr-go")
        await pg.wait_for_function("document.querySelector('#tuya-msg').innerText.includes('nie zna tego kodu')")
        errs[:] = [e for e in errs if "status of 502" not in e]
        await pg.fill("#qr_code", "abc123XY")
        await pg.click("#qr-go")
        await pg.wait_for_selector(".qr-img svg")
        ok(await pg.locator(".qr-img svg path").count() == 1 and "Kod ważny" in await pg.inner_text("#qr-time"), "kod QR i odliczanie")
        if SHOTS: await pg.screenshot(path=str(SHOTS / "tuya-qr.png"))
        await pg.wait_for_timeout(3000)
        ok(await pg.locator(".qr-img svg").count() == 1 and h.tuya.app.pending, "czeka na zeskanowanie")
        fake.scanned = True
        await pg.wait_for_selector("#modal-body .stat", timeout=25000)
        txt = await pg.inner_text("#modal-body")
        ok("Dodano 3" in txt and "Grzejnik" in txt and h.tuya.app.logged(), ("po zeskanowaniu: logowanie i dodanie urzadzen", txt))
        if SHOTS: await pg.screenshot(path=str(SHOTS / "tuya-qr-result.png"))
        await pg.click("#modal [data-close]")
        await h.broadcast(); await pg.wait_for_timeout(300)
        await settings_menu()
        ok("automatycznie po sparowaniu" in await pg.inner_text("[data-m=tuya]"), "po logowaniu automat wlaczony")
        await pg.click("[data-m=tuya]")
        await pg.wait_for_selector("#tc-out")
        txt = await pg.inner_text("#modal-body")
        ok("piotr@example" in txt and "apigw.tuyaeu.com" in txt and await pg.locator("#tc_pw").count() == 0, ("widok konta aplikacji", txt))
        if SHOTS: await pg.screenshot(path=str(SHOTS / "tuya-app.png"))
        await pg.click("#tc-out")
        await pg.click("#cf-yes")
        await pg.wait_for_timeout(800)
        ok(not h.tuya.app.logged() and "POST /v1.0/m/token/terminal/expire" in fake.calls, "wylogowanie z panelu")
        await pg.click("#modal [data-close]")

        # asystent: wybor dostawcy kafelkami, brak klucza widoczny
        await settings_menu()
        if SHOTS: await pg.screenshot(path=str(SHOTS / "menu.png"))
        await pg.click("[data-m=assistant]")
        await pg.wait_for_selector("[data-prov=gemini]")
        ok("Brak klucza" in await pg.inner_text("[data-prov=gemini]"), "Gemini bez klucza oznaczone")
        await pg.click("[data-prov=local]")
        ok(await pg.locator(".eng").count() == 4 and await pg.locator(".eng.sel[data-eng=transcribe]").count() == 1, "cztery silniki, domyslnie przepisanie")
        ok("Zalety" in await pg.inner_text(".eng.sel") and "Koszt:" in await pg.inner_text(".eng.sel"), "opis wybranego silnika rozwiniety")
        await pg.click("[data-eng-pick=audio]")
        ok(await pg.locator(".eng.sel[data-eng=audio]").count() == 1 and await pg.is_disabled("#as-routes input[value=llm_only]"),
           "wybor silnika; 'kto odpowiada' tylko dla przepisania")
        await pg.select_option("#as-gm", "gemini-3.5-flash-lite")
        if SHOTS: await pg.screenshot(path=str(SHOTS / "assistant.png"))
        await pg.click("#as-save")
        await pg.wait_for_selector(".ok-box")
        cfgt = (d / "config.toml").read_text(encoding="utf-8")
        ok('provider = "local"' in cfgt and 'engine = "audio"' in cfgt and 'model = "gemini-3.5-flash-lite"' in cfgt, "dostawca, silnik i model zapisane")
        # Wstecz: asystent -> slowa budzace -> wstecz -> asystent -> wstecz -> lista ustawien
        await pg.click("#as-voice")
        await pg.wait_for_selector("[data-wake='hej mochi']")
        await pg.click("#modal-back")
        await pg.wait_for_selector("#as-save")
        await pg.click("#modal-back")
        await pg.wait_for_selector("[data-m=assistant]")
        ok(await pg.is_hidden("#modal-back"), "na liscie ustawien bez Wstecz")
        await pg.click("[data-m=assistant]")
        await pg.wait_for_selector("[data-eng-pick=transcribe]")
        await pg.click("[data-eng-pick=transcribe]")
        await pg.click("#as-save")
        await pg.wait_for_selector(".ok-box")
        await pg.click("#modal [data-close]")
        # glos: slowa budzace i sprzet
        await settings_menu()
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

        # ---- dodatki ----
        # stary przycisk "Zgaś światła" (z ukladu sprzed tej wersji) staje sie przelacznikiem
        mig = await pg.evaluate("""() => { const p = {pages: [{modules: [{type: 'button', config: {action: 'lights_off', label: 'Zgaś światła', target: 'bulbs'}},
          {type: 'button', config: {action: 'lights_off', label: 'Moje'}}]}]}; const ch = migratePanel(p); return [ch, p.pages[0].modules.map((m) => m.config.action)]; }""")
        ok(mig == [True, ["lights_toggle", "lights_off"]], ("migracja tylko domyslnego przycisku", mig))
        dflt = json.loads((Path(__file__).resolve().parents[1] / "app" / "web" / "default_panel.json").read_text(encoding="utf-8"))
        ok(any(m["config"].get("action") == "lights_toggle" for pg_ in dflt["pages"] for m in pg_["modules"] if m["type"] == "button"), "domyslny panel: przelacznik")

        # wybor modulow w kategoriach i nowe moduly bez bledow
        await pg.click("#btn-edit")
        await pg.wait_for_timeout(200)
        await pg.wait_for_selector("body.editing")
        await pg.click("[data-edit=add]")
        await pg.wait_for_selector(".add-cats")
        heads = await pg.locator(".add-cats h4").all_inner_texts()
        ok(len(heads) >= 6 and any("Czas" in x for x in heads) and any("koszty" in x for x in heads), heads)
        for typ in ("cost", "worldclock", "calendar", "countdown", "air", "hourly", "sun", "fact"):
            ok(await pg.locator(f".add-cats [data-type={typ}]").count() == 1, ("nowy modul na liscie", typ))
        await pg.click("#modal [data-close]")
        await pg.click("[data-edit=cancel]")
        await pg.wait_for_timeout(200)
        await h.costs.refresh()
        panel = h.panel.load()
        panel["pages"].append({"id": "test2", "title": "Test2", "modules": [
            {"id": "q1", "type": "clock", "x": 0, "y": 0, "w": 3, "h": 3, "config": {"style": "analog", "seconds": True, "date": True}},
            {"id": "q2", "type": "worldclock", "x": 3, "y": 0, "w": 3, "h": 3, "config": {"zones": ["Asia/Tokyo"]}},
            {"id": "q3", "type": "calendar", "x": 6, "y": 0, "w": 3, "h": 4, "config": {}},
            {"id": "q4", "type": "cost", "x": 9, "y": 0, "w": 3, "h": 5, "config": {}},
            {"id": "q5", "type": "countdown", "x": 0, "y": 3, "w": 3, "h": 2, "config": {"title": "Test", "date": "2099-01-01"}},
            {"id": "q6", "type": "air", "x": 3, "y": 3, "w": 3, "h": 2, "config": {}},
            {"id": "q7", "type": "hourly", "x": 0, "y": 5, "w": 6, "h": 2, "config": {}},
            {"id": "q8", "type": "sun", "x": 6, "y": 4, "w": 3, "h": 2, "config": {}},
            {"id": "q9", "type": "fact", "x": 9, "y": 5, "w": 3, "h": 2, "config": {}},
            {"id": "q10", "type": "value", "x": 6, "y": 6, "w": 3, "h": 2, "config": {"source": "cost_month"}},
            {"id": "q11", "type": "button", "x": 9, "y": 7, "w": 3, "h": 1, "config": {"action": "lights_toggle"}}]})
        h.panel.save(panel)
        await pg.reload(); await pg.wait_for_function("window.__names === true"); await pg.wait_for_selector(".mod")
        await pg.click(".pages button:last-child")
        await pg.wait_for_timeout(1300)
        txt = await pg.inner_text("#grid")
        ok("Błąd modułu" not in txt and "Nieznany moduł" not in txt, "nowe moduly renderuja sie")
        ok("41,27 zł" in txt and "3,84 zł" in txt and "≈ 104 zł" in txt and "LODÓWKA" in txt, "koszt prądu z arkusza")
        ok("Tokio" in txt and "Umiarkowane" in txt.title() or "umiarkowane" in txt.lower(), "zegary swiata, powietrze")
        ok(await pg.locator(".cal i.today").count() == 1 and await pg.locator(".hourly > div").count() >= 3, "kalendarz i prognoza")
        ok("dni" in txt, "odliczanie")
        tr = await pg.get_attribute(".js-analog .mm", "transform")
        m_now = datetime.now().minute
        ok(tr and abs(float(tr.split("(")[1].split()[0]) - (m_now * 6 + datetime.now().second / 10)) < 7, ("wskazowka minut", tr))
        f1 = await pg.inner_text(".fact")
        await pg.click(".fact")
        await pg.wait_for_timeout(200)
        ok(await pg.inner_text(".fact") != f1, "dotyk zmienia ciekawostke")

        # przycisk-przelacznik: Zgaś / Zapal w tym samym miejscu, inny kolor
        await setLightsOn(h, True)
        await h.broadcast(); await pg.wait_for_timeout(400)
        sw = pg.locator(".big-btn.sw-btn").first
        ok("Zgaś" in await sw.inner_text() and "is-on" in await sw.get_attribute("class"), "swiatlo wlaczone: Zgaś, ciemny")
        await sw.click()
        await pg.wait_for_function("document.querySelector('.big-btn.sw-btn').classList.contains('is-off')", timeout=5000)
        ok("Zapal" in await sw.inner_text() and not any(e["on"] for e in h.devices.entities() if e["kind"] == "bulb"), "po dotyku: zgaszone, napis Zapal")
        await sw.click()
        await pg.wait_for_function("document.querySelector('.big-btn.sw-btn').classList.contains('is-on')", timeout=5000)
        ok(any(e["on"] for e in h.devices.entities() if e["kind"] == "bulb"), "w tym samym miejscu zapala")

        # wygaszacz: rzeczywiste odstepy slajdow, odswiezenie danych bez animacji, Mochi co N slajdow
        sc = h.cfg["screen"]
        sc.update(saver="news", saver_seconds=5, saver_mochi_every=2, saver_weather_every=0, saver_energy_every=0,
                  night_start="23:59", night_end="23:59", saver_clock_style="bold", saver_clock_size=200)
        await h.broadcast(); await pg.wait_for_timeout(400)
        await pg.evaluate("""() => { window.__sl = []; new MutationObserver(() => { const s = document.querySelector('#sv-news .slide.enter');
          if (s && s !== window.__last) { window.__last = s; window.__sl.push(Date.now()); } }).observe(document.querySelector('#sv-news'), {childList: true});
          window.__mv = []; new MutationObserver(() => { if (document.querySelector('#sv-visit.on')) window.__mv.push(Date.now()); })
          .observe(document.querySelector('#saver'), {subtree: true, attributes: true, attributeFilter: ['class']}); S.saverStepN = 0; sleep(); }""")
        ok(await pg.evaluate("getComputedStyle(document.querySelector('#sv-clock')).fontSize") == "200px", "wielkosc zegara z ustawien")
        await pg.wait_for_timeout(1000)
        await pg.evaluate("loadNews()")             # dane przyszly w trakcie slajdu: bez nowej animacji
        await pg.wait_for_timeout(15500)
        sl = await pg.evaluate("window.__sl")
        gaps = [round((b2 - a2) / 1000, 1) for a2, b2 in zip(sl, sl[1:])]
        ok(len(sl) >= 2 and all(g >= 4.8 for g in gaps), ("slajdy co 5 s (z wizyta Mochi 10 s), odswiezenie bez skoku", gaps))
        visits = await pg.evaluate("window.__mv.length")
        ok(visits >= 1, "Mochi przyszla")
        await pg.wait_for_function("document.querySelector('#sv-visit.on .bubble')", timeout=12000)
        ok(len(await pg.inner_text("#sv-visit .bubble")) > 10, "Mochi cos mowi")
        await pg.evaluate("wake()")
        ok(await pg.locator("#sv-visit.on").count() == 0, "pobudka chowa Mochi")
        sc.update(saver_clock_style="analog")
        await h.broadcast(); await pg.wait_for_timeout(300)
        await pg.evaluate("sleep()")
        await pg.wait_for_timeout(1200)
        ok(await pg.locator("#sv-clock .js-analog").count() == 1, "wskazowkowy zegar na wygaszaczu")
        await pg.evaluate("wake()")

        # zrodla wiadomosci w panelu
        await settings_menu()
        await pg.click("[data-m=news]")
        await pg.wait_for_selector("[data-src=tvn24]")
        ok(not await pg.is_checked("[data-src=tvn24]") and await pg.is_checked("[data-src=epoznan]"), "domyslnie Poznan i technologie, bez TVN24")
        await pg.click("[data-src=tvn24]")
        await pg.click("#ns-save")
        await pg.wait_for_timeout(500)
        import tomllib
        saved = tomllib.loads((d / "config.toml").read_text(encoding="utf-8"))["news"]["sources"]
        ok(set(saved) == {"epoznan", "radiopoznan", "spidersweb", "geekweek", "chip", "tvn24"}, ("zapisane zrodla", saved))

        # wlasny tryb swiatla (jasnosc 100%, najcieplejsza) jako domyslny po zapaleniu
        await settings_menu()
        await pg.click("[data-m=modes]")
        await pg.wait_for_selector("[data-defsel]")
        await pg.click("#mm-new")
        await pg.wait_for_selector("#pe-n")
        ok(await pg.input_value("#pe-bri") == "100" and await pg.input_value("#pe-tmp") == "0", "nowy tryb: 100% i najcieplejsza")
        await pg.fill("#pe-n", "Pełne ciepłe")
        await pg.click("[data-pe-e='🔥']")
        await pg.select_option("#pe-def", "bulbs")
        await pg.click("#pe-save")
        await pg.wait_for_selector("[data-mm-edit]")
        pres = json.loads((d / "panel.json").read_text(encoding="utf-8"))["presets"]
        ok(len(pres) == 1 and pres[0]["n"] == "Pełne ciepłe" and pres[0]["e"] == "🔥" and pres[0]["v"] == {"brightness": 100, "temp": 0, "on": True}, pres)
        bulb_ids = [e["id"] for e in h.devices.entities() if e["kind"] == "bulb" and e.get("device") != "bfLAMP"]  # bez zarowki z udawanej chmury (bez barwy)
        ok(all((h.prefs.data.get(i) or {}).get("default", {}).get("brightness") == 100 for i in bulb_ids), "domyslne dla wszystkich zarowek")
        lists = [m["config"].get("list") for pg_ in json.loads((d / "panel.json").read_text(encoding="utf-8"))["pages"] for m in pg_["modules"] if m["type"] in ("light", "scenes")]
        ok(lists and all(pres[0]["id"] in (x or []) for x in lists), ("tryb w szybkich trybach modulow", lists))
        sel = await pg.locator("[data-defsel]").first.input_value()
        ok(sel == pres[0]["id"], ("lista pokazuje wybrany tryb", sel))
        await pg.click("#modal [data-close]")
        await pg.click(".pages button:first-child")
        await pg.wait_for_timeout(500)
        ok(await pg.locator(f".mod [data-a=preset][data-p='{pres[0]['id']}']").count() >= 1, "przycisk trybu w module swiatla")
        # przytrzymanie kafla zarowki: "Po zapaleniu" i ustawienie obecnego swiatla jako domyslne
        await setLightsOn(h, True)
        await h.devices.set(bulb_ids[0], brightness=40, temp=80)
        await h.devices.poll_all(); await h.broadcast(); await pg.wait_for_timeout(300)
        await pg.evaluate(f"navRoot(openDevice, {json.dumps(bulb_ids[0])})")
        await pg.wait_for_selector("#dp-def")
        ok(await pg.input_value("#dp-def") == pres[0]["id"], "okno zarowki pokazuje domyslne")
        await pg.select_option("#dp-def", "__now")
        await pg.click("#dp-save")
        await pg.wait_for_timeout(700)
        dflt = h.prefs.data[bulb_ids[0]]["default"]
        ok(dflt.get("brightness") == 40 and dflt.get("temp") == 80, ("obecne jako domyslne", dflt))
        # tryb tylko tej zarowki: ⚙ na module -> nowy tryb -> zapis wraca do okna zarowki, tryb przy zarowce
        await pg.click(".pages button:first-child")
        await pg.wait_for_timeout(300)
        lamp = await pg.get_attribute(".mod[data-mid=d-light] .dev-gear", "data-id")
        await pg.click(".mod[data-mid=d-light] .dev-gear")
        await pg.wait_for_selector("[data-dp-new]")
        await pg.click("[data-dp-new]")
        await pg.wait_for_selector("#pe-n")
        ok(await pg.is_visible("#modal-back") and "· " in await pg.inner_text("#modal-title"), "tryb dla zarowki: tytul z nazwa i Wstecz")
        await pg.fill("#pe-n", "Tylko tu")
        await pg.click("#pe-save")
        await pg.wait_for_selector("[data-dp-edit]")
        pres2 = json.loads((d / "panel.json").read_text(encoding="utf-8"))["presets"]
        own = [x for x in pres2 if x.get("dev")]
        ok(len(own) == 1 and own[0]["n"] == "Tylko tu" and own[0]["dev"] == lamp, pres2)
        await pg.click("#modal [data-close]")
        chips = await pg.eval_on_selector_all(".mod[data-mid=d-light] .presets .chip", "els => els.map(e => e.dataset.p)")
        ok(chips[:2] == ["__def", own[0]["id"]], ("na module: domyslne i tryb tej zarowki na poczatku", chips))
        ok(await pg.locator(f".mod[data-mid=d-scenes] [data-p='{own[0]['id']}']").count() == 0, "tryb jednej zarowki nie trafia do trybow wszystkich")
        want = h.prefs.data[lamp]["default"]["brightness"]
        await h.devices.set(lamp, on=True, brightness=7 if want != 7 else 9)
        await pg.click(".mod[data-mid=d-light] [data-p=__def]")
        await pg.wait_for_timeout(700)
        await h.devices.poll_all()
        e0 = [e for e in h.devices.entities() if e["id"] == lamp][0]
        ok(e0["brightness"] == want and e0["on"], ("⭐ Domyslne zapala domyslne swiatlo", e0.get("brightness"), want))

        # "＋ Dodaj" w module Urzadzenia otwiera dodawanie urzadzen
        ok(await pg.locator(".mod h3 .h-add").count() >= 1, "przycisk Dodaj w module Urzadzenia")
        await pg.evaluate("document.querySelector('.mod h3 .h-add').click()")
        await pg.wait_for_selector("#modal:not([hidden])")
        ok("urządze" in (await pg.inner_text("#modal")).lower(), "＋ Dodaj otwiera dodawanie urzadzen")
        await pg.click("#modal [data-close]")
        await settings_menu()
        ok(await pg.evaluate("document.querySelector('#modal-body [data-m]').dataset.m") == "tuya", "Dodaj urzadzenia na gorze menu ⚙")
        await pg.click("#modal [data-close]")

        # szacowanie zuzycia: zarowka bez czujnika domyslnie szacowana, zmiana mocy, pralka z podpowiedzi, Start
        await settings_menu()
        await pg.click("[data-m=est]")
        await pg.wait_for_selector("[data-est-on='bf_test_room_led']")
        ok(await pg.is_checked("[data-est-on='bf_test_room_led']") and "szacunek" in await pg.inner_text("#modal-body"), "zarowka: szacunek domyslnie wlaczony")
        await pg.fill("[data-est-w='bf_test_room_led']", "15")
        await pg.dispatch_event("[data-est-w='bf_test_room_led']", "change")
        await pg.wait_for_selector("#modal-body .ok-box")
        ok(h.estimates.data["devices"]["bf_test_room_led"]["w"] == 15.0, "moc zarowki zapisana")
        if SHOTS: await pg.screenshot(path=str(SHOTS / "est-list.png"))
        await pg.click("#est-add")
        await pg.wait_for_selector("#es-presets [data-p]")
        await pg.click("#es-presets [data-p='0']")
        ok(await pg.input_value("#es_name") == "Pralka" and await pg.input_value("#es_kwh") == "0,7" and "etykieta" in await pg.inner_text("#es-note"),
           "podpowiedz wypelnia pralke")
        ok(await pg.locator("#es_w").is_hidden() and await pg.locator("#es_kwh").is_visible(), "na uzycie: tylko pola kWh i czas")
        if SHOTS: await pg.screenshot(path=str(SHOTS / "est-edit.png"))
        await pg.fill("#es_name", "")
        await pg.click("#es-save")
        await pg.wait_for_selector("#est-msg .err-box")
        ok("nazwę" in await pg.inner_text("#est-msg"), "bez nazwy: czytelny blad")
        errs[:] = [e for e in errs if "status of 400" not in e]      # zamierzona odmowa zapisu
        await pg.fill("#es_name", "Pralka Whirlpool")
        await pg.click("#es-save")
        await pg.wait_for_selector("[data-est-run='pralka-whirlpool']")
        ok(h.estimates.find("pralka-whirlpool")["kwh"] == 0.7, "pralka zapisana")
        await pg.click("[data-est-run='pralka-whirlpool']")
        await pg.wait_for_selector("[data-est-run='pralka-whirlpool'][data-op=stop]")
        ok(h.estimates.running("pralka-whirlpool", time.time()) is not None, "Start pralki z okna szacunkow")
        await pg.click("[data-est-run='pralka-whirlpool']")
        await pg.wait_for_selector("[data-est-run='pralka-whirlpool'][data-op=start]")
        await pg.click("#modal [data-close]")

        # pasek stanu na dole: zawsze widoczny, kolory, szczegoly po dotknieciu, przejscie do ustawien
        await pg.wait_for_selector("#sbar .st-chip[data-st=net]")
        bar = await pg.evaluate("""(() => { const r = document.getElementById('sbar').getBoundingClientRect();
          const chips = [...document.querySelectorAll('#sbar .st-chip')];
          return {top: r.top, bottom: r.bottom, n: chips.length, cut: chips.filter((c) => { const b = c.querySelector('b');
            return b.scrollWidth > b.clientWidth + 1; }).map((c) => c.dataset.st), right: Math.max(...chips.map((c) => c.getBoundingClientRect().right)),
            grid: document.getElementById('grid').getBoundingClientRect().bottom}; })()""")
        ok(bar["bottom"] <= 768 and bar["top"] >= bar["grid"] and bar["n"] >= 5, ("pasek na dole, pod siatka", bar))
        ok(not bar["cut"] and bar["right"] <= 1366, ("teksty paska nieuciete na 1366 px", bar))
        ok(await pg.locator("#sbar .st-chip[data-st=voice].lv-warn").count() == 1, "Mochi bez klucza: zolty")
        await pg.click("#sbar .st-chip[data-st=voice]")
        await pg.wait_for_selector("#modal .st-row.lv-warn [data-go=assistant]")
        ok(await pg.inner_text("#modal-title") == "Stan systemu", "dotkniecie paska: Stan systemu")
        ok("brak klucza Gemini" in await pg.inner_text("#modal-body"), "powod zapasowego silnika w szczegolach")
        await pg.click("#modal [data-go=assistant]")
        await pg.wait_for_function("document.getElementById('modal-title').textContent === 'Asystent i mowa'")
        await pg.click("#modal-back")
        await pg.wait_for_function("document.getElementById('modal-title').textContent === 'Stan systemu'")
        await pg.click("#st-check")
        await pg.wait_for_function("!document.getElementById('st-check') || document.getElementById('st-check').textContent.includes('Sprawdź')")
        if SHOTS: await pg.screenshot(path=str(SHOTS / "stan-systemu.png"))
        await pg.click("#modal [data-close]")
        # brak polaczenia z usluga: pasek mowi to od razu
        await pg.evaluate("S.connected = false; renderStatusBar()")
        ok(await pg.locator("#sbar .st-chip[data-st=hub].lv-bad").count() == 1 and await pg.locator("#sbar .st-chip.stale").count() >= 5,
           "brak polaczenia: czerwony, reszta wyszarzona")
        await pg.evaluate("S.connected = true; renderStatusBar()")
        # obracanie ekranu: ustawienia i nauka na atrapie xrandr
        await pg.click("#btn-settings")
        await pg.click("[data-m=rotate]")
        await pg.wait_for_selector("#rot-now")
        ok(await pg.locator(".rot-pick [data-rset]").count() == 4, "4 polozenia do wyboru")
        await pg.click("[data-rmode=fixed]")
        await pg.wait_for_function("document.querySelector('[data-rmode=fixed]').closest('.eng').classList.contains('sel')")
        await pg.click("[data-rset=inverted]")
        await pg.wait_for_function("document.querySelector('[data-rset=inverted] .rot-g').classList.contains('on')")
        ok(panel_demo.ROT["screen"] == "inverted" and h.rotation.cfg["fixed"] == "inverted", "staly obrot z panelu")
        if SHOTS: await pg.screenshot(path=str(SHOTS / "obracanie.png"))
        await pg.click("[data-rmode=auto_landscape]")
        await pg.wait_for_function("document.querySelector('[data-rmode=auto_landscape]').closest('.eng').classList.contains('sel')")
        await pg.click("#modal [data-close]")

        # widok prosty na telefonie
        phctx = await b.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
        await phctx.grant_permissions(["microphone"], origin="http://127.0.0.1:18620")
        await phctx.add_init_script(PHONE_VOICE_MOCK)
        ph = await phctx.new_page()
        ph.on("pageerror", lambda e: errs.append("telefon: " + str(e)))
        # DomHub: atrapa wykrywacza slowa budzacego - "slyszy" Hej Mochi po 1 s dzwieku z mikrofonu telefonu
        wake_log = {"bytes": 0, "resets": 0, "wakes": 0}

        class FakeWake:
            """Atrapa wykrywacza: "Hej Mochi" po 1 s dzwieku; w trybie pytania (stt=hub) pytanie po 0,5 s."""
            gate = types.SimpleNamespace(level="normal")

            def __init__(self):
                self.n = 0
                self.cmd = None

            def feed(self, pcm):
                wake_log["bytes"] += len(pcm)
                self.n += len(pcm)
                if self.n >= 32000:
                    self.n = 0
                    wake_log["wakes"] += 1
                    return "hej mochi"
                return None

            def reset(self):
                self.n = 0
                self.cmd = None
                wake_log["resets"] += 1

            def listen(self, seconds=7, pre=False):
                self.cmd, self.cn = wake_log.get("hub_q", "ile prądu zużyłem"), 0

            def feed_command(self, pcm):
                wake_log["cmd_bytes"] = wake_log.get("cmd_bytes", 0) + len(pcm)
                self.cn += len(pcm)
                if self.cn >= 16000:
                    text, self.cmd = self.cmd, None
                    return text, ""
                return None, self.cmd.split()[0]

        async def fake_phone_wake(level="normal"):
            wake_log.setdefault("levels", []).append(level)
            return FakeWake()
        h.phones.detector = fake_phone_wake
        sent = []
        ph.on("request", lambda rq: sent.append((rq.url, rq.post_data)) if "/api/command" in rq.url or "/api/tts" in rq.url else None)
        await panel_demo.open_panel(ph, "http://127.0.0.1:18620/?view=simple")
        await ph.wait_for_selector(".mb-card")
        ok(await ph.evaluate("document.documentElement.scrollWidth") <= 392, "bez przewijania w bok")
        ok(await ph.locator("#grid").is_hidden() and await ph.locator(".mb-dev").count() >= 3, "widok prosty zamiast siatki")
        master = ph.locator(".mb-master")
        was = any(e["on"] for e in h.devices.entities() if e["kind"] == "bulb")
        await master.tap()
        await ph.wait_for_timeout(1200)
        ok(any(e["on"] for e in h.devices.entities() if e["kind"] == "bulb") != was, "telefon: zgaś/zapal wszystkie")
        ok("zł" in await ph.inner_text("#mb-dyn"), "telefon: koszty")
        # szybkie komendy na telefonie (zwiniete, rozwijane dotknieciem)
        await ph.locator("#mb-cmd-det summary").tap()
        await ph.wait_for_selector("#mb-cmds [data-cmd=uptime]")
        await ph.locator("#mb-cmds [data-cmd=uptime]").tap()
        await ph.wait_for_selector("#cmd-out")
        ok("load average" in await ph.inner_text("#cmd-out"), "telefon: wynik komendy")
        ok(await ph.evaluate("document.documentElement.scrollWidth") <= 392, "telefon: wynik bez przewijania w bok")
        await ph.locator("#cmd-back").tap()
        await ph.wait_for_selector("#modal [data-cmd=restart]")
        await ph.locator("#modal [data-cmd=restart]").tap()
        await ph.wait_for_selector("#cf-yes")
        ok("Restart usługi" in await ph.inner_text("#modal-body"), "restart z potwierdzeniem")
        await ph.locator("#modal-foot [data-close]").first.tap()
        await ph.wait_for_timeout(200)
        ok(await ph.locator("#modal:not([hidden])").count() == 0, "anulowano restart")
        # dodawanie z telefonu: kod uzytkownika wklejony na telefonie, kod QR na ekranie DomHuba, telefon czeka na skan
        fake2 = FakeTuyaCloud()
        h.tuya.app.http = fake2
        ok(await ph.locator("#mb-dyn [data-a=add-dev]").count() == 1, "telefon: przycisk Dodaj urzadzenie")
        await ph.click("#mb-dyn [data-a=add-dev]")
        await ph.wait_for_selector("#qr_code")
        ok("DomHubie" in await ph.inner_text("#qr-go") and await ph.locator("#qr_code[data-osk]").count() == 0,
           "telefon: formularz kodu, zwykla klawiatura telefonu")
        if SHOTS: await ph.screenshot(path=str(SHOTS / "phone-add.png"))
        await ph.fill("#qr_code", " abc123XY ")
        await ph.click("#qr-go")
        await ph.wait_for_function("document.querySelector('#modal-body').innerText.includes('na ekranie DomHuba')")
        await pg.wait_for_selector("#kqr .qr-img svg", timeout=5000)
        ok(await ph.locator(".qr-img svg").count() == 0 and h.kiosk.qr, "kod QR na ekranie DomHuba, nie na telefonie")
        if SHOTS: await pg.screenshot(path=str(SHOTS / "kiosk-qr.png")); await ph.screenshot(path=str(SHOTS / "phone-qr-wait.png"))
        fake2.scanned = True
        await ph.wait_for_selector("#modal-body .stat", timeout=25000)
        await pg.wait_for_function("document.querySelector('#modal').hidden && KQR === 0", timeout=5000)
        ok(h.tuya.app.logged() and h.kiosk.qr is None, "telefon: zalogowano, kod zniknal z ekranu DomHuba")
        await ph.click("#modal [data-close]")
        await ph.wait_for_timeout(300)
        ok("pojawi się tu samo" in await ph.inner_text("#mb-dyn"), "telefon: po polaczeniu podpowiedz o automacie")
        # telefon: karta "Bez czujnika" - Start pralki
        await ph.wait_for_selector("#mb-dyn [data-a=est-run][data-id='pralka-whirlpool']")
        await ph.click("#mb-dyn [data-a=est-run][data-id='pralka-whirlpool']")
        await ph.wait_for_function("document.querySelector(\"#mb-dyn [data-a=est-run][data-id='pralka-whirlpool']\").dataset.op === 'stop'", timeout=5000)
        ok(h.estimates.running("pralka-whirlpool", time.time()) is not None and "pracuje do" in await ph.inner_text("#mb-dyn"), "telefon: Start pralki")
        if SHOTS: await ph.screenshot(path=str(SHOTS / "phone-est.png"), full_page=True)
        await ph.click("#mb-dyn [data-a=est-run][data-id='pralka-whirlpool']")
        await ph.wait_for_timeout(500)
        ok(h.estimates.running("pralka-whirlpool", time.time()) is None, "telefon: Stop pralki")
        await ph.fill("#mb-q", "zgaś światło")
        await ph.click("#mb-send")
        await ph.wait_for_function("window.__said.length >= 1", timeout=10000)
        ok("zgaś światło" in await ph.inner_text("#mb-reply"), "telefon: polecenie do asystenta")
        ok(await ph.evaluate("window.__said.length") == 1, ("telefon: odpowiedz przeczytana na telefonie", await ph.evaluate("[window.__said, document.querySelector('#mb-reply').innerText, typeof speechSynthesis.speak, localStorage.getItem('domhub.mb')]")))
        ok(json.loads(sent[-1][1])["speak"] is False, "domyslnie bez mowienia w domu")

        # wpisane z wolaniem: "Hej Mochi, ..." -> do asystenta samo pytanie
        await ph.fill("#mb-q", "Hej Mochi, która godzina?")
        await ph.press("#mb-q", "Enter")
        await ph.wait_for_function("window.__said.length >= 2", timeout=10000)
        ok(json.loads(sent[-1][1])["text"] == "która godzina?" and "Jest" in await ph.inner_text("#mb-reply"), "wolanie uciete z wpisanego pytania")

        ok(await ph.evaluate("mbPrefs().stt") == "gemini" and await ph.evaluate("$('mb-stt').value") == "gemini",
           "telefon: domyslnie DomHub + Gemini")
        hlp = await ph.evaluate("document.querySelector('#mb-stt-h').textContent")
        ok("jednym tchem" in hlp or "klucza Gemini" in hlp, ("opis trybu Gemini", hlp))
        await ph.evaluate("(() => { const el = $('mb-stt'); el.value = 'google'; el.dispatchEvent(new Event('change', {bubbles: true})); })()")
        ok(await ph.evaluate("mbPrefs().stt") == "google", "przelaczenie na Google")     # ponizej testy trybu Google
        # mikrofon: najpierw samo "emoji" (= Hej Mochi), przerwa, potem pytanie - telefon czeka na pytanie
        await ph.wait_for_function("document.querySelector('#mb-ask').dataset.v === 'idle'")
        await ph.evaluate("window.__srScript = [{r: [['emoji', true]]}, {r: [], e: 'no-speech'}, {r: [['ile prądu', false], ['zużyłem dzisiaj', true]]}]")
        await ph.click("#mb-mic")
        try:
            await ph.wait_for_function("window.__said.length >= 3", timeout=10000)
        except Exception:
            print("DEBUG", await ph.evaluate("[String(window.SpeechRecognition).slice(0,40), document.querySelector('#mb-mic').hidden, document.querySelector('#mb-mic').onclick === null, window.__said, window.__sr.length, document.querySelector('#mb-ask').dataset.v, document.querySelector('#mb-live').innerText, document.querySelector('#mb-reply').innerText, window.__srScript]"), sent[-3:])
            raise
        ok(await ph.evaluate("window.__sr.length") == 3, "po samym slowie budzacym i chwili ciszy slucha dalej (bez wysylania 'emoji')")
        ok(json.loads(sent[-1][1])["text"] == "ile prądu zużyłem dzisiaj", ("pytanie bez 'emoji'", sent[-1]))
        await ph.wait_for_function("document.querySelector('#mb-ask').dataset.v === 'idle'", timeout=3000)
        ok(await ph.inner_text("#mb-live") == "" and await ph.inner_text("#mb-mic") == "🎤", "po odpowiedzi stan spoczynku")
        # cisza po mikrofonie: komunikat, bez wysylania
        n_cmd = len([x for x in sent if "/api/command" in x[0]])
        await ph.wait_for_function("document.querySelector('#mb-ask').dataset.v === 'idle'")
        await ph.evaluate("window.__srScript = [{r: [], e: 'no-speech'}, {r: [], e: 'no-speech'}, {r: [], e: 'no-speech'}]")
        await ph.click("#mb-mic")
        await ph.wait_for_function("document.querySelector('#mb-live').innerText.includes('Nie usłyszałem')", timeout=8000)
        ok(len([x for x in sent if "/api/command" in x[0]]) == n_cmd, "cisza -> nic nie wyslane")

        # nasluch "Hej Mochi": prawdziwy mikrofon (udawany w Chromium) -> PCM 16 kHz -> /ws/wake -> pytanie -> odpowiedz -> znowu nasluch
        await ph.wait_for_function("document.querySelector('#mb-ask').dataset.v === 'idle'")
        await ph.evaluate("window.__srScript = [{r: [['zapal światło', true]]}]")
        n_said = await ph.evaluate("window.__said.length")
        await ph.click("#mb-wake")
        await ph.wait_for_function(f"window.__said.length > {n_said}", timeout=15000)
        ok(wake_log["wakes"] == 1 and wake_log["bytes"] >= 32000, ("dzwiek z telefonu dotarl i obudzil Mochi", wake_log))
        ok(json.loads(sent[-1][1])["text"] == "zapal światło", "pytanie po slowie budzacym")
        await ph.wait_for_function("document.querySelector('#mb-wake-st').innerText.includes('czekam')", timeout=8000)
        await ph.wait_for_timeout(500)
        ok(wake_log["resets"] >= 2 and await ph.get_attribute("#mb-wake", "aria-pressed") == "true", ("po odpowiedzi znowu nasluch", wake_log))
        b0 = wake_log["bytes"]
        await ph.wait_for_timeout(700)
        ok(wake_log["bytes"] > b0, "mikrofon znowu wysyla dzwiek")
        ok(await ph.evaluate("JSON.parse(localStorage.getItem('domhub.mb')).wake") is True, "nasluch zapamietany")
        # wylaczenie: mikrofon zwolniony
        await ph.click("#mb-wake")
        await ph.wait_for_timeout(400)
        b1 = wake_log["bytes"]
        await ph.wait_for_timeout(700)
        ok(wake_log["bytes"] == b1 and "wyłączony" in await ph.inner_text("#mb-wake-st"), "wylaczony nasluch nic nie wysyla")

        # przegladarka przyjmuje start(sciezka), ale nic nie slyszy: ta sama proba raz na zwyklym mikrofonie
        ncmd = lambda: len([x for x in sent if "/api/command" in x[0]])  # noqa: E731
        await ph.wait_for_function("document.querySelector('#mb-ask').dataset.v === 'idle'")
        await ph.evaluate("window.__srTrack = []; window.__srScript = [{r: [], e: 'no-speech'}, {r: [['zgaś światło', true]]}]")
        n0 = ncmd()
        await ph.click("#mb-wake")
        await ph.wait_for_function(f"window.__srTrack.length >= 2 && window.__srScript.length === 0", timeout=15000)
        await ph.wait_for_timeout(600)
        ok(ncmd() > n0 and json.loads([x for x in sent if "/api/command" in x[0]][n0][1])["text"] == "zgaś światło",
           ("cisza ze strumienia -> pytanie z mikrofonu", ncmd() - n0))
        ok(await ph.evaluate("window.__srTrack.slice(0, 2)") == [True, False], await ph.evaluate("window.__srTrack"))
        # Chrome na Androidzie: bez start(sciezka), mikrofon zwolniony przed pytaniem
        await ph.evaluate("Object.defineProperty(navigator, 'userAgent', {value: 'Mozilla/5.0 (Linux; Android 14; K) Chrome/148 Mobile', configurable: true});"
                          "window.__srTrack = []; window.__srScript = [{r: [['zapal światło', true]]}]")
        n1 = ncmd()
        await ph.wait_for_function("window.__srTrack.length >= 1 && window.__srScript.length === 0", timeout=15000)
        await ph.wait_for_timeout(600)
        ok(ncmd() > n1 and json.loads([x for x in sent if "/api/command" in x[0]][n1][1])["text"] == "zapal światło", "Android: pytanie po Hej Mochi")
        ok(await ph.evaluate("window.__srTrack[0]") is False, "Android: rozpoznawanie bez naszego strumienia")
        await ph.evaluate("delete navigator.userAgent")
        await ph.wait_for_function("document.querySelector('#mb-ask').dataset.v === 'idle'", timeout=15000)
        await ph.click("#mb-wake")
        await ph.wait_for_timeout(400)
        ok("wyłączony" in await ph.inner_text("#mb-wake-st"), "nasluch wylaczony po tescie Androida")

        # opcje: glos Mochi z DomHuba (WAV z /api/tts) i mowienie w domu
        await ph.click(".mb-opts summary")
        await ph.select_option("#mb-vsel", "hub")
        await ph.check("#mb-home")
        await ph.fill("#mb-q", "zapal światło")
        await ph.click("#mb-send")
        await ph.wait_for_function("document.querySelector('#mb-ask').dataset.v === 'idle' && !document.querySelector('#mb-reply .wait')", timeout=10000)
        await ph.wait_for_timeout(800)
        ok(any("/api/tts" in u for u, _ in sent), "glos Mochi pobrany z DomHuba")
        ok(json.loads([x for x in sent if "/api/command" in x[0]][-1][1])["speak"] is True, "'Mów też w domu' -> odpowiedz z glosnika w domu")
        await ph.uncheck("#mb-tts")
        n_said = await ph.evaluate("window.__said.length")
        n_tts = len([x for x in sent if "/api/tts" in x[0]])
        await ph.fill("#mb-q", "która godzina")
        await ph.click("#mb-send")
        await ph.wait_for_timeout(1200)
        ok(await ph.evaluate("window.__said.length") == n_said and len([x for x in sent if "/api/tts" in x[0]]) == n_tts, "czytanie wylaczone -> cisza")
        await ph.check("#mb-tts")
        await ph.select_option("#mb-vsel", "phone")
        await ph.uncheck("#mb-home")
        idle = "document.querySelector('#mb-ask').dataset.v === 'idle'"
        cmds = lambda: [json.loads(x[1])["text"] for x in sent if "/api/command" in x[0] and "/api/commands" not in x[0]]  # noqa: E731

        # historia rozmowy w dymkach
        ok(await ph.locator("#mb-reply .mb-b.q").count() >= 4 and await ph.locator("#mb-reply .mb-b.a").count() >= 4, "rozmowa w dymkach")
        await ph.click("#mb-clear")
        ok(await ph.locator("#mb-reply .mb-b").count() == 0, "wyczyszczona rozmowa")

        # dalsza rozmowa (jak Continued Conversation w Google): po odpowiedzi slucha bez "Hej Mochi", "dziekuje" konczy
        await ph.select_option("#mb-follow", "always")
        await ph.wait_for_function(idle)
        await ph.evaluate("window.__srScript = [{r: [['zgaś światło', true]]}, {r: [['a która godzina', true]]}, {r: [['dziękuję', true]]}]")
        n_cmd = len(cmds())
        await ph.click("#mb-mic")
        await ph.wait_for_function("document.querySelector('#mb-live').innerText.includes('Koniec rozmowy')", timeout=15000)
        ok(cmds()[n_cmd:] == ["zgaś światło", "a która godzina"], ("dwa pytania w jednej rozmowie, 'dziękuję' nie poszlo do asystenta", cmds()[n_cmd:]))
        ok(await ph.evaluate("window.__sr.length") >= 3, "po odpowiedzi sluchal dalej")
        # cisza po odpowiedzi = koniec, bez komunikatu o bledzie
        await ph.wait_for_function(idle)
        await ph.evaluate("window.__srScript = [{r: [['zgaś światło', true]]}, {r: [], e: 'no-speech'}]")
        n_cmd = len(cmds())
        await ph.click("#mb-mic")
        await ph.wait_for_function(f"window.__srScript.length === 0 && {idle}", timeout=15000)
        await ph.wait_for_timeout(300)
        ok(cmds()[n_cmd:] == ["zgaś światło"] and "Nie usłyszałem" not in await ph.inner_text("#mb-live"), "cisza po odpowiedzi konczy rozmowe")
        # wpisane pytanie nie otwiera dalszej rozmowy
        n_sr = await ph.evaluate("window.__sr.length")
        await ph.fill("#mb-q", "która godzina")
        await ph.click("#mb-send")
        await ph.wait_for_timeout(1000)
        ok(await ph.evaluate("window.__sr.length") == n_sr, "wpisane pytanie: bez sluchania dalej")
        await ph.select_option("#mb-follow", "question")

        # prog glosu: do DomHuba idzie dzwiek tylko, gdy ktos mowi (z zapasem przed i po)
        vad = await ph.evaluate("""() => {
          const out = [], keep = [MV.ws, MV.mode];
          MV.ws = {readyState: 1, bufferedAmount: 0, send: (b) => out.push(b), close() {}};
          MV.mode = 'wake'; MV.vad = {floor: 0.01, hang: 0, pre: []};
          const silent = new Int16Array(1600), loud = new Int16Array(1600).map((_, i) => Math.round(8000 * Math.sin(i / 3)));
          for (let i = 0; i < 30; i++) mvChunk(silent.slice().buffer);
          const before = out.length;
          mvChunk(loud.buffer);
          for (let i = 0; i < 30; i++) mvChunk(silent.slice().buffer);
          [MV.ws, MV.mode] = keep;
          return [before, out.length];
        }""")
        ok(vad[0] == 0 and 15 <= vad[1] <= 19, ("cisza nie jest wysylana; glos z 0,5 s przed i 1,2 s po", vad))

        # pytanie rozpoznaje DomHub (prywatnie): mikrofon -> /ws/wake?stt=hub -> {"op":"listen"} -> tekst
        await ph.select_option("#mb-stt", "hub")
        ok("nic nie wychodzi poza dom" in await ph.inner_text("#mb-stt-h"), "opis trybu DomHub")
        n_cmd, n_sr = len(cmds()), await ph.evaluate("window.__sr.length")
        wake_log["hub_q"] = "ile prądu zużyłem"
        await ph.click("#mb-mic")
        await ph.wait_for_function(f"{idle} && document.querySelector('#mb-reply').innerText.includes('ile prądu')", timeout=15000)
        ok(cmds()[n_cmd:] == ["ile prądu zużyłem"] and await ph.evaluate("window.__sr.length") == n_sr and wake_log.get("cmd_bytes", 0) >= 16000,
           ("pytanie rozpoznane na DomHubie, bez Google", cmds()[n_cmd:], wake_log))
        await ph.wait_for_timeout(400)
        ok(await ph.evaluate("MV.ws === null && MV.stream === null"), "bez nasluchu mikrofon zwolniony po pytaniu")
        # nasluch + DomHub: "Hej Mochi" i pytanie z jednego strumienia
        wake_log["hub_q"] = "zapal światło"
        n_cmd = len(cmds())
        await ph.click("#mb-wake")
        await ph.wait_for_function(f"document.querySelector('#mb-reply').innerText.includes('zapal światło') && {idle}", timeout=15000)
        ok(cmds()[n_cmd:] == ["zapal światło"] and wake_log["levels"][-1] == "normal", ("Hej Mochi + pytanie przez DomHub", cmds()[n_cmd:]))
        # czulosc -> nowe polaczenie z inna czuloscia
        await ph.select_option("#mb-level", "low")
        await ph.wait_for_function("document.querySelector('#mb-wake-st').innerText.includes('czekam')", timeout=8000)
        ok(wake_log["levels"][-1] == "low", ("nowa czulosc przekazana DomHubowi", wake_log["levels"]))
        # glosnik w domu uslyszal pierwszy -> telefon milczy
        real_claim = h.phones.claim
        h.phones.claim = lambda source, window=1.5: False
        await ph.wait_for_function("document.querySelector('#mb-live').innerText.includes('głośnik w domu')", timeout=10000)
        ok(await ph.get_attribute("#mb-ask", "data-v") == "idle", "odpowiada glosnik w domu, telefon czeka dalej")
        h.phones.claim = real_claim
        await ph.click("#mb-wake")
        await ph.select_option("#mb-stt", "google")

        # minutnik dzwoni tez na telefonie
        n_said = await ph.evaluate("window.__said.length")
        await h.notify("Herbata: koniec.", "timer")
        await ph.wait_for_function(f"window.__said.length > {n_said}", timeout=8000)
        ok((await ph.evaluate("window.__said"))[-1] == "Herbata: koniec.", "minutnik powiedziany na telefonie")
        await h.notify("Aktualizacja gotowa", "info")
        await ph.wait_for_timeout(2500)
        ok((await ph.evaluate("window.__said"))[-1] == "Herbata: koniec.", "zwykle powiadomienie bez mowienia")

        if SHOTS:
            await ph.screenshot(path=str(SHOTS / "telefon-mochi.png"), full_page=True)
        # skrot "Zapytaj Mochi" z ikony na ekranie glownym
        man = await (await ph.request.get("http://127.0.0.1:18620/manifest.webmanifest")).json()
        ok(man["shortcuts"][0]["url"] == "/?view=simple&ask=1", "skrot w manifescie")
        n_sr = await ph.evaluate("window.__sr.length")
        await ph.evaluate("window.__srScript = [{r: [['która godzina', true]]}]")
        await panel_demo.open_panel(ph, "http://127.0.0.1:18620/?view=simple&ask=1")
        await ph.wait_for_function("window.__sr.length >= 1", timeout=8000)
        await ph.wait_for_function("document.querySelector('#mb-reply').innerText.includes('Jest')", timeout=8000)
        ok("ask=1" not in ph.url, "skrot: od razu slucha, adres wyczyszczony")
        ok(await ph.locator("#mb-status .st-chip[data-st=phone]").count() == 1 and await ph.locator("#mb-status .st-chip[data-st=net]").count() == 1,
           "telefon: pasek stanu z nasluchem telefonu")
        await ph.click("#mb-full")
        await ph.wait_for_selector(".mod")
        ok(await ph.evaluate("localStorage.getItem('domhub.view')") == "full" and not await ph.locator("#mobile").count(), "przejscie do pelnego panelu")
        await ph.close()
        await phctx.close()

        ok(not errs, f"bledy w konsoli: {errs}")
        await b.close()
    await runner.cleanup()


asyncio.run(main())
print(f"TEST PANELU W PRZEGLADARCE OK: {N} sprawdzen")
