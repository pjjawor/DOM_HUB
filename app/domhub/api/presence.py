"""Obecnosc w domu: ustawienia, sprawdzenie, szukanie telefonu w sieci."""
from __future__ import annotations

import asyncio
import logging
import socket

from aiohttp import web

from domhub.api.http import fail, HUB, reply
from domhub.home import presence
from domhub.system import remote

log = logging.getLogger("domhub.api")
routes = web.RouteTableDef()


@routes.get("/api/presence")
async def presence_get(request):
    hub = request.app[HUB]
    return reply(hub.occupancy.info())


@routes.put("/api/presence")
async def presence_put(request):
    hub = request.app[HUB]
    try:
        hub.occupancy.save(await request.json())
    except (ValueError, TypeError) as exc:
        return fail(str(exc))
    st = await hub.occupancy.tick(probe=False)
    if not st["home"] and hub.cfg["screen"].get("away_off", True) and hub.screen.backlight.mode != "off":
        await hub.occupancy.changed(st)
    return reply(hub.occupancy.info())


@routes.post("/api/presence/touch")
async def presence_touch(request):
    hub = request.app[HUB]
    if hub.remote.is_remote(request):
        return reply({"ok": True})
    was = hub.presence.state.get("home", True)
    hub.occupancy.interaction()
    if not was:                      # dotyk pierwszy zauwazyl powrot: powitanie i automatyzacje jak przy telefonie
        await hub.occupancy.tick(probe=False)
    return reply({"ok": True})


@routes.post("/api/presence/check")
async def presence_check(request):
    hub = request.app[HUB]
    await hub.occupancy.tick()
    return reply(hub.occupancy.info())


@routes.get("/api/presence/network")
async def presence_network(request):
    """Urzadzenia w sieci domowej (do wyboru telefonu): szturchniecie podsieci, potem tablica ARP."""
    hub = request.app[HUB]
    nb = hub.presence.nb
    nb.poke(presence.subnet_hosts(hub.ip))
    await asyncio.sleep(hub.presence.scan_wait)
    tuya_ips = {getattr(d, "ip", None) for d in hub.devices.devices.values()}
    rows = []
    for r in await nb.table():
        if r["mac"] and r["state"] not in ("FAILED", "INCOMPLETE"):
            rows.append({"ip": r["ip"], "mac": r["mac"], "state": r["state"], "tuya": r["ip"] in tuya_ips,
                         "random": presence.is_random_mac(r["mac"])})
    loop = asyncio.get_running_loop()

    def name(ip):
        try:
            return socket.gethostbyaddr(ip)[0]
        except OSError:
            return ""
    names = await asyncio.gather(*(asyncio.wait_for(loop.run_in_executor(None, name, x["ip"]), 2)
                                   for x in rows), return_exceptions=True)
    for x, n in zip(rows, names):
        x["name"] = n if isinstance(n, str) else ""
    rows.sort(key=lambda x: (x["tuya"], [int(p) for p in x["ip"].split(".")]))
    return reply({"ok": True, "devices": rows})


@routes.get("/api/presence/whoami")
async def presence_whoami(request):
    """Telefon otwierajacy panel zdalnie: jego adres MAC z tablicy ARP (do "Dodaj ten telefon")."""
    hub = request.app[HUB]
    ip = remote.Remote.client_ip(request)
    if not ip or ip.startswith("127.") or ip == hub.ip:
        return fail("To jest ekran DomHuba, a nie telefon.", 200)
    hub.presence.nb.poke([ip])
    await asyncio.sleep(hub.presence.scan_wait / 2)
    mac = next((r["mac"] for r in await hub.presence.nb.table() if r["ip"] == ip and r["mac"]), "")
    if not mac:
        return reply({"ok": False, "ip": ip, "error": "Nie widzę adresu MAC tego urządzenia "
                                  "(połączenie spoza sieci domowej, np. przez VPN?)."})
    return reply({"ok": True, "ip": ip, "mac": mac, "random": presence.is_random_mac(mac)})
