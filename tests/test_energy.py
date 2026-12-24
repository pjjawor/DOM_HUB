"""Testy kolektora pradu (bez prawdziwych urzadzen). Uruchom: python3 -I tests/test_energy.py"""
import asyncio, json, math, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from domhub.energy.collector import EnergyCollector  # noqa: E402
from domhub.energy.sources import Reading, ShellySource, TuyaSource  # noqa: E402
from domhub.energy.store import Store  # noqa: E402
from domhub.energy.settings import merged_config  # noqa: E402
from aiohttp import web, ClientSession

POLL, GAP, THR = 20, 60, 2.0
T0 = 1765400400 - 86400 * 3        # pelna godzina UTC, 3 dni temu
ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1
    print("  OK", msg)

def feed(store, uid, start, end, pfun, fail=lambda t: False, step=POLL):
    t = start
    while t < end:
        if fail(t):
            store.add_samples(t, [Reading(uid, uid, "test", ok=False)])
        else:
            store.add_samples(t, [Reading(uid, uid, "test", ok=True, power_w=pfun(t), voltage_v=230.0)])
        t += step

def hb(store, kind, uid):
    n = store.uid_n[uid]
    return {r[0]: r[1:] for r in store.db.execute(
        "SELECT start, wh, avg_w, max_w, on_s, cover_s, v_avg, n_ok, n_all FROM buckets WHERE kind=? AND dev=? ORDER BY start", (kind, n))}

print("1. Stala moc 100 W przez 2 h")
d = Path(tempfile.mkdtemp())
s = Store(d / "a.db"); s.put("res", 5)
feed(s, "x:a", T0, T0 + 7200, lambda t: 100.0)
s.aggregate(T0 + 7200 + 20, 5, POLL, GAP, THR)
h = hb(s, "h", "x:a"); m = hb(s, "m", "x:a")
check(len(h) == 2 and all(abs(v[0] - 100.0) < 1e-6 for v in h.values()), "2 godziny po 100 Wh")
check(len(m) == 24 and all(abs(v[0] - 100 / 12) < 1e-3 for v in m.values()), "24 przedzialy 5-min po 8,333 Wh")
check(all(v[4] == 3600 and v[3] == 3600 and v[7] == 180 for v in h.values()), "pokrycie 3600 s, czas pracy 3600 s, 180 probek/h")
check(abs(sum(v[0] for v in h.values()) - sum(v[0] for v in m.values())) < 0.01, "suma 5-min = suma godzin")

print("2. Luka 10 min (Chromebook wylaczony) i pojedyncze nieudane odczyty")
s2 = Store(d / "b.db")
feed(s2, "x:b", T0, T0 + 3600, lambda t: 60.0, fail=lambda t: (t - T0) % 600 == 300)  # co 10 min 1 nieudany
feed(s2, "x:b", T0 + 3600, T0 + 3600 + 1200, lambda t: 60.0)
feed(s2, "x:b", T0 + 3600 + 1800, T0 + 7200, lambda t: 60.0)   # dziura 20-30 min drugiej godziny
s2.aggregate(T0 + 7220, 5, POLL, GAP, THR)
h = hb(s2, "h", "x:b")
check(abs(h[T0][0] - 60.0) < 1e-6, "pojedyncze bledy w ramach max_gap: godzina dalej 60 Wh (moc przeciagnieta)")
check(h[T0][6] == 174 and h[T0][7] == 180, "liczniki: 174 udane z 180 probek")
second = h[T0 + 3600]
check(second[4] == 1240 + 1800, f"druga godzina: pokrycie {second[4]} s = 1180 s probek + {GAP} s po ostatniej przed luka + 1800 s po luce")
check(abs(second[0] - 60 * second[4] / 3600) < 1e-3, "kWh = moc x pokryty czas, bez zgadywania w luce")

