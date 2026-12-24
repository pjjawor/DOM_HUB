"""Asystent: polecenia po polsku, odpowiedzi o pradzie i kosztach, "chwileczke", Claude z narzedziami
(atrapa API), wiadomosci RSS i czytnik, rozpoznawanie klawiatury/touchpada."""
import asyncio, json, sys, time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import panel_demo  # noqa: E402  (atrapy tinytuya i mowy)
from domhub.assistant import llm as assistant  # noqa: E402
from domhub.screen import inputs  # noqa: E402
from domhub.assistant import intents  # noqa: E402
from domhub.info import news  # noqa: E402
from domhub.system import sheet_setup  # noqa: E402

N = 0


def ok(cond, msg):
    global N
    if not cond:
        raise AssertionError(msg)
    N += 1


# --- liczby po polsku na glos -------------------------------------------------------------
ok(assistant.say_kwh(1) == "1 kilowatogodzina", assistant.say_kwh(1))
ok(assistant.say_kwh(3) == "3 kilowatogodziny" and assistant.say_kwh(12) == "12 kilowatogodzin", assistant.say_kwh(12))
ok(assistant.say_kwh(3.24) == "3,2 kilowatogodziny" and assistant.say_kwh(0.456) == "0,46 kilowatogodziny", assistant.say_kwh(0.456))
ok(assistant.say_money(12.4) == "12 złotych i 40 groszy", assistant.say_money(12.4))
ok(assistant.say_money(1.01) == "1 złoty i 1 grosz" and assistant.say_money(0.5) == "50 groszy", assistant.say_money(1.01))
ok(assistant.say_money(22) == "22 złote" and assistant.say_money(0) == "0 złotych", assistant.say_money(22))
ok(assistant.say_watts(163.6) == "164 waty" and assistant.say_watts(2.1) == "2,1 wata" and assistant.say_watts(5) == "5 watów",
   assistant.say_watts(163.6))

tz = ZoneInfo("Europe/Warsaw")
now = datetime(2026, 12, 11, 14, 30, tzinfo=tz)              # piatek
a, b = assistant.period_range("week", now)
ok(datetime.fromtimestamp(a, tz) == datetime(2026, 12, 7, tzinfo=tz) and b == int(now.timestamp()), "tydzien od poniedzialku")
a, b = assistant.period_range("last_month", now)
ok(datetime.fromtimestamp(a, tz) == datetime(2026, 11, 1, tzinfo=tz) and datetime.fromtimestamp(b, tz) == datetime(2026, 12, 1, tzinfo=tz),
   "zeszly miesiac")
a, b = assistant.period_range("last_week", datetime(2026, 10, 27, 9, tzinfo=tz))
ok(b - a == 7 * 86400 + 3600, "zeszly tydzien przez zmiane czasu ma 169 h")

# --- polecenia -------------------------------------------------------------------------------
E = [{"id": "led", "name": "ROOM LED", "kind": "bulb", "room": "Pokój"},
     {"id": "lod", "name": "LODÓWKA", "kind": "switch", "room": "Kuchnia"},
     {"id": "pie", "name": "PIEKARNIK", "kind": "switch", "room": "Kuchnia"},
     {"id": "kom", "name": "KOMPUTER", "kind": "switch", "room": "Pokój"}]
P = lambda t: intents.parse(t, E)  # noqa: E731
ok(P("zgaś światło w pokoju") == {"kind": "lights", "targets": ["led"], "on": False}, "swiatlo w pokoju bez komputera")
ok(P("ile w tym miesiącu kosztowała mnie lodówka") == {"kind": "energy", "metric": "cost", "period": "month", "targets": ["lod"]}, "koszt lodowki")
ok(P("ile pieniędzy zabrał mi piekarnik w tym tygodniu")["period"] == "week", "piekarnik w tygodniu")
ok(P("ile prądu zużyłem dzisiaj") == {"kind": "energy", "metric": "kwh", "period": "today", "targets": []}, "kwh dzis")
ok(P("ile teraz pobiera komputer")["metric"] == "power", "moc teraz")
# pytania i opowiadanie o stanie to nie polecenia (2026-12-22: "czy komputer jest wylaczony" wylaczalo komputer)
for t, tg in [("czy komputer jest wyłączony", ["kom"]), ("czy lodówka jest włączona", ["lod"]), ("czy światło jest zapalone", ["led"]),
              ("czy wyłączyłem piekarnik", ["pie"]), ("czy zgasiłam światło", ["led"])]:
    ok(P(t) == {"kind": "state", "targets": tg}, ("pytanie o stan nic nie przelacza", t, P(t)))
