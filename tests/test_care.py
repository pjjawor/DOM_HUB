"""Opieka nad domem: bateria i brak pradu (battery.py), ostrzezenia IMGW (imgw.py), raport tygodniowy (report.py),
"Na teraz" (attention.py), kopia ustawien (backup.py), API i polecenia glosowe. Bez prawdziwego /sys, sieci i Dysku."""
import asyncio, json, os, shutil, subprocess, sys, tempfile, time
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "app"))
import panel_demo  # noqa: E402
from domhub.care import attention
from domhub.care import backup
from domhub.care import battery
from domhub.info import imgw
from domhub.assistant import intents
from domhub.energy import report  # noqa: E402
from aiohttp import ClientSession  # noqa: E402

N = 0
TZ = ZoneInfo("Europe/Warsaw")


def ok(cond, msg):
    global N
    if not cond:
        raise AssertionError(msg)
    N += 1


class Clock:
    def __init__(self, t):
        self.t = float(t)

    def __call__(self):
        return self.t


def fake_power(d: Path, pct=100, ac=1, mode="auto", modes=("auto", "inhibit-charge", "force-discharge")):
    b, a = d / "BAT0", d / "AC"
    b.mkdir(parents=True, exist_ok=True)
    a.mkdir(exist_ok=True)
    for f, v in {"type": "Battery", "capacity": pct, "status": "Not charging", "charge_full": 2333000, "charge_full_design": 3685000, "cycle_count": 477}.items():
        (b / f).write_text(f"{v}\n")
    (b / "charge_behaviour").write_text(" ".join(f"[{m}]" if m == mode else m for m in modes) + "\n")
    (a / "type").write_text("Mains\n")
    (a / "online").write_text(f"{ac}\n")


