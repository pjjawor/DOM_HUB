"""Ustawienia uzytkownika dla urzadzen (device_prefs.json): nazwa, pokoj, ochrona, swiatlo po zapaleniu."""
from __future__ import annotations

import asyncio
import json
import logging

from domhub.devices.light import clean_light

log = logging.getLogger("domhub.devices")


class DevicePrefs:
    def __init__(self, hub):
        self.hub = hub
        self.path = hub.state_dir / "device_prefs.json"
        self.data: dict[str, dict] = {}

    PROTECT = ("none", "confirm", "lock")

    def protect_of(self, e: dict) -> str:
        p = (self.data.get(e["id"]) or {}).get("protect")
        if p in self.PROTECT:
            return p
        return "none" if e["kind"] == "bulb" else "confirm"   # gniazdka: domyslnie pytaj

    def load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.data = data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            self.data = {}
        self.apply()

    def apply(self):
        self.hub.devices.locked = {eid for eid, p in self.data.items() if isinstance(p, dict) and p.get("protect") == "lock"}
        self.hub.devices.defaults = {eid: p["default"] for eid, p in self.data.items()
                                 if isinstance(p, dict) and isinstance(p.get("default"), dict)}
        self.hub.devices.on_back = self.device_back

    def device_back(self, dev):
        """Zarowka wrocila po braku pradu: ustawienie domyslne, jesli wybrano "takze po wlaczeniu pradu"."""
        for e in dev.entities():
            p = self.data.get(e["id"]) or {}
            d = p.get("default")
            if e.get("on") and isinstance(d, dict) and p.get("default_power"):
                log.info("%s: wrocil prad - ustawienie domyslne", e["name"])
                asyncio.get_running_loop().create_task(self._apply_default(e["id"], d))

    async def _apply_default(self, eid: str, d: dict):
        try:
            await self.hub.devices.set(eid, brightness=d.get("brightness"), temp=d.get("temp"), color=d.get("color"))
            await self.hub.broadcast()
        except Exception as exc:  # noqa: BLE001
            log.warning("Ustawienie domyslne %s: %s", eid, exc)

    def save(self, changes: dict) -> dict:
        known = {e["id"] for e in self.hub.devices.entities()}
        for eid, val in (changes or {}).items():
            if eid not in known or not isinstance(val, dict):
                continue
            p = val.get("protect")
            if p in self.PROTECT:
                self.data.setdefault(eid, {})["protect"] = p
            if "default" in val:                  # ustawienie po wlaczeniu (None = jak ostatnio swiecila)
                d = clean_light(val["default"])
                if d:
                    self.data.setdefault(eid, {})["default"] = d
                else:
                    (self.data.get(eid) or {}).pop("default", None)
            if "default_power" in val:
                self.data.setdefault(eid, {})["default_power"] = bool(val["default_power"])
            for k in ("name", "room"):
                if k in val:
                    v = str(val[k] or "").strip()[:40]
                    if v:
                        self.data.setdefault(eid, {})[k] = v
                    else:
                        (self.data.get(eid) or {}).pop(k, None)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)
        self.apply()
        return self.data
