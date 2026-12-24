"""Wejscie do panelu: strona, logowanie zdalne, sesje i manifest aplikacji."""
from __future__ import annotations

import logging
from pathlib import Path

from aiohttp import web

from domhub.api.http import HUB, reply
from domhub.screen.panel import WEB_DIR
from domhub.system import remote

log = logging.getLogger("domhub.api")
routes = web.RouteTableDef()


def web_files(kind: str) -> list[Path]:
    return sorted((WEB_DIR / kind).rglob(f"*.{kind}"))


@routes.get("/")
async def index(_):
    """Strona panelu. Pliki JS i CSS maja wersje w adresie (/static/v<wersja>/...), a moduly JS sa wczytywane z gory naraz."""
    scripts = web_files("js")
    ver = str(int(max(f.stat().st_mtime for f in scripts + web_files("css"))))
    preload = "\n".join(f'<link rel="modulepreload" href="/static/v{ver}/{f.relative_to(WEB_DIR).as_posix()}">'
                        for f in scripts if not f.name.endswith("-worklet.js"))
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8").replace("__PRELOAD__", preload).replace("__V__", ver)
    return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "no-store"})


@routes.get(r"/static/v{ver:\d+}/{path:(js|css)/.+}")
async def versioned_file(request):
    """Plik panelu z wersja w adresie: przegladarka trzyma go na stale, nowa wersja panelu ma nowe adresy."""
    path = (WEB_DIR / request.match_info["path"]).resolve()
    if not (path.is_file() and path.is_relative_to(WEB_DIR.resolve())):
        raise web.HTTPNotFound()
    return web.FileResponse(path, headers={"Cache-Control": "public, max-age=31536000, immutable"})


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
