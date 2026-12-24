"""Opieka nad domem i samym DomHubem: petle baterii, ostrzezen, "Na teraz", kopii ustawien i raportu."""
from __future__ import annotations

import asyncio
import logging
import time

from domhub.care import attention, now
from domhub.screen.panel import validate_panel

log = logging.getLogger("domhub.care")


class CareService:
    def __init__(self, hub):
        self.hub = hub
        self.delays = {"backup": 180, "report": 90, "imgw": 5}      # s po starcie (testy: 0)
        self._usage_at = 0.0

    def loops(self):
        return self.battery_loop(), self.imgw_loop(), self.attention_loop(), self.backup_loop(), self.report_loop()

    def drive(self, payload: dict):
        return self.hub.tuya.keys_call(payload) if self.hub.tuya.keys_ready() else None

    async def battery_loop(self):
        while True:
            try:
                await self.battery_tick()
            except Exception:  # noqa: BLE001
                log.exception("Bateria")
            await asyncio.sleep(self.hub.battery.TICK)

    async def battery_tick(self):
        old = self.hub.battery.line()
        events = await asyncio.get_running_loop().run_in_executor(None, self.hub.battery.tick)
        for e in events:
            log.info("Zasilanie: %s", self.hub.battery.event_text(e))
            await self.hub.notify(("🔋 " if e["type"] == "lost" else "⚡ ") + self.hub.battery.event_text(e), "err" if e["type"] == "lost" else "info")
        if events or old != self.hub.battery.line():
            await self.attention_tick()

    async def imgw_loop(self):
        await asyncio.sleep(self.delays["imgw"])
        while True:
            good = True
            try:
                good = await self.hub.imgw.refresh(self.hub.session)
                await self.attention_tick()
            except Exception:  # noqa: BLE001
                log.exception("Ostrzezenia IMGW")
            await asyncio.sleep(self.hub.imgw.EVERY if good else self.hub.imgw.RETRY)

    async def attention_loop(self):
        await asyncio.sleep(30)
        while True:
            try:
                if self.hub.energy and time.time() - self._usage_at > 1800:
                    self._usage_at = time.time()
                    end = int(time.time())
                    rows, names = await self.hub.energy.hours(end - 9 * 86400, end)
                    self.hub.attention.usage_items = attention.usage(rows, names, end)
                await self.attention_tick()
            except Exception:  # noqa: BLE001
                log.exception("Na teraz")
            await asyncio.sleep(20)

    async def backup_loop(self):
        await asyncio.sleep(self.delays["backup"])
        while True:
            try:
                await self.backup_run()
            except Exception:  # noqa: BLE001
                log.exception("Kopia ustawien")
            await asyncio.sleep(86400 if self.hub.backup.meta.get("drive") != "error" else 3 * 3600)

    async def backup_run(self, force: bool = False) -> dict:
        return await asyncio.get_running_loop().run_in_executor(None, self.hub.backup.run, force)

    async def report_loop(self):
        await asyncio.sleep(self.delays["report"])
        while True:
            try:
                await self.report_run()
            except Exception:  # noqa: BLE001
                log.exception("Raport tygodniowy")
            await asyncio.sleep(1800)

    async def report_run(self) -> bool:
        if not self.hub.energy:
            return False
        cost = (lambda a, b: self.hub.energy.sheet_cost(a, b, [])) if self.hub.energy.sheet["configured"] else None
        changed = await self.hub.reports.update(self.hub.energy.hours, cost)
        if changed:
            await self.attention_tick()
        return changed

    def now_sources(self) -> list[dict]:
        return now.collect(self.hub)

    async def attention_tick(self):
        before = self.hub.attention.brief()
        tell = self.hub.attention.update(self.now_sources())
        for i in tell[:3]:
            await self.hub.notify(f"{i['icon']} {i['title']}. {i['text']}".strip(), "err" if i["level"] == "bad" else "info")
        if not tell and before != self.hub.attention.brief():
            await self.hub.broadcast()

    def state(self) -> dict:
        r = self.hub.reports.latest()
        return {"now": self.hub.attention.brief(), "battery": self.hub.battery.brief(), "warnings": self.hub.imgw.brief(),
                "backup": {"at": self.hub.backup.meta.get("at", 0), "drive": self.hub.backup.meta.get("drive", "off")},
                "report": {k: r[k] for k in ("id", "title", "kwh", "zl", "pct", "days")} if r else None}

    def restart_later(self):
        """Restart uslugi po przywroceniu ustawien (najpierw odpowiedz, potem restart). Testy podmieniaja."""
        asyncio.create_task(self.hub.commands.run("restart"))

    async def restore(self, data: dict) -> dict:
        res = await asyncio.get_running_loop().run_in_executor(
            None, lambda: self.hub.backup.restore(data, self.hub.config.write, validate_panel))
        # to, co w pamieci, tez od razu nowe - zaden zapis przed restartem nie moze przywrocic starego
        self.hub.prefs.load()
        for x in (self.hub.auto, self.hub.estimates, self.hub.sensors, self.hub.rotation, self.hub.lists):
            x.load()
        self.restart_later()
        return dict(res, ok=True)
