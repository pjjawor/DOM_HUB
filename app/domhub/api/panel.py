"""Uklad panelu, ustawienia, wlasna maskotka i kody QR."""
from __future__ import annotations

import asyncio
import logging

from aiohttp import web

from domhub.api.http import body_of, fail, HUB, reply

log = logging.getLogger("domhub.api")
routes = web.RouteTableDef()


@routes.get("/api/panel")
async def panel_get(request):
    hub = request.app[HUB]
    return reply(hub.panel.load(), headers={"Cache-Control": "no-store"})


@routes.put("/api/panel")
async def panel_put(request):
    hub = request.app[HUB]
    try:
        panel = hub.panel.save(await request.json())
    except (ValueError, TypeError, OSError) as exc:
        return fail(str(exc))
    return reply({"ok": True, "panel": panel})


@routes.post("/api/panel/reset")
async def panel_reset(request):
    hub = request.app[HUB]
    # domyslny uklad modulow, ale wlasne tryby swiatla i motyw zostaja (to ustawienia, nie uklad)
    old = hub.panel.load()
    hub.panel.path.unlink(missing_ok=True)
    panel = hub.panel.load()
    keep = {k: old[k] for k in ("presets", "theme", "mig") if old.get(k)}
    if keep:
        try:
            panel = hub.panel.save(dict(panel, **keep))
        except (ValueError, TypeError, OSError) as exc:
            log.warning("Domyslny panel: nie zachowalem trybow/motywu: %s", exc)
    return reply({"ok": True, "panel": panel})


@routes.get("/api/settings")
async def settings_get(request):
    hub = request.app[HUB]
    return reply(hub.settings.view())


@routes.put("/api/settings")
async def settings_put(request):
    hub = request.app[HUB]
    try:
        return reply(dict(hub.settings.save(await request.json()), ok=True))
    except (ValueError, TypeError, OSError) as exc:
        return fail(str(exc))
    finally:
        asyncio.create_task(hub.sound.apply_volume())


@routes.get("/mascot/{name}")
async def mascot(request):
    hub = request.app[HUB]
    name = request.match_info["name"]
    f = (hub.panel.mascot_dir / name).resolve()
    if hub.panel.mascot_dir.resolve() not in f.parents or not f.is_file():
        raise web.HTTPNotFound()
    return web.FileResponse(f)


@routes.get("/api/mascot")
async def mascot_list(request):
    hub = request.app[HUB]
    files = sorted(p.name for p in hub.panel.mascot_dir.glob("*") if p.suffix.lower() in (".png", ".gif", ".webp", ".svg")) \
        if hub.panel.mascot_dir.is_dir() else []
    return reply({"ok": True, "files": files})


@routes.post("/api/qr")
async def qr(request):
    """Kod QR z tekstu (modul "Kod QR", np. Wi-Fi dla gosci). POST: haslo Wi-Fi nie trafia do adresu ani logow."""
    from domhub.devices import tuya_cloud
    t = str((await body_of(request)).get("text") or "")[:300]
    if not t:
        return fail("Brak tekstu.")
    return reply({"ok": True, "svg": tuya_cloud.qr_svg(t, 2)})
