"""Wspolne czesci adresow API: odpowiedzi, tresc zapytania i jedna obsluga bledow."""
from __future__ import annotations

import asyncio
import json
import logging

from aiohttp import web

log = logging.getLogger("domhub.api")
HUB: web.AppKey = web.AppKey("hub", object)


def reply(data, **kw) -> web.Response:
    return web.json_response(data, **kw)


def fail(error, status: int = 400, **extra) -> web.Response:
    """Odmowa z opisem dla czlowieka."""
    return web.json_response({"ok": False, "error": str(error), **extra}, status=status)


async def body_of(request) -> dict:
    """Tresc zapytania; pusta albo zla = {} (zapytania, ktore moga nie miec tresci)."""
    try:
        body = await request.json()
    except ValueError:
        body = {}
    return body if isinstance(body, dict) else {}


@web.middleware
async def safe_api(request, handler):
    """Zle zapytanie (nie JSON, nie obiekt, tekst zamiast liczby) = 400 z opisem, a nie "500 Server got itself in
    trouble". Bledy w kodzie trafiaja z pelnym sladem do logu (hubctl logs)."""
    if not request.path.startswith("/api/"):
        return await handler(request)
    try:
        if request.method in ("POST", "PUT", "DELETE") and request.can_read_body and (await request.read()).strip():
            if not isinstance(await request.json(), dict):
                return fail("Zapytanie musi być obiektem JSON.")
        return await handler(request)
    except web.HTTPException:
        raise
    except json.JSONDecodeError:
        return fail("Zapytanie nie jest poprawnym JSON.")
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        log.warning("API %s %s: zle dane (%s: %s)", request.method, request.path, type(exc).__name__, exc, exc_info=True)
        return fail(f"Niepoprawne dane: {exc}")
    except (asyncio.CancelledError, ConnectionError):
        raise
    except Exception as exc:  # noqa: BLE001
        log.exception("API %s %s", request.method, request.path)
        return fail(f"Błąd usługi: {exc}", 500)
