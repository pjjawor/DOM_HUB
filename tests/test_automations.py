"""Automatyzacje i sceny (automations.py) na udawanym domu z przestawianym zegarem, potem w calej usludze: powitanie po
powrocie, haslo glosowe, "za 10 minut...", listy zakupow, minutniki po restarcie, zle zapytania API, wersja protokolu Tuya."""
import asyncio, json, sys, tempfile, time
from datetime import datetime, timedelta
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "app"))
import panel_demo  # noqa: E402
from domhub.home import automations as A  # noqa: E402
from domhub.devices.tuya import TuyaDevice  # noqa: E402
from domhub.home.timers import Timers  # noqa: E402
from domhub.assistant import intents  # noqa: E402
from domhub.devices import sensors  # noqa: E402
from domhub.home.rules import TEMPLATES, clean_condition, clean_rule, minutes_text  # noqa: E402
from aiohttp import ClientSession  # noqa: E402

N = 0


def ok(cond, msg):
    global N
    if not cond:
        raise AssertionError(msg)
    N += 1


class Home:
    """Atrapa domu: to, czego silnik uzywa z Hub."""

    def __init__(self):
        self.t = datetime(2026, 12, 14, 12, 0).timestamp()        # poniedzialek
        self.es = [{"id": "b1", "name": "Lampa", "kind": "bulb", "room": "Pokój", "on": False, "online": True, "protect": "none"},
                   {"id": "p1", "name": "PRALKA", "kind": "switch", "room": "", "on": True, "online": True, "protect": "confirm"},
                   {"id": "p2", "name": "LODÓWKA", "kind": "switch", "room": "", "on": True, "online": True, "protect": "lock"}]
        self.w, self.s, self.wx, self.home, self.away = {}, {}, {"temp": 3, "rain": 70, "wind": 10, "aqi": 40}, True, 0
        self.done, self.slept = [], []

    def clock(self): return self.t
    def entities(self): return self.es
    def sun(self): return "07:52", "15:44"
    def power(self, i): return self.w.get(i)
    def power_name(self, i): return "PRALKA"
    def sensor(self, i, m): return self.s.get((i, m))
    def sensor_name(self, i): return "Okno"
    def weather_value(self, k): return self.wx.get(k)
    def is_home(self): return self.home
    def away_minutes(self): return self.away
    def fill(self, t): return t.replace("{temp}", "3")
    async def set_many(self, ids, **kw): self.done.append((tuple(ids), kw)); return []
    async def auto_action(self, a): self.done.append(a)
    async def auto_notify(self, t): self.done.append(t)
    async def broadcast(self): pass
    async def sleep(self, s): self.slept.append(s); await asyncio.sleep(0)


SAY = [{"type": "say", "text": "hej {temp}"}]


