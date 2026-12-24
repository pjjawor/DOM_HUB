"""Szybkie komendy (⚙ -> Komendy, telefon): tylko lista QUICK_COMMANDS, wynik bez kolorow ANSI, limit czasu,
jedna naraz, restart uslugi po odpowiedzi. Na Chromebooku (testy przy aktualizacji) nie restartuje prawdziwej uslugi."""
import asyncio, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "app"))
import panel_demo  # noqa: E402
from domhub.system.commands import ANSI_RE, QUICK_COMMANDS, QUICK_IDS, system_temps  # noqa: E402
from aiohttp import ClientSession  # noqa: E402

N = 0


def ok(cond, msg):
    global N
    if not cond:
        raise AssertionError(msg)
    N += 1


ids = [c[0] for c in QUICK_COMMANDS]
ok(len(ids) == len(set(ids)) and {"status", "logs", "diag", "restart", "screen_on"} <= set(ids), "lista komend")
ok(all(c[5] is None or (isinstance(c[5], list) and all(isinstance(x, str) for x in c[5])) for c in QUICK_COMMANDS),
   "polecenia jako lista argumentow (bez powloki)")
ok(ANSI_RE.sub("", "\x1b[1;32mOK\x1b[0m tekst") == "OK tekst", "kolory ANSI usuwane")
d = Path(tempfile.mkdtemp())
(d / "thermal_zone0").mkdir()
(d / "thermal_zone0" / "temp").write_text("47500\n")
(d / "thermal_zone0" / "type").write_text("x86_pkg_temp\n")
(d / "wireless").write_text("Inter-| sta-|   Quality        |\n face | tus | link level noise\n wlan0: 0000   52.  -58.  -256 0 0\n")
t = system_temps(str(d), str(d / "wireless"))
ok("x86_pkg_temp" in t and "47.5 °C" in t and "wlan0" in t and "-58 dBm" in t, t)
ok("Brak" in system_temps(str(d / "nie"), str(d / "nie")), "bez czujnikow: czytelny komunikat")


async def main():
    h, runner, _ = await panel_demo.start(18663, days=1)
    api = "http://127.0.0.1:18663"
    # restart uslugi i dlugie komendy na atrapach: test nie moze restartowac prawdziwej uslugi na Chromebooku
    real = dict(QUICK_IDS)
    QUICK_IDS["restart"] = real["restart"][:5] + (["true"],) + real["restart"][6:]
    QUICK_IDS["long"] = ("long", "Test", "⏳", "Dlugo", "sleep", ["sleep", "5"], False)
    QUICK_IDS["color"] = ("color", "Test", "🎨", "Kolor", "printf", ["printf", "\x1b[31mczerwony\x1b[0m\\n"], False)
    try:
        async with ClientSession() as s:
            async def run(cid):
                async with s.post(api + "/api/commands/run", json={"id": cid}) as r:
                    return r.status, await r.json()
            async with s.get(api + "/api/commands") as r:
                lst = await r.json()
            ok(lst["ok"] and [c["id"] for c in lst["commands"]] == ids and all("cmd" not in c for c in lst["commands"]),
               "API pokazuje nazwy, nie polecenia")
            st, r = await run("uptime")
            ok(st == 200 and r["ok"] and r["code"] == 0 and "load average" in r["output"], r)
            st, r = await run("color")
            ok(r["ok"] and r["output"] == "czerwony", ("bez kolorow", r))
            st, r = await run("temp")
            ok(r["ok"] and r["output"], r)
            st, r = await run("rm -rf /")
            ok(st == 400 and not r["ok"] and "Nieznana" in r["error"], "spoza listy: odrzucone")
            st, r = await run("version")        # hubctl: na Chromebooku jest, w CI nie ma
            ok(r["ok"] or "Brak programu hubctl" in r["error"], r)
            h.commands.timeout = 0.5
            st, r = await run("long")
            ok(not r["ok"] and "za długo" in r["error"] and not h.commands.busy, ("limit czasu", r))
            h.commands.timeout = 3
            task = asyncio.create_task(run("long"))
            await asyncio.sleep(0.3)
            st, r = await run("uptime")
            ok(not r["ok"] and "jeszcze działa" in r["error"], ("jedna komenda naraz", r))
            await task
            st, r = await run("restart")
            ok(r["ok"] and "ponownie" in r["output"], r)
            await asyncio.sleep(1.2)
            ok(h.commands.restart_task.done(), "restart po odpowiedzi (tu atrapa 'true')")
    finally:
        QUICK_IDS.clear()
        QUICK_IDS.update(real)
        await runner.cleanup()


asyncio.run(main())
print(f"TEST KOMEND OK: {N} sprawdzen")
