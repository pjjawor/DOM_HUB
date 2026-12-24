"""Koniec-koniec: kolektor (energy.py) -> udawany Web App z prawdziwym sheets/odbior.gs (Node) -> arkusz.
Uruchom: python3 -I tests/test_sheet_e2e.py  (wymaga node)"""
import asyncio, json, shutil, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from domhub.energy import collector as energy
from domhub.energy.sources import Reading
from domhub.energy.settings import merged_config  # noqa: E402
from aiohttp import ClientSession

if not shutil.which("node"):
    print("POMINIETO: brak node"); sys.exit(0)
PORT = 18766
srv = subprocess.Popen(["node", str(ROOT / "tests/gas/server.js"), str(PORT), "tajne"], stdout=subprocess.PIPE, text=True)
assert srv.stdout.readline().startswith("ready")
ok = 0
def check(c, m):
    global ok
    if not c: raise AssertionError(m)
    ok += 1; print("  OK", m)
def dump():
    return json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/dump").read())

def feed(st, uid, name, start, end, p):
    t = start
    while t < end:
        st.add_samples(t, [Reading(uid, name, "tuya", ok=True, power_w=p, voltage_v=231.0)])
        t += 20

async def main():
    d = Path(tempfile.mkdtemp())
    cfg = merged_config({"db_file": str(d / "e.db"), "sheet_url": f"http://127.0.0.1:{PORT}/exec",
                                "sheet_secret": "tajne", "batch_rows": 100, "shelly": {"enabled": False}})
    col = energy.EnergyCollector(cfg)
    async with ClientSession() as cs:
        await col.start(cs); col.task.cancel()
        now = int(time.time()); base = now - now % 3600 - 4 * 3600
        await col.db(feed, col.store, "tuya:lod", "LODÓWKA", base, base + 3 * 3600, 85.0)
        await col.db(feed, col.store, "tuya:pc", "KOMPUTER", base, base + 3 * 3600, 163.6)
        res = await col.sync()
        check(res["pending"] == 0 and not res["error"], f"wyslano {res['sent_rows']} wierszy paczkami po 100 przez 302")
        s = dump()
        check(len(s["godziny"]) == 6 and len(s["minuty"]) == 72, "arkusz: 6 godzin, 72 przedzialy 5 min")
        lod = [r for r in s["godziny"] if r[2] == "tuya:lod"]
        check(abs(lod[0][4] - 0.085) < 1e-9 and lod[0][3] == "LODÓWKA", f"LODÓWKA 0,085 kWh/h: {lod[0][:6]}")
        check({u[0] for u in s["urzadzenia"]} == {"tuya:lod", "tuya:pc"}, "zakladka Urzadzenia")
        res = await col.rebuild()
        s2 = dump()
        check(len(s2["godziny"]) == 6 and len(s2["minuty"]) == 72 and res["pending"] == 0, "odbudowa arkusza daje to samo, bez dubli")
        await col.stop()

def keys_test():
    import os
    from domhub.devices import keysync
    d = Path(tempfile.mkdtemp())
    dev = d / "devices.json"
    real = json.loads((ROOT / "tests/fixtures/devices.sample.json").read_text(encoding="utf-8"))
    dev.write_text(json.dumps(real, ensure_ascii=False), encoding="utf-8")
    keys = {"url": f"http://127.0.0.1:{PORT}/keys", "secret": "tajne-klucze"}
    r = keysync.backup(keys, dev)
    check(r["devices"] == 7, "kopia kluczy: 7 urzadzen zapisanych w arkuszu kluczy (urllib + 302)")
    dev.write_text("[]", encoding="utf-8")
    r = keysync.restore(keys, dev)
    back = json.loads(dev.read_text(encoding="utf-8"))
    check(back == real and oct(os.stat(dev).st_mode & 0o777) == "0o600", "przywrocenie: identyczny devices.json, prawa 600")
    check((d / "devices.json.bak").exists(), "poprzedni plik zachowany jako .bak")
    try:
        keysync.call({"url": keys["url"], "secret": "tajne"}, {"action": "load"})
        check(False, "zly klucz powinien byc odrzucony")
    except SystemExit as e:
        check("zly klucz" in str(e), "klucz arkusza zuzycia nie otwiera arkusza kluczy")

def setup_test():
    import tomllib
    from domhub.system import sheet_setup
    check(sheet_setup.check_energy(f"http://127.0.0.1:{PORT}/exec", "tajne") == "", "sheet-setup: test polaczenia z arkuszem zuzycia")
    check("zly klucz" in sheet_setup.check_energy(f"http://127.0.0.1:{PORT}/exec", "zle"), "sheet-setup: zly klucz wykryty")
    check(sheet_setup.check_keys(f"http://127.0.0.1:{PORT}/keys", "tajne-klucze") == "", "sheet-setup: test polaczenia z arkuszem kluczy")
    t = sheet_setup.set_value((ROOT / "config.example.toml").read_text(encoding="utf-8"), "energy", "sheet_url", "https://x/exec")
    t = sheet_setup.set_value(t, "keys", "secret", "abc")
    c = tomllib.loads(t)
    check(c["energy"]["sheet_url"] == "https://x/exec" and c["keys"]["secret"] == "abc" and c["energy"]["send_minutes"] == 5,
          "sheet-setup: zapis do config.toml bez psucia reszty")

try:
    asyncio.run(main())
    keys_test()
    setup_test()
finally:
    srv.terminate()
print(f"\nWSZYSTKO OK: {ok} sprawdzen")
