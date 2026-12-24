"""Urzadzenia Tuya odnajduja sie same: nowy adres IP z rozgloszen, nowe urzadzenia i klucze z chmury."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path

from domhub.devices import tuya_cloud
from domhub.devices.tuya import TuyaDevice
from domhub.storage import write_private_with_backup

log = logging.getLogger("domhub.finder")


class DeviceFinder:
    def __init__(self, hub):
        self.hub = hub
        self._adopting: set[str] = set()
        # automatyczne dodawanie: nieznane ID w sieci / zly klucz -> chmura Tuya sama (tuya_cloud.auto_ready)
        self.auto_tried: dict[str, float] = {}       # id -> kiedy probowano (6 h przerwy dla tego samego)
        self._auto_task: asyncio.Task | None = None
        self._auto_last = 0.0
        self._auto_err_told = 0.0
        self.auto_delay = 5.0                         # sekundy: chmura i siec dostaja chwile po sparowaniu
        self._ips_task: asyncio.Task | None = None

    def missing(self) -> bool:
        return any(isinstance(d, TuyaDevice) and not d.online and not d.key_error
                   for d in self.hub.devices.devices.values())

    def seen(self, dev_id: str, ip: str, version: str = ""):
        """Rozgloszenie urzadzenia (wywolywane w petli zdarzen, nawet co kilka sekund - musi byc lekkie)."""
        dev = self.hub.devices.devices.get(dev_id)
        if dev is None:
            self.auto_add(dev_id)                      # nowe urzadzenie sparowane w aplikacji Tuya Smart?
            return
        if not isinstance(dev, TuyaDevice) or dev_id in self._adopting:
            return
        moved = ip != dev.ip
        wake = not dev.online and time.monotonic() - dev.woken > 15
        if moved or wake:
            self._adopting.add(dev_id)
            asyncio.get_running_loop().create_task(self._adopt(dev, ip, version))

    AUTO_RETRY_SAME = 6 * 3600        # to samo nieznane ID (np. urzadzenie z innego konta) - nie czesciej

    AUTO_MIN_GAP = 120                # zapytania do chmury Tuya (darmowy limit) - nie czesciej niz co 2 min

    def auto_add(self, reason: str):
        """Nieznane urzadzenie w sieci albo zly klucz: zaplanuj szukanie w chmurze (z ograniczeniami)."""
        now = time.time()
        if now - self.auto_tried.get(reason, 0) < self.AUTO_RETRY_SAME:
            return
        if self._auto_task and not self._auto_task.done():
            return
        if not self.hub.tuya.auto_ready():
            return
        self.auto_tried[reason] = now
        delay = max(self.auto_delay, self.AUTO_MIN_GAP - (now - self._auto_last))
        self._auto_task = asyncio.get_running_loop().create_task(self._auto_sync(delay, reason))

    def check_key_errors(self):
        for dev in list(self.hub.devices.devices.values()):
            if getattr(dev, "key_error", False):     # sparowane ponownie w aplikacji -> nowy klucz z chmury
                self.auto_add("klucz:" + dev.id)

    async def _auto_sync(self, delay: float, reason: str):
        await asyncio.sleep(delay)
        self._auto_last = time.time()
        log.info("Automatyczne dodawanie: szukam w chmurze Tuya (%s)", reason)
        try:
            res = await self.hub.devices._run(self.hub.tuya.sync, "")
        except tuya_cloud.TuyaCloudError as exc:
            log.warning("Automatyczne dodawanie: %s", exc)
            if exc.code in ("busy", "password", "setup"):       # trwa reczne szukanie / opcje wylaczono
                return
            if time.time() - self._auto_err_told > 86400:      # o bledzie chmury mow raz na dobe
                self._auto_err_told = time.time()
                await self.hub.notify("Automatyczne dodawanie urządzeń: " + str(exc), "err")
            return
        except Exception:  # noqa: BLE001
            log.exception("Automatyczne dodawanie")
            return
        if res.get("changed"):
            await self.reload()
        added = [a["name"] for a in res.get("added", [])]
        if added:
            await self.hub.notify("➕ Dodano: " + ", ".join(added) + ". Nazwę i pokój zmienisz w ⚙ → „Nazwy, pokoje i ochrona”.", "info")
        elif res.get("updated"):
            await self.hub.notify("🔑 Odświeżono klucze: " + ", ".join(res["updated"]), "info")
        log.info("Automatyczne dodawanie: dodano %d, odswiezono %d", len(added), len(res.get("updated", [])))

    async def reload(self):
        """devices.json od nowa: ustawienia uzytkownika, adresy uslyszane w sieci i pierwszy odczyt."""
        self.hub.devices.load()
        self.hub.prefs.apply()
        self.apply_heard()
        await self.hub.devices.poll_all()
        await self.hub.broadcast()

    def scan_with_heard(self, scan):
        """Szukanie w sieci uzupelnione o to, co slyszal nasluch (odpowiedzi 3.5 trafiaja tylko do jednego gniazda)."""
        def run(devices, seconds=10):
            found = scan(devices, seconds)
            for dev_id, info in self.hub.discovery.recent().items():
                found.setdefault(dev_id, info)
            return found
        return run

    def after_poll(self):
        """Po kazdym odczycie: zle klucze i wersje protokolu znalezione proba."""
        self.check_key_errors()
        found = [d for d in self.hub.devices.devices.values() if getattr(d, "version_found", False)]
        for d in found:
            d.version_found = False
        if found:
            self.schedule_ip_save()

    def flush(self):
        """Zatrzymanie uslugi: nowe adresy nie moga przepasc przy restarcie."""
        if self._ips_task and not self._ips_task.done():
            self._ips_task.cancel()
            try:
                self.save_ips()
            except Exception:  # noqa: BLE001
                log.exception("Zapis adresow urzadzen")

    def apply_heard(self):
        """Po wczytaniu devices.json od nowa: od razu adresy uslyszane w sieci."""
        if self.hub.discovery:
            for dev_id, info in self.hub.discovery.recent().items():
                self.seen(dev_id, info["ip"], info["version"])

    async def _adopt(self, dev: TuyaDevice, ip: str, version: str):
        try:
            lock = self.hub.devices.locks.get(dev.id)
            if lock is None or self.hub.devices.devices.get(dev.id) is not dev:
                return
            async with lock:
                old = dev.ip
                changed = dev.set_address(ip, version)
                if changed:
                    log.info("Tuya %s: nowy adres %s -> %s (z rozgloszenia)", dev.name, old or "-", ip)
                    self.schedule_ip_save()
                if changed or not dev.online:        # nowy adres albo powrot pradu: sprawdz od razu
                    was = dev.online
                    dev.woken = time.monotonic()
                    await self.hub.devices._run(dev.poll)
                    self.hub.devices.check_back(dev)
                    if dev.online and not was:
                        log.info("Tuya %s: znow odpowiada", dev.name)
            if changed or dev.online:
                await self.hub.broadcast()
        except Exception:  # noqa: BLE001
            log.exception("Tuya %s: obsluga rozgloszenia", dev.name)
        finally:
            self._adopting.discard(dev.id)

    def schedule_ip_save(self, delay: float = 10):
        if self._ips_task is None or self._ips_task.done():
            async def later():
                await asyncio.sleep(delay)
                await self.hub.devices._run(self.save_ips)
            self._ips_task = asyncio.get_running_loop().create_task(later())

    def save_ips(self) -> int:
        """Adresy (i wersje protokolu) z pamieci do devices.json; klucze i reszta pliku bez zmian."""
        path = Path(self.hub.cfg["tuya"]["devices_file"])
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            log.warning("Nie zapisuje adresow urzadzen: %s", exc)
            return 0
        if not isinstance(data, list):
            return 0
        n = 0
        for e in data:
            dev = self.hub.devices.devices.get(e.get("id")) if isinstance(e, dict) else None
            if not isinstance(dev, TuyaDevice) or not dev.ip:
                continue
            ver = f"{dev.version:.1f}"
            if e.get("ip") != dev.ip:
                e["ip"] = dev.ip
                n += 1
            if str(e.get("version") or "") not in ("", ver):
                e["version"] = ver
                n += 1
        if n:
            write_private_with_backup(path, data)
            log.info("Zapisano nowe adresy urzadzen w %s", path)
        return n
