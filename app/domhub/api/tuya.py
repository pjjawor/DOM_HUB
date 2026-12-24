"""Nowe urzadzenia Tuya: sejf z danymi chmury i logowanie kodem QR."""
from __future__ import annotations

import asyncio
import logging
import time

from aiohttp import web

from domhub.api.http import body_of, fail, HUB, reply
from domhub.devices import tuya_cloud

log = logging.getLogger("domhub.api")
routes = web.RouteTableDef()


def tuya_err(exc: Exception):
    code = getattr(exc, "code", "cloud")
    status = {"password": 403, "blocked": 429, "busy": 409, "input": 400, "setup": 400}.get(code, 502)
    return fail(str(exc), status, code=code)


async def tuya_run(fn, *args):
    try:
        return await asyncio.get_running_loop().run_in_executor(None, fn, *args), None
    except tuya_cloud.TuyaCloudError as exc:
        return None, tuya_err(exc)


@routes.get("/api/tuya/cloud")
async def tuya_status(request):
    hub = request.app[HUB]
    st = hub.tuya.status()
    st["key_errors"] = hub.state()["key_errors"]
    return reply(st)


@routes.post("/api/tuya/cloud/setup")
async def tuya_setup(request):
    hub = request.app[HUB]
    res, err = await tuya_run(hub.tuya.setup, await body_of(request))
    return err or reply(res)


@routes.post("/api/tuya/cloud/forget")
async def tuya_forget(request):
    hub = request.app[HUB]
    res, err = await tuya_run(hub.tuya.forget, str((await body_of(request)).get("password") or ""))
    return err or reply(res)


@routes.post("/api/tuya/auto")
async def tuya_auto(request):
    hub = request.app[HUB]
    body = await body_of(request)
    res, err = await tuya_run(hub.tuya.set_auto, bool(body.get("on")), str(body.get("password") or ""))
    return err or reply(res)


@routes.post("/api/tuya/app/start")
async def tuya_app_start(request):
    hub = request.app[HUB]
    body = await body_of(request)
    res, err = await tuya_run(hub.tuya.app_start, str(body.get("user_code") or ""))
    if not err and body.get("kiosk"):          # z telefonu: kod QR pokazuje ekran DomHuba (telefon nim skanuje)
        hub.kiosk.qr = {"svg": res.get("svg", ""), "until": time.time() + float(res.get("seconds") or 170), "ts": time.time()}
        await hub.broadcast()
    return err or reply(res)


@routes.get("/api/tuya/app/poll")
async def tuya_app_poll(request):
    hub = request.app[HUB]
    res, err = await tuya_run(hub.tuya.app_poll)
    if res and res.get("state") in ("ok", "expired"):
        hub.kiosk.qr = None
    if res and res.get("state") == "ok":
        a = hub.tuya.app.status()
        # wyrazne potwierdzenie na ekranie DomHuba i na telefonie (wczesniej znikal tylko kod QR)
        await hub.notify("✅ Połączono z aplikacją Tuya" + (f" ({a['user']})" if a.get("user") else "") +
                         (". Nowe urządzenia z aplikacji dodadzą się same." if a.get("auto") else "."))
    elif res and res.get("state") == "expired":
        await hub.broadcast()
    return err or reply(res)


@routes.post("/api/tuya/app/cancel")
async def tuya_app_cancel(request):
    hub = request.app[HUB]
    res = hub.tuya.app_cancel()
    if hub.kiosk.qr:
        hub.kiosk.qr = None
        await hub.broadcast()
    return reply(res)


@routes.post("/api/tuya/app/logout")
async def tuya_app_logout(request):
    hub = request.app[HUB]
    res, err = await tuya_run(hub.tuya.app_logout)
    await hub.broadcast()
    return err or reply(res)


@routes.post("/api/tuya/app/auto")
async def tuya_app_auto(request):
    hub = request.app[HUB]
    res, err = await tuya_run(hub.tuya.app_auto, bool((await body_of(request)).get("on")))
    await hub.broadcast()
    return err or reply(res)


@routes.post("/api/tuya/sync")
async def tuya_sync(request):
    hub = request.app[HUB]
    res, err = await tuya_run(hub.tuya.sync, str((await body_of(request)).get("password") or ""))
    if err:
        return err
    if res.get("changed"):
        await hub.finder.reload()
    res["devices"] = len(hub.devices.devices)
    return reply(res)
