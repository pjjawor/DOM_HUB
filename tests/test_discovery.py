"""Urzadzenia Tuya odnajduja sie same po zmianie adresu IP (discovery.py + Hub), straznik kiosku (/api/kiosk),
noc i wygaszacz po stronie uslugi. Prawdziwe gniazda UDP i prawdziwe zaszyfrowane rozgloszenia (tinytuya)."""
import asyncio, json, socket, sys, tempfile, time, types
from pathlib import Path
APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))
speech = types.ModuleType("speech")


class Speaker:
    def __init__(self, cfg): pass
    async def say(self, t): pass
    async def beep(self): pass


speech.Speaker, speech.VoiceListener = Speaker, object
sys.modules["domhub.voice.speech"] = speech
intents = types.ModuleType("intents"); sys.modules["domhub.assistant.intents"] = intents

import tinytuya
from tinytuya.core import udp_helper

CURRENT = {"bf_bulb": "10.0.0.99", "bf_pc": "10.0.0.3"}   # gdzie urzadzenia sa naprawde
UNPOWERED: set[str] = set()                                # "wylaczone przelacznikiem"
KEYS = {"bf_bulb": "kb", "bf_pc": "kp", "bf_new": "kn"}     # klucz, ktory urzadzenie przyjmuje
calls = {"status": 0, "made": []}


class FakeDevice:
    def __init__(self, dev_id, ip, key, version=3.3):
        self.id, self.ip, self.version, self.key = dev_id, ip, version, key
        calls["made"].append((dev_id, ip, version))
    def set_socketTimeout(self, *a): pass
    def set_socketRetryLimit(self, *a): pass
    def set_socketPersistent(self, *a): pass
    def updatedps(self, idx, nowait=False): pass
    def status(self):
        calls["status"] += 1
        if self.id in UNPOWERED or self.ip != CURRENT.get(self.id):
            return {"Error": "Network Error: Device Unreachable", "Err": "905"}
        if self.key != KEYS.get(self.id):
            return {"Error": "Check device key or version", "Err": "914"}
        if self.id == "bf_bulb":
            return {"dps": {"20": True, "21": "white", "22": 500}}
        return {"dps": {"1": True, "19": 1200, "20": 2300}}


tinytuya.Device = FakeDevice

from domhub.devices import discovery  # noqa: E402
from domhub.devices.finder import DeviceFinder  # noqa: E402
from domhub.api import make_app  # noqa: E402
from domhub.config import load_config  # noqa: E402
from domhub.hub import Hub  # noqa: E402
from domhub.devices import tuya_cloud  # noqa: E402
from aiohttp import ClientSession, web  # noqa: E402

n_ok = 0


def ok(cond, msg):
    global n_ok
    if not cond:
        raise SystemExit(f"BLAD: {msg}")
    n_ok += 1


async def _await_for(cond, timeout):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        await asyncio.sleep(0.05)
    return False


def pkt(dev_id, ip, version="3.5"):
    body = json.dumps({"ip": ip, "gwId": dev_id, "active": 2, "ability": 0, "encrypt": True,
                       "productKey": "p", "version": version}).encode()
    if version == "3.5":
        m = tinytuya.TuyaMessage(0, 0x13, None, body, 0, True, tinytuya.PREFIX_6699_VALUE, True)
        return tinytuya.pack_message(m, hmac_key=tinytuya.udpkey)
    enc = body if version == "3.1" else udp_helper.encrypt(body, tinytuya.udpkey)
    return tinytuya.pack_message(tinytuya.TuyaMessage(0, 0x13, 0, b"\0\0\0\0" + enc, 0, True,
                                                      tinytuya.PREFIX_55AA_VALUE, False))


