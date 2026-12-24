"""Prawdziwa struktura devices.json z tinytuya wizard (6x Gosund SP6 + zarowka), klucze/ID/IP podmienione.
Sprawdza klasyfikacje urzadzen w panelu, wykrycie miernikow, skale i polecenia dla zarowki. Uruchom: python3 -I tests/test_devices_sp6.py"""
import asyncio, json, sys, tempfile, types
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "app"))
speech = types.ModuleType("speech"); speech.Speaker, speech.VoiceListener = lambda cfg: None, object; sys.modules["domhub.voice.speech"] = speech
sys.modules["domhub.assistant.intents"] = types.ModuleType("intents")
import tinytuya

SP6 = {"1": True, "7": True, "9": 0, "15": 0, "17": 71, "18": 678, "19": 1636, "20": 2412,
       "38": "2", "39": "relay", "40": False, "41": "", "42": "", "43": ""}
BULB = {"20": True, "21": "white", "22": 500, "23": 300, "24": "000003e803e8", "26": 0, "34": False}
written = []

class FakeDevice:
    def __init__(self, dev_id, ip, key, version=3.3):
        self.id, self.version = dev_id, version
    def set_socketTimeout(self, *a): pass
    def set_socketRetryLimit(self, *a): pass
    def set_socketPersistent(self, *a): pass
    def updatedps(self, idx, nowait=False): written.append(("updatedps", self.id, tuple(idx)))
    def status(self): return {"dps": dict(BULB if "room_led" in self.id else SP6)}
    def set_value(self, k, v): written.append((self.id, {str(k): v})); return {}
    def set_multiple_values(self, vals): written.append((self.id, dict(vals))); return {}
tinytuya.Device = FakeDevice

from domhub.api import make_app  # noqa: E402

from domhub.config import load_config  # noqa: E402

from domhub.devices.manager import DeviceManager  # noqa: E402

from domhub.hub import Hub  # noqa: E402
from domhub.energy import collector as energy
from domhub.energy.sources import TuyaSource  # noqa: E402

ok = 0
def check(c, m):
    global ok
    if not c: raise AssertionError(m)
    ok += 1; print("  OK", m)

async def main():
    cfg = load_config(Path("/nonexistent"))
    cfg["update"]["state_dir"] = tempfile.mkdtemp()      # nigdy prawdziwe /var/lib/domhub (automatyzacje, minutniki)
    cfg["lan"], cfg["bluetooth"] = {"enabled": False}, {"enabled": False}
    cfg["tuya"]["devices_file"] = str(HERE / "fixtures" / "devices.sample.json")
    dm = DeviceManager(cfg)
    check(len(dm.devices) == 7 and not dm.demo, "7 urzadzen z devices.json, bez trybu demo")
    check(all(d.version == 3.5 for d in dm.devices.values()), "wersja protokolu 3.5 z pliku")
    await dm.poll_all()
    ents = {e["name"]: e for e in dm.entities()}
    check(ents["ROOM LED"]["kind"] == "bulb" and ents["ROOM LED"]["brightness"] == 49, "zarowka: typ bulb, jasnosc 500 (skala 10-1000) -> 49%")
    plugs = [e for e in ents.values() if e["kind"] == "switch"]
    check(len(plugs) == 6, "6 gniazdek jako przelaczniki (DPS 20 = napiecie NIE robi z nich zarowek)")
    check(sum(1 for w in written if w[0] == "updatedps") >= 6, "prosba o swiezy pomiar tylko do gniazdek")
    check(not any(w[0] == "updatedps" and "room_led" in w[1] for w in written), "zarowka bez updatedps")
    src = TuyaSource(lambda: dm.devices.values(), {})
    rs = await src.read()
    check(len(rs) == 6 and all(r.power_w == 163.6 and r.voltage_v == 241.2 for r in rs), "6 miernikow: 163,6 W / 241,2 V ze skali w mapping")
    check({r.name for r in rs} >= {"ODKURZACZ", "LODÓWKA", "KĄCIK KUCHENNY"}, "nazwy z polskimi znakami")
    written.clear()
    await dm.set("bf_test_room_led", brightness=100)
    check(written[-1][1] == {"22": 1000, "20": True}, f"jasnosc 100% -> DPS 22 = 1000: {written[-1][1]}")
    await dm.set("bf_test_odkurzacz", on=False)
    check(written[-1] == ("bf_test_odkurzacz", {"1": False}), "wylaczenie gniazdka -> DPS 1 = False")
    check(len(dm.entities()) == 7, "jeden kafel na gniazdko (DPS 7 = port USB nie jest drugim kanalem)")
    # "zgas wszystko" (panel i glos) nie moze wylaczyc lodowki ani komputera
    from aiohttp.test_utils import TestClient, TestServer
    h = Hub(cfg); h.devices = dm
    app = make_app(h); app.on_startup.clear(); app.on_shutdown.clear(); app.on_cleanup.clear()
    async with TestClient(TestServer(app)) as cl:
        written.clear()
        r = await (await cl.post("/api/all", json={"on": False})).json()
        check(r["ok"] and {w[0] for w in written} == {"bf_test_room_led"}, f"/api/all bez 'kind' wylacza tylko swiatla: {written}")
    del sys.modules["domhub.assistant.intents"]
    import importlib; intents = importlib.import_module("domhub.assistant.intents")
    t = intents.parse("zgaś wszystko", dm.entities())
    check(t["targets"] == ["bf_test_room_led"] and t["on"] is False, "glos 'zgas wszystko' -> tylko zarowka")
    t = intents.parse("wyłącz lodówkę", dm.entities())
    check(t["targets"] == ["bf_test_lodowka"], "glos 'wylacz lodowke' -> gniazdko wymienione z nazwy")

asyncio.run(main())
print(f"\nWSZYSTKO OK: {ok} sprawdzen")
