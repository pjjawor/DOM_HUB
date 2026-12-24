"""Nowe ekrany panelu w prawdziwej przegladarce: automatyzacje, sceny, szukanie, czujniki, moduly, wlaczniki,
motywy, gotowe strony, powitanie, polecenia dla ekranu, telefon. Bez Playwrighta albo Chrome test sie pomija (kod 0)."""
import asyncio, os, shutil, sys, time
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
from domhub.care import attention  # noqa: E402
from domhub.energy import report  # noqa: E402

N = 0
LED = "bf_test_room_led"


def ok(cond, msg):
    global N
    if not cond:
        raise AssertionError(msg)
    N += 1


async def until(fn, msg, sec=5):
    end = time.time() + sec
    while time.time() < end:
        r = fn()
        if asyncio.iscoroutine(r):
            r = await r
        if r:
            return ok(True, msg)
        await asyncio.sleep(0.05)
    ok(False, msg)


async def main():
    h, runner, _d = await panel_demo.start(18647, days=1)
    said = []

    async def say(t):
        said.append(t)
    h.sound.speaker.say = say
    h.sound.quiet = lambda: False
    h.weather_backup = h.weather
    sid = "ble:11:22:33:44:55:66"
    h.sensors.set(sid, {"added": True, "name": "Okno", "room": "Kuchnia"})
    h.sensors.update(sid, "SBDW", "ble", {"contact": False, "battery": 100, "temperature": 21.5}, rssi=-60)
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        pg = await b.new_page(viewport={"width": 1366, "height": 768}, has_touch=True)
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await panel_demo.open_panel(pg, "http://127.0.0.1:18647/")
        await pg.wait_for_selector(".mod[data-mid=d-clock] .clock")
        ev, txt = pg.evaluate, pg.inner_text

        async def has(sel, t):
            return await pg.locator(sel).count() and t in await txt(sel)
        # --- strona Centrum: sceny, wlaczniki, lista
        await pg.click("#pages [data-page='1']")
        ok(await pg.locator("#grid .swk-wall").count() == 7 and await pg.locator(".p3-scenes button").count() == 4, "tablica i sceny")
        panel_demo.STATE[LED]["20"] = False
        await pg.click(".p3-scenes button:has-text('Film')")
        await until(lambda: panel_demo.STATE[LED]["20"] is True and panel_demo.STATE[LED]["21"] == "colour", "scena z panelu zapala")
        await pg.click("[data-a=todo-add]")
        await pg.click("#f_text")
        ok(await pg.locator("#osk").is_visible(), "klawiatura ekranowa w formularzu")
        for k in ("m", "l", "e", "k", "o"):
            await pg.locator(f"#osk [data-k={k}]").dispatch_event("pointerdown")
        ok(await pg.input_value("#f_text") == "mleko", await pg.input_value("#f_text"))
        await pg.click("#form-ok")
        await until(lambda: has(".mod[data-mid=c-todo]", "Mleko"), "lista zakupow")
        await pg.click(".p3-t")
        await until(lambda: h.lists.data["zakupy"][0]["done"], "skreslone")
        # --- urzadzenie nie odpowiada: dotyk mowi dlaczego
        await ev("(S.state.devices.find((e) => e.id === 'bf_test_komputer').online = false, toggle('bf_test_komputer'))")
        ok("nie odpowiada" in await txt("#toast"), await txt("#toast"))
        # --- nowa regula od zera: O godzinie + godziny + swiatlo + mowa
        await pg.click("#btn-settings")
        await pg.click("[data-m=autos]")
        await pg.click("#au-new")
        await pg.click("#ed-save")
        await until(lambda: has("#ed-msg", "Wpisz nazwę"), "blad widoczny w edytorze")
        await pg.fill("#ed-name", "Wieczór")
        await pg.click("[data-ed=add][data-s=when]")
        await pg.click("[data-ed=type][data-t=time]")
        ok(await pg.input_value("#e-when-0-at") == "18:00" and await pg.input_value("#ed-name") == "Wieczór", "nazwa zostaje po dodaniu wyzwalacza")
        await pg.locator(".ed-when [data-th='1']").dispatch_event("pointerdown")
        await pg.locator(".ed-when [data-th='1']").dispatch_event("pointerup")
        await pg.click("#e-when-0-days input[value='7']")
        await pg.click("[data-ed=add][data-s=when]")
        await pg.click("[data-ed=type][data-t=sensor]")
        await pg.select_option("#e-when-1-id", sid)
        await pg.wait_for_selector("#e-when-1-measure")
        await pg.select_option("#e-when-1-measure", "contact")
        await pg.wait_for_function("document.querySelector('#e-when-1-sval') && document.querySelector('#e-when-1-sval').value === 'true'")
        ok(True, "czujnik otwarcia: lista otwarte / zamkniete")
        await pg.click("[data-ed=add][data-s=if]")
        await pg.click("[data-ed=type][data-t=device]")
        await pg.select_option("#e-if-0-id", "bulbs")
        await pg.check("#e-if-0-not")
        await pg.click("[data-ed=add][data-s=if]")
        await pg.click("[data-ed=type][data-t=elapsed]")
        await pg.select_option("#ed-match", "any")
        await pg.click("[data-ed=add][data-s=do]")
        await pg.click("[data-ed=type][data-t=say]")
        await pg.click("#e-do-0-text")
        await pg.fill("#e-do-0-text", "Jest")
        await pg.click("[data-ed=var][data-v='{godzina}']")
        ok(await pg.input_value("#e-do-0-text") == "Jest {godzina}", "wstawianie pola")
        await pg.click("[data-ed=add][data-s=do]")
        await pg.click("[data-ed=type][data-t=light]")
        await pg.fill("#e-do-1-brightness", "42")
        await pg.select_option("#e-do-1-look", "c:#3a4dff")
        await pg.click("[data-ed=up][data-i='1']")
        ok(await pg.input_value("#e-do-0-brightness") == "42" and await pg.input_value("#e-do-0-look") == "c:#3a4dff", "zmiana kolejnosci zachowuje pola")
        await pg.click("#ed-try")
        await until(lambda: has("#ed-msg", "Akcje wykonane"), "proba akcji")
        ok(said and said[-1].startswith("Jest ") and "{" not in said[-1], said)
        await pg.click("#ed-save")
        await until(lambda: has("#modal-title", "Automatyzacje"), "po zapisie wraca lista")
        r = next(x for x in h.auto.rules if x["name"] == "Wieczór")
        ok(r["when"][0] == {"type": "time", "at": "19:00", "days": [1, 2, 3, 4, 5, 6]} and r["when"][1] == {"type": "sensor", "id": sid, "measure": "contact", "op": "is", "value": True, "for": 0}, r["when"])
        ok(r["match"] == "any" and r["if"][0] == {"type": "device", "id": "bulbs", "is": "on", "not": True} and r["if"][1]["type"] == "elapsed", r["if"])
        ok(r["do"] == [{"type": "light", "target": "bulbs", "op": "on", "brightness": 42, "color": "#3a4dff"}, {"type": "say", "text": "Jest {godzina}", "where": "home"}], r["do"])
        # wlacznik reguly, edycja istniejacej, usuniecie
        await pg.wait_for_selector(f"[data-au=on][data-id={r['id']}]")
        await pg.click(f"[data-au=on][data-id={r['id']}]")
        await until(lambda: h.auto.rule(r["id"])["enabled"] is False, "wylaczona z listy")
        await pg.wait_for_selector(f"[data-au=on][data-id={r['id']}][data-on='1']")
        await pg.click(f"[data-au=edit][data-id={r['id']}]")
        ok(await pg.input_value("#ed-name") == "Wieczór" and await pg.is_checked("#e-if-0-not") and not await pg.is_checked("#e-when-0-days input[value='7']"), "edycja wczytuje wszystko")
        await pg.fill("#ed-name", "Wieczór 2")
        await pg.click("#ed-save")
        await until(lambda: h.auto.rule(r["id"]) and h.auto.rule(r["id"])["name"] == "Wieczór 2" and not h.auto.rule(r["id"])["enabled"], "zmiana nazwy nie wlacza reguly")
        await until(lambda: has("#modal-title", "Automatyzacje"), "lista")
        # szkic przezywa wyjscie do Obecnosci i powrot
        await pg.click("#au-new")
        await pg.fill("#ed-name", "Szkic")
        await pg.click("[data-ed=add][data-s=when]")
        await pg.click("[data-ed=type][data-t=arrive]")
        await pg.click("[data-ed=presence]")
        await until(lambda: has("#modal-title", "Obecność"), "do obecnosci")
        await pg.click("#modal-back")
        await until(lambda: has("#modal-title", "Nowa automatyzacja"), "wstecz")
        ok(await pg.input_value("#ed-name") == "Szkic" and await pg.locator(".ed-when .ed-card").count() == 1, "szkic zostal")
        # kazdy rodzaj wyzwalacza, warunku i akcji da sie narysowac i odczytac
        bad = await ev("""() => { const out = []; for (const s of ['when', 'if', 'do']) for (const t of Object.keys(SPEC[s])) { ED.d = {name: 'x', icon: 'x', when: [], if: [], do: []}; ED.kind = 'rule';
            ED.d[s].push(Object.assign({type: t}, clone(SPEC[s][t].d))); try { edDraw(); const a = JSON.stringify(ED.d[s][0]); edRead(); edDraw(); edRead(); if (t !== 'sensor' && t !== 'light' && JSON.stringify(ED.d[s][0]) !== a) out.push([s, t, a, ED.d[s][0]]); } catch (e) { out.push([s, t, String(e)]); } } return out; }""")
        ok(not bad, bad)
        # wszystkie gotowe przyklady otwieraja sie w edytorze z kompletem pol i nic nie zmienia sie od samego otwarcia
        bad = await ev("""async () => { const a = await loadAuto(), out = [], a0 = {scenes: a.scenes};
            const items = a.templates.map((t) => ['rule', t.rule]).concat(a0.scenes.map((x) => ['scene', x]));
            for (const [k, raw] of items) { openEditor(k, Object.assign({icon: 'x'}, clone(raw))); edRead(); edRead();
              for (const s of ['when', 'if', 'do']) (raw[s] || []).forEach((x, i) => { for (const f of Object.keys(x)) if (JSON.stringify(ED.d[s][i][f]) !== JSON.stringify(x[f]) && s + x.type !== 'whensensor') out.push([raw.name, x.type, f, x[f], ED.d[s][i][f]]); });
              if ([...document.querySelectorAll('#ed-body select')].some((e) => e.value === '' && !/window|look|-id$|measure/.test(e.id))) out.push([raw.name, 'puste pole wyboru']);
              if ([...document.querySelectorAll('#ed-body .checks')].some((e) => !e.querySelector('input:checked'))) out.push([raw.name, 'brak dni']); } return out; }""")
        ok(not bad, bad)
        await ev("closeModal()")
        # --- szablon, dziennik, sceny
        await ev("navRoot(openTemplates)")
        await pg.click("[data-tp]:has-text('Pranie skończone')")
        await pg.select_option("#e-when-0-id", "bf_test_mikrofala")
        await pg.click("#ed-save")
        await until(lambda: any(x["name"] == "Pranie skończone" and x["when"][0]["id"] == "bf_test_mikrofala" for x in h.auto.rules), "szablon zapisany")
        await ev("navRoot(openAutoLog)")
        await until(lambda: has("#modal-title", "Dziennik"), "dziennik")
        await ev("navRoot(openScenes)")
        await pg.click("#sc-new")
        await pg.fill("#ed-name", "Kino")
        await pg.fill("#ed-phrase", "robimy kino")
        await pg.click("[data-ed=add][data-s=do]")
        ok(await pg.locator("[data-ed=type][data-t=scene]").count() == 0, "scena w scenie niedostepna")
        await pg.click("[data-ed=type][data-t=screen]")
        await pg.click("#ed-save")
        await until(lambda: h.auto.voice("robimy kino"), "scena z haslem")
        # --- szukaj w domu: udawane Shelly w sieci i czujnik, glosnik, telefon przez Bluetooth
        h.lan.scanner.result = {"at": int(time.time()), "busy": False, "problem": "", "rows": [
            {"ip": "10.0.0.7", "mac": "aa", "random": False, "name": "Żarówka <b>", "icon": "💡", "desc": "Shelly — można dodać", "driver": "shelly", "state": "new", "auth": False, "model": "S3"},
            {"ip": "10.0.0.8", "mac": "ab", "random": False, "name": "TV", "icon": "📺", "desc": "Chromecast", "driver": "", "state": "info", "auth": False, "model": ""}]}
        base = {"rssi": -60, "paired": False, "connected": False, "values": {}, "random": False, "encrypted": False, "added": False}
        h.bt.found = lambda since=0: [dict(base, mac="AA:00:00:00:00:01", name="SBHT", kind="sensor", icon="🌡️", desc="czujnik BLE", values={"temperature": 20.1}),
                                      dict(base, mac="AA:00:00:00:00:02", name="JBL", kind="audio", icon="🔊", desc="głośnik / słuchawki"),
                                      dict(base, mac="AA:00:00:00:00:03", name="Telefon P", kind="phone", icon="📱", desc="telefon")]
        ops = []

        async def audio(mac, op):
            ops.append((mac, op))
            return {"ok": True, "connected": True}
        h.bt.audio = audio
        h.presence.bt = lambda mac: "here"
        await ev("navRoot(openScan)")
        await until(lambda: has("#sn-body", "Żarówka <b>"), "nazwa z sieci bez HTML")
        ok(await pg.locator("#sn-body [data-s-a=lan-add]").count() == 1 and "20,1 °C" in await txt("#sn-body"), "wyniki")
        await pg.click("[data-s-a=ble-add]")
        await until(lambda: "ble:AA:00:00:00:00:01" in h.sensors.added(), "czujnik BLE dodany")
        await pg.click("[data-s-a=audio]")
        await until(lambda: ops == [("AA:00:00:00:00:02", "connect")], ops)
        await pg.wait_for_selector("#sn-msg .ok-box")
        await pg.click("[data-s-a=mine]")
        await until(lambda: h.cfg["presence"]["bt_phones"] == ["Telefon P|aa:00:00:00:00:03"], h.cfg["presence"].get("bt_phones"))
        ok(await pg.locator("#sn-body").is_visible(), "ekran szukania dalej otwarty")
        # --- obecnosc: Bluetooth, nazwa okna harmonogramu
        await ev("navRoot(openPresence)")
        await until(lambda: has("#pr-bt", "Telefon P"), "telefon BT w obecnosci")
        await pg.click("#pr-sadd")
        await pg.fill("[data-rn='0']", "Praca")
        ok(await pg.locator("#pr-bt [data-gap]").input_value() == "30", "telefon: powitanie po 30 min")
        await pg.click("[data-btrole='0']")
        ok(await pg.locator("#pr-bt [data-gap]").input_value() == "180", "zegarek: po 3 h")
        await pg.select_option("#pr-bt [data-gap]", "60")
        await pg.click("[data-pv='15'][data-for=pr-gmin]")
        await pg.click("#pr-save")
        await until(lambda: h.presence.schedule() and h.presence.schedule()[0]["name"] == "Praca" and h.cfg["presence"]["bt_watches"], (h.cfg["presence"]["schedule"], h.cfg["presence"]["bt_watches"]))
        await pg.wait_for_function("$('modal').hidden")
        ok(h.cfg["presence"]["greet_gap"] == ["aa:00:00:00:00:03|60"] and h.greeting.info() == {"enabled": True, "minutes": 15}, (h.cfg["presence"]["greet_gap"], h.greeting.info()))
        # --- czujniki: nazwa i pokoj
        await ev("navRoot(openSensors)")
        await pg.fill(f"[data-sn-n='{sid}']", "Okno sypialni")
        await pg.click("#sen-ok")
        await until(lambda: h.sensors.name(sid) == "Okno sypialni", "nazwa czujnika")
        # --- powitanie: karta na panelu, napis pod zegarem, dotyk zamyka
        await h.house.auto_action({"type": "banner", "title": "Witaj w domu!", "text": "Nie było Cię 2 godziny"})
        await pg.wait_for_selector("#greet.show")
        ok("Nie było Cię 2 godziny" in await txt("#greet") and await txt("#sv-banner b") == "Witaj w domu!", "powitanie")
        h.greeting.banner["ts"] -= 10
        await pg.click("#greet")
        await until(lambda: h.greeting.banner is None, "dotyk zamyka powitanie")
        await h.house.auto_action({"type": "banner", "title": "Witaj w domu!", "text": "", "minutes": 5})
        await pg.wait_for_selector("#greet.show")
        await pg.mouse.click(400, 740)           # dotyk obok karty, zaraz po poprzednim
        await until(lambda: h.greeting.banner is None, "dotyk gdziekolwiek zamyka powitanie")
        await pg.wait_for_function("!$('greet').classList.contains('show')")
        await h.house.auto_action({"type": "banner", "title": "Witaj w domu!", "text": "", "minutes": 5})
        await pg.wait_for_selector("#greet.show")
        h.greeting.banner["until"] = 0
        h.greeting.end(h.greeting.banner)
        await pg.wait_for_function("!$('greet').classList.contains('show') && $('sv-banner').hidden")
        # --- polecenia dla ekranu z automatyzacji
        await h.house.auto_action({"type": "screen", "op": "saver"})
        await pg.wait_for_function("S.asleep === true && !S.dark")
        await h.house.auto_action({"type": "page", "page": 3})
        await pg.wait_for_function("S.asleep === false && S.page === 2")
        await h.house.auto_action({"type": "screen", "op": "off"})
        await pg.wait_for_function("S.dark === true")
        await h.house.auto_action({"type": "banner", "title": "Hej!", "text": ""})
        await pg.wait_for_function("S.dark === false && S.asleep === true")
        ok(await pg.locator("#sv-banner").is_visible(), "ciemny ekran: powitanie pokazuje wygaszacz")
        await ev("wake()")
        # --- edytor: gotowa strona, wszystkie moduly na pustych i pelnych danych, daty
        await pg.click("#btn-edit")
        await pg.click("[data-edit=page-add]")
        await pg.click("[data-pg]:has-text('Sypialnia')")
        ok(await txt("#pages button.on") == "Sypialnia" and await pg.locator("#grid .mod").count() == 6, "gotowa strona")
        await pg.click("[data-edit=save]")
        await pg.wait_for_function("!S.edit && S.panel.pages.length === 5")
        bad = await ev("""() => { const out = [], st = S.state, keep = {s: st.sensors, a: st.auto, l: st.lists, d: st.devices};
            for (const t of PAGE_TPL) for (const m of t.f()) { if (!MODULES[m.type]) out.push([t.k, m.type]); if (t.f().some((o, i) => t.f().some((q, j) => i !== j && overlaps(o, q)) || o.x + o.w > 12 || o.y + o.h > 8)) out.push([t.k, 'uklad']); }
            for (const empty of [0, 1]) { if (empty) Object.assign(st, {sensors: undefined, auto: undefined, lists: undefined, devices: []});
              for (const k of ['room', 'switches', 'myscenes', 'autos', 'sensors', 'presence', 'todo', 'gauge', 'greeting', 'dimmer', 'qr', 'dates', 'switch']) for (const ph of [30, 200]) {
                try { const x = MODULES[k].render({id: 'x', config: clone(MODULES[k].def)}, {pw: 260, ph}); if (/undefined|NaN/.test(x)) out.push([k, empty, x.slice(0, 200)]); } catch (e) { out.push([k, empty, String(e)]); } } }
            Object.assign(st, {sensors: keep.s, auto: keep.a, lists: keep.l, devices: keep.d}); return out; }""")
        ok(not bad, bad)
        dt = await ev("""() => { const n = (d, r, t) => { const x = nextDate({d, r}, new Date(t + 'T10:00')); return x ? x.toLocaleDateString('sv') : null; };
            return [n('2026-01-05', '2week', '2026-12-22'), n('2026-12-22', 'none', '2026-12-22'), n('2026-12-21', 'none', '2026-12-22'), n('2026-01-31', 'month', '2026-02-10'), n('2024-02-29', 'year', '2026-02-10'),
              n('2026-03-28', 'week', '2026-04-01'), n('2026-12-24', 'year', '2026-12-25'), wifiQr('Dom;1', 'a:b')]; }""")
        ok(dt == ["2027-01-04", "2026-12-22", None, "2026-02-28", "2026-02-28", "2026-04-04", "2027-12-24", "WIFI:T:WPA;S:Dom\\;1;P:a\\:b;;"], dt)
        await pg.click("#pages [data-page='1']")
        await pg.click(".mod[data-mid=c-dates] [data-a=dates-open] >> nth=0")
        await pg.fill("#dt-t", "Śmieci")
        await pg.click("#dt-add")
        await pg.click("#dt-save")
        await until(lambda: has(".mod[data-mid=c-dates]", "Śmieci"), "data dodana")
        # --- wyglad: motyw, tlo, wlaczniki, motyw nocny
        await ev("navRoot(openLook)")
        await pg.click("[data-theme=goth]")
        await pg.select_option("#lk-bg", "serca")
        await pg.select_option("#lk-sw", "neon")
        await pg.select_option("#lk-night", "oled")
        await until(lambda: h.panel.load()["theme"].get("night") == "oled", "zapis motywu")
        ok(await ev("[document.body.dataset.theme, document.body.dataset.bg, document.body.dataset.sw]") == ["goth", "serca", "neon"], "motyw i tlo")
        await ev("(S.state.screen.night = true, homeState(S.state))")
        ok(await ev("document.body.dataset.theme") == "oled", "motyw nocny")
        await ev("(S.state.screen.night = false, homeState(S.state), closeModal())")
        ok(await ev("document.body.dataset.theme") == "goth", "rano wraca dzienny")
        # duzo stron: aktywna zakladka widoczna
        await ev("(() => { for (let i = 0; i < 10; i++) S.panel.pages.push({id: 'z' + i, title: 'Strona numer ' + i, modules: []}); renderPage(); goPage(14); })()")
        await pg.wait_for_timeout(600)
        ok(await ev("(() => { const a = document.querySelector('#pages .on').getBoundingClientRect(), b = $('pages').getBoundingClientRect(); return a.left >= b.left - 1 && a.right <= b.right + 1; })()"), "aktywna zakladka miesci sie w pasku")
        # --- opieka nad domem: "Na teraz", pasek, wygaszacz, bateria, ostrzezenia, raport, kopia
        await ev("closeModal()")
        real_src = h.care.now_sources
        it = attention.item
        fake = [it("power:lost", "bad", "🔋", "Brak prądu w domu", "Od 14:10. Bateria 71%.", "battery"),
                it("long:tuya:x", "warn", "🔥", "PIEKARNIK działa od 2 h", "Pobiera ok. 1900 W.", "energy"),
                it("report:x", "info", "📊", "Raport tygodniowy jest gotowy", "", "report")]
        h.care.now_sources = lambda: fake
        await h.care.attention_tick()
        await ev("goPage(1)")
        await until(lambda: has(".mod[data-mid=c-now]", "Brak prądu w domu"), "modul Na teraz na stronie Centrum")
        await until(lambda: has("#sbar .st-now", "2 sprawy"), "liczba spraw na pasku")
        ok("Brak prądu" in await pg.evaluate("$('sv-status').textContent") and "Raport" not in await pg.evaluate("$('sv-status').textContent"), "wygaszacz: tylko wazne")
        await pg.click("#sbar .st-now")
        await until(lambda: has("#modal-title", "Na teraz"), "okno Na teraz")
        ok(await pg.locator("#modal .now-row").count() == 3, "wszystkie sprawy")
        await pg.click("#modal [data-a=now-dismiss][data-id='long:tuya:x']")
        await until(lambda: "long:tuya:x" in h.attention.hidden, "Wiem")
        await until(lambda: has("#modal-foot", "Pokaż ukryte (1)"), "ukryta sprawa")
        await pg.click("#now-back")
        await until(lambda: not h.attention.hidden, "przywrocona")
        d = _d / "power_supply"
        for f, v in {"BAT0/type": "Battery", "BAT0/capacity": "100", "BAT0/charge_behaviour": "[auto] inhibit-charge force-discharge", "BAT0/charge_full": "23", "BAT0/charge_full_design": "36",
                     "AC/type": "Mains", "AC/online": "1"}.items():
            (d / f).parent.mkdir(parents=True, exist_ok=True)
            (d / f).write_text(v)
        h.battery.history = [{"from": time.time() - 9000, "to": time.time() - 6300, "kind": "outage"}]
        await h.care.battery_tick()
        await pg.click("#modal [data-a=now-open][data-go=battery]")
        await until(lambda: has("#modal-title", "Bateria"), "okno baterii")
        ok("Brak prądu: 45 min" in await txt("#modal-body") and "64% fabrycznej" in await txt("#modal-body"), await txt("#modal-body"))
        await ev("($('bt-lim').value = 70, $('bt-lim').oninput())")
        await pg.click("#bt-ok")
        await until(lambda: h.battery.limit() == 70, "limit z panelu")
        await until(lambda: has("#modal-title", "Na teraz"), "po zapisie wstecz")
        await ev("closeModal()")
        await pg.click("#btn-settings")
        await pg.click("[data-m=warnings]")
        await pg.fill("#wa-t", "3064, 3021")
        await pg.click("#wa-ok")
        await until(lambda: h.cfg["alerts"]["teryt"] == "3064, 3021", "powiaty z panelu")
        rep = report
        mon = rep.monday(time.time(), h.reports.tz, 1)
        b0, b1 = rep.bounds(mon, h.reports.tz)[0] - 8 * 86400, rep.bounds(mon, h.reports.tz)[7]
        rows = [(u, t, w, 3600) for u, w in (("a", 60), ("b", 90)) for t in range(b0 // 3600 * 3600, b1, 3600)]
        h.reports.items = [rep.build(rows, {"a": "LODÓWKA <b>", "b": "KOMPUTER"}, mon, h.reports.tz, time.time())]
        await ev("navRoot(openReport)")
        await until(lambda: has("#modal-body", "25,2 kWh"), "raport")
        ok(await pg.locator(".wk > div").count() == 7 and await pg.locator(".wk-t tbody tr").count() == 2 and "LODÓWKA <b>" in await txt(".wk-t") and "tyle samo" in await txt(".wk-sum"), "slupki i tabela")
        await until(lambda: h.reports.seen == mon.isoformat(), "obejrzany raport nie przypomina")
        await ev("navRoot(openBackup)")
        await until(lambda: has("#modal-title", "Kopia ustawień"), "kopia")
        await pg.click("#bk-now")
        await until(lambda: has("#modal-body .ok-box", "Kopia zapisana"), "kopia zapisana")
        restarts = []
        h.care.restart_later = lambda: restarts.append(1)
        await pg.locator("[data-bk]").first.click()
        await until(lambda: has("#modal-body", "Przywrócić kopię"), "pytanie przed przywroceniem")
        ok(not restarts, "samo dotkniecie nic nie przywraca")
        await pg.click("#modal-foot button:has-text('Przywróć')")
        await until(lambda: restarts, "przywrocone i restart")
        await ev("closeModal()")
        h.care.now_sources = real_src
        # stary uklad: druga pogoda na stronie Centrum zamienia sie raz na "Na teraz"; zmieniony uklad zostaje bez zmian
        mig = await ev("""() => { const m = (x) => [{id: 'dom', modules: [{type: 'weather'}]}, {id: 'centrum', modules: [Object.assign({id: 'w', type: 'weather', x: 8, y: 0, w: 4, h: 2}, x)]}];
            const a = {mig: 1, pages: m({})}, b = {mig: 1, pages: m({x: 0})}, c = {mig: 2, pages: m({})}; return [migratePages(a), a.pages[1].modules[0].type, a.mig, migratePages(b), b.pages[1].modules[0].type, migratePages(c), c.pages[1].modules[0].type]; }""")
        ok(mig == [True, "alerts", 2, True, "weather", False, "weather"], mig)
        ok(not errs, errs)

        # --- telefon
        c = await b.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
        ph = await c.new_page()
        ph.on("pageerror", lambda e: errs.append(str(e)))
        await ph.add_init_script("window.__said=[];Object.defineProperty(window,'speechSynthesis',{value:{speak(u){window.__said.push(u.text);setTimeout(()=>u.onend&&u.onend(),30)},cancel(){},getVoices(){return[{lang:'pl-PL',name:'P'}]}}});")
        await panel_demo.open_panel(ph, "http://127.0.0.1:18647/?view=simple")
        await ph.wait_for_selector("#mb-dyn .p3-scenes")
        ok("Okno sypialni" in await ph.inner_text("#mb-dyn3") and "Zakupy" in await ph.inner_text("#mb-dyn3"), "telefon: czujniki i lista")
        await ph.click("#mb-dyn3 [data-a=todo-add] >> nth=0")
        await ph.fill("#f_text", "Masło")
        await ph.click("#form-ok")
        await until(lambda: any(x["text"] == "Masło" for x in h.lists.data["zakupy"]), "telefon: dopisane")
        await h.house.auto_action({"type": "say", "text": "Witaj!", "where": "phone"})
        await ph.wait_for_function("window.__said.includes('Witaj!')")
        ok(True, "telefon: mowa z automatyzacji")
        ok("Raport tygodniowy" in await ph.inner_text("#mb-dyn3") and "Kopia ustawień" in await ph.inner_text("#mb-dyn3"), "telefon: raport i opieka")
        for scr in ("openNow", "openBattery", "openWarnings", "openReport", "openBackup", "openAutos", "openScenes", "openScan", "openSensors", "openPresence", "openLook"):
            await ph.evaluate(f"navRoot({scr})")
            await ph.wait_for_timeout(500)
            w = await ph.evaluate("[$('modal-body').scrollWidth - $('modal-body').clientWidth, document.documentElement.scrollWidth]")
            ok(w[0] <= 1 and w[1] <= 390, (scr, w))
        await ph.evaluate("navRoot(openAutos)")
        await ph.wait_for_timeout(300)
        await ph.click("[data-au=edit] >> nth=0")
        w = await ph.evaluate("$('modal-body').scrollWidth - $('modal-body').clientWidth")
        ok(w <= 1, ("edytor na telefonie", w))
        ok(not errs, errs)
        await b.close()
    await runner.cleanup()


asyncio.run(main())
print(f"TEST NOWYCH EKRANOW OK: {N} sprawdzen")