# --- 1. rozgloszenia: wszystkie wersje protokolu, smieci, zapytania aplikacji -------------------------
ok(discovery.parse_packet(pkt("a31", "192.168.1.31", "3.1"), "192.168.1.31") == {"id": "a31", "ip": "192.168.1.31", "version": "3.1"}, "3.1")
ok(discovery.parse_packet(pkt("a33", "192.168.1.33", "3.3"), "192.168.1.33")["version"] == "3.3", "3.3")
ok(discovery.parse_packet(pkt("a35", "192.168.1.35", "3.5"), "192.168.1.35")["id"] == "a35", "3.5 (GCM, prefiks 6699)")
ok(discovery.parse_packet(pkt("a35", "192.168.1.35"), "192.168.1.40")["ip"] == "192.168.1.40", "adres nadawcy wazniejszy niz tresc")
ok(discovery.parse_packet(pkt("a35", "192.168.1.35"), "127.0.0.1")["ip"] == "192.168.1.35", "z petli zwrotnej: adres z tresci")
app_q = tinytuya.pack_message(tinytuya.TuyaMessage(0, tinytuya.REQ_DEVINFO, None, json.dumps({"from": "app", "ip": "1.2.3.4"}).encode(),
                                                   0, True, tinytuya.PREFIX_6699_VALUE, True), hmac_key=tinytuya.udpkey)
ok(discovery.parse_packet(app_q, "192.168.1.5") is None, "zapytanie aplikacji to nie urzadzenie")
ok(discovery.parse_packet(b"\x00\x01smieci", "192.168.1.5") is None and discovery.parse_packet(b"", "x") is None, "smieci")
ok(discovery.parse_packet(pkt("a35", "bzdura"), "tez-bzdura") is None, "bez poprawnego adresu")

PORTS = (26666, 26667, 27000)


