"""Adresy HTTP i WebSocket. Kazdy modul to jeden temat; logika mieszka w uslugach (hub.<usluga>), nie tutaj."""
from __future__ import annotations

from aiohttp import web

from domhub.api import (
    access, automations, devices, energy, live, nearby, news, panel, presence, screen, system, tuya, voice,
)
from domhub.api.http import HUB, safe_api
from domhub.screen.panel import WEB_DIR

MODULES = (access, live, devices, tuya, voice, screen, presence, news, automations, nearby, energy, panel, system)


def make_app(hub) -> web.Application:
    app = web.Application(middlewares=[hub.remote.middleware(), safe_api])
    app[HUB] = hub
    app.on_startup.append(hub.on_startup)
    app.on_shutdown.append(hub.on_shutdown)
    app.on_cleanup.append(hub.on_cleanup)
    for mod in MODULES:
        app.add_routes(mod.routes)
    app.router.add_static("/static/", WEB_DIR, show_index=False)
    return app
