"""Pasek stanu i obracanie ekranu: health.py (siec, internet na atrapach /sys, /proc i polaczen), status.py (co dziala,
co nie, powody zapasowego silnika glosu), rotation.py (pozycja czujnika, nauka/kalibracja, opoznienie, tryby, xrandr
i dotyk na atrapie), API /api/health/check i /api/rotation. Bez prawdziwej sieci i bez prawdziwego X."""
import asyncio, json, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "app"))
import panel_demo  # noqa: E402
from domhub.screen import rotation  # noqa: E402
from domhub.system import status  # noqa: E402
from aiohttp import ClientSession  # noqa: E402

N = 0


def ok(cond, msg):
    global N
    if not cond:
        raise AssertionError(msg)
    N += 1


# --- rotation: pozycja czujnika i nauka --------------------------------------------------------------
rp = rotation.raw_position
ok(rp(0, -1000, 50) == 0 and rp(1000, 0, 50) == 1 and rp(0, 1000, 50) == 2 and rp(-1000, 0, 50) == 3, "4 pozycje")
ok(rp(0, -200, 1000) is None, "plasko: bez zmiany")
ok(rp(700, -700, 0, prev=0) == 0 and rp(700, -700, 0) in (0, 1, None), "przekatna: zostaje poprzednia")
ok(rp(380, -920, 0, prev=1) == 0, "wyraznie poza przekatna: nowa pozycja")
ok(rotation.fit({}) == (1, 0) and rotation.rotation_for(2, {}) == "inverted", "bez nauki: konwencja iio-sensor-proxy")
# czujnik zamontowany "do gory nogami": jedna probka ustawia przesuniecie dla wszystkich pozycji
c1 = {"0": "inverted"}
ok(rotation.rotation_for(0, c1) == "inverted" and rotation.rotation_for(2, c1) == "normal", ("jedna probka", rotation.fit(c1)))
# czujnik lustrzany: dwie sasiednie probki ustawiaja tez kierunek
c2 = {"0": "normal", "1": "left"}
ok(rotation.fit(c2) == (-1, 0) and rotation.rotation_for(3, c2) == "right" and rotation.rotation_for(2, c2) == "inverted",
   ("lustro z dwoch probek", rotation.fit(c2)))
# sprzeczne probki: wygrywa nowsza
c3 = {"0": "normal", "2": "normal"}
ok(rotation.rotation_for(2, c3) == "normal", "sprzecznosc: nowsza probka")


async def audio_hang():
    """Zawieszona lista mikrofonow (PortAudio) nie zatrzymuje uslugi: po limicie ostatnia znana lista."""
    from domhub.voice import audio
    first = await audio.list_inputs_async(2)
    ok(first and first[0]["name"].startswith("Atrapa mikrofonu"), first)
    keep = audio.list_inputs
    audio.list_inputs = lambda query=None: time.sleep(30) or []
    t0 = time.monotonic()
    again = await audio.list_inputs_async(0.5)
    ok(time.monotonic() - t0 < 2 and again == first, ("limit czasu listy mikrofonow", again))
    audio.list_inputs = keep
asyncio.run(audio_hang())


