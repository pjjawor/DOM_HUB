"""Urzadzenia LAN bez chmury (Shelly, WLED, Tasmota, WiZ): dodawanie znalezionych i szukanie po zmianie adresu."""
from __future__ import annotations

import asyncio
import logging
import time

from domhub.devices import lan as lan_devices, scanner
from domhub.home import presence

log = logging.getLogger("domhub.lan")


class LanService:
    def __init__(self, hub):
        self.hub = hub
        self.scanner = scanner.Scanner(hub.cfg.get("lan"), neighbors=lambda: hub.presence.nb, local_ip=lambda: hub.ip, on_found=self.found)
        self.told: set[str] = set()                   # o tych juz bylo powiadomienie
        self._seek_at = 0.0

    def start(self) -> list:
        """Petle do uruchomienia (nic, gdy [lan] enabled = false)."""
        self.scanner.loop = asyncio.get_running_loop()
        if not self.scanner.cfg.get("enabled", True):
            return []
        self.scanner.loop.run_in_executor(None, self.scanner.start)
        return [self.loop()]

    def list(self) -> list:
        return [d for d in self.hub.devices.devices.values() if isinstance(d, lan_devices.LanDevice)]

    async def found(self, host: str, info: dict):
        """Skaner rozpoznal urzadzenie: znane -> nowy adres, nowe Shelly -> dodaj samo, reszta -> powiadomienie."""
        store = self.hub.devices.lan
        if store.find(info["id"]):
            if store.moved(info["id"], host):
                dev = self.hub.devices.devices.get(info["id"])
                if dev is not None:
                    log.info("%s: nowy adres %s", dev.name, host)
                    dev.host = host
                    await self._poll(dev)
            return
        if info["id"] in store.ignored or info["id"] in self.told:
            return
        self.told.add(info["id"])
        if info["driver"] in (self.scanner.cfg.get("auto_add") or []) and not info.get("auth"):
            await self.add(host, info)
            await self.hub.notify(f"➕ Dodano: {info['name']}. Nazwę i pokój zmienisz, przytrzymując kafel.", "info")
        else:
            await self.hub.notify(f"💡 Znaleziono {info['name']} ({lan_devices.DRIVERS[info['driver']]}). Dodasz w ⚙ → „Szukaj w domu”.", "info")

    async def _poll(self, dev):
        async with self.hub.devices.locks[dev.id]:
            await self.hub.devices._run(dev.poll)
        await self.hub.broadcast()

    async def add(self, host: str, info: dict, name: str = "", room: str = "", password: str = "") -> dict:
        self.hub.devices.lan.add(info, host, name, room, password)
        if self.hub.devices.demo:                       # pierwsze prawdziwe urzadzenie konczy tryb demo
            self.hub.devices.load()
            self.hub.prefs.apply()
        else:
            dev = self.hub.devices.lan.build(self.hub.cfg.get("devices"))[info["id"]]
            self.hub.devices.devices[dev.id] = dev
            self.hub.devices.locks.setdefault(dev.id, asyncio.Lock())
        dev = self.hub.devices.devices[info["id"]]
        await self._poll(dev)
        return {"ok": dev.online, "id": dev.id, "name": dev.name, "error": dev.error}

    async def loop(self):
        """Urzadzenie LAN nie odpowiada -> poszukaj go po adresie MAC (router mogl dac mu nowy adres IP)."""
        await asyncio.sleep(20)
        for h in self.scanner.cfg.get("hosts") or []:
            await self.scanner.check(str(h))
        while True:
            try:
                lost = [d for d in self.list() if not d.online and d.raw.get("mac")]
                if lost and time.time() - self._seek_at > 110:
                    self._seek_at = time.time()
                    await self.seek(lost)
            except Exception:  # noqa: BLE001
                log.exception("Szukanie urzadzen LAN")
            await asyncio.sleep(30)

    async def seek(self, lost):
        nb = self.hub.presence.nb
        nb.poke(presence.subnet_hosts(self.hub.ip))
        await asyncio.sleep(self.hub.presence.scan_wait)
        by_mac = {r["mac"].replace(":", ""): r["ip"] for r in await nb.table() if r["mac"] and r["state"] not in ("FAILED", "INCOMPLETE")}
        for d in lost:
            ip = by_mac.get(str(d.raw["mac"]).lower())
            if ip and ip != d.ip:
                await self.scanner.check(ip)
