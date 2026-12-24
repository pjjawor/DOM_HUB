"""Wejscie do panelu: strona, logowanie zdalne, sesje i manifest aplikacji."""
from __future__ import annotations

import logging

from aiohttp import web

from domhub.api.http import HUB, reply
from domhub.screen.panel import WEB_DIR
from domhub.system import remote

log = logging.getLogger("domhub.api")
routes = web.RouteTableDef()


@routes.get("/")
async def index(_):
    web_dir = WEB_DIR
    ver = str(int(max((web_dir / f).stat().st_mtime for f in ("panel.js", "panel2.js", "panel3.js", "panel4.js", "panel.css", "panel3.css", "wake-worklet.js"))))
    html = (web_dir / "index.html").read_text(encoding="utf-8").replace("__V__", ver)
    return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "no-store"})


@routes.get("/login")
async def login_page(request):
    hub = request.app[HUB]
    if not hub.remote.is_remote(request):
        raise web.HTTPFound("/")
    return web.Response(text=remote.LOGIN_HTML, content_type="text/html", headers={"Cache-Control": "no-store"})


@routes.post("/api/login")
async def login(request):
    hub = request.app[HUB]
    return await hub.remote.login(request)


@routes.post("/api/logout")
async def logout(request):
    hub = request.app[HUB]
    return await hub.remote.logout(request)


@routes.get("/api/whoami")
async def whoami(request):
    a = request.get("auth") or {"local": True}
    u = a.get("user") or {}
    return reply({"ok": True, "local": a.get("local", True), "name": u.get("name"),
                              "kind": u.get("kind"), "ip": a.get("ip")})


@routes.get("/api/remote")
async def remote_status(request):
    hub = request.app[HUB]
    st = hub.remote.status()
    st["addresses"] = [ip for ip in [hub.ip] if ip]
    return reply(dict(st, ok=True))


@routes.post("/api/remote/revoke")
async def remote_revoke(request):
    hub = request.app[HUB]
    body = await request.json()
    n = hub.remote.sessions.revoke(sid=str(body.get("id") or ""))
    return reply({"ok": True, "removed": n})


@routes.get("/manifest.webmanifest")
async def manifest(_):
    return reply({"name": "DomHub", "short_name": "DomHub", "start_url": "/", "display": "standalone",
                              "background_color": "#0b0e13", "theme_color": "#0b0e13", "lang": "pl",
                              "icons": [{"src": "/static/icon.svg", "sizes": "any", "type": "image/svg+xml"}],
                              # przytrzymanie ikony na telefonie -> "Zapytaj Mochi" (od razu slucha)
                              "shortcuts": [{"name": "Zapytaj Mochi", "short_name": "Mochi",
                                             "url": "/?view=simple&ask=1",
                                             "icons": [{"src": "/static/icon.svg", "sizes": "any"}]}]},
                             content_type="application/manifest+json")
