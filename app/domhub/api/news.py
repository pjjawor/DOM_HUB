"""Wiadomosci: lista, zrodla, artykul."""
from __future__ import annotations

import asyncio
import logging
import time

from aiohttp import web

from domhub.api.http import fail, HUB, reply

log = logging.getLogger("domhub.api")
routes = web.RouteTableDef()


@routes.get("/api/news")
async def news_get(request):
    hub = request.app[HUB]
    if not hub.news.items and hub.news.cfg.get("enabled", True) and time.time() - hub.news.updated > 60:
        hub.news.updated = time.time()          # nie odpytuj kanalow przy kazdym odswiezeniu panelu
        await hub.news.refresh()
    return reply(dict(hub.news.status(), ok=True))


@routes.post("/api/news/refresh")
async def news_refresh(request):
    hub = request.app[HUB]
    await hub.news.refresh()
    return reply(dict(hub.news.status(), ok=True))


@routes.get("/api/news/sources")
async def news_sources(request):
    hub = request.app[HUB]
    return reply(hub.news.sources())


@routes.put("/api/news/sources")
async def news_sources_put(request):
    hub = request.app[HUB]
    try:
        res = hub.settings.save_news(await request.json())
    except (ValueError, TypeError, OSError) as exc:
        return fail(str(exc))
    asyncio.create_task(hub.news.refresh())
    return reply(dict(res, ok=True))


@routes.post("/api/news/test")
async def news_test(request):
    hub = request.app[HUB]
    body = await request.json()
    return reply(await hub.news.test_feed(str(body.get("url", "")).strip()))


@routes.get("/api/news/article")
async def news_article(request):
    hub = request.app[HUB]
    try:
        return reply(dict(await hub.news.article(request.query.get("url", "")), ok=True))
    except PermissionError as exc:
        return fail(str(exc), 403)
    except Exception as exc:  # noqa: BLE001
        return fail(f"Nie udało się pobrać artykułu: {exc}", 502)
