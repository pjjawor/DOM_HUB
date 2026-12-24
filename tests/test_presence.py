"""Obecnosc w domu i zachowanie ekranu: presence.py (telefon w ARP, dotyk, urzadzenia, harmonogram),
wylaczanie wyswietlacza (xset na atrapie), reakcja na wyjscie/powrot, API /api/presence, oraz wiadomosci:
nowinki technologiczne domyslnie, przeniesienie starych ustawien, przeplatanie grup, filtr przykrych."""
import asyncio, json, sys, tempfile, time
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "app"))
import panel_demo  # noqa: E402
from domhub.home import presence  # noqa: E402
from domhub.info import news  # noqa: E402
import tomllib  # noqa: E402
from aiohttp import ClientSession  # noqa: E402

N = 0


def ok(cond, msg):
    global N
    if not cond:
        raise AssertionError(msg)
    N += 1


# --- presence: parsowanie -----------------------------------------------------------------------
ok(presence.norm_mac("A4-5E-60-12-34-56") == "a4:5e:60:12:34:56" and presence.norm_mac("a45e60123456") == "a4:5e:60:12:34:56"
   and presence.norm_mac("zly") == "", "normalizacja MAC")
ok(presence.is_random_mac("da:a1:19:00:00:01") and not presence.is_random_mac("a4:5e:60:12:34:56"), "adres prywatny (bit 0x02)")
ok(presence.parse_phones(["Pixel|DA:A1:19:00:00:01", "zly|xx", "Dubel|da:a1:19:00:00:01", "|a4:5e:60:12:34:56"])
   == [{"name": "Pixel", "mac": "da:a1:19:00:00:01"}, {"name": "Telefon", "mac": "a4:5e:60:12:34:56"}], "telefony")
ok(presence.parse_devices(["tuya:bf1|30", "tuya:bf2", "x|abc"]) == [{"id": "tuya:bf1", "watts": 30.0}, {"id": "tuya:bf2", "watts": 20.0},
                                                                       {"id": "x", "watts": 20.0}], "urzadzenia z progiem")
ok(presence.parse_days("1-5") == {1, 2, 3, 4, 5} and presence.parse_days("6-1") == {6, 7, 1} and presence.parse_days("1,3,7") == {1, 3, 7}, "dni")
rules = presence.parse_schedule(["1-5 07:30-16:00", "6,7 22:00-06:00", "zle", "1 10:00-10:00", "8 07:00-08:00"])
ok(rules == [{"days": [1, 2, 3, 4, 5], "start": "07:30", "end": "16:00"}, {"days": [6, 7], "start": "22:00", "end": "06:00"}], rules)
ok(presence.schedule_text(rules[0]) == "1-5 07:30-16:00" and presence.schedule_text(rules[1]) == "6,7 22:00-06:00", "zapis harmonogramu")
# 2026-12-14 to poniedzialek
ok(presence.in_schedule(datetime(2026, 12, 14, 9, 0), rules) is rules[0], "pn 9:00 w pracy")
ok(presence.in_schedule(datetime(2026, 12, 14, 16, 0), rules) is None, "koniec okna wylaczny")
ok(presence.in_schedule(datetime(2026, 12, 19, 23, 0), rules) is rules[1] and presence.in_schedule(datetime(2026, 12, 21, 3, 0), rules) is rules[1],
   "przez polnoc: sb 23:00 i pn 3:00 (od niedzieli)")
ok(presence.in_schedule(datetime(2026, 12, 15, 3, 0), rules) is None, "wt 3:00 poza oknem")
neigh = json.dumps([{"dst": "192.168.1.20", "lladdr": "DA:A1:19:00:00:01", "state": ["REACHABLE"]},
                    {"dst": "192.168.1.21", "state": ["FAILED"]}, {"dst": "fe80::1", "lladdr": "aa:bb:cc:dd:ee:ff", "state": ["STALE"]}])