def test_battery():
    d = Path(tempfile.mkdtemp(prefix="domhub-bat-"))
    clk, plugs = Clock(1_780_000_000), [0]
    b = battery.Battery({"enabled": True, "limit": 80, "drain": True, "sysfs": str(d / "ps")}, d / "power.json", plugs_online=lambda: plugs[0], clock=clk)
    ok(b.tick() == [] and b.line() == "ten komputer nie ma baterii", "bez baterii nic sie nie dzieje")
    beh = d / "ps/BAT0/charge_behaviour"

    def step(pct, ac=1, sec=10):
        """Jeden krok; atrapa jadra: zapisany tryb staje sie biezacym [w nawiasie]."""
        cur = beh.read_text().strip() if beh.exists() else "auto"
        cur = cur if " " not in cur else b.state.get("mode") or "auto"
        fake_power(d / "ps", pct, ac, cur)
        clk.t += sec
        ev = b.tick()
        return ev, beh.read_text().strip()
    ok(step(100) == ([], "[auto] inhibit-charge force-discharge"), "nieuzbrojona (test, podglad) nie steruje bateria")
    b.armed = True
    ok(step(100)[1] == "force-discharge" and b.line() == "100% · schodzi do 80%", b.line())
    ok(b.brief()["health"] == 63 and b.brief()["cycles"] == 477 and b.brief()["can"], b.brief())
    ok(" " in step(81)[1] and b.state["mode"] == "force-discharge", "schodzi az do limitu")
    ok(step(80)[1] == "inhibit-charge" and b.line() == "80% · trzymana przy 80%", b.line())
    step(81)
    ok(b.state["mode"] == "inhibit-charge", "1% ponad limit nie wlacza rozladowywania w kolko")
    step(76)
    ok(b.state["mode"] == "inhibit-charge", "w pasmie 75-80 odpoczywa")
    ok(step(75)[1] == "auto", "przy 75% doladowanie")
    step(79)
    ok(b.state["mode"] == "auto", "laduje az do limitu")
    ok(step(80)[1] == "inhibit-charge", "i znow przestaje")
    # brak pradu: jeden odczyt to za malo, komunikat po KIND_AFTER, powrot z czasem trwania
    ok(step(80, ac=0)[0] == [] and b.open is None, "jeden odczyt bez pradu to za malo")
    ok(step(79, ac=0)[0] == [] and b.open and b.state["mode"] == "auto" and "na baterii" in b.line(), (b.open, b.line()))
    ev = step(78, ac=0, sec=100)[0]
    ok(len(ev) == 1 and ev[0]["kind"] == "outage" and "Brak prądu w domu od" in b.event_text(ev[0]), ev)
    ok(step(70, ac=0, sec=2600)[0] == [], "komunikat raz")
    b2 = battery.Battery(b.cfg, d / "power.json", plugs_online=lambda: 0, clock=clk)
    ok(b2.open and b2.open["from"] == b.open["from"], "restart w trakcie przerwy jej nie gubi")
    ev = step(60, ac=1)[0]
    ok(ev[0]["type"] == "back" and "Prąd wrócił. Nie było go 45 min" in b.event_text(ev[0]) and b.history[-1]["kind"] == "outage", b.event_text(ev[0]))
    # gniazdka odpowiadaja = to tylko odlaczona ladowarka
    plugs[0] = 3
    step(60, ac=0)
    ev = step(60, ac=0, sec=100)[0]
    ok(ev[0]["kind"] == "charger" and "Ładowarka DomHuba jest odłączona" in b.event_text(ev[0]), ev)
    ok("znów podłączona" in b.event_text(step(60)[0][0]), "powrot ladowarki")
    # rozladowywanie, ktore udaje brak ladowarki, jest wylaczane na stale
    step(95)
    ok(b.state["mode"] == "force-discharge", "95%: schodzi")
    ok(step(95, ac=0) == ([], "auto") and step(95, ac=1)[0] == [] and b.drain_bad and b.open is None, "to nie awaria pradu")
    ok(b.state["mode"] == "inhibit-charge" and battery.Battery(b.cfg, d / "power.json").drain_bad, "zostaje samo wstrzymanie ladowania")
    b.drain_bad = False
    step(95)
    b.release()
    ok(beh.read_text() == "inhibit-charge", "zamykanie uslugi przerywa rozladowywanie")
    b.cfg["limit"] = 100
    ok(step(95)[1] == "auto" and "do pełna" in b.line(), "limit 100 = zwykle ladowanie")
    ok(battery.minutes(20) == "1 min" and battery.minutes(3600) == "1 h" and battery.minutes(5400) == "1 h 30 min", "czas slownie")
    shutil.rmtree(d, ignore_errors=True)


def test_perms_script():
    if os.name == "nt":
        return print("  (skrypt praw do baterii: pominiete na Windows)")
    d = Path(tempfile.mkdtemp(prefix="domhub-perms-"))
    fake_power(d)
    os.chmod(d / "BAT0/charge_behaviour", 0o644)
    import grp
    env = dict(os.environ, DOMHUB_POWER_DIR=str(d), DOMHUB_GROUP=grp.getgrgid(os.getgid()).gr_name, DOMHUB_TRIES="1", DOMHUB_SLEEP="0")
    r = subprocess.run(["sh", str(ROOT / "kiosk/battery-perms.sh")], env=env, capture_output=True, text=True)
    ok(r.returncode == 0 and (d / "BAT0/charge_behaviour").stat().st_mode & 0o060 == 0o060, r)
    r = subprocess.run(["sh", str(ROOT / "kiosk/battery-perms.sh")], env=dict(env, DOMHUB_POWER_DIR=str(d / "nic")), capture_output=True, text=True)
    ok(r.returncode == 0 and "nie ma" in r.stdout, "komputer bez przelacznika: bez bledu")
    shutil.rmtree(d, ignore_errors=True)


def warn_raw(**kw):
    return dict({"id": "Po1", "nazwa_zdarzenia": "Silny wiatr", "stopien": "2", "prawdopodobienstwo": "80", "obowiazuje_od": "2026-12-23 14:00:00",
                 "obowiazuje_do": "2026-12-24 06:00:00", "tresc": "Porywy do 90 km/h.", "teryt": ["3064", "3021"]}, **kw)


