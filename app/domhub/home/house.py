"""Dom oczami automatyzacji: to, co automations.py moze sprawdzic i zrobic (jedyne polaczenie z reszta uslugi)."""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime

from domhub.home import automations

log = logging.getLogger("domhub.house")


DAYS_FULL = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]


class House:
    def __init__(self, hub):
        self.hub = hub
        self.sleep = asyncio.sleep                # testy: bez czekania
        self.entities, self.broadcast = hub.catalog.entities, hub.broadcast

    def sun(self) -> tuple[str, str]:
        d = ((self.hub.weather.data or {}).get("days") or [{}])[0]
        return d.get("sunrise") or "", d.get("sunset") or ""

    def _power_uid(self, id_: str) -> str:
        if not self.hub.energy or id_ in self.hub.energy.live:
            return id_
        return next((e.get("uid") or "" for e in self.hub.catalog.entities() if e["id"] == id_), "") or f"tuya:{id_}"

    def power(self, id_: str):
        if not self.hub.energy:
            return None
        if id_ == "total":
            return self.hub.energy.brief()["power_w"]
        lv = self.hub.energy.live.get(self._power_uid(id_))
        return lv["power_w"] if lv and lv.get("ok") else None

    def power_name(self, id_: str) -> str:
        if id_ == "total":
            return "cały dom"
        lv = self.hub.energy.live.get(self._power_uid(id_)) if self.hub.energy else None
        return (lv or {}).get("name") or next((e["name"] for e in self.hub.catalog.entities() if e["id"] == id_), "urządzenie")

    def sensor(self, sid: str, measure: str):
        return self.hub.sensors.get(sid, measure)

    def sensor_name(self, sid: str) -> str:
        return self.hub.sensors.name(sid) if sid in self.hub.sensors.live or sid in self.hub.sensors.cfg else ""

    def weather_value(self, key: str):
        w = self.hub.weather.data or {}
        if key == "rain":
            return ((w.get("days") or [{}])[0]).get("rain")
        return (w.get("air") or {}).get("aqi") if key == "aqi" else w.get(key)

    def is_home(self) -> bool:
        return bool(self.hub.presence.state.get("home", True))

    def away_minutes(self) -> int:
        p = self.hub.presence
        if not self.is_home():
            return max(0, round((time.time() - (p.left_at or time.time())) / 60))
        return int(p.last_away.get("minutes") or 0)

    async def set_many(self, ids, **kw) -> list[str]:
        err = await self.hub.devices.set_many(ids, **kw)
        await self.hub.broadcast()
        return err

    def fill(self, text: str) -> str:
        """{godzina}, {pogoda}, {nieobecnosc}... w tekstach automatyzacji."""
        if "{" not in str(text):
            return text
        w, now = self.hub.weather.data or {}, datetime.now()
        days = w.get("days") or []
        rain = (days[0].get("rain") if days else None)
        tm = days[1] if len(days) > 1 else None
        n = len([x for x in self.hub.lists.data["zakupy"] if not x["done"]])
        h = now.hour
        vals = {"godzina": f"{h}:{now.minute:02d}", "dzien": DAYS_FULL[now.weekday()], "data": f"{now.day}.{now.month:02d}",
                "powitanie": "Dzień dobry!" if 4 <= h < 18 else "Dobry wieczór!",
                "nieobecnosc": automations.minutes_text(self.away_minutes()), "temp": str(w.get("temp", "?")), "pogoda": str(w.get("desc") or "brak danych o pogodzie").lower(),
                "deszcz": "" if rain is None else f"Szansa opadów {rain}%." if rain >= 50 else "Raczej bez deszczu.",
                "pogoda_jutro": f"od {tm['min']} do {tm['max']} stopni, {(tm.get('desc') or '').lower()}".rstrip(", ") if tm else "bez prognozy",
                "moc": str(round(self.hub.energy.brief()["power_w"])) if self.hub.energy else "?", "zakupy": f"{n} rzeczy" if n else "nic"}
        for k, v in vals.items():
            text = text.replace("{" + k + "}", v)
        return " ".join(text.split())

    async def auto_notify(self, text: str):
        await self.hub.notify(text, "info")

    async def auto_action(self, a: dict):
        t = a["type"]
        if t == "say":
            if a["where"] in ("phone", "both"):
                self.hub.kiosk.spoken = {"text": a["text"], "ts": time.time()}
                await self.hub.broadcast()
            if a["where"] in ("home", "both"):
                if self.hub.sound.quiet() and not a.get("loud"):
                    log.info("Automatyzacja: cicha godzina, nie mowie %r", a["text"])
                elif self.hub.cfg["sound"].get("voice", True):
                    await self.hub.voice.say(a["text"])
        elif t == "banner":
            mins = int(a.get("minutes", automations.BANNER_MINUTES))
            self.hub.greeting.banner = {"title": a["title"], "text": a["text"], "ts": time.time(), "until": time.time() + mins * 60 if mins else self.hub.greeting._until()}
            if self.hub.screen.backlight.mode == "dim":
                self.hub.screen.dim()                    # noc: zgaszony wygaszacz pokazuje powitanie
            asyncio.get_running_loop().call_later(max(0.0, self.hub.greeting.banner["until"] - time.time()) + 0.3, self.hub.greeting.end, self.hub.greeting.banner)
            await self.hub.broadcast()
        elif t == "notify":
            await self.hub.notify(a["text"], "info")
        elif t == "screen":
            if a["op"] == "wake":
                self.hub.screen.wake()
            await self.hub.kiosk.do(a["op"])
        elif t == "page":
            await self.hub.kiosk.do("page", page=a["page"])
        elif t == "timer":
            self.hub.timers.add(a["minutes"] * 60, a.get("label") or "Minutnik")
            await self.hub.broadcast()
        elif t == "command":
            await self.hub.dialog.handle_text(a["text"], speak=False)