ok(presence.parse_neigh_json(neigh) == [{"ip": "192.168.1.20", "mac": "da:a1:19:00:00:01", "state": "REACHABLE"},
                                        {"ip": "192.168.1.21", "mac": "", "state": "FAILED"}], "ip -j neigh (bez IPv6)")
arp = ("IP address       HW type     Flags       HW address            Mask     Device\n"
       "192.168.1.20     0x1         0x2         da:a1:19:00:00:01     *        wlan0\n"
       "192.168.1.21     0x1         0x0         00:00:00:00:00:00     *        wlan0\n")
ok(presence.parse_proc_arp(arp) == [{"ip": "192.168.1.20", "mac": "da:a1:19:00:00:01", "state": "STALE"},
                                    {"ip": "192.168.1.21", "mac": "", "state": "FAILED"}], "/proc/net/arp")
hosts = presence.subnet_hosts("192.168.1.10")
ok(len(hosts) == 253 and "192.168.1.10" not in hosts and presence.subnet_hosts("8.8.8.8") == [], "podsiec /24 tylko prywatna")


# --- presence: ocena -----------------------------------------------------------------------------
class NB:
    def __init__(self):
        self.rows, self.poked = [], []

    async def table(self):
        return [dict(r) for r in self.rows]

    def poke(self, ips):
        self.poked += list(ips)
        return len(self.poked)


async def unit():
    cfg = dict(presence.PRESENCE_DEFAULTS)
    power = {"tuya:komp": 5.0}
    lights = []
    nb = NB()
    p = presence.Presence(cfg, local_ip=lambda: "192.168.1.10", neighbors=nb, power_of=power.get,
                          lights_on=lambda: lights, names=lambda u: "KOMPUTER")
    p.probe_wait = 0.01
    ok(p.evaluate() == dict(p.state) and p.state["configured"] is False and p.state["home"], "bez telefonu: wylaczone, zawsze 'jest'")
    cfg["phones"] = ["Pixel|da:a1:19:00:00:01"]
    t0 = time.time()
    st = p.evaluate(t0)
    ok(st["configured"] and st["home"] and "sprawdzam" in st["reasons"][0], ("po starcie zakladamy, ze telefon jest", st))
    st = p.evaluate(t0 + 16 * 60)
    ok(not st["home"] and st["away_reasons"] == ["telefon Pixel poza siecią"], ("15 min bez telefonu = nikogo", st))
    # telefon odpowiada na ARP
    await p.probe()
    ok(not nb.poked or len(nb.poked) == 253, "nieznany adres: przeszukanie podsieci")
    nb.rows = [{"ip": "192.168.1.20", "mac": "da:a1:19:00:00:01", "state": "STALE"}]
    nb.poked.clear()
    p.last_sweep = 0
    await p.probe()
    ok(nb.poked == ["192.168.1.20"], ("znany adres: tylko telefon", nb.poked[:3]))
    ok("da:a1:19:00:00:01" not in p.seen, "STALE to jeszcze nie odpowiedz")
    nb.rows[0]["state"] = "REACHABLE"
    await p.probe()
    ok(p.seen["da:a1:19:00:00:01"]["ip"] == "192.168.1.20", "REACHABLE = w sieci")
    st = p.evaluate()
    ok(st["home"] and st["reasons"][0].startswith("telefon Pixel w sieci"), st)
    later = time.time() + 20 * 60
    ok(not p.evaluate(later)["home"], "telefon zniknal 20 min")
    power["tuya:komp"] = 140.0
    cfg["devices"] = ["tuya:komp|30"]
    st = p.evaluate(later)
    ok(st["home"] and "KOMPUTER pobiera 140 W" in st["reasons"], ("wlaczony komputer = ktos jest", st))
    power["tuya:komp"] = 3.0
    cfg["lights"] = True
    lights.append("ROOM LED")
    ok(p.evaluate(later)["home"], "zapalone swiatlo = ktos jest")
    lights.clear()
    p.touch(later - 60)
    st = p.evaluate(later)
    ok(st["home"] and st["reasons"][0].startswith("dotyk"), "dotyk = ktos jest")
    ok(not p.evaluate(later + 31 * 60)["home"], "dotyk wygasa po 30 min")
    # sam harmonogram (bez telefonu)
    cfg["phones"] = []
    cfg["schedule"] = ["1-7 00:00-23:59"]
    p2 = presence.Presence(cfg, neighbors=NB())
    st = p2.evaluate()
    ok(st["configured"] and not st["home"] and st["away_reasons"][0].startswith("harmonogram"), st)
    p2.touch()
    ok(p2.evaluate()["home"], "dotyk w czasie harmonogramu = ktos jest")
    cfg["enabled"] = False
    ok(p2.evaluate()["configured"] is False and p2.evaluate()["home"], "wylaczone wykrywanie")