def test_imgw():
    now = datetime(2026, 12, 23, 10, 0, tzinfo=TZ).timestamp()
    raw = [warn_raw(), warn_raw(id="Po1b"), warn_raw(id="X", teryt=["1465"]), warn_raw(id="Stare", obowiazuje_od="2026-12-22 01:00:00", obowiazuje_do="2026-12-23 09:00:00"),
           warn_raw(id="M", nazwa_zdarzenia="Gęsta mgła", stopien="3", obowiazuje_od="2026-12-23 08:00:00"), "smiec", {"teryt": None}, warn_raw(id="zle", obowiazuje_do="?")]
    got = imgw.parse(raw, ["3064"], now, TZ)
    ok([x["name"] for x in got] == ["Gęsta mgła", "Silny wiatr"] and got[0]["icon"] == "🌫️" and got[1]["icon"] == "💨", got)
    ok(imgw.parse({"status": False}, ["3064"], now, TZ) == [], "odpowiedz, ktora nie jest lista")
    ok(imgw.codes("3064, 3021;abc 12") == ["3064", "3021"] and imgw.codes("") == [], "kody")
    clk = Clock(now)
    w = imgw.Imgw({"imgw": True, "teryt": "3064"}, clock=clk)

    async def fetch(session):
        return raw
    w.fetch = fetch
    ok(asyncio.run(w.refresh(None)) and [x["when"] for x in w.current()] == ["do jutro 6:00", "od 14:00 do jutro 6:00"], w.current())
    ok("gęsta mgła, stopień 3" in w.spoken(), w.spoken())

    async def broken(session):
        raise OSError("brak sieci")
    w.fetch = broken
    ok(not asyncio.run(w.refresh(None)) and len(w.current()) == 2 and w.error, "blad sieci: ostatnie ostrzezenia zostaja")
    clk.t += 86400
    ok(w.current() == [] and w.spoken() == "", "po terminie znika samo")
    w.cfg["imgw"] = False
    ok(asyncio.run(w.refresh(None)) and not w.items and not w.enabled(), "wylaczone")


def hour_rows(uid, frm, to, wh, cover=3600):
    return [(uid, t, wh(t) if callable(wh) else wh, cover) for t in range(int(frm), int(to), 3600)]


