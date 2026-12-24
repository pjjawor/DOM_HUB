"""Obecnosc w domu: sprawdzanie co chwile, co zrobic z ekranem, ustawienia (wykrywanie: presence.py)."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import datetime

from domhub.energy import estimates
from domhub.home import presence

log = logging.getLogger("domhub.presence")


class Occupancy:
    def __init__(self, hub):
        self.hub = hub

    async def tick(self, probe: bool = True) -> dict:
        was = self.hub.presence.state.get("home", True)
        if probe and (self.hub.presence.phones() or self.hub.presence.bt_phones() or self.hub.presence.bt_watches()):
            await asyncio.gather(self.hub.presence.probe(), self.hub.presence.probe_bt())
        st = self.hub.presence.evaluate()
        if st["home"] != was:
            await self.changed(st)
        return st

    async def changed(self, st: dict):
        sc = self.hub.cfg["screen"]
        if not st["home"]:
            log.info("Obecnosc: nikogo nie ma (%s)", "; ".join(st.get("away_reasons") or []))
            if sc.get("away_off", True) and self.hub.screen.backlight.mode != "off":
                self.hub.screen.sleep()
        else:
            log.info("Obecnosc: ktos jest (%s)", "; ".join(st.get("reasons") or []))
            arrive = "dark" if st.get("quiet") else sc.get("arrive", "saver")     # krotkie wyjscie: ekran czeka na dotyk
            if self.hub.screen.backlight.mode == "off" and sc.get("away_off", True):
                if arrive == "panel":
                    self.hub.screen.wake()
                elif arrive == "saver":
                    self.hub.screen.dim()
        await self.hub.broadcast()
        await self.announce(st)

    async def loop(self):
        await asyncio.sleep(15)
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001
                log.exception("presence_loop")
            await asyncio.sleep(max(10, int(self.hub.cfg["presence"].get("probe_seconds", 30))))

    def info(self) -> dict:
        pc = self.hub.cfg["presence"]
        devs = []
        if self.hub.energy:
            for uid, lv in sorted(self.hub.energy.live.items(), key=lambda x: x[1]["name"]):
                if lv.get("source") != estimates.SOURCE:
                    devs.append({"id": uid, "name": lv["name"], "power_w": lv["power_w"] if lv["ok"] else None})
        chosen = {d["id"]: d["watts"] for d in presence.parse_devices(pc.get("devices"))}
        for d in devs:
            d["watts"] = chosen.get(d["id"])
        return {"ok": True, "state": self.hub.presence.evaluate(), "enabled": bool(pc.get("enabled", True)),
                "phones": self.hub.presence.phone_status(), "bt": self.hub.presence.bt_status(), "watch_hours": float(pc.get("watch_hours", 3)),
                "motion": bool(pc.get("motion", True)), "motion_now": self.motion_now(), "away_minutes": int(pc.get("away_minutes", 15)),
                "touch_minutes": int(pc.get("touch_minutes", 30)), "lights": bool(pc.get("lights")),
                "schedule": self.hub.presence.schedule(), "devices": devs, "greet": self.hub.greeting.info(),
                "screen": {k: self.hub.cfg["screen"].get(k) for k in ("away_off", "arrive", "saver_minutes", "off_method")}}

    def save(self, body: dict) -> dict:
        new: dict = {}
        if "enabled" in body:
            new["enabled"] = bool(body["enabled"])
        for k in ("lights", "motion"):
            if k in body:
                new[k] = bool(body[k])
        if "watch_hours" in body:
            new["watch_hours"] = max(1, min(48, int(float(body["watch_hours"]))))
        for k, what in (("bt_phones", "telefonu"), ("bt_watches", "zegarka")):
            if k in body:
                lines = []
                for p in body[k] or []:
                    mac = presence.norm_mac(p.get("mac", "")) if isinstance(p, dict) else ""
                    if not mac:
                        raise ValueError(f"Zły adres Bluetooth {what} (6 par znaków, np. A4:5E:60:12:34:56).")
                    lines.append(re.sub(r"[|\"\n]", " ", str(p.get("name") or "Telefon")).strip()[:30] + "|" + mac)
                new[k] = [f"{p['name']}|{p['mac']}" for p in presence.parse_phones(lines)]
        gaps = presence.parse_gaps(self.hub.cfg["presence"].get("greet_gap"))
        for p in [p for k in ("phones", "bt_phones", "bt_watches") for p in body.get(k) or [] if isinstance(p, dict) and p.get("gap") is not None]:
            gaps.update(presence.parse_gaps([f"{p.get('mac', '')}|{p['gap']}"]))
        for k, lo, hi in (("away_minutes", 3, 240), ("touch_minutes", 1, 240)):
            if k in body:
                new[k] = max(lo, min(hi, int(body[k])))
        if "phones" in body:
            lines = []
            for p in body["phones"] or []:
                mac = presence.norm_mac(p.get("mac", "")) if isinstance(p, dict) else ""
                if not mac:
                    raise ValueError("Zły adres MAC telefonu (6 par znaków, np. a4:5e:60:12:34:56).")
                name = re.sub(r"[|\"\n]", " ", str(p.get("name") or "Telefon")).strip()[:30] or "Telefon"
                lines.append(f"{name}|{mac}")
            new["phones"] = [f"{p['name']}|{p['mac']}" for p in presence.parse_phones(lines)]
        if "devices" in body:
            new["devices"] = [f"{d['id']}|{d['watts']:g}" for d in presence.parse_devices(
                [f"{d.get('id')}|{d.get('watts', 20)}" for d in body["devices"] or [] if isinstance(d, dict)])]
        if "schedule" in body:
            rules = []
            for r in body["schedule"] or []:
                days = sorted({int(x) for x in (r.get("days") or []) if str(x).isdigit() and 1 <= int(x) <= 7})
                name = re.sub(r"[|\"\n]", " ", str(r.get("name") or "")).strip()[:24]
                line = ",".join(str(x) for x in days) + f" {r.get('start', '')}-{r.get('end', '')}" + (f"|{name}" if name else "")
                parsed = presence.parse_schedule([line])
                if not parsed:
                    raise ValueError("Harmonogram: wybierz dni i dwie różne godziny (GG:MM).")
                rules.append(presence.schedule_text(parsed[0]))
            new["schedule"] = rules
        kept = {p["mac"] for k in ("phones", "bt_phones", "bt_watches")
                for p in presence.parse_phones(new.get(k, self.hub.cfg["presence"].get(k)))}
        gaps = [f"{m}|{v}" for m, v in gaps.items() if m in kept]
        if gaps != list(self.hub.cfg["presence"].get("greet_gap") or []):
            new["greet_gap"] = gaps
        self.hub.config.write("presence", new)
        if isinstance(body.get("greet"), dict):
            self.hub.greeting.save(body["greet"])
        scr = {k: v for k, v in (body.get("screen") or {}).items() if k in ("away_off", "arrive")}
        if scr:
            self.hub.settings.save({"screen": scr})
        return self.info()

    def text(self) -> str:
        """Odpowiedz na "czy ktos jest w domu" (Mochi, kontekst modelu): to, co wie presence.py, bez zgadywania."""
        st = self.hub.presence.state
        if not st.get("configured"):
            return "Nie wiem, czy ktoś jest w domu, bo wykrywanie obecności nie jest ustawione."
        if st.get("home", True):
            why = st.get("reasons") or []
            return f"Ktoś jest w domu: {why[0]}." if why else "Zakładam, że ktoś jest w domu, ale nie mam świeżego sygnału."
        t = datetime.fromtimestamp(self.hub.presence.left_at or st.get("since") or time.time())
        days = (datetime.now().date() - t.date()).days
        when = "" if days == 0 else "wczoraj, od " if days == 1 else f"{t.day}.{t.month:02d}, od "
        return f"Nikogo nie ma w domu od {when}{t.hour}:{t.minute:02d}."

    def interaction(self, kind: str = "touch"):
        """Ktos dotknal ekranu, otworzyl panel z telefonu albo mowi do Mochi: napis znika, "pierwszy dotyk po ..." rusza."""
        p = self.hub.presence
        idle = (time.time() - (p.last_touch or p.started or time.time())) / 60
        if kind != "remote":                         # panel otwarty zdalnie nie znaczy, ze ktos jest w domu
            p.touch()
        shown = self.hub.greeting.banner is not None and time.time() - self.hub.greeting.banner["ts"] > 3
        if shown:
            self.hub.greeting.banner = None
        loop = asyncio.get_running_loop()
        if kind == "touch":
            loop.create_task(self.hub.auto.event("touch", idle_minutes=idle))
        if shown:
            loop.create_task(self.hub.broadcast())

    async def announce(self, st: dict):
        """Po zmianie "ktos jest / nikogo": wyzwalacze "wraca do domu" i "wszyscy wyszli"."""
        if st["home"]:
            la = self.hub.presence.last_away
            await self.hub.auto.event("arrive", minutes=la.get("minutes", 0), window=la.get("window", ""), gap=la.get("gap", 0), gap_ok=la.get("gap_ok", True))
        else:
            await self.hub.auto.event("leave")

    def motion_now(self) -> list[str]:
        """Czujniki, ktore teraz widza czlowieka (obecnosc mmWave albo ruch w ostatnich 5 min)."""
        out, now = [], time.time()
        for s in self.hub.sensors.list():
            v, tm = s["values"], (self.hub.sensors.live.get(s["id"]) or {}).get("times", {})
            if s["online"] and (v.get("occupancy") is True or (v.get("motion") is True and now - tm.get("motion", 0) < 300)):
                out.append(s["name"])
        return out