asyncio.run(unit())


async def stale_phone():
    """Prawdziwy przypadek 2026-12-22: telefon z wylaczonym Wi-Fi od kilku dni, a moc komputera skacze wokol progu."""
    cfg = dict(presence.PRESENCE_DEFAULTS, phones=["Pixel|da:a1:19:00:00:01"], devices=["tuya:komp|123"])
    power, f = {"tuya:komp": 140.0}, Path(tempfile.mkdtemp(prefix="domhub-pres-")) / "presence.json"
    p = presence.Presence(cfg, neighbors=NB(), power_of=power.get, names=lambda u: "KOMPUTER", state_file=f)
    t0, mac = p.boot, "da:a1:19:00:00:01"
    hour = 3600
    ok(p.evaluate(t0 + hour)["home"], "komputer dziala")
    power["tuya:komp"] = 110.0
    st = p.evaluate(t0 + hour + 60)
    ok(st["home"] and st["reasons"] == ["KOMPUTER — praca przed chwilą"], ("spadek ponizej progu na chwile = dalej ktos jest", st))
    ok(not p.evaluate(t0 + hour + 11 * 60)["home"], "po 10 min bez pracy komputera nikogo nie ma")
    ok(p.left_at == t0 + hour, ("nieobecnosc liczona od ostatniego znaku, nie od konca zapasu", p.left_at - t0))
    # dotyk po 5 h nie wystarczy (domownik bez telefonu), po ponad dobie to juz zly adres
    p.touch(t0 + 5 * hour)
    ok(not p.stale(mac) and not p.evaluate(t0 + 6 * hour)["home"], "5 h bez telefonu: telefon dalej jest dowodem")
    p.touch(t0 + 25 * hour)
    st = p.evaluate(t0 + 30 * hour)
    ok(p.stale(mac) and st["home"] and st["stale"] == ["Pixel"] and st["away_reasons"] == [], ("zly adres telefonu to nie dowod nieobecnosci", st))
    ok(p.phone_status()[0]["stale"] is True, "panel dostaje ostrzezenie przy telefonie")
    # drugi, dzialajacy telefon dalej decyduje
    cfg["phones"] = ["Pixel|" + mac, "Galaxy|a4:5e:60:12:34:56"]
    p.seen["a4:5e:60:12:34:56"] = {"ts": t0 + 26 * hour, "ip": "192.168.1.21"}
    st = p.evaluate(t0 + 30 * hour)
    ok(not st["home"] and st["away_reasons"] == ["telefon Galaxy poza siecią"], ("liczy sie tylko telefon z dobrym adresem", st))
    cfg["phones"] = ["Pixel|" + mac]
    # telefon wraca (ten sam adres): znowu dowod; ostatnie widzenie przezywa restart
    nb = NB()
    nb.rows = [{"ip": "192.168.1.20", "mac": mac, "state": "REACHABLE"}]
    p.nb, p.probe_wait, p.last_touch, p._stored = nb, 0.01, time.time(), 0.0       # zapis najwyzej raz na godzine
    await p.probe()
    ok(not p.stale(mac) and json.loads(f.read_text(encoding="utf-8"))["seen"].get(mac), "telefon widoczny: adres dobry i zapisany")
    d = json.loads(f.read_text(encoding="utf-8"))
    d["seen"][mac] = time.time() - 50 * hour
    f.write_text(json.dumps(d), encoding="utf-8")
    p2 = presence.Presence(cfg, neighbors=NB(), power_of=power.get, state_file=f)
    ok(not p2.stale(mac), "po restarcie bez dotyku: nic nie wiadomo")
    p2.touch()
    ok(p2.stale(mac), "po restarcie i dotyku: od razu wiadomo, ze adres jest zly (bez czekania kolejnej doby)")


