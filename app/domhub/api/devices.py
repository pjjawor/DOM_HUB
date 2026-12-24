"""Urzadzenia: przelaczanie, ustawienia uzytkownika, wczytanie od nowa, minutniki."""
from __future__ import annotations

import logging

from aiohttp import web

from domhub.api.http import fail, HUB, reply
from domhub.devices.manager import Locked

log = logging.getLogger("domhub.api")
routes = web.RouteTableDef()


@routes.get("/api/devices/prefs")
async def prefs_get(request):
    hub = request.app[HUB]
    return reply({"ok": True, "devices": [
        {"id": e["id"], "name": e["name"], "kind": e["kind"], "room": e["room"], "protect": e["protect"]}
        for e in hub.catalog.entities()]})


@routes.put("/api/devices/prefs")
async def prefs_put(request):
    hub = request.app[HUB]
    try:
        hub.prefs.save(await request.json())
    except (ValueError, TypeError, OSError) as exc:
        return fail(str(exc))
    await hub.broadcast()
    return reply({"ok": True})


@routes.post("/api/device/{eid}")
async def device(request):
    hub = request.app[HUB]
    body = await request.json()
    try:
        color = body.get("color")
        if color is not None and not (isinstance(color, str) and len(color) == 7 and color.startswith("#")):
            return fail("kolor w formacie #rrggbb")
        await hub.devices.set(request.match_info["eid"], on=body.get("on"),
                              brightness=body.get("brightness"), temp=body.get("temp"), color=color)
        ok, err = True, ""
    except KeyError:
        return fail("nieznane urządzenie", 404)
    except Locked as exc:
        return fail(str(exc), 423, locked=True)
    except Exception as exc:  # noqa: BLE001
        ok, err = False, str(exc)
    await hub.broadcast()
    return reply({"ok": ok, "error": err})


@routes.post("/api/all")
async def all_devices(request):
    hub = request.app[HUB]
    body = await request.json()
    # domyslnie tylko swiatla: "zgas wszystko" nie moze wylaczyc lodowki ani komputera
    kind = body.get("kind") or "bulb"
    ids = body.get("ids") if isinstance(body.get("ids"), list) else \
        [e["id"] for e in hub.devices.entities()
         if (kind == "any" or e["kind"] == kind) and e["id"] not in hub.devices.locked]
    color = body.get("color")
    if color is not None and not (isinstance(color, str) and len(color) == 7 and color.startswith("#")):
        return fail("kolor w formacie #rrggbb")
    on = body.get("on")
    errors = await hub.devices.set_many(ids, on=None if on is None else bool(on),
                                        brightness=body.get("brightness"), temp=body.get("temp"),
                                        color=color)
    await hub.broadcast()
    return reply({"ok": not errors, "errors": errors})


@routes.post("/api/reload")
async def reload(request):
    hub = request.app[HUB]
    await hub.finder.reload()
    return reply({"ok": True, "devices": len(hub.devices.devices),
                              "demo": hub.devices.demo})


@routes.post("/api/timers")
async def timer_add(request):
    hub = request.app[HUB]
    body = await request.json()
    t = hub.timers.add(int(body.get("seconds", 60)), str(body.get("label", "")), body.get("action"))
    await hub.broadcast()
    return reply({"ok": True, "id": t["id"]})


@routes.post("/api/timers/{tid}/{op}")
async def timer_op(request):
    hub = request.app[HUB]
    tid, op = request.match_info["tid"], request.match_info["op"]
    if tid not in hub.timers.items:
        return fail("nie ma takiego minutnika", 404)
    {"pause": hub.timers.pause, "resume": hub.timers.resume, "cancel": hub.timers.cancel}.get(
        op, lambda _t: None)(tid)
    await hub.broadcast()
    return reply({"ok": True})
