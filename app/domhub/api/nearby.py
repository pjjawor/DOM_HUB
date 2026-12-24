"""Szukaj w domu: siec, urzadzenia LAN, Bluetooth i czujniki."""
from __future__ import annotations

import asyncio
import logging
import time

from aiohttp import web

from domhub.api.http import body_of, fail, HUB, reply
from domhub.devices import bluetooth, lan as lan_devices

log = logging.getLogger("domhub.api")
routes = web.RouteTableDef()


def known_ips(hub):
    lan = {d.ip: d.name for d in hub.lan.list()}
    tuya = {d.ip: d.name for d in hub.devices.devices.values() if hasattr(d, "dps") and d.ip}
    heard = hub.discovery.recent() if hub.discovery else {}
    return lan, tuya, {k: v for k, v in heard.items() if k not in hub.devices.devices}


def scan_view(hub):
    res = dict(hub.lan.scanner.result)
    lan, _t, _u = known_ips(hub)
    rows = []
    for x in res["rows"]:
        rows.append(dict(x, state="added", name=lan[x["ip"]], desc="już w DomHubie") if x["state"] == "new" and x["ip"] in lan else x)
    return {"ok": True, "net": dict(res, rows=rows, mdns=hub.lan.scanner.problem), "bt": dict(hub.bt.status(), rows=hub.bt.found(time.time() - 600)),
            "lan": [{"id": d.id, "name": d.name, "host": d.host, "driver": lan_devices.DRIVERS[d.driver], "model": d.model, "online": d.online, "error": d.error}
                    for d in hub.lan.list()], "phones": {p["mac"].upper(): p["name"] for p in hub.presence.bt_phones() + hub.presence.bt_watches()}}


@routes.get("/api/scan")
async def scan_get(request):
    hub = request.app[HUB]
    return reply(scan_view(hub))


@routes.post("/api/scan")
async def scan_post(request):
    hub = request.app[HUB]
    what = (await body_of(request)).get("what", "all")
    jobs = []
    if what in ("all", "net"):
        jobs.append(hub.lan.scanner.scan(*known_ips(hub)))
    if what in ("all", "bt"):
        jobs.append(hub.bt.scan())
    out = await asyncio.gather(*jobs, return_exceptions=True)
    for x in out:
        if isinstance(x, Exception) and not isinstance(x, bluetooth.BluetoothError):
            log.error("Szukaj w domu: %r", x)
    return reply(scan_view(hub))


@routes.post("/api/lan/add")
async def lan_add(request):
    hub = request.app[HUB]
    b = await body_of(request)
    try:
        host = lan_devices.valid_host(b.get("host"))
    except ValueError as exc:
        return fail(exc)
    pw = str(b.get("password") or "")
    info = await asyncio.get_running_loop().run_in_executor(None, lan_devices.identify, host, pw)
    if not info:
        return fail("Pod tym adresem nie widzę Shelly, WLED, Tasmoty ani WiZ. Sprawdź adres i czy urządzenie jest w tej samej sieci "
                   "(WiZ: w aplikacji włącz „Allow local communication”).", 404)
    if info["auth"] and not pw:
        return reply({"ok": False, "need_password": True, "error": f"{info['name']} ma ustawione hasło — wpisz je."}, status=401)
    res = await hub.lan.add(host, info, str(b.get("name") or ""), str(b.get("room") or ""), pw)
    if not res["ok"]:
        hub.devices.lan.remove(info["id"])
        hub.devices.lan.ignored = [x for x in hub.devices.lan.ignored if x != info["id"]]
        hub.devices.devices.pop(info["id"], None)
        if not hub.devices.devices:                 # nic innego nie ma: wraca tryb demo
            hub.devices.load()
        await hub.broadcast()
    return reply(res, status=200 if res["ok"] else 502)


@routes.post("/api/lan/remove")
async def lan_remove(request):
    hub = request.app[HUB]
    dev_id = str((await body_of(request)).get("id") or "")
    ok = hub.devices.lan.remove(dev_id)
    if ok:
        hub.devices.devices.pop(dev_id, None)
        if not hub.devices.devices:
            hub.devices.load()
        await hub.broadcast()
    return reply({"ok": ok, "error": "" if ok else "Nie ma takiego urządzenia."}, status=200 if ok else 404)


@routes.post("/api/bluetooth/audio")
async def bt_audio(request):
    hub = request.app[HUB]
    b = await body_of(request)
    try:
        res = await hub.bt.audio(str(b.get("mac") or ""), str(b.get("op") or "connect"))
    except (bluetooth.BluetoothError, asyncio.TimeoutError) as exc:
        return fail(str(exc) or "Urządzenie nie odpowiedziało na czas.", 502)
    if b.get("op", "connect") == "connect":
        asyncio.create_task(hub.sound.apply_volume())
    return reply(res)


@routes.post("/api/bluetooth/test")
async def bt_test(request):
    """Czy telefon/zegarek o tym adresie odpowiada (przed dodaniem do obecnosci)."""
    hub = request.app[HUB]
    mac = bluetooth.norm_mac((await body_of(request)).get("mac"))
    if not mac:
        return fail("Zły adres Bluetooth (6 par znaków, np. A4:5E:60:12:34:56).")
    t0 = time.time()
    res = await asyncio.get_running_loop().run_in_executor(None, hub.presence.bt, mac)
    txt = {"here": "✅ Odpowiada — można używać do wykrywania obecności.", "gone": "Nie odpowiada. Sprawdź adres i czy Bluetooth w telefonie jest włączony.",
           "error": "Bluetooth DomHuba nie działa albo jest zajęty. Spróbuj jeszcze raz; potem hubctl diag."}[res]
    return reply({"ok": res == "here", "result": res, "mac": mac, "text": txt, "seconds": round(time.time() - t0, 1)})


@routes.post("/api/sensors")
async def sensor_post(request):
    hub = request.app[HUB]
    b = await body_of(request)
    sid = str(b.get("id") or "")[:80]
    if not sid:
        return fail("Brak czujnika.")
    if b.get("remove"):
        hub.sensors.remove(sid)
    else:
        hub.sensors.set(sid, {k: b[k] for k in ("name", "room", "hidden", "added") if k in b})
        if b.get("added") and sid.startswith("ble:"):
            d = hub.bt.devices.get(sid[4:])
            if d and d.get("values"):                # od razu z wartosciami ze skanu
                hub.sensors.update(sid, d.get("name") or sid[4:], "ble", {k: v for k, v in d["values"].items() if k != "button"}, rssi=d.get("rssi"))
    await hub.bt.apply()
    await hub.broadcast()
    return reply({"ok": True, "sensors": hub.sensors.list()})