asyncio.run(stale_phone())

# --- wiadomosci: domyslne, przeniesienie ustawien, przeplatanie, filtr --------------------------
d = news.merged_config(None)
ok(d["sources"] == news.DEFAULT_SOURCES and "_save" not in d and d["hide_sad"] is True, "domyslnie Poznan + technologie")
ok(all(t in news.CATALOG_IDS for t in news.DEFAULT_SOURCES), "domyslne sa w katalogu")
old = news.merged_config({"sources": ["epoznan", "tvn24"], "custom": ["Mój|https://moj.pl/rss"]})
ok(old["sources"] == ["epoznan", "tvn24"] + news.TECH_DEFAULT and old["_save"]["tech_added"] is True
   and old["_save"]["sources"] == old["sources"], ("zapisane zrodla: technologie dopisane raz", old))
again = news.merged_config({"sources": ["epoznan"], "tech_added": True})
ok(again["sources"] == ["epoznan"] and "_save" not in again, "po zapisie wybor Piotra zostaje (bez ponownego dopisywania)")
legacy = news.merged_config({"feeds": [{"name": "epoznan.pl", "url": "https://epoznan.pl/rss"},
                                       {"name": "Blog", "url": "https://blog.pl/rss"}]})
ok(legacy["sources"] == ["epoznan"] and legacy["custom"] == ["Blog|https://blog.pl/rss"] and legacy["_save"]["tech_added"], legacy)
feeds = news.resolve_feeds(d)
ok([f["group"] for f in feeds] == ["Poznań", "Poznań", "Technologie", "Technologie", "Technologie"], "grupy kanalow")
pat = news.sad_pattern()
for title, sad in (("Wypadek na Hetmańskiej", True), ("Policja zatrzymała złodzieja", True), ("Zginął rowerzysta", True),
                   ("Sąd uniewinnił kierowcę", True), ("Gwałtowne burze nad Poznaniem", False), ("Nowy zabieg w szpitalu", False),
                   ("Pobieranie aplikacji", False), ("Sądecki festiwal", False), ("Bombowy przepis na pierniki", False),
                   ("Nowy tramwaj na Naramowicach", False), ("Teleskop Webba pokazał galaktykę", False)):
    ok(news.is_sad({"title": title}, pat) is sad, (title, sad))
ok(news.is_sad({"title": "Remont mostu"}, news.sad_pattern(["remont"])), "wlasne slowa")
now = 1_700_000_000
items = ([{"title": f"Poznan {i}", "ts": now - i * 60, "source": "epoznan.pl", "group": "Poznań"} for i in range(6)] +
         [{"title": f"Tech {i}", "ts": now - 30 - i * 60, "source": "Spider's Web", "group": "Technologie"} for i in range(6)])
mix = news.interleave(items, 8, 10)
ok([x["group"] for x in mix] == ["Poznań", "Technologie"] * 4, ("na zmiane Poznan i technologie", [x["title"] for x in mix]))
ok(len(news.interleave(items, 20, 3)) == 6, "limit z jednego zrodla")


