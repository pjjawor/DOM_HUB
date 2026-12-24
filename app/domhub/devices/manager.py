"""Spis urzadzen (Tuya, LAN, demo): wczytanie, odczyt wszystkich naraz i przelaczanie."""
from __future__ import annotations

import asyncio
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from domhub.devices import lan as lan_devices
from domhub.devices.demo import DemoDevice
from domhub.devices.tuya import TuyaDevice
from domhub.system import updater

log = logging.getLogger("domhub.devices")


class Locked(Exception):
    """Urzadzenie zablokowane w panelu (ustawienia urzadzen) - nie przelaczamy go wcale."""


class DeviceManager:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="tuya")
        self.devices: dict[str, TuyaDevice | DemoDevice] = {}
        self.locks: dict[str, asyncio.Lock] = {}
        self.locked: set[str] = set()      # encje zablokowane w panelu (Hub.apply_prefs)
        self.defaults: dict[str, dict] = {}  # encja -> jasnosc/barwa/kolor po wlaczeniu (Hub.apply_prefs)
        self.on_back = None                # wolane, gdy urzadzenie wraca po braku pradu (Hub.device_back)
        self.demo = False
        self.lan = lan_devices.LanStore(Path((cfg.get("update") or updater.UPDATE_DEFAULTS)["state_dir"]) / "lan_devices.json")
        self.load()

    def load(self):
        path = Path(self.cfg["tuya"]["devices_file"])
        overrides = self.cfg.get("devices", {})
        self.devices.clear()
        raw_list = []
        if path.exists():
            try:
                raw_list = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001
                log.error("Nie moge wczytac %s: %s", path, exc)
        for raw in raw_list:
            if not isinstance(raw, dict) or not raw.get("id") or not raw.get("key"):
                continue
            if raw.get("sub"):  # urzadzenia Zigbee za bramka - nieobslugiwane lokalnie
                continue
            dev = TuyaDevice(raw, overrides.get(raw["id"], {}),
                             updatedps=bool(self.cfg["tuya"].get("updatedps", True)))
            self.devices[dev.id] = dev
        self.devices.update(self.lan.build(overrides))     # Shelly, WLED, Tasmota, WiZ
        self.demo = not self.devices
        if self.demo:
            log.warning("Brak urzadzen w %s - tryb demo", path)
            for d in (DemoDevice("demo1", "Lampa sufitowa", "Pokój", "bulb"),
                      DemoDevice("demo2", "Lampka biurko", "Pokój", "bulb"),
                      DemoDevice("demo3", "Lodówka", "Kuchnia", "switch"),
                      DemoDevice("demo4", "Komputer", "Pokój", "switch"),
                      DemoDevice("demo5", "Mikrofala", "Kuchnia", "switch")):
                self.devices[d.id] = d
        self.locks = {i: asyncio.Lock() for i in self.devices}
        log.info("Urzadzenia: %d%s", len(self.devices), " (demo)" if self.demo else "")

    def entities(self) -> list[dict]:
        out = []
        for dev in self.devices.values():
            out.extend(dev.entities())
        return out

    async def _run(self, fn, *args):
        return await asyncio.get_running_loop().run_in_executor(self.pool, fn, *args)

    async def poll_all(self):
        async def one(dev):
            async with self.locks[dev.id]:
                await self._run(dev.poll)
            self.check_back(dev)
        await asyncio.gather(*(one(d) for d in list(self.devices.values())))

    async def set(self, entity_id: str, on=None, brightness=None, temp=None, color=None):
        dev = self.devices.get(entity_id.split(":", 1)[0])
        if dev is None:
            raise KeyError(entity_id)
        if entity_id in self.locked:
            name = next((e["name"] for e in dev.entities() if e["id"] == entity_id), entity_id)
            raise Locked(f"{name} jest zablokowane w panelu")
        async with self.locks[dev.id]:
            d = self.defaults.get(entity_id)
            if d and on is True and brightness is None and temp is None and color is None:
                cur = next((e for e in dev.entities() if e["id"] == entity_id), None)
                if cur is not None and not cur.get("on"):     # wlaczenie zgaszonej: od razu ustawienie domyslne
                    brightness, temp, color = d.get("brightness"), d.get("temp"), d.get("color")
            values = dev.command(entity_id, on=on, brightness=brightness, temp=temp, color=color)
            if values:
                await self._run(dev.write, values)

    def check_back(self, dev):
        """Urzadzenie widziane juz wczesniej wraca po przerwie (np. wlaczony prad przelacznikiem)."""
        online = bool(getattr(dev, "online", False))
        was = getattr(dev, "_was_online", None)
        dev._was_online = online
        if online and was is False and self.on_back:
            self.on_back(dev)

    async def set_many(self, entity_ids, on=None, brightness=None, temp=None, color=None) -> list[str]:
        results = await asyncio.gather(
            *(self.set(e, on=on, brightness=brightness, temp=temp, color=color) for e in entity_ids),
            return_exceptions=True)
        return [str(r) for r in results if isinstance(r, Exception)]