async def main():
    h, runner, d = await panel_demo.start(18671, days=1)
    api = "http://127.0.0.1:18671"
    try:
        async with ClientSession() as cs:
            async def get(path):
                async with cs.get(api + path) as r:
                    return await r.json()

            async def send(path, body=None, method="post"):
                async with getattr(cs, method)(api + path, json=body or {}) as r:
                    return await r.json()

            # --- siec i internet -------------------------------------------------------------------------
            await h.health.check()
            hs = h.health.state
            ok(hs["internet"] == "ok" and hs["net"]["type"] == "wifi" and hs["net"]["iface"] == "wlan0", hs)
            ok(hs["net"]["ssid"] == "Dom-2.4GHz" and 45 <= hs["net"]["signal"] <= 55 and hs["net"]["dbm"] < -40, hs["net"])
            st = await get("/api/state")
            items = {i["id"]: i for i in st["status"]["items"]}
            ok(set(items) == {"net", "dev", "voice", "listen", "sheet", "sys"}, list(items))
            ok(items["net"]["level"] == "ok" and items["net"]["short"].startswith("Wi-Fi"), items["net"])
            ok(items["dev"]["level"] == "ok" and items["dev"]["short"] == "Tuya 7/7", items["dev"])
            # brak klucza Gemini: Mochi dziala zapasowo przez Vosk - zolty, z powodem
            ok(items["voice"]["level"] == "warn" and "brak klucza" in items["voice"]["short"] and "Vosk" in items["voice"]["short"],
               items["voice"])
            ok(items["listen"]["level"] == "off" and items["sheet"]["level"] == "off", (items["listen"], items["sheet"]))
            ok(st["status"]["level"] == "warn" and st["status"]["problems"] == 1, st["status"]["level"])
            # klucz jest: Gemini dziala, wszystko zielone
            h.cfg["gemini"]["api_key"] = "test-klucz"
            items = {i["id"]: i for i in h.state()["status"]["items"]}
            ok(items["voice"]["level"] == "ok" and items["voice"]["short"] == "Gemini", items["voice"])
            ok(h.state()["status"]["level"] == "ok", "wszystko dziala")
            # internet pada: czerwony internet, Mochi zapasowo z powodem "brak internetu"
            panel_demo.NET["internet"] = False
            r = await send("/api/health/check")
            items = {i["id"]: i for i in r["status"]["items"]}
            ok(items["net"]["level"] == "bad" and "bez internetu" in items["net"]["short"], items["net"])
            # silnik transcribe nie wie sam o braku internetu (zapas przy pierwszym bledzie) - pasek mowi prawde o sieci
            ok(r["status"]["level"] == "bad", r["status"]["level"])
            h.stt.block_until = time.time() + 60
            h.stt.stats["last_error"] = "brak polaczenia"
            items = {i["id"]: i for i in h.state()["status"]["items"]}
            ok(items["voice"]["level"] == "warn" and "brak internetu" in items["voice"]["short"], items["voice"])
            panel_demo.NET.update(internet=True)
            await h.health.check()
            # jeden zgubiony pakiet: druga proba po chwili, pasek nie miga na zolto
            h.health.RETRY, real, tries = 0.01, h.health.connect, []

            async def once(host, port, *a, **k):
                tries.append(host)
                if len(tries) == 1:
                    raise OSError("zgubiony pakiet")
                return await real(host, port, *a, **k)
            h.health.connect = once
            await h.health.check()
            ok(h.health.state["internet"] == "ok" and len(tries) == 3, ("jedna nieudana proba nie zmienia stanu", h.health.state, tries))
            h.health.connect = real
            # DNS nie dziala, a IP tak
            panel_demo.NET.update(internet=True, dns=False)
            await h.health.check()
            ok(h.health.state["internet"] == "dns", h.health.state)
            items = {i["id"]: i for i in h.state()["status"]["items"]}
            ok(items["net"]["level"] == "warn" and items["net"]["short"] == "błąd DNS", items["net"])
            # slaby sygnal
            panel_demo.NET.update(dns=True, signal=20)
            panel_demo.NET["write"]()
            await h.health.check()
            items = {i["id"]: i for i in h.state()["status"]["items"]}
            ok(items["net"]["level"] == "warn" and "słabe" in items["net"]["short"], items["net"])
            panel_demo.NET["signal"] = 52
            h.stt.block_until = 0
            await h.health.check()
            # brak sieci w ogole (kabel i Wi-Fi w dol)
            (h.health.sys_net / "wlan0" / "operstate").write_text("down\n")
            route = (h.health.proc_net / "route").read_text()
            (h.health.proc_net / "route").write_text(route.splitlines()[0] + "\n")
            await h.health.check()
            ok(h.health.state["net"]["type"] == "none" and h.health.state["internet"] == "down", h.health.state)
            items = {i["id"]: i for i in h.state()["status"]["items"]}
            ok(items["net"]["level"] == "bad" and items["net"]["value"] == "brak sieci", items["net"])
            (h.health.sys_net / "wlan0" / "operstate").write_text("up\n")
            (h.health.proc_net / "route").write_text(route)
            await h.health.check()
            # kabel zamiast Wi-Fi
            import shutil
            shutil.rmtree(h.health.sys_net / "wlan0" / "wireless")
            await h.health.check()
            ok(h.health.state["net"]["type"] == "ethernet", h.health.state["net"])
            ok({i["id"]: i for i in h.state()["status"]["items"]}["net"]["short"] == "kabel", "kabel")
            (h.health.sys_net / "wlan0" / "wireless").mkdir()
            await h.health.check()

            # urzadzenie nie odpowiada / zly klucz
            dev = next(iter(h.devices.devices.values()))
            dev.online = False
            items = {i["id"]: i for i in h.state()["status"]["items"]}
            ok(items["dev"]["level"] == "warn" and items["dev"]["short"] == "Tuya 6/7" and dev.name in items["dev"]["detail"],
               items["dev"])
            dev.key_error = True
            items = {i["id"]: i for i in h.state()["status"]["items"]}
            ok(items["dev"]["level"] == "bad" and items["dev"]["go"] == "tuya", items["dev"])
            dev.key_error, dev.online = False, True

            # arkusz: blad wysylki i powrot
            h.energy.cfg["sheet_url"] = "https://script.google.com/x"
            h.energy.sheet.update(configured=True, last_error="HTTP 500", pending=12, last_ok=int(time.time()) - 600)
            items = {i["id"]: i for i in h.state()["status"]["items"]}
            ok(items["sheet"]["level"] == "bad" and "HTTP 500" in items["sheet"]["detail"] and "12" in items["sheet"]["value"],
               items["sheet"])
            h.energy.sheet.update(last_error="", pending=0)
            items = {i["id"]: i for i in h.state()["status"]["items"]}
            ok(items["sheet"]["level"] == "ok" and items["sheet"]["short"] == "10 min temu", items["sheet"])

            # nasluch: telefon polaczony, Mochi wlasnie slucha
            h.phones.listening.add(object())
            h.voice.state["state"] = "listening"
            items = {i["id"]: i for i in h.state()["status"]["items"]}
            ok(items["listen"]["level"] == "ok" and items["listen"]["short"] == "telefon", items["listen"])
            ok(items["voice"]["level"] == "busy" and items["voice"]["short"].startswith("słucha"), items["voice"])
            h.phones.listening.clear()
            h.voice.state["state"] = "off"
            # potwierdzenie "tak/nie" to nie usterka
            h.confirm.pending = {"ids": ["x"], "args": {"on": True}, "name": "PIEKARNIK", "verb": "włączyć", "since": time.time(),
                         "until": time.time() + 30}
            items = {i["id"]: i for i in h.state()["status"]["items"]}
            ok(items["voice"]["level"] in ("ok", "busy"), items["voice"])
            h.confirm.pending = None
            # wybrany silnik "tylko lokalnie" = zielony (to wybor, nie awaria)
            h.cfg["voice"]["engine"] = "local"
            items = {i["id"]: i for i in h.state()["status"]["items"]}
            ok(items["voice"]["level"] == "ok" and "Vosk" in items["voice"]["short"], items["voice"])
            h.cfg["voice"]["engine"] = "transcribe"
            # jedna pozycja nie moze zepsuc calego stanu
            orig = status.listening
            status.listening = lambda hub: 1 / 0
            ok(h.state()["status"] is None and h.state()["devices"], "blad paska nie psuje stanu")
            status.listening = orig
            ok(status.ago(time.time() - 30) == "przed chwilą" and status.ago(time.time() - 7200) == "2 godz. temu", "ago")

            # --- obracanie ekranu (atrapa czujnika i xrandr) ----------------------------------------------
            R = panel_demo.ROT
            rot = h.rotation
            rot.cfg["delay"] = 1.0
            t0 = 1000.0
            await rot.tick(t0)
            ok(rot.raw == 0 and rot.current == "normal" and rot.output == "eDP-1", (rot.raw, rot.current, rot.output))
            # do gory nogami (namiot / zawias w druga strone): dopiero po opoznieniu
            R["xyz"] = (30, 980, 150); R["write"]()
            await rot.tick(t0 + 0.5)
            ok(R["screen"] == "normal", "przed opoznieniem bez zmiany")
            await rot.tick(t0 + 1.7)
            ok(rot.raw == 2 and R["screen"] == "inverted" and rot.current == "inverted", (rot.raw, R["screen"]))
            ok(any(c == "xinput map-to-output 10 eDP-1" for c in R["calls"]), "dotyk obraca sie z obrazem")
            # na boku w trybie "tylko poziomo": obraz zostaje
            R["xyz"] = (990, 20, 100); R["write"]()
            await rot.tick(t0 + 2.0); await rot.tick(t0 + 3.5)
            ok(rot.raw == 1 and R["screen"] == "inverted", "na boku: zostaje poziomo")
            # tryb "takze pionowo"
            r = await send("/api/rotation", {"mode": "auto"}, "put")
            ok(r["ok"] and r["mode"] == "auto" and R["screen"] == "right", (r.get("mode"), R["screen"]))
            # plasko: bez zmiany
            R["xyz"] = (10, 30, 1000); R["write"]()
            await rot.tick(t0 + 5); await rot.tick(t0 + 9)
            ok(R["screen"] == "right", "plasko: bez zmiany")
            # nauka: czujnik pokazuje "normalnie", a Piotr mowi, ze w tej pozycji obraz ma byc do gory nogami
            R["xyz"] = (0, -1000, 60); R["write"]()
            await rot.tick(t0 + 10); await rot.tick(t0 + 12)
            ok(R["screen"] == "normal", R["screen"])
            r = await send("/api/rotation/set", {"rot": "inverted"})
            ok(r["ok"] and r["learned"] and r["calib"] == {"0": "inverted"} and R["screen"] == "inverted", r)
            ok(json.loads((d / "rotation.json").read_text())["calib"] == {"0": "inverted"}, "nauka zapisana")
            # druga pozycja dziala od razu wedlug nauki (przesuniecie o pol obrotu)
            R["xyz"] = (0, 1000, 60); R["write"]()
            await rot.tick(t0 + 13); await rot.tick(t0 + 15)
            ok(R["screen"] == "normal", ("druga pozycja po nauce", R["screen"]))
            r = await send("/api/rotation", {"calib_reset": True}, "put")
            ok(r["calib"] == {} and not r["calibrated"], "zapomniana nauka")
            # zawsze tak samo
            r = await send("/api/rotation", {"mode": "fixed", "fixed": "left"}, "put")
            ok(R["screen"] == "left" and r["mode"] == "fixed", R["screen"])
            R["xyz"] = (0, -1000, 60); R["write"]()
            await rot.tick(t0 + 20); await rot.tick(t0 + 30)
            ok(R["screen"] == "left", "staly obrot nie slucha czujnika")
            # restart X (obrot wraca do kiosk.env) -> DomHub przywraca swoj
            R["screen"] = "normal"; rot._checked = 0
            await rot.tick(t0 + 31)
            ok(R["screen"] == "left", "po restarcie X obrot przywrocony")
            # wylaczone: nie rusza
            await send("/api/rotation", {"mode": "off"}, "put")
            R["screen"] = "normal"; rot._checked = 0
            await rot.tick(t0 + 40)
            ok(R["screen"] == "normal", "tryb wylaczony nie rusza obrotu")
            g = await get("/api/rotation")
            ok(g["ok"] and g["using"] == "iio:device1" and g["sensor_location"] == "lid" and len(g["sensors"]) == 2, g)
            ok((await send("/api/rotation/set", {"rot": "bokiem"}))["ok"] is False, "zly obrot odrzucony")
            ok((await send("/api/rotation", {"mode": "auto_landscape", "delay": 99}, "put"))["delay"] == 10.0, "opoznienie z limitem")
            # brak czujnika
            rot.iio_dir = d / "brak"
            st2 = rot.status()
            ok(st2["using"] is None and st2["sensors"] == [], st2)
            ok(h.state()["rotation"]["sensor"] in (True, False), "stan obrotu w state")
            # pliki panelu: wersja zmienia sie tez po zmianie panel2.js (pamiec przegladarki)
            async with cs.get(api + "/") as resp:
                html = await resp.text()
            ok('id="sbar"' in html and "panel2.js?v=" in html, "pasek stanu w panelu")
    finally:
        await runner.cleanup()


asyncio.run(main())
print(f"TEST PASKA STANU I OBRACANIA OK: {N} sprawdzen")
