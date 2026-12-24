"""Prad: pomiary, szacunki, koszty i raport tygodniowy."""
from __future__ import annotations

import logging
import time

from aiohttp import web

from domhub.api.http import body_of, fail, HUB, reply
from domhub.energy import estimates

log = logging.getLogger("domhub.api")
routes = web.RouteTableDef()


@routes.post("/api/costs/refresh")
async def costs_refresh(request):
    hub = request.app[HUB]
    return reply(await hub.costs.refresh())


def no_energy():
    return fail("kolektor pradu wylaczony (sprawdz [energy] i logi)", 503)


def est_view(hub):
    now = time.time()
    devs = []
    for e, c in hub.est_source.device_rows():
        p = None
        if c["on"]:
            p = estimates.bulb_power(float(c["w"]), e) if e["kind"] == "bulb" else (float(c["w"]) if e.get("online") and e.get("on") else 0.0)
        devs.append({"id": e["id"], "name": e["name"], "kind": e["kind"], "on": c["on"], "w": c["w"], "hint": c["hint"],
                     "custom": c["custom"], "power_w": p, "online": bool(e.get("online")), "lit": bool(e.get("on"))})
    man = []
    for m in hub.estimates.manual():
        u = hub.estimates.running(m["id"], now) if m["type"] == "use" else None
        man.append(dict(m, until=u, power_w=hub.estimates.manual_power(m, u) if m.get("active", True) else 0.0))
    return {"ok": True, "devices": devs, "manual": man, "presets": estimates.PRESETS,
            "energy": bool(hub.energy), "suffix": estimates.SUFFIX.strip()}


async def est_do(hub, fn, *args):
    try:
        res = fn(*args)
    except ValueError as exc:
        return fail(str(exc))
    await hub.broadcast()
    out = est_view(hub)
    if isinstance(res, dict):
        out["item"] = res
    return reply(out)


@routes.get("/api/estimates")
async def est_get(request):
    hub = request.app[HUB]
    return reply(est_view(hub))


@routes.put("/api/estimates/device")
async def est_device(request):
    hub = request.app[HUB]
    b = await body_of(request)
    ent = next((e for e in hub.catalog.entities() if e["id"] == str(b.get("id"))), None)
    if not ent:
        return fail("Nie ma takiego urządzenia", 404)
    return await est_do(hub, hub.estimates.set_device, ent["id"], b.get("on"), b.get("w"))


@routes.post("/api/estimates/manual")
async def est_manual(request):
    hub = request.app[HUB]
    return await est_do(hub, hub.estimates.upsert, await body_of(request))


@routes.post("/api/estimates/manual/delete")
async def est_delete(request):
    hub = request.app[HUB]
    return await est_do(hub, hub.estimates.delete, str((await body_of(request)).get("id") or ""))


@routes.post("/api/estimates/run")
async def est_run(request):
    hub = request.app[HUB]
    b = await body_of(request)
    return await est_do(hub, hub.estimates.run, str(b.get("id") or ""), b.get("op", "start") == "start")


@routes.get("/api/energy/status")
async def energy_status(request):
    hub = request.app[HUB]
    if not hub.energy:
        return no_energy()
    return reply(dict(await hub.energy.status(), ok=True))


@routes.post("/api/energy/send")
async def energy_send(request):
    hub = request.app[HUB]
    if not hub.energy:
        return no_energy()
    return reply(dict(await hub.energy.sync(), ok=True))


@routes.post("/api/energy/rebuild")
async def energy_rebuild(request):
    hub = request.app[HUB]
    if not hub.energy:
        return no_energy()
    return reply(dict(await hub.energy.rebuild(), ok=True))


def range_args(request):
    q = request.query
    now = int(time.time())
    return q.get("id", ""), int(q.get("from", now - 3600)), int(q.get("to", now + 1))


@routes.get("/api/energy/samples")
async def energy_samples(request):
    hub = request.app[HUB]
    if not hub.energy:
        return no_energy()
    uid, frm, to = range_args(request)
    rows = await hub.energy.samples(uid, frm, to)
    return reply({"ok": True, "id": uid, "columns": ["ts", "ok", "p", "v", "sw"],
                              "rows": rows})


@routes.get("/api/energy/buckets")
async def energy_buckets(request):
    hub = request.app[HUB]
    if not hub.energy:
        return no_energy()
    uid, frm, to = range_args(request)
    kind = "h" if request.query.get("kind") == "h" else "m"
    rows = await hub.energy.buckets(kind, uid, frm, to)
    return reply({"ok": True, "id": uid, "kind": kind,
                              "columns": ["start", "wh", "avg_w", "max_w", "on_s", "cover_s"],
                              "rows": rows})


@routes.get("/api/energy/summary")
async def energy_summary(request):
    hub = request.app[HUB]
    if not hub.energy:
        return no_energy()
    return reply(dict(await hub.energy.summary(), ok=True))


@routes.get("/api/energy/total")
async def energy_total(request):
    hub = request.app[HUB]
    if not hub.energy:
        return no_energy()
    _, frm, to = range_args(request)
    kind = "h" if request.query.get("kind") == "h" else "m"
    rows = await hub.energy.series_total(kind, frm, to)
    return reply({"ok": True, "kind": kind, "columns": ["start", "avg_w", "wh"], "rows": rows})


# raport tygodniowy
@routes.get("/api/report")
async def report_get(request):
    hub = request.app[HUB]
    return reply({"ok": True, "items": hub.reports.items, "energy": bool(hub.energy)})


@routes.post("/api/report/seen")
async def report_seen(request):
    hub = request.app[HUB]
    hub.reports.mark()
    await hub.care.attention_tick()
    return reply({"ok": True})