for t in ("zapomniałem wyłączyć piekarnik", "komputer jest włączony", "wyłączyłem już piekarnik", "kto wyłączył lodówkę", "jak włączyć piekarnik",
          "czy mam wyłączyć lodówkę", "czy warto wyłączać lodówkę na noc", "przypomnij mi żeby wyłączyć piekarnik", "czy telewizor jest włączony"):
    ok(P(t)["kind"] == "unknown", ("to nie jest polecenie", t, P(t)))
ok(P("co jest wyłączone") == {"kind": "status", "on": False} and P("czy wszystko jest wyłączone")["kind"] == P("co jest włączone")["kind"] == "status", "stan calego domu")
for t, on in [("czy możesz wyłączyć komputer", False), ("wyłącz komputer", False), ("czy mogłabyś włączyć komputer", True), ("za 10 minut wyłącz komputer", False)]:
    ok(P(t)["kind"] == "lights" and P(t)["targets"] == ["kom"] and P(t)["on"] is on, ("polecenie dziala dalej", t, P(t)))
for t in ("czy ktoś jest w domu", "czy jestem w domu", "od kiedy nikogo nie ma", "czy dom jest pusty", "kiedy ktoś był ostatnio w domu"):
    ok(P(t) == {"kind": "presence"}, ("pytanie o obecnosc", t, P(t)))
ok(P("czy w domu jest ciepło")["kind"] == "unknown" and P("jestem w domu")["kind"] == "unknown", "to nie sa pytania o obecnosc")
ok(P("ile zapłacę za prąd w zeszłym miesiącu")["period"] == "last_month", "zeszly miesiac")
ok(P("włącz tryb film")["color"] == "#3a4dff" and P("ustaw ciepłe światło na 40 procent")["brightness"] == 40, "tryby i barwa")
ok(P("ustaw minutnik na 10 minut") == {"kind": "timer", "seconds": 600} and P("minutnik pół godziny")["seconds"] == 1800, "minutnik")
ok(P("co jest włączone") == {"kind": "status"} and P("wyłącz lodówkę")["targets"] == ["lod"], "status, gniazdko z nazwy")
ok(P("zgaś wszystko")["targets"] == ["led"], "wszystko = tylko swiatla")

# --- klawiatura i touchpad -----------------------------------------------------------------
XL = """⎡ Virtual core pointer                    \tid=2\t[master pointer  (3)]
⎜   ↳ Virtual core XTEST pointer              \tid=4\t[slave  pointer  (2)]
⎜   ↳ Atmel maXTouch Touchscreen              \tid=9\t[slave  pointer  (2)]
⎜   ↳ Cypress APA Trackpad (cyapa)            \tid=10\t[slave  pointer  (2)]
⎜   ↳ Logitech USB Mouse                      \tid=14\t[slave  pointer  (2)]
⎣ Virtual core keyboard                   \tid=3\t[master keyboard (2)]
    ↳ Virtual core XTEST keyboard             \tid=5\t[slave  keyboard (3)]
    ↳ Power Button                            \tid=6\t[slave  keyboard (3)]
    ↳ Video Bus                               \tid=7\t[slave  keyboard (3)]
    ↳ Atmel maXTouch Touchscreen              \tid=11\t[slave  keyboard (3)]
    ↳ AT Translated Set 2 keyboard            \tid=12\t[slave  keyboard (3)]"""
