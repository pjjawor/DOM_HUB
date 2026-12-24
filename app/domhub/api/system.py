"""DomHub sam: aktualizacje, szybkie komendy, bateria i ostrzezenia, kopia ustawien."""
from __future__ import annotations

import asyncio
import logging
import time

from aiohttp import web

from domhub.api.http import body_of, fail, HUB, reply
from domhub.care import backup, battery
from domhub.config import DEFAULTS
from domhub.info import imgw
from domhub.system.commands import quick_list

log = logging.getLogger("domhub.api")
routes = web.RouteTableDef()


@routes.get("/api/update")
async def update_get(request):
    hub = request.app[HUB]
    return reply(dict(hub.updater.status(), ok=True))


@routes.post("/api/update/check")
async def update_check(request):
    hub = request.app[HUB]
    st = await hub.updater.check()
    await hub.broadcast()
    return reply(dict(st, ok=not st["error"]))


@routes.post("/api/update/install")
async def update_install(request):
    hub = request.app[HUB]
    body = await body_of(request)
    if not hub.updater.current:
        return fail("Ta instalacja nie pochodzi z GitHuba (brak /opt/domhub/REVISION). Uruchom raz: hubctl update", 409)
    res = hub.updater.request(str(body.get("sha") or ""))
    await hub.broadcast()
    return reply(res, status=200 if res["ok"] else 409)


@routes.put("/api/update/settings")
async def update_settings(request):
    hub = request.app[HUB]
    try:
        st = hub.settings.save_update(await request.json())
    except (ValueError, TypeError, OSError) as exc:
        return fail(str(exc))
    return reply(dict(st, ok=True))


@routes.get("/api/update/log")
async def update_log(request):
    hub = request.app[HUB]
    try:
        lines = (hub.state_dir / "update.log").read_text(encoding="utf-8", errors="replace").splitlines()[-80:]
    except OSError:
        lines = []
    return reply({"ok": True, "lines": lines})


# bateria, ostrzezenia, progi "Na teraz"
@routes.put("/api/care")
async def care_put(request):
    hub = request.app[HUB]
    b = await body_of(request)
    new = {}
    x = b.get("battery") or {}
    new["battery"] = {**{k: bool(x[k]) for k in ("enabled", "drain") if k in x}, **_int(x, "limit", *battery.LIMITS)}
    a = b.get("alerts") or {}
    new["alerts"] = {**({"imgw": bool(a["imgw"])} if "imgw" in a else {}), **_int(a, "long_watts", 0, 5000), **_int(a, "long_minutes", 0, 1440)}
    if "teryt" in a:
        codes = imgw.codes(a["teryt"])
        if not codes and str(a["teryt"]).strip():
            return fail("Kod powiatu to 4 cyfry, np. 3064 (Poznań). Kilka kodów oddziel przecinkiem.")
        new["alerts"]["teryt"] = ", ".join(codes)
    for sec, vals in new.items():
        if vals:
            hub.config.write(sec, vals)
    if new["battery"]:
        await hub.care.battery_tick()
    if new["alerts"]:
        await hub.imgw.refresh(hub.session)
        await hub.care.attention_tick()
    await hub.broadcast()
    return reply({"ok": True, "battery": hub.battery.brief(), "warnings": hub.imgw.brief(), "alerts": care_cfg(hub)})


def care_cfg(hub):
    return {k: hub.cfg["alerts"].get(k) for k in DEFAULTS["alerts"]}


@routes.get("/api/care")
async def care_get(request):
    hub = request.app[HUB]
    return reply({"ok": True, "battery": hub.battery.brief(), "warnings": hub.imgw.brief(), "alerts": care_cfg(hub), "cities": imgw.CITY_TERYT})


# kopia ustawien
@routes.get("/api/backup")
async def backup_get(request):
    hub = request.app[HUB]
    return reply(dict(hub.backup.status(), ok=True, keys=hub.tuya.keys_ready()))


@routes.post("/api/backup")
async def backup_post(request):
    hub = request.app[HUB]
    res = await hub.care.backup_run(force=True)
    await hub.care.attention_tick()
    return reply(dict(res, ok=not res["error"], keys=hub.tuya.keys_ready()))


@routes.get("/api/backup/file")
async def backup_file(request):
    hub = request.app[HUB]
    data = hub.backup.collect()
    name = time.strftime("domhub-ustawienia-%Y-%m-%d.json")
    return reply(data, headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@routes.post("/api/backup/restore")
async def backup_restore(request):
    hub = request.app[HUB]
    b = await body_of(request)
    try:
        if b.get("source") == "drive":
            data = await asyncio.get_running_loop().run_in_executor(None, hub.backup.from_drive)
        elif b.get("source") == "file":
            data = b.get("data")
        else:
            data = hub.backup.read(b.get("name"))
        if b.get("check"):                         # podglad przed potwierdzeniem
            c = backup.check(data)
            return reply({"ok": True, "saved_at": c["saved_at"], "version": c["version"], "what": [backup.FILES[f] for f in c["files"]], "config": list(c["config"])})
        return reply(await hub.care.restore(data))
    except ValueError as exc:
        return fail(exc)
    except Exception as exc:  # noqa: BLE001  (Dysk nie odpowiada, stary skrypt)
        old = "nieznana akcja" in str(exc)
        return fail("Skrypt na Dysku jest stary i nie zna kopii ustawień. Wklej nowy (opis w oknie kopii)." if old else exc, 502)


def _int(body, key, lo, hi) -> dict:
    return {key: max(lo, min(hi, int(float(body[key]))))} if body.get(key) not in (None, "") else {}


@routes.get("/api/commands")
async def commands_get(_):
    return reply({"ok": True, "commands": quick_list()})


@routes.post("/api/commands/run")
async def commands_run(request):
    hub = request.app[HUB]
    body = await body_of(request)
    cid = str(body.get("id") or "")
    a = request.get("auth") or {}
    log.info("Komenda z panelu: %s (%s)", cid, f"zdalnie {a.get('ip', '')}" if a.get("local") is False else "ekran")
    res = await hub.commands.run(cid)
    return reply(res, status=200 if "id" in res else 400)