async def main():
    d = Path(tempfile.mkdtemp())
    devs = [{"id": "bf_bulb", "key": "kb", "name": "ROOM LED", "ip": "10.0.0.4", "version": "3.5", "category": "dj",
             "mapping": {"20": {"code": "switch_led"}}, "product_name": "Zarowka"},
            {"id": "bf_pc", "key": "kp", "name": "KOMPUTER", "ip": "10.0.0.3", "version": "3.5", "category": "cz"},
            {"id": "sub1", "key": "ks", "name": "CZUJNIK", "sub": True}]
    (d / "devices.json").write_text(json.dumps(devs))
    (d / "config.toml").write_text(f'''
[general]
port = 18656
[voice]
enabled = false
[tuya]
devices_file = "{d / 'devices.json'}"
cloud_vault = "{d / 'tuya_cloud.enc'}"
cloud_state = "{d / 'tuya_cloud.json'}"
poll_seconds = 60
[lan]
enabled = false
[bluetooth]
enabled = false
[energy]
enabled = false
[battery]
sysfs = "{d}/power_supply"
[alerts]
imgw = false
[backup]
drive = false
[update]
state_dir = "{d}"
''')
    other = {"bf_new": {"ip": "10.0.0.50", "version": "3.3"}}
    tuya_cloud.scan_lan = lambda devices, seconds=10: dict(other)      # bez prawdziwego skanu sieci
    cfg = load_config(d / "config.toml")
    h = Hub(cfg)
    # obrot ekranu i siec bez prawdziwego X i internetu (test bywa uruchamiany na Chromebooku)
    async def no_run(*a, **k):
        return 127, "test"

    async def no_net(host, port):
        raise OSError("test")

    async def no_iw(*a):
        return ""
    h.rotation.run, h.rotation.iio_dir, h.rotation.path = no_run, d / "brak-iio", d / "rotation.json"
    h.health.connect, h.health.run = no_net, no_iw
    h.discovery.ports = PORTS
    probes = []
    h.discovery.probe = lambda: probes.append(time.time())
    h.discovery.probe_seconds, h.discovery.fast_seconds = 3, 0.5
    h.finder.schedule_ip_save = lambda delay=0.5: DeviceFinder.schedule_ip_save(h.finder, delay)
    runner = web.AppRunner(make_app(h)); await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 18656).start()
    api = "http://127.0.0.1:18656"
    tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def send(data, port=26667):
        tx.sendto(data, ("127.0.0.1", port))

    async with ClientSession() as cs:
        await asyncio.sleep(1.0)
        await h.devices.poll_all()
        bulb, pc = h.devices.devices["bf_bulb"], h.devices.devices["bf_pc"]
        ok(h.discovery.listening == list(PORTS), h.discovery.listening)
        ok(not bulb.online and pc.online, "start: zarowka pod starym adresem nie odpowiada")
        ok(h.finder.missing(), "brak urzadzenia -> czestsze zapytania")
        await asyncio.sleep(1.2)
        ok(len(probes) >= 2, ("zapytania 'from app' czesciej, gdy ktos nie odpowiada", probes))

        # --- 2. zarowka dostala nowy adres: jedno rozgloszenie i dziala, bez czekania na odczyt co 60 s
        s0 = calls["status"]
        send(b"\x00smieci")
        send(app_q, 27000)
        send(pkt("bf_bulb", "10.0.0.99"))
        await asyncio.sleep(0.6)
        ok(bulb.ip == "10.0.0.99" and bulb.online, ("nowy adres z rozgloszenia", bulb.ip, bulb.online))
        ok(calls["status"] - s0 == 1, "od razu jeden odczyt")
        async with cs.get(api + "/api/state") as r:
            st = await r.json()
        e = next(x for x in st["devices"] if x["device"] == "bf_bulb")
        ok(e["online"] and e["on"] and st["discovery"] is True, e)
        await asyncio.sleep(1.0)
        saved = json.loads((d / "devices.json").read_text())
        sb = next(x for x in saved if x["id"] == "bf_bulb")
        ok(sb["ip"] == "10.0.0.99" and sb["key"] == "kb" and sb["mapping"] == {"20": {"code": "switch_led"}}
           and sb["product_name"] == "Zarowka" and len(saved) == 3 and saved[2] == devs[2], ("zapis tylko adresu", saved))
        ok((d / "devices.json.bak").exists() and oct((d / "devices.json").stat().st_mode & 0o777) == "0o600", "kopia .bak, prawa 600")

        # --- 3. rozgloszenia co kilka sekund przy dzialajacym urzadzeniu: zero dodatkowej pracy
        s1 = calls["status"]
        for _ in range(5):
            send(pkt("bf_bulb", "10.0.0.99"))
        await asyncio.sleep(0.4)
        ok(calls["status"] == s1, "powtarzane rozgloszenia nic nie kosztuja")

        # --- 4. noc bez pradu: gniazdko znika, rano wraca pod tym samym adresem -> kafelek ozywa od razu
        UNPOWERED.add("bf_pc")
        await h.devices.poll_all()
        ok(pc.online and not pc.fresh and pc.misses == 1, "jeden nieudany odczyt (slabe Wi-Fi) to jeszcze nie offline")
        await h.devices.poll_all()
        ok(not pc.online, "dwa odczyty z rzedu bez odpowiedzi = niedostepne")
        async with cs.get(api + "/api/state") as r:
            ok(next(x for x in (await r.json())["devices"] if x["device"] == "bf_pc")["online"] is False, "panel: niedostepne")
        send(pkt("bf_pc", "10.0.0.3"))          # jeszcze bez pradu? rozgloszenie, ale odczyt sie nie udaje
        await asyncio.sleep(0.4)
        ok(not pc.online, "nadal bez pradu")
        UNPOWERED.discard("bf_pc")
        s2 = calls["status"]
        send(pkt("bf_pc", "10.0.0.3"))          # <15 s od ostatniej proby: bez zasypywania urzadzenia
        await asyncio.sleep(0.3)
        ok(calls["status"] == s2 and not pc.online, "ograniczenie: najwyzej jedna proba na 15 s")
        pc.woken -= 20
        send(pkt("bf_pc", "10.0.0.3"))
        await asyncio.sleep(0.4)
        ok(pc.online and calls["status"] == s2 + 1, "po wlaczeniu pradu: jeden odczyt i dziala")

        # --- 5. zmiana wersji protokolu z rozgloszenia (np. po aktualizacji firmware)
        CURRENT["bf_pc"] = "10.0.0.7"
        send(pkt("bf_pc", "10.0.0.7", "3.4"), 26667)
        await asyncio.sleep(0.4)
        ok(pc.ip == "10.0.0.7" and pc.version == 3.4 and pc.online and calls["made"][-1] == ("bf_pc", "10.0.0.7", 3.4), (pc.ip, pc.version, pc.online, calls["made"][-3:]))

        # --- 6. "Szukaj nowych": to, co uslyszal nasluch, dochodzi do wyniku skanu
        found = h.tuya.scan([], 1)
        ok(found["bf_new"]["ip"] == "10.0.0.50" and found["bf_bulb"]["ip"] == "10.0.0.99", found)

        # --- 7. "hubctl tuya-scan" w tym samym czasie: port wspoldzielony (SO_REUSEPORT)
        s = discovery.make_socket(26667); s.close()
        ok(True, "drugi nasluch na tym samym porcie")

        # --- 8. reload devices.json ze starym adresem: od razu adres uslyszany w sieci
        stale = json.loads((d / "devices.json").read_text())
        for x in stale:
            if x["id"] == "bf_bulb":
                x["ip"] = "10.0.0.4"
        (d / "devices.json").write_text(json.dumps(stale))
        async with cs.post(api + "/api/reload", json={}) as r:
            await r.json()
        await asyncio.sleep(0.5)
        nb = h.devices.devices["bf_bulb"]
        ok(nb is not bulb and nb.ip == "10.0.0.99" and nb.online, ("po reload adres z nasluchu", nb.ip, nb.online))

        # --- 9. straznik kiosku: panel na ekranie = polaczenie WebSocket z 127.0.0.1
        async with cs.get(api + "/api/kiosk") as r:
            k0 = await r.json()
        ok(k0["clients"] == 0, k0)
        ws = await cs.ws_connect(api + "/ws")
        await ws.receive()
        async with cs.get(api + "/api/kiosk") as r:
            k1 = await r.json()
        ok(k1 == {"clients": 1, "idle": 0}, k1)
        await ws.close()
        await asyncio.sleep(0.2)
        async with cs.get(api + "/api/kiosk") as r:
            k2 = await r.json()
        ok(k2["clients"] == 0 and k2["idle"] >= 0, k2)

        # --- 10. ekran: noc -> wygaszacz staje sie zgaszonym ekranem i z powrotem, bez dotyku
        sc = h.cfg["screen"]
        sc.update(saver="news", saver_night_off=True, night_start="00:00", night_end="23:59")
        h.screen.dim()
        ok(h.screen.backlight.mode == "dim" and h.screen.backlight.asleep, "w nocy wygaszacz = zgaszony ekran")
        sc.update(night_start="23:59", night_end="23:59")
        h.screen.dim()
        ok(h.screen.backlight.mode == "dim" and not h.screen.backlight.asleep, "w dzien wygaszacz przyciemniony")
        h.screen.wake()
        ok(h.screen.backlight.mode == "on", "dotyk budzi")
        async with cs.get(api + "/api/state") as r:
            ok((await r.json())["screen"]["saver_night_off"] is True, "panel zna ustawienie nocy")

        # --- 11. automatyczne dodawanie: sparowane w aplikacji -> odzywa sie w sieci -> samo w DomHub
        ok(h.tuya.auto_ready() is False, "bez sejfu automat wylaczony")
        before = set(h.devices.devices)
        send(pkt("bf_new", "10.0.0.50"))
        await asyncio.sleep(0.3)
        ok(set(h.devices.devices) == before, "bez wlaczonej opcji nic sie nie dzieje")
        h.finder.auto_tried.clear()
        creds = {"api_key": "abcd1234efgh5678ijkl", "api_secret": "0123456789abcdef0123456789abcdef", "region": "eu"}
        (d / "tuya_cloud.enc").write_text(json.dumps(tuya_cloud.seal(creds, "dlugie-haslo-1")))
        ok(h.tuya.set_auto(True, "dlugie-haslo-1")["auto"] and h.tuya.auto_ready(), "wlaczone haslem")
        CLOUD = [{"id": "bf_bulb", "key": "kb", "name": "Zarowka", "category": "dj"},
                 {"id": "bf_pc", "key": "kp", "name": "Gniazdko", "category": "cz"},
                 {"id": "bf_new", "key": "kn", "name": "NOWE GNIAZDKO", "category": "cz",
                  "mapping": {"1": {"code": "switch_1"}, "19": {"code": "cur_power"}}}]
        fetches = []

        def fake_fetch(c, old):
            fetches.append(c["api_key"])
            return [dict(x) for x in CLOUD]
        h.tuya.fetch = fake_fetch
        h.finder.auto_delay, h.finder.AUTO_MIN_GAP = 0.2, 0
        CURRENT["bf_new"] = "10.0.0.50"
        send(pkt("bf_new", "10.0.0.50"))
        send(pkt("bf_new", "10.0.0.50"))            # kilka rozgloszen naraz = jedno szukanie
        ok(await _await_for(lambda: "bf_new" in h.devices.devices and h.devices.devices["bf_new"].online, 5), "nowe urzadzenie dodane samo")
        await asyncio.sleep(0.3)
        ok(len(fetches) == 1 and fetches[0] == creds["api_key"], ("jedno zapytanie do chmury, bez hasla", fetches))
        ok(h.flash and "Dodano: NOWE GNIAZDKO" in h.flash["text"], h.flash)
        nd = {x["id"]: x for x in json.loads((d / "devices.json").read_text())}
        ok(nd["bf_new"]["key"] == "kn" and nd["bf_new"]["ip"] == "10.0.0.50" and nd["bf_bulb"]["ip"] == "10.0.0.99", nd.get("bf_new"))
        async with cs.get(api + "/api/state") as r:
            st = await r.json()
        ok(st["tuya_auto"] is True and any(e["device"] == "bf_new" and e["online"] for e in st["devices"]), "kafelek w panelu")
        # urzadzenie spoza konta (np. sasiada w tej samej sieci): jedno sprawdzenie, potem 6 h spokoju
        send(pkt("bf_obcy", "10.0.0.77"))
        ok(await _await_for(lambda: len(fetches) == 2, 5), "nieznane: jedno sprawdzenie")
        await asyncio.sleep(0.3)
        for _ in range(3):
            send(pkt("bf_obcy", "10.0.0.77"))
        await asyncio.sleep(0.5)
        ok(len(fetches) == 2 and "bf_obcy" not in h.devices.devices, "obce urzadzenie nie zasypuje chmury")
        # ponowne sparowanie w aplikacji = nowy klucz: urzadzenie go odrzuca -> DomHub sam pobiera nowy
        KEYS["bf_pc"] = "kp2"
        CLOUD[1]["key"] = "kp2"
        await h.devices.poll_all()
        ok(h.devices.devices["bf_pc"].key_error, "zly klucz wykryty")
        h.finder.check_key_errors()
        ok(await _await_for(lambda: not h.devices.devices["bf_pc"].key_error and h.devices.devices["bf_pc"].online, 5), "klucz naprawiony sam")
        await _await_for(lambda: h.flash and "Odświeżono klucze" in h.flash["text"], 3)   # powiadomienie idzie po odczycie
        ok(len(fetches) == 3 and "Odświeżono klucze" in h.flash["text"], (fetches, h.flash))
        # blad chmury (np. wygasl darmowy okres IoT Core): jedno czytelne powiadomienie, bez petli
        def cloud_down(c, old):
            fetches.append("x")
            raise tuya_cloud.TuyaCloudError("Wygasł darmowy okres usługi IoT Core.", "cloud")
        h.tuya.fetch = cloud_down
        send(pkt("bf_inny", "10.0.0.88"))
        ok(await _await_for(lambda: "IoT Core" in (h.flash or {}).get("text", ""), 5), "blad chmury w panelu")
        h.finder.auto_tried.clear()
        send(pkt("bf_inny2", "10.0.0.89"))
        await asyncio.sleep(0.6)
        ok(fetches.count("x") == 2 and "bf_inny2" not in h.devices.devices, "drugi blad bez drugiego powiadomienia w ciagu doby")
        h.tuya.set_auto(False)
        bulb = h.devices.devices["bf_bulb"]

        # --- 12. nowy adres zapisany takze przy zatrzymaniu uslugi (zanim minie opoznienie zapisu)
        h.finder.schedule_ip_save = lambda delay=30: DeviceFinder.schedule_ip_save(h.finder, delay)
        CURRENT["bf_bulb"] = "10.0.0.123"
        send(pkt("bf_bulb", "10.0.0.123"))
        await asyncio.sleep(0.4)
    await runner.cleanup()
    final = {x["id"]: x for x in json.loads((d / "devices.json").read_text())}
    ok(final["bf_bulb"]["ip"] == "10.0.0.123" and final["bf_pc"]["ip"] == "10.0.0.7" and final["bf_pc"]["version"] == "3.4", final)
    ok(h.discovery.listening == [], "porty zwolnione")
    print(f"TEST ODNAJDYWANIA URZADZEN OK: {n_ok} sprawdzen")


asyncio.run(main())
