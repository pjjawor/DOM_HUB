"""Automatyzacje, sceny oraz listy zakupow i zadan."""
from __future__ import annotations

import logging

from aiohttp import web

from domhub.api.http import body_of, fail, HUB, reply
from domhub.home.rules import clean_action, clean_list, MAX_ACTIONS

log = logging.getLogger("domhub.api")
routes = web.RouteTableDef()


@routes.get("/api/automations")
async def auto_get(request):
    hub = request.app[HUB]
    return reply(dict(hub.auto.full(), presence=bool(hub.presence.state.get("configured")), quiet=hub.sound.quiet(), voice=bool(hub.cfg["sound"].get("voice", True))))


@routes.post("/api/automations/save")
async def auto_save(request):
    hub = request.app[HUB]
    b = await body_of(request)
    try:
        item = hub.auto.put_scene(b) if b.get("kind") == "scene" else hub.auto.put_rule(b)
    except ValueError as exc:
        return fail(exc)
    await hub.broadcast()
    return reply({"ok": True, "item": item})


@routes.post("/api/automations/{id}/{op}")
async def auto_op(request):
    hub = request.app[HUB]
    iid, op = request.match_info["id"], request.match_info["op"]
    b = await body_of(request)
    res = {"ok": True}
    if op == "delete":
        res["ok"] = hub.auto.delete(iid)
    elif op == "enable":
        res["ok"] = hub.auto.enable(iid, bool(b.get("on", True)))
    elif op == "run":
        rule = hub.auto.rule(iid)
        try:
            res = {"ok": hub.auto.fire(rule, "próba z panelu", force=True), "name": rule["name"]} if rule else await hub.auto.run_scene(iid)
        except ValueError as exc:
            return fail(exc, 404)
    else:
        return fail("Nieznana operacja.")
    await hub.broadcast()
    return reply(res, status=200 if res["ok"] else 404 if op != "run" else 409)


@routes.post("/api/automations/try")
async def auto_try(request):
    """Wyprobowanie akcji z edytora przed zapisaniem."""
    hub = request.app[HUB]
    b = await body_of(request)
    try:
        do = clean_list(b.get("do"), clean_action, "Akcja", MAX_ACTIONS)
    except ValueError as exc:
        return fail(exc)
    do = [dict(a, seconds=min(a["seconds"], 2)) if a["type"] == "wait" else a for a in do]
    err = await hub.auto.run_actions(do)
    return reply({"ok": not err, "error": "; ".join(err)})


@routes.post("/api/lists/{name}")
async def list_post(request):
    hub = request.app[HUB]
    b, name = await body_of(request), request.match_info["name"]
    try:
        if b.get("op", "add") == "add":
            hub.lists.add(name, [x for x in str(b.get("text") or "").split(",")])
        else:
            hub.lists.op(name, str(b["op"]), str(b.get("id") or ""))
    except ValueError as exc:
        return fail(exc)
    await hub.broadcast()
    return reply({"ok": True, "items": hub.lists.data[name]})
