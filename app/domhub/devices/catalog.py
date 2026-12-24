"""Urzadzenia tak, jak widzi je dom: nazwa i pokoj z ustawien, ochrona, moc i identyfikator w bazie pradu."""
from __future__ import annotations

from domhub.devices import lan as lan_devices


class Catalog:
    def __init__(self, hub):
        self.hub = hub

    def product_of(self, dev_id: str) -> str:
        return getattr(self.hub.devices.devices.get(dev_id), "product", "")

    def has_meter(self, dev_id: str) -> bool:
        dev = self.hub.devices.devices.get(dev_id)
        if isinstance(dev, lan_devices.LanDevice):
            return bool(dev.meters)
        if dev is None or not hasattr(dev, "dps"):
            return False
        tuya_src = next((s for s in (self.hub.energy.sources if self.hub.energy else []) if s.name == "tuya"), None)
        if tuya_src is None:
            return False
        return dev.id in tuya_src.meters or tuya_src.is_meter(dev)

    def _apply_names(self, e: dict):
        p = self.hub.prefs.data.get(e["id"]) or {}
        if p.get("name"):
            e["name"] = p["name"]
        if p.get("room") is not None and p.get("room") != "":
            e["room"] = p["room"]

    def entities(self) -> list[dict]:
        ents = self.hub.devices.entities()
        for e in ents:
            self._apply_names(e)
            e["protect"] = self.hub.prefs.protect_of(e)
            p = self.hub.prefs.data.get(e["id"]) or {}
            if e["kind"] == "bulb":
                e["default"] = p.get("default")
                e["default_power"] = bool(p.get("default_power"))
        if self.hub.energy:
            for e in ents:
                uid = e.get("uid") or f"tuya:{e['device']}"
                lv = self.hub.energy.live.get(uid)
                if lv:
                    e["power_w"] = lv["power_w"] if lv["ok"] else None
                # identyfikator w bazie pradu; urzadzenia bez licznika (zarowki) maja szacunek "szac:"
                e["uid"] = uid if lv or f"szac:{e['id']}" not in self.hub.energy.live else f"szac:{e['id']}"
        return ents

    def power_of(self, uid: str):
        if not self.hub.energy:
            return None
        lv = self.hub.energy.live.get(uid) or self.hub.energy.live.get(f"tuya:{uid}")
        return lv["power_w"] if lv and lv.get("ok") else None

    def lights_on(self) -> list[str]:
        return [e["name"] for e in self.hub.devices.entities() if e["kind"] == "bulb" and e.get("on") and e.get("online")]

    def name_of(self, uid: str) -> str:
        if self.hub.energy and uid in self.hub.energy.live:
            return self.hub.energy.live[uid]["name"]
        dev = self.hub.devices.devices.get(uid.split(":", 1)[-1])
        return dev.name if dev else uid

    def uid_map(self) -> dict[str, str]:
        """encja panelu -> identyfikator w bazie pradu (Tuya, Shelly albo szacunek zarowki)."""
        return {e["id"]: e["uid"] for e in self.entities() if e.get("uid")}

    def plugs_online(self) -> int | None:
        plugs = [e for e in self.hub.devices.entities() if e["kind"] != "bulb"]
        return sum(1 for e in plugs if e.get("online")) if plugs and not self.hub.devices.demo else None