print("3. Skoki mocy i granice przedzialow")
s3 = Store(d / "c.db")
feed(s3, "x:c", T0, T0 + 3600, lambda t: 1150.0 if T0 + 280 <= t < T0 + 340 else 1.0)  # mikrofala przez 5-min granice
s3.aggregate(T0 + 3620, 5, POLL, GAP, THR)
m = hb(s3, "m", "x:c")
check(m[T0][2] == 1150.0 and m[T0 + 300][2] == 1150.0, "moc max lapie skok w obu przedzialach")
check(abs(m[T0][0] - (1150 * 20 + 1 * 280) / 3600) < 1e-3, "energia rozdzielona dokladnie na granicy 5 min")
check(m[T0][3] == 20 and m[T0 + 300][3] == 40, "czas pracy (>2 W) liczony w sekundach w kazdym przedziale")

print("4. Ponowne przeliczenie nie tworzy dubli ani nowych rewizji")
rev_before = s.get("rev")
s.aggregate(T0 + 7240, 5, POLL, GAP, THR, start=T0)
check(s.get("rev") == rev_before, "brak zmian -> brak nowych rewizji")
check(s.db.execute("SELECT COUNT(*) FROM buckets").fetchone()[0] == 26, "26 wierszy (2 h + 24 x 5 min), bez dubli")

print("5. Zmiana rozdzielczosci 5 -> 15 min")
frm = s.change_resolution(15, POLL, GAP, THR, T0 + 7300)
m = hb(s, "m", "x:a")
check(frm == T0 and len(m) == 8 and all(abs(v[0] - 25.0) < 1e-6 for v in m.values()), "8 przedzialow po 25 Wh")
check(s.get("reset")["min_from"] == T0, "arkusz dostanie polecenie wymiany zakladki od poczatku probek")

print("6. Zrodlo Tuya: mapping z devices.json, skala, offline, nowe urzadzenie")
class FakeTuya:
    def __init__(self, id, name, dps, mapping=None, online=True):
        self.id, self.name, self.dps, self.mapping, self.online, self.key = id, name, dps, mapping or {}, online, "k"
devs = [FakeTuya("bf1", "LODÓWKA", {"1": True, "18": 412, "19": 905, "20": 2311}),
        FakeTuya("bf2", "SALON", {"20": True, "22": 500}),                            # zarowka - bez pomiaru
        FakeTuya("bf3", "INNE", {"1": True, "4": 120, "5": 2650, "6": 2299},
                 mapping={"5": {"code": "cur_power", "values": {"unit": "W", "scale": 1}},
                          "6": {"code": "cur_voltage", "values": {"unit": "V", "scale": 1}},
                          "4": {"code": "cur_current", "values": {"unit": "mA", "scale": 0}}})]
src = TuyaSource(lambda: devs, {})
rs = asyncio.run(src.read())
by = {r.uid: r for r in rs}
check(set(by) == {"tuya:bf1", "tuya:bf3"}, "zarowka pominieta, 2 mierniki")
check(by["tuya:bf1"].power_w == 90.5 and by["tuya:bf1"].voltage_v == 231.1 and by["tuya:bf1"].current_a == 0.412, "domyslne DPS 19/20/18 i skale")
check(by["tuya:bf3"].power_w == 265.0 and by["tuya:bf3"].voltage_v == 229.9, "DPS i skala z mapping (scale 1)")
devs[0].online = False
rs = asyncio.run(src.read())
check([r.ok for r in rs if r.uid == "tuya:bf1"] == [False], "znany miernik offline -> nieudany odczyt (nie znika)")
# prawdziwe gniazdko Gosund SP6 (mapping z tinytuya wizard i odczyt lokalny z 2026-12-11, KOMPUTER wlaczony)
SP6_MAPPING = {"18": {"code": "cur_current", "values": {"unit": "mA", "min": 0, "max": 30000, "scale": 0, "step": 1}},
               "19": {"code": "cur_power", "values": {"unit": "W", "min": 0, "max": 50000, "scale": 1, "step": 1}},
               "20": {"code": "cur_voltage", "values": {"unit": "V", "min": 0, "max": 5000, "scale": 1, "step": 1}}}
sp6 = FakeTuya("bf99a39cbb5046e08abies", "KOMPUTER",
               {"1": True, "7": True, "9": 0, "15": 0, "17": 71, "18": 678, "19": 1636, "20": 2412,
                "38": "2", "39": "relay", "40": False}, mapping=SP6_MAPPING)
