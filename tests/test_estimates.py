"""Szacowanie zuzycia urzadzen bez czujnika (domhub/energy/estimates.py): model zarowki, urzadzenia reczne, zapis,
droga przez baze kolektora (kWh w godzinach) i historia po wylaczeniu. Uruchom: python3 -I tests/test_estimates.py"""
import asyncio, json, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from domhub.energy import estimates  # noqa: E402
from domhub.energy.store import Store  # noqa: E402

N = 0


def ok(cond, msg):
    global N
    if not cond:
        raise AssertionError(msg)
    N += 1


# --- moc z nazwy produktu i model zarowki -----------------------------------------------------------
ok(estimates.rated_from_text("KP... A60 14W RGB+CW") == 14, "14W z nazwy produktu")
ok(estimates.rated_from_text("LUMILED SAYO 15 W A65") == 15 and estimates.rated_from_text("SP6_LN", "ROOM LED") is None, "15 W / brak")
ok(estimates.rated_from_text("Gniazdko 3680W") is None, "3680 W to nie zarowka (poza 1-200)")
B = {"online": True, "on": True, "brightness": 100, "mode": "white"}
ok(estimates.bulb_power(14, B) == 14.0, "100% bieli = moc znamionowa")
ok(abs(estimates.bulb_power(14, dict(B, brightness=50)) - 14 * (0.08 + 0.46)) < 0.01, "50% jasnosci ~ 54% mocy")
ok(estimates.bulb_power(14, dict(B, brightness=1)) < 1.5, "1% jasnosci ~ kilka procent")
ok(estimates.bulb_power(14, dict(B, mode="colour")) == round(14 * 0.6, 2), "kolor: mniej niz pelna biel")
ok(estimates.bulb_power(14, dict(B, on=False)) == estimates.STANDBY_W, "wylaczona w aplikacji: czuwanie")
ok(estimates.bulb_power(14, dict(B, online=False)) == 0.0, "wylacznik na scianie (offline): 0 W")

# --- urzadzenia reczne ------------------------------------------------------------------------------
d = Path(tempfile.mkdtemp(prefix="domhub-est-"))
est = estimates.Estimates(d / "estimates.json")
p1 = est.upsert({"name": "Pralka", "type": "use", "kwh": "0,7", "minutes": 60})
p2 = est.upsert({"name": "Pralka", "type": "use", "kwh": 0.5, "minutes": 30})
r = est.upsert({"name": "Router Wi-Fi", "type": "const", "w": 8})
tv = est.upsert({"name": "Telewizor ŁÓDŹ", "type": "const", "w": 80, "hours": 3})
ok(p1["id"] == "pralka" and p2["id"] == "pralka-2" and r["id"] == "router-wi-fi" and tv["id"] == "telewizor-lodz", [p1, p2, r, tv])
for bad, msg in [({"name": "", "type": "use"}, "nazwę"), ({"name": "X", "type": "inny"}, "rodzaj"),
                 ({"name": "X", "type": "use", "kwh": "abc", "minutes": 5}, "liczbę"),
                 ({"name": "X", "type": "const", "w": 99999}, "od"), ({"name": "X", "type": "const", "w": 5, "hours": 30}, "Godzin")]:
    try:
        est.upsert(bad)
        ok(False, "powinien odrzucic: " + msg)
    except ValueError as exc:
        ok(msg in str(exc), (msg, str(exc)))
ok(est.manual_power(est.find("router-wi-fi"), None) == 8.0, "router 8 W caly czas")
ok(abs(est.manual_power(est.find("telewizor-lodz"), None) - 10.0) < 1e-9, "TV 80 W x 3 h/24 = 10 W srednio")
T0 = 1765400400 - 86400 * 3                                  # pelna godzina UTC
ok(est.manual_power(est.find("pralka"), None) == 0.0, "pralka bez Start: 0 W")
until = est.run("pralka", True, now=T0)["until"]
ok(until == T0 + 3600 and est.manual_power(est.find("pralka"), est.running("pralka", T0 + 10)) == 700.0, "pranie 0,7 kWh / 60 min = 700 W")
ok(est.running("pralka", T0 + 3601) is None, "po czasie pranie samo sie konczy")
try:
    est.run("router-wi-fi", True)
    ok(False, "Start tylko dla 'na uzycie'")
except ValueError:
    ok(True, "")
