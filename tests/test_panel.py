"""Testy nowego panelu po stronie uslugi: kolory zarowki (Tuya v2), uklad panelu, minutniki,
ustawienia ekranu w config.toml, podsumowanie energii i API przez HTTP (na udawanym sprzecie)."""
import asyncio
import json, re, sys, tempfile, time
from pathlib import Path

from yarl import URL

sys.path.insert(0, str(Path(__file__).resolve().parent))
import panel_demo  # noqa: E402  (podmienia tinytuya i speech, zanim zaladuje hub)
from domhub.devices.light import hex_to_hsv, hsv_format, hsv_parse, hsv_to_hex  # noqa: E402
from domhub.devices.tuya import TuyaDevice  # noqa: E402
from domhub.screen.panel import WEB_DIR, validate_panel  # noqa: E402
from domhub.system import sheet_setup  # noqa: E402

N = 0


def ok(cond, msg):
    global N
    if not cond:
        raise AssertionError(msg)
    N += 1


# --- konwersje kolorow ---------------------------------------------------------------
ok(hsv_format(360, 1000, 1000) == "016803e803e8", hsv_format(360, 1000, 1000))
ok(hsv_parse("016803e803e8") == (360, 1000, 1000), "hsv_parse")
ok(hsv_parse("zly") is None and hsv_parse(None) is None, "hsv_parse zle dane")
ok(hex_to_hsv("#ff0000") == (0, 1000, 1000), hex_to_hsv("#ff0000"))
ok(hex_to_hsv("#0000ff")[0] == 240, "niebieski 240")
ok(hsv_to_hex(120, 1000) == "#00ff00", hsv_to_hex(120, 1000))

# --- polecenia dla zarowki v2 (ROOM LED z fixtures) ---------------------------------
raw = next(d for d in panel_demo.FIX if d["category"] == "dj")
bulb = TuyaDevice(raw, {})
bulb.dps = {"20": True, "21": "white", "22": 500, "23": 300, "24": "000003e803e8"}
bulb._classify()
e = bulb.entities()[0]
ok(e["kind"] == "bulb" and set(e["caps"]) == {"brightness", "temp", "color"}, e)
ok(e["temp"] == 30 and e["mode"] == "white", e)
v = bulb.command(bulb.id, color="#00ff00")
ok(v == {"21": "colour", "24": "007803e803e8", "20": True}, v)
v = bulb.command(bulb.id, color="#ff0000", brightness=20)
ok(v["24"] == "000003e800c8", v)
v = bulb.command(bulb.id, temp=80)
ok(v == {"23": 800, "21": "white", "20": True}, v)
bulb.dps.update({"21": "colour", "24": "007803e803e8"})
v = bulb.command(bulb.id, brightness=50)
ok(v == {"24": "007803e801f4", "20": True}, f"jasnosc w trybie koloru zmienia V: {v}")
e = bulb.entities()[0]
ok(e["mode"] == "colour" and e["color"] == "#00ff00" and e["brightness"] == 100, e)
v = bulb.command(bulb.id, brightness=50, temp=10)
ok(v["21"] == "white" and v["23"] == 100 and "22" in v, f"barwa wraca do bieli: {v}")
v = bulb.command(bulb.id, on=False)
ok(v == {"20": False}, v)

# --- walidacja ukladu ---------------------------------------------------------------------
default = json.loads((WEB_DIR / "default_panel.json").read_text(encoding="utf-8"))
ok(validate_panel(default)["pages"][0]["title"] == "Dom", "domyslny uklad poprawny")
p = validate_panel({"pages": [{"title": "A", "modules": [{"type": "clock", "x": 11, "y": 7, "w": 5, "h": 5},
                                                               {"bad": 1}, "x"]}]})
m = p["pages"][0]["modules"]
ok(len(m) == 1 and (m[0]["x"], m[0]["y"], m[0]["w"], m[0]["h"]) == (11, 7, 1, 1), f"przyciecie do siatki: {m}")
for bad in ({}, {"pages": []}, {"pages": "x"}, {"pages": [{"modules": [{"type": "x"}] * 170}]}):
    try:
        validate_panel(bad)
        ok(False, f"powinien odrzucic {str(bad)[:40]}")
    except ValueError:
        ok(True, "")