devs = {d["name"]: d for d in inputs.parse_xinput(XL)}
ok(set(devs) == {"Atmel maXTouch Touchscreen", "Cypress APA Trackpad (cyapa)", "Logitech USB Mouse", "AT Translated Set 2 keyboard"}, devs)
ok(devs["Atmel maXTouch Touchscreen"]["type"] == "touchscreen" and devs["Atmel maXTouch Touchscreen"]["ids"] == [9, 11], "ekran: oba id")
ok(devs["Cypress APA Trackpad (cyapa)"]["type"] == "touchpad" and devs["AT Translated Set 2 keyboard"]["type"] == "keyboard", "touchpad, klawiatura")
ic = inputs.InputControl({"mode": "auto", "disabled": ["Logitech USB Mouse"]})
ic.tablet = True
ok(ic.wanted_off(list(devs.values())) == {"Cypress APA Trackpad (cyapa)", "AT Translated Set 2 keyboard"}, "auto: tablet wylacza klawiature i touchpad")
ic.cfg["mode"] = "manual"
ok(ic.wanted_off(list(devs.values())) == {"Logitech USB Mouse"}, "manual: lista z ustawien")
# wylaczone urzadzenia xinput pokazuje jako "floating slave" - musza zostac na liscie, inaczej nie da sie ich wlaczyc
XL_OFF = XL.replace("    ↳ AT Translated Set 2 keyboard            \tid=12\t[slave  keyboard (3)]",
                    "∼ AT Translated Set 2 keyboard            \tid=12\t[floating slave]")
XL_OFF = XL_OFF.replace("⎜   ↳ Cypress APA Trackpad (cyapa)            \tid=10\t[slave  pointer  (2)]\n", "") + \
    "\n∼ Cypress APA Trackpad (cyapa)            \tid=10\t[floating slave]\n∼ Logitech USB Mouse 2 \tid=15\t[floating slave]"
off = {d["name"]: d for d in inputs.parse_xinput(XL_OFF, {"Logitech USB Mouse 2": "mouse"})}
ok(off["AT Translated Set 2 keyboard"]["type"] == "keyboard" and off["AT Translated Set 2 keyboard"]["ids"] == [12]
   and off["Cypress APA Trackpad (cyapa)"]["type"] == "touchpad" and off["Logitech USB Mouse 2"]["type"] == "mouse",
   ("wylaczone zostaja na liscie", off))


async def _inputs_reenable():
    ic2 = inputs.InputControl({"mode": "manual", "disabled": []})
    ran = []

    async def fake_run(*args):
        ran.append(args)
        if args[0] == "list":
            return 0, XL_OFF
        if args[0] == "list-props":
            return 0, "Device Enabled (152):\t" + ("0" if args[1] in ("10", "12", "15") else "1")
        return 0, ""
    ic2._run = fake_run
    await ic2.apply()
    return ran
import tempfile  # noqa: E402
kenv = Path(tempfile.mkdtemp()) / "kiosk.env"
kenv.write_text("ROTATE=normal\nDISABLE_KEYBOARD=1\nURL=x\n")
ick = inputs.InputControl({"mode": "manual", "disabled": [], "kiosk_env": str(kenv)})
ick.devices = list(devs.values())
ok(ick.wanted_off(ick.devices) == {"AT Translated Set 2 keyboard"} and ick.status()["disabled"] == ["AT Translated Set 2 keyboard"],
   "hubctl keyboard off = to samo ustawienie co w panelu (panel nie wlacza jej z powrotem)")
ok(ick.clear_kiosk_keyboard() and "DISABLE_KEYBOARD=0" in kenv.read_text() and "ROTATE=normal" in kenv.read_text()
   and ick.wanted_off(ick.devices) == set(), "wlaczenie w panelu kasuje DISABLE_KEYBOARD=1")