r = asyncio.run(TuyaSource(lambda: [sp6], {}).read())[0]
check((r.power_w, r.voltage_v, r.current_a, r.on) == (163.6, 241.2, 0.678, True),
      f"SP6 z prawdziwymi danymi: {r.power_w} W, {r.voltage_v} V, {r.current_a} A")
check(abs(r.voltage_v * r.current_a - r.power_w) / r.power_w < 0.05, "spojnosc: V x A ~ W (cos phi ~1)")
src2 = TuyaSource(lambda: devs, {"bf3": {"power_dps": "5", "power_scale": 1}})
check(asyncio.run(src2.read())[-1].power_w == 2650.0, "nadpisanie skali z config.toml")

print("7. Shelly Gen2 i Gen1 (udawany serwer HTTP)")
async def shelly_test():
    app = web.Application()
    async def g2_info(r): return web.json_response({"id": "shellyplugsg3-aabbcc", "gen": 3, "name": "Pralka"})
    async def g2_st(r): return web.json_response({"switch:0": {"apower": 512.3, "voltage": 230.1, "current": 2.2, "output": True}, "sys": {}})
    app.router.add_get("/shelly", g2_info); app.router.add_get("/rpc/Shelly.GetStatus", g2_st)
    app1 = web.Application()
    async def g1_info(r): return web.json_response({"type": "SHPLG-S", "mac": "A1B2C3D4E5F6"})
    async def g1_st(r): return web.json_response({"meters": [{"power": 33.0}], "relays": [{"ison": True}]})
    app1.router.add_get("/shelly", g1_info); app1.router.add_get("/status", g1_st)
    r1, r2 = web.AppRunner(app), web.AppRunner(app1)
    await r1.setup(); await r2.setup()
    await web.TCPSite(r1, "127.0.0.1", 18081).start(); await web.TCPSite(r2, "127.0.0.1", 18082).start()
    sh = ShellySource({"discover": False, "hosts": ["127.0.0.1:18081", "127.0.0.1:18082"]})
    async with ClientSession() as cs:
        rs = await sh.read(cs)
        await r1.cleanup()
        rs2 = await sh.read(cs)
    await r2.cleanup()
    return rs, rs2
rs, rs2 = asyncio.run(shelly_test())
by = {r.uid: r for r in rs}
check(by["shelly:shellyplugsg3-aabbcc:switch:0"].power_w == 512.3 and by["shelly:shellyplugsg3-aabbcc:switch:0"].name == "Pralka", "Gen2+ RPC: moc, nazwa z urzadzenia")
check(by["shelly:a1b2c3d4e5f6:meter0"].power_w == 33.0, "Gen1 /status")
check([r.ok for r in rs2 if r.uid.startswith("shelly:shellyplugsg3")] == [False], "Shelly niedostepny -> nieudany odczyt")

print("8. Wysylka: udawany Apps Script z przekierowaniem 302 (jak Google), awaria, dosylanie, odbudowa")
class FakeSheet:
    def __init__(self): self.rows = {"hour": {}, "min": {}}; self.devices = {}; self.fail = False; self.calls = 0; self.resets = []; self.answers = {}
    async def exec_(self, req):
        self.calls += 1
        if self.fail: return web.Response(status=500, text="<html>Blad Google</html>")
        p = await req.json()
        if p["secret"] != "tajne": return web.json_response({"ok": False, "error": "zly klucz"})
        if p["reset"]:
            self.resets.append(p["reset"])
            if p["reset"].get("hour_from") is not None: self.rows["hour"] = {k: v for k, v in self.rows["hour"].items() if k[1] < p["reset"]["hour_from"]}
            if p["reset"].get("min_from") is not None: self.rows["min"] = {k: v for k, v in self.rows["min"].items() if k[1] < p["reset"]["min_from"]}
        for r in p["hour"]: self.rows["hour"][(r[2], r[0])] = r
        for r in p["min"]: self.rows["min"][(r[2], r[0])] = r
        for dv in p["devices"]: self.devices[dv["id"]] = dv
        self.answers[p["batch"]] = {"ok": True, "batch": p["batch"], "hour": len(p["hour"]), "min": len(p["min"])}
        raise web.HTTPFound(f"/echo?b={p['batch']}")
    async def echo(self, req):
        return web.json_response(self.answers[req.query["b"]])

