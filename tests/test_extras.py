"""Dodatki: koszty w zl z arkusza (CostService.refresh na atrapie arkusza), zrodla wiadomosci (katalog, wlasne RSS,
zapis w config.toml), pogoda godzinowa / slonce / powietrze, ustawienia zegara i Mochi na wygaszaczu."""
import asyncio, json, sys, time
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "app"))
import panel_demo  # noqa: E402
from domhub.energy.costs import CostService  # noqa: E402
from domhub.info.weather import _hm, aqi_label, hours_from  # noqa: E402
from domhub.info import news  # noqa: E402
import tomllib  # noqa: E402
from aiohttp import ClientSession, web  # noqa: E402

N = 0


def ok(cond, msg):
    global N
    if not cond:
        raise AssertionError(msg)
    N += 1


# --- pogoda: pomocnicze -------------------------------------------------------------------------
ok(_hm("2026-12-13T07:52") == "07:52" and _hm(None) == "", "godzina z ISO")
ok(aqi_label(15) == ("bardzo dobre", "#2fd16b") and aqi_label(55)[0] == "umiarkowane" and aqi_label(140)[0] == "skrajnie złe", "AQI")
hourly = {"time": [f"2026-12-13T{h:02d}:00" for h in range(24)], "temperature_2m": [h / 2 for h in range(24)],
          "precipitation_probability": [h for h in range(24)], "weather_code": [0] * 24, "is_day": [1 if 8 <= h < 16 else 0 for h in range(24)]}
hs = hours_from(hourly, "2026-12-13T14:45", 6)
ok([x["h"] for x in hs] == ["14", "15", "16", "17", "18", "19"] and hs[0]["temp"] == 7 and hs[0]["icon"] == "☀️" and hs[2]["icon"] == "🌙",
   ("prognoza od biezacej godziny, w nocy ksiezyc", hs))
ok(hours_from({}, None) == [] and len(hours_from(hourly, "2026-12-13T23:10")) == 1, "brzegi prognozy")

# --- wiadomosci: katalog i wlasne kanaly ----------------------------------------------------------
ok(len(news.CATALOG) >= 12 and len({c["id"] for c in news.CATALOG}) == len(news.CATALOG), "katalog bez dubli")
ok(all(c["url"].startswith(("http://", "https://")) for c in news.CATALOG), "adresy kanalow")
legacy = {"feeds": [{"name": "epoznan.pl", "url": "https://epoznan.pl/rss"}]}
ok(news.resolve_feeds(legacy) == legacy["feeds"], "stary config: dotychczasowe kanaly bez zmian")
ok([f["name"] for f in news.resolve_feeds({"sources": ["tvn24", "nie-ma"], "custom": ["Blog|https://blog.pl/rss", "bez-adresu"]})]
   == ["TVN24 – najnowsze", "Blog"], "wybor z katalogu + wlasny")
ok(news.parse_custom(["https://x.pl/feed"])[0] == {"name": "x.pl", "url": "https://x.pl/feed"}, "wlasny bez nazwy")


async def dev_poll(h, dev):
    async with h.devices.locks[dev.id]:
        await h.devices._run(dev.poll)
    h.devices.check_back(dev)