est2 = estimates.Estimates(d / "estimates.json")
ok(len(est2.manual()) == 4 and est2.data["runs"].get("pralka") == T0 + 3600, "zapis i odczyt z pliku")
upd = est.upsert({"id": "pralka", "name": "Pralka Whirlpool", "type": "use", "kwh": 0.9, "minutes": 75})
ok(upd["id"] == "pralka" and est.find("pralka")["kwh"] == 0.9, "edycja zachowuje identyfikator (historia)")

# --- zrodlo kolektora: zarowki, gniazdka bez licznika, urzadzenia reczne -----------------------------
ENTS = [dict(B, id="bulb1", device="bulb1", name="ROOM LED", kind="bulb", brightness=50),
        {"id": "plug1", "device": "plug1", "name": "LODÓWKA", "kind": "switch", "online": True, "on": True},
        {"id": "plug2", "device": "plug2", "name": "Lampka", "kind": "switch", "online": True, "on": True}]
src = estimates.EstimateSource(est, lambda: ENTS, lambda i: "A60 14W RGB+CW" if i == "bulb1" else "",
                               lambda i: i == "plug1")
est.delete("pralka-2")
rows = {x.uid: x for x in asyncio.run(src.read())}
ok("szac:bulb1" in rows and abs(rows["szac:bulb1"].power_w - 14 * 0.54) < 0.01 and rows["szac:bulb1"].name == "ROOM LED (szacunek)",
   ("zarowka domyslnie szacowana z mocy z produktu", rows.get("szac:bulb1")))
ok("szac:plug1" not in rows and "szac:plug2" not in rows, "gniazdko z pomiarem pominiete, bez licznika dopiero po wpisaniu mocy")
est.set_device("plug2", on=True, w="40")
rows = {x.uid: x for x in asyncio.run(src.read())}
ok(rows["szac:plug2"].power_w == 40.0 and rows["reczne:router-wi-fi"].power_w == 8.0 and "reczne:pralka-2" not in rows,
   "gniazdko bez licznika z wpisana moca, router, usunieta pralka-2")
est.set_device("bulb1", on=False)
rows = {x.uid: x for x in asyncio.run(src.read())}
ok("szac:bulb1" not in rows, "szacunek zarowki wylaczony")
try:
    est.set_device("bulb1", w="-3")
    ok(False, "ujemna moc")
except ValueError:
    ok(True, "")

# --- droga przez baze kolektora: pranie 60 min = 0,9 kWh w godzinie; wylaczenie nie kasuje historii -----
est.upsert({"id": "pralka", "name": "Pralka Whirlpool", "type": "use", "kwh": 0.7, "minutes": 60})
s = Store(d / "e.db"); s.put("res", 5)
import time as _t  # noqa: E402
real = _t.time
try:
    est.run("pralka", True, now=T0)
    t = T0
    while t < T0 + 7200:                                       # 2 godziny odczytow co 20 s
        _t.time = lambda t=t: t
        s.add_samples(t, asyncio.run(src.read()))
        if t == T0 + 3600:                                    # po praniu: szacunek routera wylaczony (od teraz)
            est.upsert({"id": "router-wi-fi", "name": "Router Wi-Fi", "type": "const", "w": 8, "active": False})
        t += 20
finally:
    _t.time = real
s.aggregate(T0 + 7220, 5, 20, 60, 2.0)
kwh = {x["id"]: x["kwh"] for x in s.energy_between(T0, T0 + 3600)}
kwh2 = {x["id"]: x["kwh"] for x in s.energy_between(T0 + 3600, T0 + 7200)}
ok(abs(kwh["reczne:pralka"] - 0.7) < 0.01, ("pranie 0,7 kWh w pierwszej godzinie", kwh))
ok(abs(kwh["reczne:router-wi-fi"] - 0.008) < 0.0005, ("router 8 Wh/h", kwh))
ok(kwh2.get("reczne:pralka", 0) < 0.001 and kwh2.get("reczne:router-wi-fi", 0) < 0.0005, ("po praniu i wylaczeniu: nic nowego", kwh2))
ok(abs({x["id"]: x["kwh"] for x in s.energy_between(T0, T0 + 3600)}["reczne:router-wi-fi"] - 0.008) < 0.0005,
   "wylaczenie szacunku nie kasuje historii")
names = {u: n for u, n, *_ in s.device_list()}
ok(names.get("reczne:pralka") == "Pralka Whirlpool (szacunek)", ("nazwa w arkuszu z dopiskiem", names))
ok({m["id"]: m["active"] for m in json.loads((d / "estimates.json").read_text())["manual"]}.get("router-wi-fi") is False,
   "plik konfiguracji: router wylaczony, ale zostaje na liscie")

print(f"TEST SZACUNKOW OK: {N} sprawdzen")
