"""Stan na zywo: WebSocket panelu, pelny stan, zycie kiosku, napis na wygaszaczu i "Na teraz"."""
from __future__ import annotations

import json
import logging

from aiohttp import web, WSMsgType

from domhub.api.http import body_of, fail, HUB, reply
from domhub.system import remote

log = logging.getLogger("domhub.api")
routes = web.RouteTableDef()


@routes.get("/api/state")
async def state(request):
    hub = request.app[HUB]
    return reply(hub.state())


@routes.post("/api/health/check")
async def health_check(request):
    """Przycisk "Sprawdz teraz" w oknie Stan systemu: siec i internet od razu, nie za 30 s."""
    hub = request.app[HUB]
    await hub.health.check()
    await hub.broadcast()
    return reply({"ok": True, "status": hub.state()["status"]})


@routes.get("/ws")
async def ws_handler(request):
    hub = request.app[HUB]
    ws = web.WebSocketResponse(heartbeat=30)
    hub.ws_open.add(ws)
    await ws.prepare(request)
    hub.ws.add(ws)
    if hub.remote.is_remote(request):
        hub.occupancy.interaction("remote")
    elif remote.Remote.client_ip(request) in ("127.0.0.1", "::1"):
        hub.kiosk.attach(ws)
    await ws.send_str(json.dumps(hub.state(), ensure_ascii=False))
    try:
        async for msg in ws:
            if msg.type == WSMsgType.ERROR:
                break
    finally:
        hub.ws.discard(ws)
        hub.kiosk.detach(ws)
    return ws


@routes.get("/api/kiosk")
async def kiosk_alive(request):
    """Pyta kiosk-session.sh (straznik bialego ekranu)."""
    return reply(request.app[HUB].kiosk.alive())


@routes.post("/api/banner/clear")
async def banner_clear(request):
    hub = request.app[HUB]
    hub.greeting.banner = None
    await hub.broadcast()
    return reply({"ok": True})


# "Na teraz"
@routes.post("/api/now/{op}")
async def now_op(request):
    hub = request.app[HUB]
    op = request.match_info["op"]
    if op == "dismiss":
        ok = hub.attention.dismiss(str((await body_of(request)).get("id") or ""))
    elif op == "restore":
        hub.attention.restore()
        ok = True
    else:
        return fail("Nieznana operacja.")
    await hub.broadcast()
    return reply({"ok": ok, "now": hub.attention.brief()}, status=200 if ok else 404)