async def main():
    h, runner, d = await panel_demo.start(18652, days=1)
    api = "http://127.0.0.1:18652"
    cfg_path = d / "config.toml"

    # --- koszty: Hub pyta arkusz (akcja "koszt") o dzis, miesiac, poprzedni miesiac ---------------
    calls = []

    async def fake_cost(frm, to, uids):
        calls.append((frm, to))
        span = (to - frm) / 86400
        return {"ok": True, "kwh": round(span * 3, 3), "zl": round(span * 3.6, 2), "bez_stawki": 2 if span > 20 else 0,
                "urzadzenia": {"tuya:a": {"nazwa": "Lodówka", "kwh": span, "zl": span * 1.2},
                               "tuya:b": {"nazwa": "Komputer", "kwh": span * 2, "zl": span * 2.4}}}
    h.energy.sheet["configured"] = True
    h.energy.sheet_cost = fake_cost
    real = CostService.refresh.__get__(h.costs)
    c = await real()
    now = datetime.now().astimezone()
    ok(c["ok"] and len(calls) == 3 and c["today"]["zl"] >= 0 and c["month"]["zl"] >= c["today"]["zl"], c)
    ok(c["devices"][0]["name"] == "Komputer" and c["devices"][0]["zl"] > c["devices"][1]["zl"], "najdrozsze pierwsze")
    ok(c["prev"]["no_rate"] == 2 and c["no_rate"] >= 0, "godziny bez stawki zgloszone")
    if now.day >= 3:
        ok(c["forecast"] and c["forecast"] >= c["month"]["zl"], ("prognoza na miesiac", c["forecast"], c["month"]))
    async with ClientSession() as s:
        async with s.get(api + "/api/state") as r:
            st = await r.json()
        ok(st["costs"]["ok"] and st["costs"]["today"] == c["today"], "koszty w stanie panelu")

        async def broken(frm, to, uids):
            return {"ok": False, "error": "zly klucz"}
        h.energy.sheet_cost = broken
        c2 = await real()
        ok(not c2["ok"] and c2["error"] == "zly klucz" and c2["month"] == c["month"], "blad arkusza: zostaja ostatnie kwoty")
        h.energy.sheet["configured"] = False
        ok((await real())["set"] is False, "bez arkusza: czytelny komunikat")
        h.costs.refresh = real
        async with s.post(api + "/api/costs/refresh", json={}) as r:
            ok((await r.json())["set"] is False, "odswiezenie z panelu")

        # --- zrodla wiadomosci przez API ---------------------------------------------------------
        async with s.get(api + "/api/news/sources") as r:
            src = await r.json()
        on = [x["id"] for x in src["catalog"] if x["on"]]
        ok(set(on) == set(news.DEFAULT_SOURCES) and len(src["catalog"]) == len(news.CATALOG), ("domyslnie Poznan + technologie", on))
        ok(src["hide_sad"] is True and src["sad_words"] == [], "domyslnie bez przykrych wiadomosci")
        async with s.put(api + "/api/news/sources", json={"sources": [], "custom": []}) as r:
            ok(r.status == 400, "co najmniej jedno zrodlo")
        async with s.put(api + "/api/news/sources", json={"sources": ["epoznan", "tvn24", "falszywe"],
                                                          "custom": [{"name": "Mój", "url": "https://moj.pl/rss"},
                                                                     {"name": "zly", "url": "ftp://x"}]}) as r:
            res = await r.json()
        ok(res["ok"] and [x["id"] for x in res["catalog"] if x["on"]] == ["epoznan", "tvn24"] and res["custom"] == [{"name": "Mój", "url": "https://moj.pl/rss"}], res)
        conf = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
        ok(conf["news"]["sources"] == ["epoznan", "tvn24"] and conf["news"]["custom"] == ["Mój|https://moj.pl/rss"], conf.get("news"))
        ok([f["url"] for f in news.resolve_feeds(h.cfg["news"])] == ["https://epoznan.pl/rss", "https://tvn24.pl/najnowsze.xml", "https://moj.pl/rss"],
           "usluga bierze nowe zrodla od razu")
        ok(conf["news"]["tech_added"] is True, "zapis z panelu = swiadomy wybor (bez ponownego dopisywania technologii)")
        async with s.put(api + "/api/news/sources", json={"sources": ["epoznan"], "custom": [], "hide_sad": False,
                                                          "sad_words": ["remont", ' zly"cudzyslow ', ""]}) as r:
            res = await r.json()
        conf = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
        ok(res["hide_sad"] is False and conf["news"]["hide_sad"] is False and conf["news"]["sad_words"] == ["remont", "zlycudzyslow"],
           ("filtr przykrych: zapis", conf["news"]))

        async def fake_get(url, limit=3_000_000):
            if "dobry" in url:
                return ('<rss><channel><item><title>Pierwsza</title><link>https://a/1</link><pubDate>Sun, 13 Dec 2026 10:00:00 +0100</pubDate></item>'
                        '<item><title>Druga</title><link>https://a/2</link></item></channel></rss>')
            if "html" in url:
                return "<html><body>to nie RSS</body></html>"
            raise RuntimeError("HTTP 404")
        h.news._get = fake_get
        for url, good in (("https://dobry.pl/rss", True), ("https://html.pl/", False), ("https://nie-ma.pl/rss", False), ("plik.xml", False)):
            async with s.post(api + "/api/news/test", json={"url": url}) as r:
                t = await r.json()
            ok(t["ok"] is good and (not good or (t["count"] == 2 and t["first"] == "Pierwsza")), (url, t))

        # --- kanal przychodzi z sieci w kawalkach: pobrany w calosci, a nie tylko pierwszy kawalek ---------
        async def chunked(request):
            resp = web.StreamResponse(headers={"Content-Type": "application/rss+xml; charset=utf-8"})
            await resp.prepare(request)
            await resp.write("<rss><channel>".encode())
            for i in range(5):
                await asyncio.sleep(0.05)
                await resp.write(f"<item><title>Część {i}</title><link>https://k/{i}</link></item>".encode())
            await resp.write("</channel></rss>".encode())
            return resp
        rss_app = web.Application()
        rss_app.router.add_get("/rss", chunked)
        srv = web.AppRunner(rss_app)
        await srv.setup()
        site = web.TCPSite(srv, "127.0.0.1", 0)
        await site.start()
        rss_url = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}/rss"
        try:
            n = news.News({})
            n.session = s
            got = news.parse_feed(await n._get(rss_url), "kawalki")
            ok([i["title"] for i in got] == [f"Część {i}" for i in range(5)], ("kanal w kawalkach pobrany w calosci", got))
            ok(await n._get(rss_url, limit=20) == "<rss><channel><item>", "limit rozmiaru (w bajtach) dalej dziala")
        finally:
            await srv.cleanup()

        # --- jeden czesto piszacy kanal nie zagluszy innych ---------------------------------------
        many = "".join(f"<item><title>Duzo {i}</title><link>https://d/{i}</link><pubDate>Sun, 13 Dec 2026 {10 + i // 60:02d}:{i % 60:02d}:00 +0100</pubDate></item>" for i in range(40))
        few = "<item><title>Rzadko</title><link>https://r/1</link><pubDate>Sun, 13 Dec 2026 08:00:00 +0100</pubDate></item>"

        async def two(url, limit=3_000_000):
            return "<rss><channel>" + (many if "duzo" in url else few) + "</channel></rss>"
        h.news._get = two
        h.news.cfg = {"sources": [], "custom": ["Duzo|https://duzo.pl/rss", "Rzadko|https://rzadko.pl/rss"], "max_items": 30}
        items = await h.news.refresh()
        ok(any(i["source"] == "Rzadko" for i in items) and sum(i["source"] == "Duzo" for i in items) <= 17, "zrodla sie mieszaja")

        # --- ustawienia wygaszacza: zegar i Mochi ------------------------------------------------
        body = {"screen": {"saver_clock_style": "analog", "saver_clock_size": 999, "saver_clock_color": "#FFB547",
                           "saver_clock_seconds": True, "saver_date": False, "saver_weather": False, "saver_mochi_every": 3,
                           "saver_mochi_topics": ["pogoda", "ciekawostka", "zle"]}}
        async with s.put(api + "/api/settings", json=body) as r:
            ok((await r.json())["ok"], "zapis ustawien wygaszacza")
        sc = h.cfg["screen"]
        ok(sc["saver_clock_style"] == "analog" and sc["saver_clock_size"] == 320 and sc["saver_clock_color"] == "#ffb547"
           and sc["saver_mochi_every"] == 3 and sc["saver_mochi_topics"] == ["pogoda", "ciekawostka"] and sc["saver_date"] is False, sc)
        conf = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
        ok(conf["screen"]["saver_mochi_topics"] == ["pogoda", "ciekawostka"] and conf["screen"]["saver_clock_style"] == "analog", "w config.toml")
        for bad in ({"saver_clock_style": "komiks"}, {"saver_clock_color": "red"}):
            async with s.put(api + "/api/settings", json={"screen": bad}) as r:
                ok(r.status == 400, ("zla wartosc odrzucona", bad))
        async with s.get(api + "/api/state") as r:
            sl = (await r.json())["screen"]["slides"]
        ok(sl["saver_clock_style"] == "analog" and sl["saver_mochi_every"] == 3 and sl["saver_seconds"] == sc["saver_seconds"], "panel zna ustawienia")
        async with s.get(api + "/api/settings") as r:
            ok((await r.json())["screen"]["saver_clock_size"] == 320, "odczyt ustawien")
        # --- ustawienie domyslne zarowki: jasnosc 100%, najcieplejsza barwa przy kazdym zapaleniu ----------
        bulb = next(e for e in h.devices.entities() if e["kind"] == "bulb")
        eid, did = bulb["id"], bulb["device"]
        dps = panel_demo.STATE[did]

        def ent():
            return next(e for e in h.catalog.entities() if e["id"] == eid)
        async with s.put(api + "/api/devices/prefs", json={eid: {"default": {"brightness": "100", "temp": 0, "name": "Pełne ciepłe"},
                                                               "default_power": True}}) as r:
            ok((await r.json())["ok"], "zapis ustawienia domyslnego")
        ok(h.prefs.data[eid]["default"] == {"brightness": 100, "temp": 0, "name": "Pełne ciepłe"} and ent()["default_power"] is True, h.prefs.data[eid])
        async with s.post(api + f"/api/device/{eid}", json={"on": False}) as r:
            await r.json()
        dps["22"], dps["23"] = 300, 800
        await h.devices.poll_all()
        async with s.post(api + f"/api/device/{eid}", json={"on": True}) as r:
            await r.json()
        await h.devices.poll_all()
        ok(dps["20"] is True and dps["22"] == 1000 and dps["23"] == 0 and dps["21"] == "white", ("zapalenie = 100%, najcieplejsza", dps))
        dps["22"] = 400
        await h.devices.poll_all()
        async with s.post(api + f"/api/device/{eid}", json={"on": True}) as r:
            await r.json()
        await h.devices.poll_all()
        ok(dps["22"] == 400, "juz swiecaca: bez zmian")
        async with s.post(api + f"/api/device/{eid}", json={"on": False}) as r:
            await r.json()
        async with s.post(api + f"/api/device/{eid}", json={"on": True, "brightness": 30}) as r:
            await r.json()
        await h.devices.poll_all()
        ok(280 <= dps["22"] <= 320, ("tryb z wlasna jasnoscia ma pierwszenstwo", dps["22"]))
        async with s.post(api + "/api/all", json={"on": False}) as r:
            await r.json()
        dps["23"] = 900
        await h.devices.poll_all()
        async with s.post(api + "/api/all", json={"on": True}) as r:
            await r.json()
        await h.devices.poll_all()
        ok(dps["22"] == 1000 and dps["23"] == 0, "Zapal wszystkie tez z ustawieniem domyslnym")
        # powrot pradu (przelacznik scienny): zarowka sama swieci jak ostatnio -> DomHub ustawia domyslne
        dev = h.devices.devices[did]
        dps["22"], dps["23"] = 250, 700
        dev.online = False
        h.devices.check_back(dev)
        await dev_poll(h, dev)
        await asyncio.sleep(0.3)
        await h.devices.poll_all()
        ok(dps["22"] == 1000 and dps["23"] == 0, ("po wlaczeniu pradu: domyslne", dps))
        h.devices.devices[did]._was_online = None          # start uslugi: nie przestawiaj swiatel
        dps["22"] = 250
        await h.devices.poll_all()
        await asyncio.sleep(0.2)
        ok(dps["22"] == 250, "restart uslugi nie zmienia swiatla")
        async with s.put(api + "/api/devices/prefs", json={eid: {"default_power": False}}) as r:
            await r.json()
        dev.online = False
        h.devices.check_back(dev)
        await dev_poll(h, dev)
        await asyncio.sleep(0.2)
        ok(dps["22"] == 250, "bez opcji 'po wlaczeniu pradu' zostaje jak bylo")
        for bad in ({"brightness": "x"}, {}, {"temp": None}):
            async with s.put(api + "/api/devices/prefs", json={eid: {"default": bad}}) as r:
                await r.json()
            ok("default" not in h.prefs.data.get(eid, {}), ("zle albo puste = bez ustawienia domyslnego", bad))
        async with s.put(api + "/api/devices/prefs", json={eid: {"default": {"brightness": 60, "color": "#FF0000"}}}) as r:
            await r.json()
        ok(h.prefs.data[eid]["default"] == {"brightness": 60, "color": "#ff0000"}, "domyslny kolor")

        # --- wlasne tryby w ukladzie panelu ---------------------------------------------------------
        pnl = h.panel.load()
        pnl["presets"] = [{"id": "u_1", "n": "Pełne ciepłe", "e": "⭐", "v": {"on": True, "brightness": 140, "temp": -5}},
                          {"id": "zly", "n": "x", "v": {"brightness": 50}}, {"id": "u_2", "n": "Pusty", "v": {}},
                          {"id": "u_3", "n": "Czerwony", "e": "❤️", "v": {"brightness": 40, "color": "#FF2D2D"}}] + \
                         [{"id": f"u_x{i}", "n": f"T{i}", "v": {"brightness": 50, "temp": 50}} for i in range(40)]
        async with s.put(api + "/api/panel", json=pnl) as r:
            saved = (await r.json())["panel"]["presets"]
        ok(saved[0] == {"id": "u_1", "n": "Pełne ciepłe", "e": "⭐", "c": "#ffb547", "v": {"brightness": 100, "temp": 0, "on": True}}
           and saved[1]["id"] == "u_3" and saved[1]["v"]["color"] == "#ff2d2d" and len(saved) == 32, (len(saved), saved[:2]))
    await runner.cleanup()
    print(f"TEST DODATKOW OK: {N} sprawdzen")


asyncio.run(main())
