"""Test integracyjny: usluga hub.py z kolektorem, udawane gniazdka Tuya (podmieniony tinytuya) + symulacja."""
import asyncio, json, sys, tempfile, time, types
from pathlib import Path
APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))
# glos i parser polecen nie sa tu testowane - zaslepki
speech = types.ModuleType("speech")
class Speaker:
    def __init__(self, cfg): pass
    async def say(self, t): pass
    async def beep(self): pass
speech.Speaker, speech.VoiceListener = Speaker, object
sys.modules["domhub.voice.speech"] = speech
intents = types.ModuleType("intents"); sys.modules["domhub.assistant.intents"] = intents

import tinytuya
calls = {"updatedps": 0, "status": 0}
class FakeDevice:
    W = {"bf_lod": 905, "bf_pc": 1234}
    def __init__(self, dev_id, ip, key, version=3.5):
        self.id = dev_id
    def set_socketTimeout(self, *a): pass
    def set_socketRetryLimit(self, *a): pass
    def set_socketPersistent(self, *a): pass
    def updatedps(self, idx, nowait=False):
        calls["updatedps"] += 1
    def status(self):
        calls["status"] += 1
        if self.id == "bf_bulb":
            return {"dps": {"20": True, "21": "white", "22": 400}}
        if self.id == "bf_new" and calls["status"] < 6:
            return {"Error": "Network Error: Device Unreachable"}
        return {"dps": {"1": True, "18": 400, "19": self.W.get(self.id, 50), "20": 2305}}
tinytuya.Device = FakeDevice

from domhub.api import make_app  # noqa: E402

from domhub.config import load_config  # noqa: E402

from domhub.hub import Hub  # noqa: E402
from aiohttp import ClientSession

async def main():
    d = Path(tempfile.mkdtemp())
    devs = [{"id": "bf_lod", "key": "k", "name": "LODÓWKA", "ip": "10.0.0.2", "version": "3.5", "category": "cz"},
            {"id": "bf_pc", "key": "k", "name": "KOMPUTER", "ip": "10.0.0.3", "version": "3.5", "category": "cz"},
            {"id": "bf_bulb", "key": "k", "name": "SALON!!!", "ip": "10.0.0.4", "version": "3.5", "category": "dj"}]
    (d / "devices.json").write_text(json.dumps(devs))
    (d / "config.toml").write_text(f'''
[general]
port = 18555
[voice]
enabled = false
[tuya]
devices_file = "{d / 'devices.json'}"
cloud_vault = "{d / 'tuya_cloud.enc'}"
discovery = false
[energy]
poll_seconds = 5
send_minutes = 1
db_file = "{d / 'energy.db'}"
simulate = true
[lan]
enabled = false
[bluetooth]
enabled = false
[battery]
sysfs = "{d}/power_supply"
[alerts]
imgw = false
[backup]
drive = false
[update]
state_dir = "{d}"
[energy.shelly]
enabled = false
''')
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
    app = make_app(h)
    from aiohttp import web
    runner = web.AppRunner(app); await runner.setup(); await web.TCPSite(runner, "127.0.0.1", 18555).start()
    api = "http://127.0.0.1:18555"
    async with ClientSession() as cs:
        await asyncio.sleep(12)
        # nowe urzadzenie dochodzi w trakcie pracy (jak po: hubctl tuya-wizard -> reload)
        devs.append({"id": "bf_new", "key": "k", "name": "PIEKARNIK", "ip": "10.0.0.5", "version": "3.5", "category": "cz"})
        (d / "devices.json").write_text(json.dumps(devs))
        async with cs.post(api + "/api/reload", json={}) as r:
            print("reload:", await r.json())
        await asyncio.sleep(25)
        async with cs.get(api + "/api/energy/status") as r:
            st = await r.json()
        async with cs.get(api + "/api/state") as r:
            state = await r.json()
        async with cs.post(api + "/api/energy/send", json={}) as r:
            sent = await r.json()
        async with cs.get(api + f"/api/energy/samples?id=tuya:bf_lod&from={int(time.time())-600}") as r:
            smp = await r.json()
        async with cs.get(api + f"/api/energy/buckets?id=tuya:bf_lod&from={int(time.time())-7200}") as r:
            bk = await r.json()
    await runner.cleanup()
    ids = {x["id"]: x for x in st["devices"]}
    print("urzadzenia w kolektorze:", sorted(ids))
    assert {"tuya:bf_lod", "tuya:bf_pc", "tuya:bf_new", "sim:lodowka"} <= set(ids), "brak urzadzen"
    assert "tuya:bf_bulb" not in ids, "zarowka nie powinna byc zliczana"
    assert ids["tuya:bf_lod"]["live"]["power_w"] == 90.5, ids["tuya:bf_lod"]
    assert ids["tuya:bf_new"]["live"]["ok"], "nowe urzadzenie powinno juz dawac odczyty"
    assert st["db"].endswith("energy-sim.db"), "symulacja -> osobna baza"
    assert state["energy"]["devices"] >= 6, state["energy"]
    assert calls["updatedps"] > 0, "updatedps nie wywolane dla gniazdek"
    assert len(smp["rows"]) >= 6, smp
    assert bk["rows"] and bk["rows"][-1][1] > 0, bk
    print("probek lodowki:", len(smp["rows"]), "| przedzial 5 min:", bk["rows"][-1])
    print("energy w /api/state:", state["energy"])
    print("wysylka bez arkusza:", sent)
    print("wywolania tinytuya:", calls)
    print("TEST HUB OK")

asyncio.run(main())