async def sheet_test():
    fs = FakeSheet()
    app = web.Application(); app.router.add_post("/exec", fs.exec_); app.router.add_get("/echo", fs.echo)
    runner = web.AppRunner(app); await runner.setup(); await web.TCPSite(runner, "127.0.0.1", 18090).start()
    cfg = merged_config({"db_file": str(d / "e.db"), "sheet_url": "http://127.0.0.1:18090/exec",
                                "sheet_secret": "tajne", "batch_rows": 50, "samples_keep_days": 1,
                                "shelly": {"enabled": False}})
    col = EnergyCollector(cfg)
    async with ClientSession() as cs:
        await col.start(cs); col.task.cancel()
        st = col.store
        now = time.time(); base = int(now) - int(now) % 3600 - 3 * 86400
        await col.db(feed, st, "tuya:lod", base, base + 3 * 3600, lambda t: 85.0)
        await col.db(feed, st, "tuya:pc", base, base + 3 * 3600, lambda t: 40.0)
        res = await col.sync()
        check(res["pending"] == 0 and res["error"] == "", f"wyslano {res['sent_rows']} wierszy paczkami po 50, nic nie czeka")
        check(len(fs.rows["hour"]) == 6 and len(fs.rows["min"]) == 72, "arkusz: 6 wierszy godzinowych, 72 pieciominutowe")
        r = fs.rows["hour"][("tuya:lod", base)]
        check(r[4] == 0.085 and r[5] == 85.0 and r[9] == 100.0 and r[1].endswith(":00"), f"wiersz godzinowy: {r}")
        check(set(fs.devices) == {"tuya:lod", "tuya:pc"}, "lista urzadzen w arkuszu")
        calls = fs.calls
        await col.sync()
        check(fs.calls == calls, "druga wysylka bez zmian nic nie wysyla (brak dubli)")
        # awaria Google, w miedzyczasie nowe dane i NOWE urzadzenie
        fs.fail = True
        await col.db(feed, st, "tuya:lod", base + 3 * 3600, base + 4 * 3600, lambda t: 85.0)
        await col.db(feed, st, "shelly:nowe:switch:0", base + 3 * 3600, base + 4 * 3600, lambda t: 500.0)
        res = await col.sync()
        check(res["pending"] > 0 and "HTTP 500" in res["error"], f"awaria: {res['pending']} wierszy czeka, blad zapamietany")
        deleted = await col.db(st.retention, 1, time.time(), True)
        smin = await col.db(lambda: st.db.execute("SELECT MIN(ts) FROM samples").fetchone()[0])
        check(smin <= base + 3 * 3600, "retencja NIE skasowala probek z niepotwierdzonych przedzialow")
        fs.fail = False
        res = await col.sync()
        check(res["pending"] == 0 and res["error"] == "", "po awarii zalegle dane doslane")
        check(("shelly:nowe:switch:0", base + 3 * 3600) in fs.rows["hour"] and "shelly:nowe:switch:0" in fs.devices, "nowe urzadzenie samo trafilo do arkusza")
        deleted = await col.db(st.retention, 1, time.time(), True)
        check(deleted > 0, f"po potwierdzeniu retencja kasuje stare probki ({deleted})")
        hcount = len(fs.rows["hour"])
        res = await col.rebuild()
        check(fs.resets[-1] == {"hour_from": 0, "min_from": 0} and len(fs.rows["hour"]) == hcount, "odbudowa: arkusz wyczyszczony i zapelniony tymi samymi danymi (przedzialy zostaja po retencji)")
        await col.stop()
    await runner.cleanup()
asyncio.run(sheet_test())
print(f"\nWSZYSTKO OK: {ok} sprawdzen")