ok(not ick.clear_kiosk_keyboard() and inputs.InputControl({"kiosk_env": "/nie/ma"}).kiosk_keyboard_off() is False, "brak pliku = nic")
ran = asyncio.run(_inputs_reenable())
ok({("enable", "12"), ("enable", "10"), ("enable", "15")} <= set(ran), ("wylaczone z listy daje sie wlaczyc", ran))
t = sheet_setup.set_value("[input]\nmode = \"manual\"\ndisabled = []  # lista\n", "input", "disabled", ["A b", "C\"d"])
import tomllib  # noqa: E402
ok(tomllib.loads(t)["input"]["disabled"] == ["A b", 'C"d'] and "# lista" in t, t)

# --- wiadomosci -------------------------------------------------------------------------------
from email.utils import format_datetime  # noqa: E402
from datetime import timezone, timedelta  # noqa: E402
rss = panel_demo.RSS.format(**{f"d{i}": format_datetime(datetime.now(timezone.utc) - timedelta(hours=i)) for i in range(1, 5)})
items = news.parse_feed(rss, "epoznan.pl")
ok(len(items) == 4 and items[0]["title"].startswith("Nowy tramwaj") and items[0]["image"].startswith("data:image")
   and items[2]["image"] == "" and items[0]["ts"] > items[1]["ts"], items[:1])
