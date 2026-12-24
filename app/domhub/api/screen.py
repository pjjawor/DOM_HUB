"""Ekran DomHuba: wlaczanie, obrot, klawiatura i touchpad."""
from __future__ import annotations

import logging

from aiohttp import web

from domhub.api.http import fail, HUB, reply
from domhub.screen import rotation

log = logging.getLogger("domhub.api")
routes = web.RouteTableDef()


@routes.get("/api/inputs")
async def inputs_get(request):
    hub = request.app[HUB]
    await hub.inputs.list()
    return reply(dict(hub.inputs.status(), ok=True))


@routes.put("/api/inputs")
async def inputs_put(request):
    hub = request.app[HUB]
    body = await request.json()
    new = {}
    if body.get("mode") in ("manual", "auto", "off"):
        new["mode"] = body["mode"]
    if isinstance(body.get("disabled"), list):
        ts = {d["name"] for d in hub.inputs.devices if d["type"] == "touchscreen"}
        new["disabled"] = [str(n)[:80] for n in body["disabled"] if str(n) not in ts][:20]
    if "tablet_angle" in body:
        new["tablet_angle"] = max(90, min(359, int(body["tablet_angle"])))
    try:
        hub.config.write("input", new)
    except (ValueError, OSError) as exc:
        return fail(str(exc))
    if "disabled" in new and any(d["type"] == "keyboard" and d["name"] not in new["disabled"] for d in hub.inputs.devices):
        hub.inputs.clear_kiosk_keyboard()
    await hub.inputs.apply()
    return reply(dict(hub.inputs.status(), ok=True))


@routes.get("/api/rotation")
async def rotation_get(request):
    hub = request.app[HUB]
    await hub.rotation.query()
    return reply(dict(hub.rotation.status(), ok=True))


@routes.put("/api/rotation")
async def rotation_put(request):
    hub = request.app[HUB]
    body = await request.json()
    try:
        hub.rotation.save(body if isinstance(body, dict) else {})
    except (ValueError, TypeError, OSError) as exc:
        return fail(str(exc))
    hub.rotation._checked = 0
    await hub.rotation.tick()
    await hub.broadcast()
    return reply(dict(hub.rotation.status(), ok=True))


@routes.post("/api/rotation/set")
async def rotation_set(request):
    """Przycisk "tak ma byc": obraz od razu (i nauka pozycji czujnika w trybie automatycznym)."""
    hub = request.app[HUB]
    body = await request.json()
    rot = str(body.get("rot", ""))
    if rot not in rotation.ROTS:
        return fail("nieznany obrót")
    res = await hub.rotation.set_now(rot, learn=body.get("learn", True) is not False)
    await hub.broadcast()
    return reply(dict(hub.rotation.status(), **res))


@routes.post("/api/screen")
async def screen(request):
    hub = request.app[HUB]
    body = await request.json()
    if body.get("action") == "sleep":
        hub.screen.sleep()
    elif body.get("action") == "dim":
        hub.screen.dim()
    else:
        was_home, away = hub.presence.state.get("home", True), bool(hub.remote.is_remote(request))
        hub.occupancy.interaction("remote" if away else "touch")     # ekran wlaczony zdalnie nie znaczy, ze ktos jest w domu
        hub.screen.wake()
        if not was_home and not away:
            await hub.occupancy.tick(probe=False)
    if "brightness" in body:
        hub.screen.backlight.set_percent(int(body["brightness"]))
    return reply({"ok": True, "asleep": hub.screen.backlight.asleep})