def test_report():
    mon = date(2026, 12, 14)
    b, p = report.bounds(mon, TZ), report.bounds(date(2026, 12, 7), TZ)
    names = {"a": "LODÓWKA", "b": "KOMPUTER", "c": "NOWE"}
    rows = hour_rows("a", p[0], b[7], 60) + hour_rows("b", p[0], p[7], 50) + hour_rows("b", b[0], b[7], lambda t: 200 if b[4] <= t < b[5] else 80) + hour_rows("c", b[3], b[7], 10)
    now = b[7] + 7 * 3600
    r = report.build(rows, names, mon, TZ, now)
    ok(r["title"] == "14–20 grudnia" and r["days"][4] == max(r["days"]) and len(r["days"]) == 7, r)
    dev = {d["name"]: d for d in r["devices"]}
    ok(dev["LODÓWKA"]["kwh"] == 10.08 == dev["LODÓWKA"]["prev"] and dev["NOWE"]["prev"] is None, dev)
    ok(any("KOMPUTER" in n and "więcej" in n for n in r["notes"]) and any("w piątek" in n for n in r["notes"]) and not any("LODÓWKA" in n for n in r["notes"]), r["notes"])
    want = round(100 * (dev["KOMPUTER"]["kwh"] - 8.4) / (10.08 + 8.4))
    ok(r["pct"] == want, ("procent tylko z urzadzen mierzonych w obu tygodniach", r["pct"], want))
    ok(report.build(hour_rows("a", b[0], b[2], 60), names, mon, TZ, now) is None, "dwa dni pomiaru to nie raport")
    r1 = report.build(hour_rows("a", b[0], b[7], 60), names, mon, TZ, now)
    ok(r1["pct"] is None and any("Nie porównuję" in n for n in r1["notes"]), r1["notes"])
    ok(report.span_text(date(2026, 11, 30)) == "30 listopada–6 grudnia", report.span_text(date(2026, 11, 30)))
    dst = report.bounds(date(2026, 10, 19), TZ)          # tydzien ze zmiana czasu: niedziela ma 25 h
    ok(dst[7] - dst[6] == 25 * 3600, dst)
    d = Path(tempfile.mkdtemp(prefix="domhub-rep-"))
    clk = Clock(b[7] + 5 * 3600)
    rp = report.Reports(d / "reports.json", TZ, clock=clk)
    ok(rp.missing()[0] == date(2026, 12, 7), "w poniedzialek przed 6:00 jeszcze nie")
    clk.t = now
    ok(rp.missing()[0] == mon, rp.missing())
    calls = []

    async def hours(frm, to):
        return [x for x in rows if frm <= x[1] < to], names

    async def busy(frm, to):
        calls.append(1)
        return {"ok": False}

    async def cost(frm, to):
        return {"ok": True, "zl": 12.345, "urzadzenia": {"a": {"zl": 10.4}}}
    ok(asyncio.run(rp.update(hours, busy)) and rp.latest()["zl"] is None and len(calls) == 1, "arkusz zajety: raport bez kwot")
    ok(rp.unseen()["id"] == "2026-12-14", "nowy raport")
    ok(asyncio.run(rp.update(hours, cost)) and rp.latest()["zl"] == 12.35 or rp.latest()["zl"] == 12.34, rp.latest())
    ok(rp.latest()["devices"][1]["zl"] == 10.4 or rp.latest()["devices"][0].get("zl") == 10.4, "kwota urzadzenia")
    ok(not asyncio.run(rp.update(hours, cost)), "drugi raz nic nie robi")
    rp.mark()
    rp2 = report.Reports(d / "reports.json", TZ, clock=clk)
    ok(rp2.unseen() is None and rp2.latest()["zl"], "zapisany i obejrzany")
    ok("kilowatogodzin" in report.spoken(rp2.latest()) and "poniedziałek" in report.spoken(None), report.spoken(rp2.latest()))
    shutil.rmtree(d, ignore_errors=True)