atom = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Atom &amp; test</title>
<link href="https://x.test/a"/><updated>2026-12-11T10:00:00Z</updated><summary>&lt;p&gt;Opis &lt;img src="https://x.test/i.jpg"&gt;&lt;/p&gt;</summary></entry></feed>"""
it = news.parse_feed(atom, "atom")[0]
ok(it["title"] == "Atom & test" and it["link"] == "https://x.test/a" and it["image"] == "https://x.test/i.jpg" and it["ts"] > 0, it)
ok(news.parse_feed("<zly", "x") == [], "zly XML nie wywraca")
art = news.extract_article(panel_demo.ARTICLE, "https://example.test/news-1")
texts = [b["v"] for b in art["blocks"]]
ok(art["title"] == "Nowy tramwaj na Naramowicach" and any("linii 10 i 12" in x for x in texts)
   and not any("stopka" in x or "Menu" in x for x in texts), art)


# --- usluga: odpowiedzi o pradzie, koszt z arkusza, "chwileczke", Claude z narzedziami ------------
async def main():
    from aiohttp import web
    h, runner, d = await panel_demo.start(18630, days=8)
    said = []

    async def say(text):
        said.append(text)
        await asyncio.sleep(0.05)
    h.sound.speaker.say = say
    names = {e["id"]: e["name"] for e in h.catalog.entities()}

    r = await h.dialog.handle_text("ile prądu zużyła lodówka wczoraj", speak=False)
    exp = await assistant.Energy(h.energy, h.energy.tz).kwh(["bf_test_lodowka"], "yesterday")
    ok("LODÓWKA wczoraj zużyła" in r and exp["kwh"] > 0.5 and assistant.say_kwh(exp["kwh"]) in r, r)
    r = await h.dialog.handle_text("ile prądu zużyłem dzisiaj", speak=False)
    ok(r.startswith("Dzisiaj zużycie wynosi") and "Najwięcej" in r, r)
    r = await h.dialog.handle_text("ile teraz pobiera komputer", speak=False)
    ok(r.startswith("KOMPUTER pobiera teraz") and "wat" in r, r)
    r = await h.dialog.handle_text("ile kosztowała lodówka w tym miesiącu", speak=False)
    ok("Nie mogę sprawdzić kosztu w arkuszu" in r and "kilowatogodzin" in r, r)

    # arkusz podlaczony (atrapa odpowiedzi Apps Script)
    asked = []

    async def post(payload):
        asked.append(payload)
        await asyncio.sleep(0.2)
        if payload.get("action") == "koszt":
            return {"ok": True, "kwh": 12.345, "zl": 12.1, "godzin": 240, "bez_stawki": 0}
        return {"ok": True, "batch": payload.get("batch"), "hour": len(payload.get("hour", [])), "min": len(payload.get("min", []))}
    h.energy._post = post
    h.energy.sheet["configured"] = True
    said.clear()
    r = await h.dialog.handle_text("ile pieniędzy zabrał mi piekarnik w tym tygodniu", speak=True)
    q = [p for p in asked if p.get("action") == "koszt"][-1]
    ok(q["ids"] == ["tuya:bf_test_piekarnik"] and q["to"] > q["from"], q)
    ok(r == "PIEKARNIK kosztował w tym tygodniu 12 złotych i 10 groszy, zużycie 12,3 kilowatogodziny.", r)
    ok(said[0] == "Chwileczkę, sprawdzam koszty w arkuszu." and said[-1] == r and len(said) == 2, said)

    # atrapa Claude API: najpierw narzedzie (koszt), potem odpowiedz tekstem
    calls = []

    async def claude(request):
        body = await request.json()
        calls.append({"key": request.headers.get("x-api-key"), "body": body})
        if len(calls) == 1:
            await asyncio.sleep(2.2)          # dluzej niz interim_seconds -> "Chwileczke, sprawdzam."
            return web.json_response({"stop_reason": "tool_use", "content": [
                {"type": "text", "text": "Sprawdzę."},
                {"type": "tool_use", "id": "t1", "name": "koszt_pradu", "input": {"okres": "month", "ids": ["bf_test_lodowka"]}}]})
        res = body["messages"][-1]["content"][0]
        data = json.loads(res["content"])
        return web.json_response({"stop_reason": "end_turn", "content": [
            {"type": "text", "text": f"Lodówka w tym miesiącu kosztowała {assistant.say_money(data['zl'])}."}]})
    app = web.Application()
    app.router.add_post("/v1/messages", claude)
    HANDLERS = {}

    async def gemini_proxy(request):
        return await HANDLERS["gemini"](request)
    app.router.add_post("/v1beta/models/{model}:generateContent", gemini_proxy)
    r2 = web.AppRunner(app)
    await r2.setup()
    await web.TCPSite(r2, "127.0.0.1", 18631).start()
    h.cfg["assistant"].update(provider="auto", claude_api_key="sk-ant-test", claude_url="http://127.0.0.1:18631/v1/messages")
    ok(h.llm.provider() == "claude", h.llm.provider())
    said.clear()
    t0 = time.time()
    r = await h.dialog.handle_text("czy w tym miesiącu lodówka była droższa niż zwykle", speak=True)
    ok(r == "Lodówka w tym miesiącu kosztowała 12 złotych i 10 groszy.", r)
    ok(said[0] == "Chwileczkę, sprawdzam." and said[-1] == r and len(said) == 2, f"jedno 'chwileczke' mimo wolnego narzedzia: {said}")
    ok(calls[0]["key"] == "sk-ant-test" and calls[0]["body"]["model"] == "claude-haiku-5-5"
       and {t["name"] for t in calls[0]["body"]["tools"]} >= {"koszt_pradu", "ustaw_urzadzenie"}, calls[0]["body"].keys())
    ok(calls[1]["body"]["messages"][-1]["content"][0]["tool_use_id"] == "t1", "wynik narzedzia wraca do modelu")
    ok(time.time() - t0 < 6, "bez zbednych opoznien")
    # narzedzie przelaczania szanuje blokade
    await h.prefs.save({"bf_test_lodowka": {"protect": "lock"}}) if asyncio.iscoroutinefunction(h.prefs.save) else h.prefs.save({"bf_test_lodowka": {"protect": "lock"}})
    out = await h.tools.call("ustaw_urzadzenie", {"id": "bf_test_lodowka", "on": False})
    ok(out["ok"] is False and "zablokowane" in str(out["bledy"]), out)
    lst = await h.tools.call("lista_urzadzen", {})
    ok(any(x["zablokowane"] for x in lst["urzadzenia"]), "model widzi blokade")
    # lokalne polecenia nie ida do Claude
    n = len(calls)
    r = await h.dialog.handle_text("ustaw czerwone światło", speak=False)
    ok(r == "Gotowe." and len(calls) == n and panel_demo.STATE["bf_test_room_led"]["21"] == "colour", r)
    # --- Gemini z narzedziami (atrapa generateContent): rownolegle wywolania, thoughtSignature, id ---
    gcalls = []
    GSTATE = {"mode": "tools"}

    async def gemini(request):
        body = await request.json()
        gcalls.append({"key": request.headers.get("x-goog-api-key"), "path": request.path, "body": body})
        if GSTATE["mode"] == "limit":
            return web.json_response({"error": {"code": 429, "status": "RESOURCE_EXHAUSTED"}}, status=429)
        if GSTATE["mode"] == "text":
            return web.json_response({"candidates": [{"finishReason": "STOP", "content": {"role": "model", "parts": [
                {"text": "Może pierogi ruskie albo szybka zupa krem z dyni?", "thoughtSignature": "SIG9"}]}}]})
        if len([c for c in gcalls if GSTATE["mode"] == "tools"]) == 1:
            return web.json_response({"candidates": [{"finishReason": "STOP", "content": {"role": "model", "parts": [
                {"functionCall": {"id": "c1", "name": "zuzycie_pradu",
                                  "args": {"okres": "yesterday", "ids": ["bf_test_komputer"]}}, "thoughtSignature": "SIG1"},
                {"functionCall": {"id": "c2", "name": "ustaw_urzadzenie",
                                  "args": {"id": "bf_test_mikrofala", "on": "false"}}}]}}]})
        fr = body["contents"][-1]["parts"]
        kwh = fr[0]["functionResponse"]["response"]["kwh"]
        return web.json_response({"candidates": [{"finishReason": "STOP", "content": {"role": "model", "parts": [
            {"text": "Najpierw sprawdzę dane.", "thought": True},
            {"text": f"Komputer wczoraj zużył {assistant.say_kwh(kwh)}, a mikrofalę wyłączyłam."}]}}]})
    HANDLERS["gemini"] = gemini
    h.cfg["assistant"].update(provider="auto", claude_api_key="",
                              gemini_url="http://127.0.0.1:18631/v1beta/models/{model}:generateContent")
    h.cfg["gemini"].update(api_key="AIza-test")
    ok(h.llm.provider() == "gemini", h.llm.provider())
    panel_demo.STATE["bf_test_mikrofala"]["1"] = True
    # mikrofala bez ochrony "Pytaj" (z ochrona glos najpierw dopytuje - tests/test_engines.py)
    await h.prefs.save({"bf_test_mikrofala": {"protect": "none"}}) if asyncio.iscoroutinefunction(h.prefs.save) else h.prefs.save({"bf_test_mikrofala": {"protect": "none"}})
    h.llm.history = []
    r = await h.dialog.handle_text("jak tam komputer wczoraj, a mikrofala niech odpocznie", speak=False)
    exp = await assistant.Energy(h.energy, h.energy.tz).kwh(["bf_test_komputer"], "yesterday")
    ok(r == f"Komputer wczoraj zużył {assistant.say_kwh(exp['kwh'])}, a mikrofalę wyłączyłam.", r)
    ok("Najpierw sprawdzę" not in r, "myśli modelu (thought) nie są czytane na głos")
    ok(panel_demo.STATE["bf_test_mikrofala"]["1"] is False, "Gemini wyłączyło mikrofalę (on='false' -> False)")
    b1, b2 = gcalls[0]["body"], gcalls[1]["body"]
    ok(gcalls[0]["key"] == "AIza-test" and gcalls[0]["path"].endswith("gemini-3.1-flash-lite:generateContent"), gcalls[0]["path"])
    decl = {x["name"]: x for x in b1["tools"][0]["functionDeclarations"]}
    ok(set(decl) == {t["name"] for t in assistant.TOOLS} and "parameters" not in decl["lista_urzadzen"]
       and decl["koszt_pradu"]["parameters"]["properties"]["okres"]["enum"], "deklaracje funkcji w formacie Gemini")
    ok(b1["toolConfig"]["functionCallingConfig"]["mode"] == "AUTO" and "temperature" not in b1["generationConfig"],
       "tryb AUTO, bez temperature (zalecenie dla Gemini 3)")
    ok('id="bf_test_mikrofala"' in b1["systemInstruction"]["parts"][0]["text"], "id urządzeń w kontekście (bez dodatkowej rundy)")
    ok(b2["contents"][-2] == {"role": "model", "parts": [
        {"functionCall": {"id": "c1", "name": "zuzycie_pradu", "args": {"okres": "yesterday", "ids": ["bf_test_komputer"]}},
         "thoughtSignature": "SIG1"},
        {"functionCall": {"id": "c2", "name": "ustaw_urzadzenie", "args": {"id": "bf_test_mikrofala", "on": "false"}}}]},
       "odpowiedź modelu wraca bez zmian, z thoughtSignature")
    frs = [x["functionResponse"] for x in b2["contents"][-1]["parts"]]
    ok(b2["contents"][-1]["role"] == "user" and [(f["id"], f["name"]) for f in frs] == [("c1", "zuzycie_pradu"), ("c2", "ustaw_urzadzenie")]
       and frs[1]["response"]["ok"] is True, "jedna odpowiedź na każde wywołanie, z id i nazwą, w kolejności")
    GSTATE["mode"] = "text"
    r = await h.dialog.handle_text("co mogę zrobić na obiad", speak=False)
    ok(r.startswith("Może pierogi"), r)
    hist = gcalls[-1]["body"]["contents"]
    ok(hist[0]["role"] == "user" and hist[1]["role"] == "model" and len(hist) == 3, "krótka historia rozmowy")
    GSTATE["mode"] = "limit"
    r = await h.dialog.handle_text("opowiedz kawał", speak=False)
    ok("darmowy limit Gemini" in r, r)
    ok(assistant.clean_args("ustaw_urzadzenie", {"brightness": 40.0, "temp": "70", "on": "tak"})
       == {"brightness": 40, "temp": 70, "on": True}, "ujednolicanie argumentów")
    out = await h.tools.call("ustaw_urzadzenie", {"id": "nie_ma", "on": True})
    ok(out["ok"] is False and "nie ma urządzenia" in out["blad"], out)
    h.cfg["gemini"].update(api_key="")

    # ustawienia asystenta i dzwieku przez API
    from aiohttp import ClientSession
    async with ClientSession() as cs:
        async with cs.put("http://127.0.0.1:18630/api/settings", json={"assistant": {"provider": "local"},
                                                                        "sound": {"volume": 35, "notify": True, "quiet_start": "23:00"}}) as rr:
            st = await rr.json()
        ok(st["ok"] and st["assistant"]["active"] == "local" and st["sound"]["volume"] == 35, st)
        cfgt = tomllib.loads((d / "config.toml").read_text(encoding="utf-8"))
        ok(cfgt["assistant"]["provider"] == "local" and cfgt["sound"]["quiet_start"] == "23:00", cfgt.get("sound"))
        async with cs.get("http://127.0.0.1:18630/api/news/article", params={"url": "https://evil.test/x"}) as rr:
            ok(rr.status == 403, "czytnik tylko dla linkow z kanalow")
        async with cs.put("http://127.0.0.1:18630/api/inputs", json={"mode": "manual", "disabled": ["Elan Touchpad", "Elan Touchscreen"]}) as rr:
            st = await rr.json()
        ok(st["disabled"] == ["Elan Touchpad"] and panel_demo.XINPUT["Elan Touchpad"][1] is False
           and panel_demo.XINPUT["Elan Touchscreen"][1] is True, "touchpad wylaczony, ekranu dotykowego nie da sie")
        cfgt = tomllib.loads((d / "config.toml").read_text(encoding="utf-8"))
        ok(cfgt["input"]["disabled"] == ["Elan Touchpad"], cfgt["input"])
        async with cs.put("http://127.0.0.1:18630/api/inputs", json={"disabled": []}) as rr:
            await rr.json()
        ok(panel_demo.XINPUT["Elan Touchpad"][1] is True, "ponowne wlaczenie")
    await r2.cleanup()
    await runner.cleanup()


asyncio.run(main())
print(f"TEST ASYSTENTA OK: {N} sprawdzen")
