"""Powitanie na wygaszaczu: napis do dotkniecia albo przez kilka minut."""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta

from domhub.home import automations

BANNER_HOURS = 6


class Greeting:
    def __init__(self, hub):
        self.hub = hub
        self.banner: dict | None = None           # napis na wygaszaczu do pierwszej interakcji

    @staticmethod
    def _until() -> float:
        now = datetime.now()
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        return min(time.time() + BANNER_HOURS * 3600, max(midnight.timestamp(), time.time() + 1800))

    def end(self, b: dict):
        """Minal czas powitania: napis znika, w nocy ekran znowu gasnie."""
        if self.banner is not b:                     # dotyk albo nowszy napis
            return
        self.banner = None
        if self.hub.screen.backlight.mode == "dim":
            self.hub.screen.dim()
        asyncio.get_running_loop().create_task(self.hub.broadcast())

    def info(self) -> dict | None:
        """Powitanie po powrocie do okna "Obecnosc w domu" (to automatyzacja "Witaj w domu"); None = usunieta."""
        r = self.hub.auto.rule(automations.WELCOME_ID)
        b = next((a for a in r["do"] if a["type"] == "banner"), None) if r else None
        return {"enabled": r["enabled"], "minutes": b["minutes"] if b else None} if r else None

    def save(self, d: dict):
        r = self.hub.auto.rule(automations.WELCOME_ID)
        if not r or self.info() == {"enabled": bool(d.get("enabled", r["enabled"])), "minutes": d.get("minutes")}:
            return
        do = [dict(a, minutes=d["minutes"]) if a["type"] == "banner" and d.get("minutes") is not None else a for a in r["do"]]
        self.hub.auto.put_rule(dict(r, enabled=bool(d.get("enabled", r["enabled"])), do=do))

    def now(self) -> dict | None:
        return self.banner if self.banner and self.banner["until"] > time.time() else None