# --- zapis liczb w TOML (ustawienia ekranu z panelu) ------------------------------------
t = '[screen]\nidle_seconds = 180   # komentarz\nnight_start = "22:30"\n'
t = sheet_setup.set_value(t, "screen", "idle_seconds", 60)
t = sheet_setup.set_value(t, "screen", "night_start", "23:00")
t = sheet_setup.set_value(t, "screen", "brightness_day", 70)
import tomllib  # noqa: E402
ok(tomllib.loads(t)["screen"] == {"idle_seconds": 60, "night_start": "23:00", "brightness_day": 70}, t)
ok("# komentarz" in t, "komentarz zachowany")


# --- usluga przez HTTP ----------------------------------------------------------------------
async def main():
    from aiohttp import ClientSession
    h, runner, d = await panel_demo.start(18610, days=2)
    api = "http://127.0.0.1:18610"
    async with ClientSession() as cs:
        async def call(method, path, body=None):
            async with cs.request(method, api + path, json=body) as r:
                return r.status, await r.json()

        async with cs.get(api + "/") as r:
            html = await r.text()
        ok(re.search(r'<script type="module" src="/static/v\d+/js/main\.js">', html) and "__" not in html, "index z wersja plikow")
        links = re.findall(r'(?:src|href)="(/static/v\d+/[^"]+)"', html)
        ok(len(links) > 80 and not any("worklet" in x for x in links), "moduly JS i CSS wczytywane z gory")
        bad = []
        for x in links:
            async with cs.get(api + x) as r:
                if r.status != 200 or "immutable" not in r.headers["Cache-Control"] or ("css" if x.endswith(".css") else "javascript") not in r.content_type:
                    bad.append(x)
        ok(not bad, bad)
        for x in ("/static/v1/js/nie_ma.js", "/static/v1/js/..%2f..%2fhub.py", "/static/v1/js/%2e%2e/%2e%2e/hub.py"):
            async with cs.get(URL(api + x, encoded=True)) as r:
                ok(r.status == 404, f"bez wychodzenia z katalogu: {x}")
        st, pnl = await call("GET", "/api/panel")
        ok([x["title"] for x in pnl["pages"]] == ["Dom", "Centrum", "Prąd", "Narzędzia"], "domyslny panel")
        pnl["pages"][0]["title"] = "Mój dom"
        st, res = await call("PUT", "/api/panel", pnl)
        ok(st == 200 and res["ok"] and (d / "panel.json").exists(), res)
        st, pnl2 = await call("GET", "/api/panel")
        ok(pnl2["pages"][0]["title"] == "Mój dom", "zapisany uklad")
        st, res = await call("PUT", "/api/panel", {"pages": "zle"})
        ok(st == 400, "zly uklad -> 400")
        st, res = await call("POST", "/api/panel/reset", {})
        ok(res["panel"]["pages"][0]["title"] == "Dom" and not res["panel"].get("presets"), "reset")
        # wlasne tryby (takze tryb jednej zarowki) zostaja po przywroceniu domyslnego ukladu
        pnl["presets"] = [{"id": "u_x1", "n": "Wieczór", "e": "🌙", "v": {"brightness": 30, "temp": 5}, "dev": "bf_test_room_led"},
                          {"id": "u_x2", "n": "Zły", "e": "⭐", "v": {"brightness": 30}, "dev": "zle id!"}]
        st, res = await call("PUT", "/api/panel", pnl)
        ok(res["ok"] and res["panel"]["presets"][0]["dev"] == "bf_test_room_led" and "dev" not in res["panel"]["presets"][1], res["panel"]["presets"])
        st, res = await call("POST", "/api/panel/reset", {})
        ok(res["panel"]["pages"][0]["title"] == "Dom" and [p["id"] for p in res["panel"]["presets"]] == ["u_x1", "u_x2"], ("tryby zostaja", res["panel"].get("presets")))

        bid = "bf_test_room_led"
        st, res = await call("POST", f"/api/device/{bid}", {"color": "#0000ff"})
        ok(res["ok"] and panel_demo.STATE[bid]["21"] == "colour" and panel_demo.STATE[bid]["24"].startswith("00f0"),
           panel_demo.STATE[bid])
        st, res = await call("POST", f"/api/device/{bid}", {"color": "niebieski"})
        ok(st == 400, "zly kolor -> 400")
        st, res = await call("POST", "/api/all", {"kind": "bulb", "temp": 0, "brightness": 40})
        ok(res["ok"] and panel_demo.STATE[bid]["21"] == "white" and panel_demo.STATE[bid]["23"] == 0, panel_demo.STATE[bid])
        lod = panel_demo.STATE["bf_test_lodowka"]["1"]
        st, res = await call("POST", "/api/all", {"on": False})
        ok(panel_demo.STATE[bid]["20"] is False and panel_demo.STATE["bf_test_lodowka"]["1"] == lod,
           "zgas wszystko gasi tylko swiatla")

        st, res = await call("POST", "/api/timers", {"seconds": 2, "label": "Herbata",
                                                    "action": {"type": "device", "id": "bf_test_komputer", "on": False}})
        ok(res["ok"], res)
        st, s1 = await call("GET", "/api/state")
        ok(s1["timers"] and s1["timers"][0]["label"] == "Herbata", s1["timers"])
        st, res = await call("POST", "/api/timers", {"seconds": 600, "label": "Pauza"})
        tid = res["id"]
        await call("POST", f"/api/timers/{tid}/pause", {})
        await asyncio.sleep(3.5)
        st, s2 = await call("GET", "/api/state")
        ok([t["label"] for t in s2["timers"]] == ["Pauza"] and s2["timers"][0]["paused"], s2["timers"])
        ok(s2["flash"] and "Herbata" in s2["flash"]["text"] and "KOMPUTER" in s2["flash"]["text"], s2["flash"])
        ok(panel_demo.STATE["bf_test_komputer"]["1"] is False, "minutnik wylaczyl komputer")
        st, res = await call("POST", f"/api/timers/{tid}/cancel", {})
        st, res = await call("POST", "/api/timers/nie-ma/cancel", {})
        ok(st == 404, "nieznany minutnik -> 404")

        st, sm = await call("GET", "/api/energy/summary")
        ok(sm["ok"] and len([x for x in sm["devices"] if x["id"].startswith("tuya:")]) == 6 and sm["month_kwh"] > 0 and sm["baseline_w"] > 0, sm)
        ok([x["id"] for x in sm["devices"] if x["id"].startswith("szac:")] == ["szac:bf_test_room_led"],
           "zarowka bez czujnika: szacunek domyslnie wlaczony")
        lodowka = next(x for x in sm["devices"] if x["name"] == "LODÓWKA")
        ok(abs(lodowka["baseline_w"] - 2.5) < 0.6, f"stale zuzycie lodowki ~2.5 W: {lodowka}")
        ok(sm["devices"][0]["today_kwh"] >= sm["devices"][-1]["today_kwh"], "posortowane")
        now = int(time.time())
        st, tot = await call("GET", f"/api/energy/total?kind=h&from={now - 86400}&to={now}")
        ok(tot["ok"] and 20 <= len(tot["rows"]) <= 25 and tot["rows"][0][1] > 0, tot["rows"][:2])
        st, s3 = await call("GET", "/api/state")
        ok(any(x.get("power_w") for x in s3["devices"] if x["kind"] == "switch"), "moc w encjach gniazdek")

        st, cfg = await call("GET", "/api/settings")
        ok(cfg["screen"]["idle_seconds"] == 0, cfg)
        st, res = await call("PUT", "/api/settings", {"screen": {"idle_seconds": 300, "brightness_night": 200, "night_start": "23:15"}})
        ok(res["ok"] and res["screen"]["idle_seconds"] == 300 and res["screen"]["brightness_night"] == 100, res)
        saved = tomllib.loads((d / "config.toml").read_text(encoding="utf-8"))
        ok(saved["screen"]["idle_seconds"] == 300 and saved["screen"]["night_start"] == "23:15"
           and saved["energy"]["poll_seconds"] == 5, "ustawienia w config.toml, reszta nietknieta")
        st, res = await call("PUT", "/api/settings", {"screen": {"night_end": "25:99"}})
        ok(st == 400, "zla godzina -> 400")

        # --- ochrona urzadzen ---------------------------------------------------------
        st, s4 = await call("GET", "/api/state")
        prot = {x["id"]: x["protect"] for x in s4["devices"]}
        ok(prot["bf_test_room_led"] == "none" and prot["bf_test_lodowka"] == "confirm", f"domyslna ochrona: {prot}")
        st, res = await call("PUT", "/api/devices/prefs", {"bf_test_lodowka": {"protect": "lock"},
                                                          "bf_test_komputer": {"protect": "none"},
                                                          "nie_ma": {"protect": "lock"}, "bf_test_mikrofala": {"protect": "zle"}})
        ok(res["ok"], res)
        saved = json.loads((d / "device_prefs.json").read_text(encoding="utf-8"))
        ok(set(saved) == {"bf_test_lodowka", "bf_test_komputer"}, f"zapis tylko znanych i poprawnych: {saved}")
        st, res = await call("GET", "/api/devices/prefs")
        ok({x["id"]: x["protect"] for x in res["devices"]}["bf_test_lodowka"] == "lock", "odczyt ochrony")
        before = panel_demo.STATE["bf_test_lodowka"]["1"]
        st, res = await call("POST", "/api/device/bf_test_lodowka", {"on": not before})
        ok(st == 423 and res["locked"] and "LODÓWKA" in res["error"], res)
        ok(panel_demo.STATE["bf_test_lodowka"]["1"] == before, "zablokowana lodowka bez zmian")
        st, res = await call("POST", "/api/all", {"kind": "any", "on": not before})
        ok(panel_demo.STATE["bf_test_lodowka"]["1"] == before, "/api/all pomija zablokowane")
        reply = await h.answers.run({"kind": "lights", "targets": ["bf_test_lodowka"], "on": False}, "wylacz lodowke")
        ok("zablokowane" in reply and panel_demo.STATE["bf_test_lodowka"]["1"] == before, reply)
        await call("POST", "/api/reload", {})
        st, res = await call("POST", "/api/device/bf_test_lodowka", {"on": not before})
        ok(st == 423, "blokada dziala po ponownym wczytaniu urzadzen")
        await call("PUT", "/api/devices/prefs", {"bf_test_lodowka": {"protect": "confirm"}})
        st, res = await call("POST", "/api/device/bf_test_lodowka", {"on": before})
        ok(res["ok"], "po zdjeciu blokady mozna przelaczac")

        # --- aktualizacje (udawany GitHub) ------------------------------------------
        st, s5 = await call("GET", "/api/state")
        ok(s5["version"] == panel_demo.OLD_SHA[:7] and s5["update"]["available"] is False, s5["update"])
        st, up = await call("POST", "/api/update/check", {})
        ok(up["ok"] and up["available"] and up["latest"]["ci"] == "success" and up["latest"]["ahead"] == 2, up)
        ok([c["title"] for c in up["latest"]["commits"]][0] == "Panel: ochrona gniazdek i aktualizacje", "najnowsze zmiany na gorze")
        st, s6 = await call("GET", "/api/state")
        ok(s6["update"]["available"] and s6["flash"]["kind"] == "update", "powiadomienie o aktualizacji")
        panel_demo.GITHUB["ci"] = "failure"
        st, up = await call("POST", "/api/update/check", {})
        ok(up["latest"]["ci"] == "failure", "czerwone testy")
        panel_demo.GITHUB["ci"] = "pending"
        st, up = await call("POST", "/api/update/check", {})
        ok(up["latest"]["ci"] == "pending", "testy w toku")
        panel_demo.GITHUB["ci"] = "success"
        await call("POST", "/api/update/check", {})
        st, res = await call("POST", "/api/update/install", {"sha": panel_demo.NEW_SHA})
        ok(res["ok"] and (d / "update.request").read_text().strip() == panel_demo.NEW_SHA, res)
        st, res = await call("POST", "/api/update/install", {})
        ok(st == 409, "druga aktualizacja w trakcie -> 409")
        st, up = await call("GET", "/api/update")
        ok(up["runner"]["state"] == "queued", up["runner"])
        (d / "update.request").unlink()
        (d / "update.status").write_text(json.dumps({"state": "error", "msg": "Test x nie przeszedł", "ts": 1}))
        st, up = await call("GET", "/api/update")
        ok(up["runner"]["state"] == "error" and "nie przeszedł" in up["runner"]["msg"], up["runner"])
        (d / "update.log").write_text("linia 1\nlinia 2\n")
        st, lg = await call("GET", "/api/update/log")
        ok(lg["lines"] == ["linia 1", "linia 2"], lg)
        st, res = await call("PUT", "/api/update/settings", {"auto": True, "auto_time": "04:15"})
        ok(res["ok"] and res["auto"] and res["auto_time"] == "04:15", res)
        cfgt = tomllib.loads((d / "config.toml").read_text(encoding="utf-8"))
        ok(cfgt["update"]["auto"] is True and cfgt["update"]["auto_time"] == "04:15", cfgt["update"])
        st, res = await call("PUT", "/api/update/settings", {"auto_time": "4:15 rano"})
        ok(st == 400, "zla godzina aktualizacji -> 400")
        from datetime import datetime as _dt
        u = h.updater
        ok(u.in_auto_window(_dt(2026, 12, 12, 4, 20)) and u.in_auto_window(_dt(2026, 12, 12, 6, 10))
           and not u.in_auto_window(_dt(2026, 12, 12, 6, 20)) and not u.in_auto_window(_dt(2026, 12, 12, 4, 10)),
           "okno automatycznej aktualizacji 2 h")
        u.current = ""
        st, res = await call("POST", "/api/update/install", {})
        ok(st == 409 and "REVISION" in res["error"], "bez REVISION nie aktualizuje")

        (d / "mascot").mkdir()
        (d / "mascot" / "idle.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
        st, ms = await call("GET", "/api/mascot")
        ok(ms["files"] == ["idle.svg"], ms)
        async with cs.get(api + "/mascot/idle.svg") as r:
            ok(r.status == 200, "plik maskotki")
        async with cs.get(api + "/mascot/..%2Fconfig.toml") as r:
            ok(r.status == 404, "bez wychodzenia poza katalog maskotki")

        # --- nowe urzadzenia Tuya z chmury (atrapa chmury, skanu i arkusza kluczy) ---
        st, tc = await call("GET", "/api/tuya/cloud")
        ok(tc["ok"] and tc["configured"] is False and tc["keys_sheet"] and tc["key_errors"] == [], tc)
        st, res = await call("POST", "/api/tuya/sync", {"password": "dlugie-haslo-1"})
        ok(st == 400 and res["code"] == "setup", "szukanie bez sejfu -> 400 setup")
        st, res = await call("POST", "/api/tuya/cloud/setup", {"source": "drive", "password": "krotkie", "password2": "krotkie"})
        ok(st == 400 and "10 znaków" in res["error"], res)
        st, res = await call("POST", "/api/tuya/cloud/setup",
                             {"source": "drive", "password": "dlugie-haslo-1", "password2": "dlugie-haslo-1"})
        ok(st == 200 and res["ok"] and res["file"] == "secrets.txt" and res["sheet_saved"], res)
        n_before = len(h.devices.devices)
        st, res = await call("POST", "/api/tuya/sync", {"password": "zle-haslo-123"})
        ok(st == 403 and res["code"] == "password" and len(h.devices.devices) == n_before, "zle haslo -> 403, bez zmian")
        st, res = await call("POST", "/api/tuya/sync", {"password": "dlugie-haslo-1"})
        ok(st == 200 and [a["name"] for a in res["added"]] == ["Lampka nocna"] and res["devices"] == n_before + 1, res)
        st, s9 = await call("GET", "/api/state")
        lamp = next((e for e in s9["devices"] if e["id"] == "bf_test_nowa_lampka"), None)
        ok(lamp and lamp["kind"] == "bulb" and lamp["online"], "nowa lampka od razu w panelu i odpowiada")
        saved = json.loads((d / "devices.json").read_text(encoding="utf-8"))
        ok(saved[-1]["ip"] == "192.168.1.77" and saved[-1]["key"] == "k_nowa_lampka_1", "devices.json z IP ze skanu")
        st, res = await call("POST", "/api/tuya/sync", {"password": "dlugie-haslo-1"})
        ok(res["ok"] and res["changed"] is False and res["added"] == [], "drugie szukanie: nic nowego")
        st, tc = await call("GET", "/api/tuya/cloud")
        ok(tc["configured"] and tc["region"] == "eu" and tc["last_sync"]["changed"] is False, tc)
        # zly klucz (Err 914) -> lista w stanie panelu
        dev = h.devices.devices["bf_test_mikrofala"]
        orig = panel_demo.FakeDevice.status
        panel_demo.FakeDevice.status = lambda self: ({"Error": "Check device key or version", "Err": "914"}
                                                     if self.id == "bf_test_mikrofala" else orig(self))
        await h.devices.poll_all()
        panel_demo.FakeDevice.status = orig
        st, s10 = await call("GET", "/api/state")
        ok(dev.key_error and len(s10["key_errors"]) == 1, s10["key_errors"])
        await h.devices.poll_all()
        st, s11 = await call("GET", "/api/state")
        ok(not dev.key_error and s11["key_errors"] == [], "po poprawnym odczycie znacznik znika")
        # przywroc stan demo dla kolejnych testow
        (d / "tuya_cloud.enc").unlink()
        (d / "devices.json").write_text(json.dumps(panel_demo.FIX, ensure_ascii=False), encoding="utf-8")
        h.devices.load()
    await runner.cleanup()


asyncio.run(main())
print(f"TEST PANELU OK: {N} sprawdzen")