def test_attention():
    end = 1_780_000_000 // 3600 * 3600
    names = {"f": "LODÓWKA", "k": "KOMPUTER"}
    frm = end - 9 * 86400
    norm_ = hour_rows("f", frm, end - 86400, 60)
    pc = hour_rows("k", frm, end, lambda t: 200 if (t // 86400) % 2 else 40)
    ok(attention.usage(norm_ + hour_rows("f", end - 86400, end, 60) + pc, names, end) == [], "zwykly tydzien: cisza")
    u = attention.usage(norm_ + hour_rows("f", end - 86400, end, 95) + pc, names, end)
    ok(len(u) == 1 and u[0]["id"] == "usage:f" and "2,3 kWh, zwykle 1,4" in u[0]["text"], u)
    u = attention.usage(norm_ + hour_rows("f", end - 86400, end - 3 * 3600, 60) + hour_rows("f", end - 3 * 3600, end, 1), names, end)
    ok(u and u[0]["id"] == "silent:f" and u[0]["level"] == "bad", u)
    ok(attention.usage(hour_rows("f", end - 3 * 86400, end, 60), names, end) == [], "za krotka historia")
    ok(attention.usage(norm_ + hour_rows("f", end - 86400, end - 3 * 3600, 60), names, end) == [], "brak pomiaru to nie awaria lodowki")
    d = Path(tempfile.mkdtemp(prefix="domhub-att-"))
    clk = Clock(end)
    a = attention.Attention(d / "attention.json", {"long_watts": 300, "long_minutes": 60}, clock=clk)
    oven = lambda w: {"o": {"name": "PIEKARNIK", "power_w": w, "ok": True}, "szac:x": {"name": "X", "power_w": 900, "ok": True}}  # noqa: E731
    got = []
    for i in range(80):                    # termostat: 6 min grzeje, 4 min przerwy
        clk.t += 60
        got = a.long_runs(oven(2000 if i % 10 < 6 else 1))
    ok(len(got) == 1 and got[0]["title"].startswith("PIEKARNIK działa od 1 h") and got[0]["tell"], got)
    ok([i["id"] for i in a.update(got)] == ["long:o"] and a.update(got) == [], "powiadomienie raz")
    ok(a.dismiss("long:o") and a.brief()["items"] == [] and a.brief()["hidden"] == 1 and not a.dismiss("nie ma"), "Wiem")
    ok(attention.Attention(d / "attention.json", a.cfg, clock=clk).update(got) == [], "po restarcie nie powtarza")
    for _ in range(12):
        clk.t += 60
        got = a.long_runs(oven(1))
    ok(got == [], "wylaczony")
    a.update([])
    ok(a.hidden == {}, "sprawa skonczona: nastepnym razem znow sie pokaze")
    lamp = {"id": "l", "device": "l", "name": "LAMPA", "kind": "bulb", "online": False}
    plug = {"id": "p", "device": "p", "name": "GNIAZDKO", "kind": "switch", "online": False}
    ok(a.offline([lamp, plug], False) == [], "chwilowe zniknięcie")
    clk.t += 400
    off = a.offline([lamp, plug], False)
    ok([(i["name"] if "name" in i else i["title"], i["level"]) for i in off] == [("LAMPA nie odpowiada", "info"), ("GNIAZDKO nie odpowiada", "warn")], off)
    ok(a.offline([lamp, plug], True) == [] and a.offline([dict(plug, key_error=True)], False)[0]["id"] == "key:p", "brak pradu tlumaczy brak urzadzen")
    a.update([attention.item("i", "info", "", "I"), attention.item("b", "bad", "", "B")])
    ok([i["id"] for i in a.visible()] == ["b", "i"] and a.spoken() == "B.", "kolejnosc i mowa")
    shutil.rmtree(d, ignore_errors=True)


def test_backup():
    cfg = {"general": {"city": "Poznań", "port": 8080, "panel_file": "/x"}, "gemini": {"api_key": "AIzaTAJNE", "model": "m"}, "keys": {"url": "u", "secret": "TAJNE"},
           "input": {"keyboard": False}, "assistant": {"claude_key": "TAJNE", "route": "local_first"}, "energy": {"sheet_secret": "TAJNE"}, "remote": {"password_hash": "TAJNE"},
           "news": {"custom": ["A|https://x"], "zle": ['a"\nb'], "ok": True}, "presence": {"phones": ["T|aa"]}, "voice": {"piper_voice": "/p"}}
    c = backup.clean_config(cfg)
    ok("TAJNE" not in json.dumps(c) and "keys" not in c and "energy" not in c and "remote" not in c and "voice" not in c, c)
    ok(c["general"] == {"city": "Poznań"} and c["input"] == {"keyboard": False} and c["news"] == {"custom": ["A|https://x"], "ok": True} and c["presence"], c)
    for bad in (None, [], {"format": "x"}, {"format": backup.FORMAT}, {"format": backup.FORMAT, "files": {"../../etc/passwd": {}, "devices.json": {}}}):
        try:
            backup.check(bad)
            ok(False, bad)
        except ValueError:
            ok(True, "")
    d = Path(tempfile.mkdtemp(prefix="domhub-bk-"))
    (d / "config.toml").write_text('[general]\ncity = "Poznań"\n[gemini]\napi_key = "TAJNE"\n', encoding="utf-8")
    (d / "lists.json").write_text('{"zakupy": []}', encoding="utf-8")
    clk, sent, mode = Clock(1_780_000_000), [], ["old"]

    def drive(payload):
        sent.append(payload)
        if mode[0] == "old":
            raise RuntimeError("Skrypt: nieznana akcja: ustawienia_zapisz")
        if mode[0] == "down":
            raise RuntimeError("timeout")
        return {"ok": True, "backup": "ustawienia-x.json"}
    b = backup.Backup({"drive": True}, d, lambda: d / "panel.json", lambda: d / "config.toml", drive=drive, clock=clk)
    s = b.run()
    ok(s["drive"] == "old_script" and len(s["local"]) == 1 and "TAJNE" not in (d / "backups" / s["local"][0]["name"]).read_text(encoding="utf-8"), s)
    mode[0] = "ok"
    clk.t += 86400
    s = b.run()
    ok(s["drive"] == "ok" and len(s["local"]) == 1 and len(sent) == 2, "bez zmian: bez nowego pliku, ale Dysk nadrobiony")
    ok(b.run() and len(sent) == 2, "bez zmian: Dysk nie jest pytany")
    mode[0] = "down"
    for i in range(20):
        clk.t += 60
        (d / "lists.json").write_text(json.dumps({"zakupy": [i]}), encoding="utf-8")
        s = b.run()
    ok(len(s["local"]) == backup.KEEP and s["drive"] == "error" and "timeout" in s["drive_error"], s)
    for bad in ("../config.toml", "ustawienia-x.json", "ustawienia-2020-01-01_000000.json"):
        try:
            b.read(bad)
            ok(False, bad)
        except ValueError:
            ok(True, "")
    shutil.rmtree(d, ignore_errors=True)


def test_voice():
    ents = [{"id": "k", "name": "KOMPUTER", "room": "Pokój", "kind": "switch"}, {"id": "l", "name": "ŻARÓWKA", "room": "Pokój", "kind": "bulb"}]
    for text, kind in (("co wymaga uwagi", "attention"), ("czy wszystko w porządku", "attention"), ("czy w domu wszystko jest w porządku", "attention"), ("podaj raport tygodniowy", "report"),
                       ("jaki był raport z ostatniego tygodnia", "report"), ("czy są ostrzeżenia pogodowe", "warnings"), ("jaka jest pogoda", "weather"), ("zgaś wszystko", "lights"),
                       ("ile prądu zużył komputer w tym tygodniu", "energy"), ("czy komputer jest włączony", "state")):
        ok(intents.parse(text, ents)["kind"] == kind, (text, intents.parse(text, ents)))


async def main():
    h, runner, d = await panel_demo.start(18793, days=16)
    api = "http://127.0.0.1:18793"
    try:
        ok(h.battery.armed is False, "test nie steruje prawdziwa bateria")
        fake_power(d / "power_supply", 100, 1)
        h.battery.state = {"present": False}
        flashes = []
        real = h.notify

        async def notify(text, kind="info"):
            flashes.append(text)
            await real(text, kind)
        h.notify = notify
        async with ClientSession() as s:
            async def call(method, path, body=None):
                async with s.request(method, api + path, json=body) as r:
                    return r.status, await r.json()
            await h.care.battery_tick()
            st, x = await call("GET", "/api/care")
            ok(st == 200 and x["battery"]["pct"] == 100 and x["battery"]["limit"] == 80 and x["alerts"]["teryt"] == "3064", x)
            st, x = await call("PUT", "/api/care", {"battery": {"limit": 70, "enabled": True}, "alerts": {"long_watts": 500, "teryt": "3021"}})
            text = (d / "config.toml").read_text(encoding="utf-8")
            ok(st == 200 and x["battery"]["limit"] == 70 and "limit = 70" in text and 'teryt = "3021"' in text, text)
            ok((await call("PUT", "/api/care", {"alerts": {"teryt": "Poznań"}}))[0] == 400 and (await call("PUT", "/api/care", {"battery": {"limit": "x"}}))[0] == 400, "zle dane: 400")
            ok((await call("PUT", "/api/care", {"battery": {"limit": 5}}))[1]["battery"]["limit"] == 50, "limit w granicach")
            # ostrzezenie IMGW trafia do "Na teraz" i raz na ekran
            t = lambda x: datetime.fromtimestamp(time.time() + x, TZ).strftime("%Y-%m-%d %H:%M:%S")  # noqa: E731

            async def fetch(session):
                return [warn_raw(obowiazuje_od=t(-60), obowiazuje_do=t(7200), teryt=["3021"])]
            h.imgw.fetch = fetch
            await call("PUT", "/api/care", {"alerts": {"imgw": True}})
            st, x = await call("GET", "/api/state")
            it = [i for i in x["now"]["items"] if i["id"].startswith("imgw:")]
            ok(it and it[0]["go"] == "warnings" and sum("Silny wiatr" in f for f in flashes) == 1, (x["now"], flashes))
            await h.care.attention_tick()
            ok(sum("Silny wiatr" in f for f in flashes) == 1, "jedno powiadomienie")
            ok("silny wiatr" in await h.dialog.handle_text("czy są ostrzeżenia pogodowe", speak=False) and "Silny wiatr" in await h.dialog.handle_text("co wymaga uwagi", speak=False), "glos")
            ok("silny wiatr" in h.dialog.llm_context().lower(), "asystent wie o ostrzezeniu")
            st, x = await call("POST", "/api/now/dismiss", {"id": it[0]["id"]})
            ok(x["ok"] and not any(i["id"] == it[0]["id"] for i in x["now"]["items"]) and x["now"]["hidden"] == 1, x)
            ok((await call("POST", "/api/now/dismiss", {"id": "nic"}))[0] == 404 and (await call("POST", "/api/now/x", {}))[0] == 400, "nieznane")
            ok((await call("POST", "/api/now/restore", {}))[1]["now"]["hidden"] == 0, "przywrocone")
            # brak pradu
            fake_power(d / "power_supply", 90, 0)
            h.battery.plugs_online = lambda: 0
            await h.care.battery_tick()
            await h.care.battery_tick()
            h.battery.open["from"] -= 200
            await h.care.battery_tick()
            ok(any("Brak prądu w domu" in f for f in flashes) and h.attention.items[0]["id"] == "power:lost" and h.attention.items[0]["title"] == "Brak prądu w domu", (flashes, h.attention.items))
            fake_power(d / "power_supply", 88, 1)
            await h.care.battery_tick()
            ok(any("Prąd wrócił" in f for f in flashes) and any(i["title"].startswith("Prądu nie było") for i in h.attention.items), h.attention.items)
            # raport z prawdziwej bazy podgladu (16 dni)
            ok(await h.care.report_run(), "raport powstal")
            st, x = await call("GET", "/api/report")
            rep = x["items"][0]
            ok(rep["kwh"] > 1 and len(rep["devices"]) >= 2 and rep["days"][3] > 0, rep)
            direct = await h.energy.energy_between(rep["from"], rep["to"])
            total = sum((v["kwh"] if isinstance(v, dict) else v) for v in direct.values()) if isinstance(direct, dict) else sum(r["kwh"] for r in direct)
            ok(abs(total - rep["kwh"]) < 0.1 + 0.01 * total, ("raport zgadza sie z zuzyciem liczonym w panelu", total, rep["kwh"]))
            ok((await call("POST", "/api/report/seen", {}))[1]["ok"] and h.reports.unseen() is None, "obejrzany")
            ok("Tydzień" in await h.dialog.handle_text("raport tygodniowy", speak=False), "raport glosem")
            # kopia i przywrocenie
            h.care.restart_later = lambda: flashes.append("RESTART")
            h.lists.data["zakupy"] = [{"id": "1", "text": "mleko", "done": False}]
            h.lists.save()
            panel = h.panel.load()
            h.panel.save(panel)
            st, x = await call("POST", "/api/backup", {})
            ok(st == 200 and x["ok"] and x["drive"] == "disabled" and len(x["local"]) >= 1, x)
            name = x["local"][0]["name"]
            h.lists.data["zakupy"] = []
            h.lists.save()
            h.config.write("battery", {"limit": 95})
            panel["pages"] = panel["pages"][:1]
            h.panel.save(panel)
            st, x = await call("POST", "/api/backup/restore", {"name": name, "check": True})
            ok(x["ok"] and "układ panelu" in x["what"] and h.lists.data["zakupy"] == [], x)
            st, x = await call("POST", "/api/backup/restore", {"name": name})
            ok(x["ok"] and not x["errors"] and flashes[-1] == "RESTART", x)
            ok(h.lists.data["zakupy"][0]["text"] == "mleko" and h.battery.limit() == 50 and len(h.panel.load()["pages"]) > 1, (h.lists.data, h.battery.limit()))
            ok(h.backup.read(x["before"])["config"]["battery"]["limit"] == 95, "stan sprzed przywrocenia zostal zapisany")
            async with s.get(api + "/api/backup/file") as r:
                body = await r.text()
                ok("attachment" in r.headers["Content-Disposition"] and json.loads(body)["format"] == backup.FORMAT, body[:80])
            keys = [x["key"] for x in json.loads((d / "devices.json").read_text(encoding="utf-8"))]
            ok(not any(k in body for k in keys), "zadnych kluczy w kopii")
            bad = json.loads(body)
            bad["files"]["panel.json"] = {"pages": "zle"}
            st, x = await call("POST", "/api/backup/restore", {"source": "file", "data": bad})
            ok(st == 400 and len(h.panel.load()["pages"]) > 1, "zly plik niczego nie psuje")
            for req in ({"source": "file", "data": {"a": 1}}, {"name": "../x"}, {}, {"source": "drive"}):
                ok((await call("POST", "/api/backup/restore", req))[0] == 400, req)
            # Dysk: stary skrypt, potem nowy
            h.cfg["backup"]["drive"] = True
            h.tuya.keys_ready = lambda: True

            def old(payload):
                raise RuntimeError("Skrypt kluczy: nieznana akcja: " + payload["action"])
            h.tuya.keys_call = old
            st, x = await call("POST", "/api/backup", {})
            ok(x["drive"] == "old_script" and any(i["id"] == "backup:script" for i in h.attention.items), x)
            st, x = await call("POST", "/api/backup/restore", {"source": "drive"})
            ok(st == 502 and "stary" in x["error"], x)
            store = {}
            h.tuya.keys_call = lambda p: store.update(p) or {"ok": True, "backup": "u.json", "dane": store.get("dane")}
            st, x = await call("POST", "/api/backup", {})
            ok(x["drive"] == "ok" and not any(i["id"].startswith("backup:") for i in h.attention.items), x)
            st, x = await call("POST", "/api/backup/restore", {"source": "drive", "check": True})
            ok(x["ok"] and x["what"], x)
            # restart uslugi: otwarty panel nie wstrzymuje zamykania (systemd zabijal usluge po 20 s, zanim zapisala dane)
            ws = await s.ws_connect(api + "/ws")
            reader = asyncio.create_task(ws.receive())
            await asyncio.sleep(0.2)
            done = []
            stop = h.energy.stop

            async def energy_stop():
                await stop()
                done.append("energia")
            h.energy.stop = energy_stop
            h.battery.release = lambda: done.append("bateria")
            t0 = time.monotonic()
            await runner.cleanup()
            ok(time.monotonic() - t0 < 6 and done == ["bateria", "energia"], ("zamykanie z otwartym panelem", time.monotonic() - t0, done))
            reader.cancel()
            await ws.close()
            runner = None
    finally:
        if runner:
            await runner.cleanup()


for t in (test_battery, test_perms_script, test_imgw, test_report, test_attention, test_backup, test_voice):
    t()
asyncio.run(main())
print(f"OK: opieka nad domem ({N} sprawdzen)")