async def engine():
    h = Home()
    a = A.Automations(h, None, clock=h.clock)
    ok(a.rules == [] and a.scenes == [], "bez pliku: pusto")

    async def go(sec, step=5):
        for _ in range(int(sec // step)):
            h.t += step
            await a.tick()
            await asyncio.sleep(0)
            await asyncio.sleep(0)
        n, h.done = h.done, []
        return n

    def rule(when, cond=(), do=SAY, **kw):
        a.rules.clear()
        a.track.clear(); a.last.clear(); a.recent.clear()
        return a.put_rule(dict({"name": "T", "when": when, "if": list(cond), "do": do}, **kw))
    # --- godzina: raz, tylko w wybrane dni
    rule([{"type": "time", "at": "12:01", "days": [1]}])
    ok(len(await go(300)) == 1, "12:01 w poniedzialek - raz")
    ok(len(await go(86400 * 2, 60)) == 0, "wt i sr: nic")
    h.t = datetime(2026, 12, 20, 23, 58).timestamp()            # niedziela
    a.prev_tick = None
    rule([{"type": "time", "at": "00:01", "days": [1]}])
    ok(len(await go(600)) == 1, "przez polnoc, poniedzialek 00:01")
    h.t = datetime(2026, 12, 14, 12, 0).timestamp()
    a.prev_tick = None
    # zachod slonca + 30 min
    rule([{"type": "sun", "event": "sunset", "offset": 30}])
    n = 0
    for _ in range(300):
        n += len(await go(60, 60))
        if n:
            break
    ok(n == 1 and datetime.fromtimestamp(h.t).strftime("%H:%M") == "16:14", datetime.fromtimestamp(h.t))
    # --- "przez N minut"
    h.t = datetime(2026, 12, 14, 12, 0).timestamp()
    a.prev_tick = None
    rule([{"type": "device", "id": "b1", "to": "on", "for": 10}])
    ok(await go(3600) == [], "zgaszona: nic")
    h.es[0]["on"] = True
    ok(await go(590) == [] and len(await go(20)) == 1 and await go(3600) == [], "zapalona 10 min: raz")
    h.es[0]["on"] = False
    await go(10)
    h.es[0]["on"] = True
    ok(await go(300) == [], "krocej niz 10 min: nic")
    # stan zastany po starcie nie wyzwala
    rule([{"type": "device", "id": "b1", "to": "on"}])
    ok(await go(600) == [], "swiecila juz przed startem: nic")
    h.es[0]["on"] = False
    await go(5)
    h.es[0]["on"] = True
    ok(len(await go(5)) == 1, "zapalenie: od razu")
    # --- pralka skonczyla: krotka przerwa w praniu nie myli
    rule([{"type": "finished", "id": "p1", "watts": 10, "for": 3}])
    h.w["p1"] = 1.0
    ok(await go(3600) == [], "nie pracowala: nic")
    h.w["p1"] = 400.0
    await go(1800)
    h.w["p1"] = 3.0
    ok(await go(120) == [], "2 min ciszy w srodku prania")
    h.w["p1"] = 500.0
    await go(600)
    h.w["p1"] = 2.0
    ok(await go(170) == [] and len(await go(20)) == 1 and await go(7200) == [], "3 min ciszy po praniu: raz")
    h.w["p1"] = None
    ok(await go(600) == [], "brak pomiaru nie znaczy, ze skonczyla")
    # --- offline
    rule([{"type": "offline", "id": "p2", "for": 10}])
    await go(5)
    h.es[2]["online"] = False
    ok(await go(500) == [] and len(await go(150)) == 1, "lodowka nie odpowiada 10 min")
    h.es[2]["online"] = True
    # --- powrot do domu: dlugosc nieobecnosci, godziny, przerwa miedzy uruchomieniami, dziennik z powodem
    r = rule([{"type": "arrive", "min_away": 60}], [{"type": "hours", "from": "07:00", "to": "22:30"}], cooldown=30)
    ok(await a.event("arrive", minutes=20) == 0, "20 min: za krotko")
    ok(await a.event("arrive", minutes=90, window="Praca") == 1, "90 min")
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    ok(h.done == [{"type": "say", "text": "hej 3", "where": "home"}], h.done)
    h.t += 60
    ok(await a.event("arrive", minutes=90) == 0 and "przerwa 30 min" in a.log[0]["detail"], a.log[0])
    h.t = datetime(2026, 12, 14, 23, 30).timestamp()
    ok(await a.event("arrive", minutes=90) == 0 and a.log[0]["result"] == "skip" and "07:00–22:30" in a.log[0]["detail"], a.log[0])
    rule([{"type": "arrive", "min_away": 0, "window": "Trening"}])
    n = len(a.log)
    rule([{"type": "arrive", "gap": True}])
    ok(await a.event("arrive", minutes=18, gap=30, gap_ok=False) == 0 and "18 min" in a.log[0]["detail"] and "30 min" in a.log[0]["detail"] and len(a.log) == n + 1, a.log[0])
    ok(await a.event("arrive", minutes=31, gap=30, gap_ok=True) == 1, "po przerwie")
    old = {"id": "a_powitanie", "name": "Witaj w domu", "when": [{"type": "arrive", "min_away": 60}], "if": [{"type": "hours", "from": "07:00", "to": "22:30"}],
           "do": [{"type": "banner", "title": "Witaj!"}], "cooldown": 30}
    f = Path(tempfile.mkdtemp()) / "automations.json"
    for raw, want in ((old, True), (dict(old, when=[{"type": "arrive", "min_away": 90}]), False)):
        f.write_text(json.dumps({"rules": [raw]}), encoding="utf-8")
        m = A.Automations(None, f).rules[0]
        ok(bool(m["when"][0].get("gap")) is want and (not m["if"]) is want and m["do"][0]["minutes"] == 5, ("stare powitanie, wlasnych zmian nie rusza", m))
    rule([{"type": "arrive", "min_away": 0, "window": "Trening"}])
    ok(await a.event("arrive", minutes=5, window="Praca") == 0 and await a.event("arrive", minutes=5, window="trening") == 1, "okno z harmonogramu")
    # --- warunki
    T = lambda c: a.test(clean_condition(c))  # noqa: E731
    ok(T({"type": "hours", "from": "22:00", "to": "06:00"}) and not T({"type": "hours", "from": "22:00", "to": "06:00", "not": True}), "godziny przez polnoc")
    ok(T({"type": "dark"}) and T({"type": "days", "days": [1]}) and T({"type": "presence", "is": "home"}), "ciemno, dzien, obecnosc")
    ok(T({"type": "device", "id": "bulbs", "is": "on"}) and T({"type": "device", "id": "room:pokój", "is": "on"}) and not T({"type": "device", "id": "nie-ma", "is": "off"}), "swiatla, pokoj")
    ok(T({"type": "weather", "key": "rain", "op": "above", "value": 60}) and not T({"type": "sensor", "id": "x", "measure": "temperature", "op": "above", "value": 1}), "pogoda; brak czujnika = nie")
    ok(T({"type": "elapsed", "of": "leave", "op": "more", "minutes": 60}), "nigdy = dawno temu")
    a.marks["leave"] = h.t - 600
    ok(not T({"type": "elapsed", "of": "leave", "op": "more", "minutes": 60}) and T({"type": "elapsed", "of": "leave", "op": "less", "minutes": 60}), "od wyjscia 10 min")
    h.away = 125
    ok(T({"type": "away_for", "op": "more", "minutes": 120}), "nieobecnosc")
    any_ = rule([{"type": "start"}], [{"type": "presence", "is": "away"}, {"type": "dark"}], match="any")
    ok(a.check(any_)[0] and not a.check(dict(any_, match="all"))[0], "dowolny / wszystkie")
    # --- akcje: kolejnosc, odczekanie, przelacz, zablokowane, scena
    for _ in range(5):
        await asyncio.sleep(0)                                  # dokonczenie akcji uruchomionych wyzej
    h.done.clear()
    sc = a.put_scene({"name": "Dobranoc", "phrase": "dobranoc", "do": [{"type": "light", "target": "bulbs", "op": "off"}]})
    rule([{"type": "start"}], do=[{"type": "light", "target": "bulbs", "op": "on", "brightness": 40, "temp": 10}, {"type": "wait", "seconds": 300}, {"type": "device", "id": "p1", "op": "toggle"},
                                  {"type": "device", "id": "p2", "op": "off"}, {"type": "scene", "id": sc["id"]}])
    await a.event("start")
    for _ in range(12):
        await asyncio.sleep(0)
    ok(h.done == [(("b1",), {"on": True, "brightness": 40, "temp": 10}), (("p1",), {"on": False}), (("b1",), {"on": False})] and h.slept == [300], (h.done, h.slept))
    ok(a.log[0]["result"] == "error" and "zablokowane: LODÓWKA" in a.log[0]["detail"], a.log[0])
    # --- glos, petla, bledy w danych
    ok(a.voice("Dobranoc!") == sc and a.voice("scena dobranoc") == sc and a.voice("dobranoc wszystkim") is None, "haslo = cala wypowiedz")
    r = rule([{"type": "button", "id": "ble:1", "event": "press"}])
    for _ in range(A.LOOP_RUNS + 1):
        await a.event("button", id="ble:1", event="press")
        await asyncio.sleep(0)
        await asyncio.sleep(0)
    ok(a.rules[0]["enabled"] is False and "zapętliła" in str(h.done[-1]), "zapetlenie wylacza regule")
    for bad, why in (({"name": "x", "when": [], "do": SAY}, "wyzwalacz"), ({"name": "", "when": [{"type": "start"}], "do": SAY}, "nazw"), ({"name": "x", "when": [{"type": "time", "at": "25:00"}], "do": SAY}, "GG:MM"),
                     ({"name": "x", "when": [{"type": "power", "id": "", "watts": 5}], "do": SAY}, "urządzenie"), ({"name": "x", "when": [{"type": "start"}], "do": [{"type": "rm"}]}, "Nieznana")):
        try:
            a.put_rule(bad)
            ok(False, bad)
        except ValueError as exc:
            ok(why in str(exc), (why, exc))
    for t in TEMPLATES:                                       # wszystkie przyklady da sie zapisac po uzupelnieniu urzadzenia
        raw = json.loads(json.dumps(t["rule"]).replace('"id": ""', '"id": "p1"'))
        c = clean_rule(raw)
        ok(all(a.describe(x) for x in c["when"] + c["if"]) and all(a.describe_action(x) for x in c["do"]), t["id"])
    ok([minutes_text(m) for m in (1, 22, 60, 135, 1500)] == ["1 minutę", "22 minuty", "1 godzinę", "2 godziny i 15 minut", "1 dzień i 1 godzinę"], [minutes_text(m) for m in (1, 22, 60, 135, 1500)])
    # --- zapis, pierwszy start, uszkodzony plik
    f = Path(tempfile.mkdtemp()) / "automations.json"
    b = A.Automations(h, f, clock=h.clock)
    ok([r["name"] for r in b.rules] == ["Witaj w domu"] and len(b.scenes) == 4 and f.exists(), "pierwsze uruchomienie: powitanie i 4 sceny")
    b.delete("s_film")
    ok(len(A.Automations(h, f, clock=h.clock).scenes) == 3, "zapis")
    f.write_text("{zle")
    ok(A.Automations(h, f, clock=h.clock).rules == [] and f.with_suffix(".zly").exists(), "uszkodzony plik nie blokuje startu, kopia zostaje")


def voice_parser():
    E = [{"id": "l", "name": "ROOM LED", "room": "Pokój", "kind": "bulb"}, {"id": "k", "name": "KOMPUTER", "room": "Pokój", "kind": "switch"},
         {"id": "kk", "name": "KĄCIK KUCHENNY", "room": "Kuchnia", "kind": "switch"}]
    p = lambda t: intents.parse(t, E)  # noqa: E731
    ok(all(p(t)["kind"] == "negated" for t in ("nie włączaj światła", "nie gaś światła", "nie wyłączaj komputera")), "zaprzeczenie niczego nie przelacza")
    for t, s in (("minutnik na godzinę i 20 minut", 4800), ("minutnik na 2 godziny 30 minut", 9000), ("minutnik na półtorej godziny", 5400), ("ustaw minutnik na 10 minut", 600), ("minutnik pół godziny", 1800),
                 ("minutnik na dwie minuty 30 sekund", 150), ("minutnik kwadrans", 900), ("minutnik 5", 300), ("minutnik na dwadzieścia pięć minut", 1500), ("minutnik na 90 sekund", 90)):
        ok(p(t) == {"kind": "timer", "seconds": s}, (t, p(t)))
    for t, w in (("za 10 minut zgaś światło", {"after": 600}), ("zgaś światło za pół godziny", {"after": 1800}), ("wyłącz komputer za godzinę", {"after": 3600}), ("o 22:30 wyłącz komputer", {"at": (22, 30)}),
                 ("zgaś światło o dwudziestej drugiej", {"at": (22, 0)}), ("zgaś światło o północy", {"at": (0, 0)}), ("włącz światło na 15 minut", {"for": 900})):
        ok(p(t).get("when") == w and p(t)["targets"], (t, p(t)))
    ok("when" not in p("ustaw światło na 40 procent") and p("ustaw światło na 40 procent")["brightness"] == 40 and p("ustaw jasność na 40 procent").get("temp") is None, "procenty to nie czas; jasnosc nie zmienia barwy")
    ok(p("zapal światło w kuchni")["targets"] == [] and p("wyłącz światło i komputer")["targets"] == ["l", "k"], "pokoj bez zarowek; dwa cele")
    ok(p("dodaj mleko, żółty ser i chleb do listy zakupów")["items"] == ["mleko", "żółty ser", "chleb"] and p("co jest na liście zakupów")["op"] == "read" and p("usuń mleko z listy")["op"] == "done", "listy")


async def service():
    h, runner, d = await panel_demo.start(18646, days=1)
    base = "http://127.0.0.1:18646"
    said = []

    async def say(t):
        said.append(t)
    h.sound.speaker.say = say
    h.sound.quiet = lambda: False
    async with ClientSession() as cs:
        async def call(m, p, body=None, raw=None):
            async with cs.request(m, base + p, **({"data": raw} if raw is not None else {"json": body})) as r:
                return r.status, await r.json()
        st, full = await call("GET", "/api/automations")
        ok(full["ok"] and full["rules"][0]["name"] == "Witaj w domu" and len(full["templates"]) >= 12 and full["presence"] is False, "lista")
        # --- powitanie po powrocie
        h.auto.rules[0]["if"] = []
        h.presence.last_away = {"minutes": 435, "window": "Praca", "at": time.time()}
        await h.occupancy.announce({"home": True})
        await asyncio.sleep(0.2)
        s = (await call("GET", "/api/state"))[1]
        ok(s["banner"]["title"] == "Witaj w domu!" and s["banner"]["text"] == "Nie było Cię 7 godzin i 15 minut" and said == ["Witaj w domu! Nie było cię 7 godzin i 15 minut."], (s["banner"], said))
        ok(290 < s["banner"]["until"] - time.time() <= 300, "napis 5 minut")
        h.greeting.banner["ts"] -= 10
        await call("POST", "/api/presence/touch", {})
        ok((await call("GET", "/api/state"))[1]["banner"] is None, "dotyk chowa napis")
        # krotkie wyjscie: ani napisu, ani glosu, a dziennik mowi dlaczego
        h.presence.last_away = {"minutes": 18, "window": "", "at": time.time(), "gap": 30, "gap_ok": False}
        await h.occupancy.announce({"home": True})
        await asyncio.sleep(0.1)
        ok(h.greeting.banner is None and len(said) == 1 and "30 min" in h.auto.log[0]["detail"], (h.greeting.banner, said, h.auto.log[0]))
        # noc: zgaszony wygaszacz pokazuje powitanie, po czasie znowu gasnie
        keep = dict(h.cfg["screen"])
        h.cfg["screen"].update(night_start="00:00", night_end="23:59", saver_night_off=True, brightness_night=5)
        h.screen.dim()
        ok(h.screen.backlight.asleep, "noc: ciemno")
        await h.house.auto_action({"type": "banner", "title": "Witaj!", "text": "", "minutes": 1})
        ok(not h.screen.backlight.asleep and h.screen.backlight.mode == "dim", "noc: powitanie widac")
        h.greeting.end({"stary": 1})
        ok(h.greeting.banner is not None, "koniec starszego napisu nie zamyka nowego")
        h.greeting.end(h.greeting.banner)
        ok(h.greeting.banner is None and h.screen.backlight.asleep, "po czasie znowu ciemno")
        h.cfg["screen"].update(keep)
        await h.house.auto_action({"type": "banner", "title": "Witaj!", "text": "", "minutes": 0})
        ok(h.greeting.banner["until"] - time.time() > 1700, "0 = do dotkniecia")
        h.greeting.banner = None
        # dotyk pierwszy zauwaza powrot: tez powitanie
        h.cfg["presence"].update(schedule=["1-7 00:00-23:59"])
        h.auto.last.clear()
        h.presence.last_touch = 0
        await h.occupancy.tick(probe=False)
        ok(not h.house.is_home(), h.presence.state)
        h.presence.left_at = time.time() - 7200
        await call("POST", "/api/screen", {"action": "wake"})
        await asyncio.sleep(0.2)
        ok(h.house.is_home() and h.greeting.banner and "2 godziny" in h.greeting.banner["text"], h.greeting.banner)
        # --- edytor: zapis, blad, wlacz/wylacz, proba, usuniecie
        rule = {"name": "Test", "when": [{"type": "voice", "phrase": "ciemno tu"}], "do": [{"type": "light", "target": "bulbs", "op": "on", "brightness": 33}]}
        st, r = await call("POST", "/api/automations/save", rule)
        rid = r["item"]["id"]
        ok(st == 200, r)
        st, r = await call("POST", "/api/automations/save", dict(rule, name=""))
        ok(st == 400 and "nazwę" in r["error"], r)
        st, r = await call("POST", "/api/command", {"text": "Hej Mochi, ciemno tu!", "speak": False})
        await asyncio.sleep(0.2)
        ok(r["reply"] == "Dobrze: Test." and panel_demo.STATE["bf_test_room_led"]["22"] == round(10 + 33 * 9.9), (r, panel_demo.STATE["bf_test_room_led"]))
        await call("POST", f"/api/automations/{rid}/enable", {"on": False})
        ok(h.auto.voice("ciemno tu") is None, "wylaczona nie slucha")
        st, r = await call("POST", f"/api/automations/{rid}/run", {})
        ok(st == 200 and r["ok"], "proba dziala takze dla wylaczonej")
        ok((await call("POST", f"/api/automations/{rid}/delete", {}))[1]["ok"] and (await call("POST", "/api/automations/nie-ma/run", {}))[0] == 404, "usuniecie")
        st, r = await call("POST", "/api/automations/try", {"do": [{"type": "device", "id": "nie-ma", "op": "on"}]})
        ok(not r["ok"] and "nie ma takiego" in r["error"], r)
        await asyncio.sleep(0.1)
        ok((await call("POST", "/api/automations/s_film/run", {}))[1]["ok"], "scena z przycisku")
        await asyncio.sleep(0.2)
        ok(panel_demo.STATE["bf_test_room_led"]["21"] == "colour", "scena Film")
        # --- polecenia na pozniej
        st, r = await call("POST", "/api/command", {"text": "za 10 minut zgaś światło", "speak": False})
        t = h.timers.list()[0]
        ok(r["reply"] == "Dobrze, za 10 minut wyłączę ROOM LED." and panel_demo.STATE["bf_test_room_led"]["20"] is True and 595 <= t["remaining"] <= 600, (r, t))
        await h.timers.done(h.timers.items[t["id"]])
        ok(panel_demo.STATE["bf_test_room_led"]["20"] is False and "Wyłączone: ROOM LED" in h.flash["text"], h.flash)
        h.timers.cancel(t["id"])
        st, r = await call("POST", "/api/command", {"text": "za godzinę wyłącz komputer", "speak": False})
        ok("Czy na pewno za 1 godzinę wyłączyć KOMPUTER?" == r["reply"] and not h.timers.items, r)
        st, r = await call("POST", "/api/command", {"text": "tak", "speak": False})
        ok("za 1 godzinę wyłączę KOMPUTER" in r["reply"] and len(h.timers.items) == 1 and panel_demo.STATE["bf_test_komputer"]["1"], r)
        st, r = await call("POST", "/api/command", {"text": "włącz światło na 15 minut", "speak": False})
        ok(r["reply"] == "Dobrze, włączone na 15 minut." and panel_demo.STATE["bf_test_room_led"]["20"] is True and len(h.timers.items) == 2, r)
        st, r = await call("POST", "/api/command", {"text": "nie włączaj światła", "speak": False})
        ok(r["reply"] == "Dobrze, niczego nie zmieniam.", r)
        # --- minutniki przezywaja restart uslugi; spoznione wylaczenie wykonuje sie po starcie
        f = d / "timers.json"
        saved = json.loads(f.read_text())
        ok(len(saved) == 2 and saved[0]["action"]["on"] is False, saved)
        saved[0]["end"] = time.time() - 1800                       # "wylacz komputer" minelo pol godziny temu
        saved.append(dict(saved[1], id="t9", end=time.time() - 1800, action={"type": "set", "ids": ["x"], "on": True}))
        f.write_text(json.dumps(saved))
        t2 = Timers(h, f)
        ids = set(t2.items)
        ok(len(ids) == 2 and "t9" not in ids, ("spoznione wylaczenie zostaje, spoznione wlaczenie pomijane", t2.items))
        ok(t2.add(60)["id"] not in ids, "numery sie nie powtarzaja")
        f.write_text("[]")
        h.timers.items.clear()
        # --- lista zakupow: panel i glos
        st, r = await call("POST", "/api/lists/zakupy", {"text": "mleko, chleb"})
        ok([x["text"] for x in r["items"]] == ["Mleko", "Chleb"], r)
        st, r = await call("POST", "/api/command", {"text": "dopisz jajka do listy zakupów", "speak": False})
        ok(r["reply"] == "Dopisane: Jajka.", r)
        st, r = await call("POST", "/api/command", {"text": "kupiłem mleko", "speak": False})
        ok(r["reply"] == "Skreślone: Mleko.", r)
        st, r = await call("POST", "/api/command", {"text": "co jest na liście zakupów", "speak": False})
        ok(r["reply"] == "Lista zakupów: Chleb, Jajka.", r)
        ok((await call("POST", "/api/lists/inna", {"text": "x"}))[0] == 400, "nieznana lista")
        r = await h.tools.call("lista", {"operacja": "dodaj", "pozycje": ["kawa"]})
        ok(r["ok"] and h.lists.data["zakupy"][-1]["text"] == "Kawa", "asystent: lista")
        r = await h.tools.call("uruchom_scene", {"nazwa": "film"})
        ok(r["ok"], r)
        r = await h.tools.call("ustaw_urzadzenie", {"id": "bf_test_room_led", "on": False, "za_minut": 5})
        ok(r["ok"] and "za 5 minut" in r["zaplanowano"], r)
        # --- zle zapytania: 400 z opisem, nigdy 500
        for p in ("/api/timers", "/api/all", "/api/command", "/api/screen", "/api/say", "/api/scan", "/api/lan/add", "/api/automations/save", "/api/sensors", "/api/device/x"):
            for raw in (b"zle{", b"[]", b"null", b'"x"'):
                st, r = await call("POST", p, raw=raw)
                ok(st == 400 and r["ok"] is False and r["error"], (p, raw, st, r))
        ok((await call("POST", "/api/timers", {"seconds": "abc"}))[0] == 400 and (await call("GET", "/api/energy/total?from=x"))[0] == 400, "tekst zamiast liczby")
        # --- zuzycie zarowki to szacunek, a nie zero
        await h.energy.tick(time.time())
        ok(h.catalog.uid_map()["bf_test_room_led"] == "szac:bf_test_room_led", h.catalog.uid_map())
        ok((await call("POST", "/api/qr", {"text": "WIFI:T:WPA;S:Gosc;P:haslo;;"}))[1]["svg"].startswith("<svg"), "kod QR")
    # --- Tuya: zla wersja protokolu w devices.json znaleziona sama; dwa nieudane odczyty = offline
    class Dev(panel_demo.FakeDevice):
        fail = False

        def __init__(self, dev_id, ip, key, version=3.5):
            super().__init__(dev_id, ip, key, version)
            self.v = version

        def status(self):
            if Dev.fail:
                return {"Error": "timeout", "Err": "901"}
            return super().status() if self.v == 3.4 else {"Error": "Check device key or version", "Err": "914"}
    old, panel_demo.tinytuya.Device = panel_demo.tinytuya.Device, Dev
    try:
        t = TuyaDevice({"id": "bf_test_komputer", "key": "k", "ip": "10.0.0.5", "version": "3.3", "category": "cz"}, {})
        mono, time.monotonic = time.monotonic, lambda: 40.0        # 40 s po wlaczeniu komputera: szukanie wersji nie moze czekac
        t.poll()
        time.monotonic = mono
        ok(t.online and t.version == 3.4 and t.version_found and not t.key_error, (t.version, t.key_error))
        Dev.fail = True
        t.poll()
        ok(t.online and not t.fresh, "jeden nieudany odczyt")
        t.poll()
        ok(not t.online, "dwa")
        s = TuyaDevice({"id": "bf_czujnik", "key": "k", "category": "wsdcg", "mapping": {"1": {"code": "va_temperature", "values": {"scale": 1}}, "2": {"code": "va_humidity", "values": {}}}}, {})
        s.dps = {"1": 215, "2": 48}
        ok(s.entities() == [] and s.sensor_values() == {"temperature": 21.5, "humidity": 48}, "czujnik Tuya to nie gniazdko")
        r = TuyaDevice({"id": "bf_radar", "key": "k", "category": "hps", "mapping": {"1": {"code": "presence_state"}}}, {})
        r.dps = {"1": "presence"}
        ok(r.sensor_values() == {"occupancy": True} and sensors.value_text("occupancy", True) == "ktoś jest", "radar mmWave")
    finally:
        panel_demo.tinytuya.Device = old
    await runner.cleanup()


asyncio.run(engine())
voice_parser()
asyncio.run(service())
print(f"TEST AUTOMATYZACJI OK: {N} sprawdzen")