# --- usluga: ekran, obecnosc, API --------------------------------------------------------------------
async def main():
    h, runner, d = await panel_demo.start(18661, days=1)
    api = "http://127.0.0.1:18661"
    cfg_path = d / "config.toml"
    nb = h.presence.nb
    try:
        async with ClientSession() as s:
            async def get(path):
                async with s.get(api + path) as r:
                    return await r.json()

            async def send(path, body=None, method="post"):
                async with getattr(s, method)(api + path, json=body or {}) as r:
                    return r.status, await r.json()

            st = await get("/api/state")
            ok(st["screen"]["slides"]["saver_minutes"] == 10 and st["screen"]["away_off"] is True and st["screen"]["arrive"] == "saver",
               ("nowe ustawienia ekranu w stanie", st["screen"]))
            ok(st["presence"]["configured"] is False and st["presence"]["home"], "bez telefonu: wykrywanie wylaczone")
            # domyslnie tylko podswietlenie (DPMS na Yoga 11e nie wracal po dotyku, 2026-12-15)
            ok(st["screen"]["slides"].get("saver_minutes") == 10 and h.cfg["screen"]["off_method"] == "backlight", "domyslnie podswietlenie")
            h.xset_calls.clear()
            await send("/api/screen", {"action": "sleep"})
            await asyncio.sleep(0.05)
            ok(h.screen.backlight.mode == "off" and h.xset_calls == [], ("domyslnie bez xset", h.xset_calls))
            await send("/api/screen", {"action": "wake"})
            await asyncio.sleep(0.05)
            ok(h.screen.backlight.mode == "on" and h.xset_calls == [], "pobudka bez xset")
            # stara wartosc "dpms" (zapisana formularzem przed poprawka) = podswietlenie
            st_, res = await send("/api/settings", {"screen": {"off_method": "dpms", "saver_minutes": 5}}, "put")
            ok(res["screen"]["off_method"] == "backlight" and res["screen"]["saver_minutes"] == 5, res)
            # wylaczony wyswietlacz (opcja eksperymentalna) i powrot
            st_, res = await send("/api/settings", {"screen": {"off_method": "display_off"}}, "put")
            ok(res["screen"]["off_method"] == "display_off", res)
            await send("/api/screen", {"action": "sleep"})
            await asyncio.sleep(0.05)
            ok(h.screen.backlight.mode == "off" and h.xset_calls == ["dpms force off"], ("ekran wylaczony przez DPMS", h.xset_calls))
            await send("/api/screen", {"action": "sleep"})
            await asyncio.sleep(0.05)
            ok(h.xset_calls == ["dpms force off"], "drugi raz bez xset")
            h.screen.backlight.last_pct = 0
            await send("/api/screen", {"action": "wake"})
            await asyncio.sleep(1.2)
            ok(h.screen.backlight.mode == "on" and h.xset_calls[1:] == ["dpms force on", "-dpms"], ("dotyk: force on i znow -dpms", h.xset_calls))
            ok(h.screen.backlight.last_pct == h.cfg["screen"]["brightness_day"], ("jasnosc ponowiona po wlaczeniu", h.screen.backlight.last_pct))
            await send("/api/screen", {"action": "wake"})
            await asyncio.sleep(0.05)
            ok(len(h.xset_calls) == 3, "wlaczony ekran: bez xset")
            st_, res = await send("/api/settings", {"screen": {"off_method": "zly"}}, "put")
            ok(st_ == 400 or not res.get("ok", True), ("zla metoda odrzucona", st_, res))
            st_, res = await send("/api/settings", {"screen": {"arrive": "panel", "saver_minutes": 999}}, "put")
            ok(res["screen"]["arrive"] == "panel" and res["screen"]["saver_minutes"] == 240, ("arrive + limit minut", res.get("screen")))
            conf = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
            ok(conf["screen"]["arrive"] == "panel" and conf["screen"]["saver_minutes"] == 240, "zapis w config.toml")

            # obecnosc: telefon
            info = await get("/api/presence")
            ok(info["ok"] and info["phones"] == [] and len(info["devices"]) >= 6 and info["screen"]["away_off"] is True, info.keys())
            st_, bad = await send("/api/presence", {"phones": [{"name": "X", "mac": "zly"}]}, "put")
            ok(st_ == 400 and "MAC" in bad["error"], bad)
            st_, bad = await send("/api/presence", {"schedule": [{"days": [], "start": "07:00", "end": "08:00"}]}, "put")
            ok(st_ == 400, "harmonogram bez dni odrzucony")
            nb.rows = [{"ip": "192.168.1.20", "mac": "da:a1:19:00:00:01", "state": "REACHABLE"},
                       {"ip": "192.168.1.30", "mac": "a4:5e:60:00:00:09", "state": "STALE"}]
            st_, info = await send("/api/presence", {
                "enabled": True, "phones": [{"name": "Pixel \"Piotra\"|x", "mac": "DA-A1-19-00-00-01"}], "away_minutes": 10,
                "touch_minutes": 20, "lights": True,
                "devices": [{"id": "tuya:bf_test_komputer", "watts": 50}],
                "schedule": [{"days": [1, 2, 3, 4, 5], "start": "07:30", "end": "16:00"}],
                "screen": {"away_off": True, "arrive": "saver"}}, "put")
            conf = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
            ok(conf["presence"]["phones"] == ["Pixel  Piotra  x|da:a1:19:00:00:01"] and conf["presence"]["away_minutes"] == 10
               and conf["presence"]["devices"] == ["tuya:bf_test_komputer|50"] and conf["presence"]["schedule"] == ["1-5 07:30-16:00"]
               and conf["presence"]["lights"] is True and conf["screen"]["arrive"] == "saver", conf["presence"])
            ok(info["state"]["configured"] and info["devices"][0].get("name"), info["state"])
            info = (await send("/api/presence/check"))[1]
            ok(info["phones"][0]["here"] and info["phones"][0]["ip"] == "192.168.1.20" and info["phones"][0]["random"], info["phones"])
            ok(info["state"]["home"], "telefon w sieci = w domu")

            # wyjscie z domu: telefon znika, nic innego nie dziala -> ekran wylaczony
            h.cfg["presence"]["lights"] = False
            h.cfg["presence"]["devices"] = []
            h.presence.seen["da:a1:19:00:00:01"]["ts"] = time.time() - 11 * 60
            h.presence.last_touch = 0
            nb.rows[0]["state"] = "FAILED"
            h.screen.wake()
            h.xset_calls.clear()
            st2 = await h.occupancy.tick()
            await asyncio.sleep(0.05)
            ok(not st2["home"] and h.screen.backlight.mode == "off" and h.xset_calls == ["dpms force off"], ("wyjscie: ekran wylaczony", st2, h.xset_calls))
            st = await get("/api/state")
            ok(st["presence"]["home"] is False and st["screen"]["mode"] == "off", "panel dostaje stan 'nikogo'")
            r = (await send("/api/command", {"text": "czy ktoś jest w domu", "speak": False}))[1]["reply"]
            ok(r.startswith("Nikogo nie ma w domu od ") and r in h.dialog.llm_context(), ("Mochi i model wiedza, ze nikogo nie ma", r))
            ok(h.presence.state["home"] is False, "samo pytanie nie udaje obecnosci")
            on = {e["id"]: e["on"] for e in h.catalog.entities()}
            sw = next(e for e in h.catalog.entities() if e["kind"] == "switch" and e.get("online", True))
            r = (await send("/api/command", {"text": f"czy {sw['name']} jest {'wyłączony' if sw['on'] else 'włączony'}", "speak": False}))[1]["reply"]
            ok(r == f"{'Włączone' if sw['on'] else 'Wyłączone'}: {sw['name']}." and h.confirm.pending is None
               and on == {e["id"]: e["on"] for e in h.catalog.entities()}, ("pytanie o stan: odpowiedz bez przelaczania", r))
            # wygaszacz w czasie nieobecnosci nie zapala ekranu
            await send("/api/screen", {"action": "dim"})
            ok(h.screen.backlight.mode == "off", "wygaszacz przy nieobecnosci = ekran wylaczony")
            # krotkie wyjscie (przerwa przy telefonie 30 min): ekran czeka na dotyk
            seen, left = dict(h.presence.seen["da:a1:19:00:00:01"]), h.presence.left_at
            h.presence.left_at = time.time() - 12 * 60
            nb.rows[0]["state"] = "REACHABLE"
            st3 = await h.occupancy.tick()
            ok(st3["home"] and st3.get("quiet") and h.screen.backlight.mode == "off", ("krotkie wyjscie: ciemno", st3, h.screen.backlight.mode))
            nb.rows[0]["state"] = "FAILED"
            h.presence.seen["da:a1:19:00:00:01"] = seen
            st3 = await h.occupancy.tick()
            ok(not st3["home"], st3)
            st_, res = await send("/api/presence", {"phones": [{"name": "Telefon", "mac": "da:a1:19:00:00:01", "gap": 0}]}, "put")
            ok(h.cfg["presence"]["greet_gap"] == ["da:a1:19:00:00:01|0"] and res["phones"][0]["gap"] == 0, h.cfg["presence"]["greet_gap"])
            # powrot: telefon znowu odpowiada -> wygaszacz (arrive = saver)
            nb.rows[0]["state"] = "REACHABLE"
            st3 = await h.occupancy.tick()
            await asyncio.sleep(0.05)
            ok(st3["home"] and h.screen.backlight.mode == "dim" and h.xset_calls[-2:] == ["dpms force on", "-dpms"], ("powrot: wygaszacz", h.screen.backlight.mode, h.xset_calls))
            # powrot z arrive = dark: zostaje ciemno
            h.cfg["screen"]["arrive"] = "dark"
            h.presence.seen["da:a1:19:00:00:01"]["ts"] = time.time() - 11 * 60
            nb.rows[0]["state"] = "FAILED"
            await h.occupancy.tick()
            nb.rows[0]["state"] = "REACHABLE"
            await h.occupancy.tick()
            ok(h.screen.backlight.mode == "off", "arrive=dark: ekran czeka na dotyk")
            # dotyk w czasie nieobecnosci = ktos jest (np. telefon zostal w pracy)
            h.presence.seen["da:a1:19:00:00:01"]["ts"] = time.time() - 11 * 60
            nb.rows[0]["state"] = "FAILED"
            await h.occupancy.tick()
            ok(not h.presence.state["home"], "znow nikogo")
            await send("/api/screen", {"action": "wake"})
            ok(h.presence.state["home"] and h.screen.backlight.mode == "on", "dotyk ekranu = ktos jest")
            await send("/api/presence/touch")
            ok(time.time() - h.presence.last_touch < 5, "panel zglasza dotyk")
            # lista urzadzen w sieci i "to jest moj telefon"
            nb.rows[0]["state"] = "REACHABLE"
            nb.rows.append({"ip": "192.168.1.77", "mac": "aa:bb:cc:dd:ee:01", "state": "REACHABLE"})
            h.devices.devices["bf_test_lodowka"].ip = "192.168.1.77"
            net = await get("/api/presence/network")
            ok(net["ok"] and [x["ip"] for x in net["devices"]][:2] == ["192.168.1.20", "192.168.1.30"]
               and net["devices"][-1]["tuya"] and len(net["devices"]) == 3, ("siec: telefon na gorze, gniazdka Tuya na dole", net))
            who = await get("/api/presence/whoami")
            ok(who["ok"] is False and "DomHuba" in who["error"], "z ekranu kiosku nie ma 'tego telefonu'")
            # wylaczenie wykrywania
            await send("/api/presence", {"enabled": False}, "put")
            ok(h.presence.state["configured"] is False and h.presence.state["home"], "wykrywanie wylaczone")

            # wiadomosci w usludze: technologie domyslnie, przykre ukryte, grupy na zmiane
            await h.news.refresh()
            nw = await get("/api/news")
            titles = [x["title"] for x in nw["items"]]
            ok(any("procesor" in t for t in titles) and any("tramwaj" in t.lower() for t in titles), ("Poznan i technologie", titles))
            ok(not any(t.startswith("Wypadek") for t in titles) and nw["hidden"] >= 3, ("przykre ukryte", nw["hidden"]))
            groups = [x.get("group") for x in nw["items"][:4]]
            ok(len(set(groups)) == 2, ("grupy na zmiane", groups))
    finally:
        await runner.cleanup()


asyncio.run(main())
print(f"TEST OBECNOSCI I EKRANU OK: {N} sprawdzen")
