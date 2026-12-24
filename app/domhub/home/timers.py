"""Minutniki i polecenia na pozniej ("za 10 minut zgas", "wlacz na 15 minut"): w usludze, wiec dzialaja po przeladowaniu panelu."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime, timedelta
from pathlib import Path

from domhub.home import automations
from domhub.storage import write_json

log = logging.getLogger("domhub.timers")


class Timers:
    """Minutniki i jednorazowe polecenia "za 10 minut...". Zapisane na dysku: restart uslugi albo aktualizacja nie gubi
    "wylacz piekarnik za 30 minut" (po starcie spozniona akcja wykonuje sie od razu)."""
    LATE_OFF = 12 * 3600           # spoznione wylaczenie: zawsze (do 12 h)
    LATE_OTHER = 10 * 60           # spoznione wlaczenie / scena / mowa: tylko, gdy przerwa byla krotka
    REFRESH = 10                   # co tyle sekund pelny stan do paneli (sekundy panel odlicza sam)

    def __init__(self, hub: "Hub", path: Path | None = None):
        self.hub = hub
        self.path = path
        self.items: dict[str, dict] = {}
        self.seq = 0
        self.load()

    def load(self):
        if not self.path:
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        now = time.time()
        for t in data if isinstance(data, list) else []:
            try:
                item = {"id": str(t["id"]), "label": str(t["label"])[:60], "duration": int(t["duration"]), "end": float(t["end"]),
                        "paused": bool(t.get("paused")), "left": float(t.get("left") or 0),
                        "action": t["action"] if isinstance(t.get("action"), dict) else None}
            except (KeyError, TypeError, ValueError):
                continue
            if not item["paused"] and item["end"] < now:
                late = now - item["end"]
                if late > (self.LATE_OFF if self.turns_off(item["action"]) else self.LATE_OTHER):
                    log.warning("Minutnik %s: minal %d min temu, gdy usluga nie dzialala - pomijam", item["label"], late // 60)
                    continue
            self.items[item["id"]] = item
            num = item["id"][1:]
            self.seq = max(self.seq, int(num) if num.isdigit() else 0)

    @staticmethod
    def turns_off(action: dict | None) -> bool:
        return bool(action) and action.get("on") is False

    def save(self):
        if not self.path:
            return
        try:
            write_json(self.path, list(self.items.values()), indent=None)
        except OSError as exc:
            log.warning("Minutniki: nie zapisano (%s)", exc)

    def list(self) -> list[dict]:
        now = time.time()
        out = []
        for t in self.items.values():
            left = t["left"] if t["paused"] else max(0.0, t["end"] - now)
            out.append({"id": t["id"], "label": t["label"], "duration": t["duration"],
                        "remaining": round(left), "paused": t["paused"], "action": t.get("action")})
        return sorted(out, key=lambda x: x["remaining"])

    def add(self, seconds: int, label: str = "", action: dict | None = None) -> dict:
        seconds = max(1, min(24 * 3600, int(seconds)))
        self.seq += 1
        tid = f"t{self.seq}"
        self.items[tid] = {"id": tid, "label": (label or "Minutnik")[:60], "duration": seconds,
                           "end": time.time() + seconds, "paused": False, "left": seconds,
                           "action": action if isinstance(action, dict) else None}
        self.save()
        return self.items[tid]

    def pause(self, tid: str):
        t = self.items[tid]
        if not t["paused"]:
            t["left"], t["paused"] = max(0.0, t["end"] - time.time()), True
            self.save()

    def resume(self, tid: str):
        t = self.items[tid]
        if t["paused"]:
            t["end"], t["paused"] = time.time() + t["left"], False
            self.save()

    def cancel(self, tid: str):
        if self.items.pop(tid, None):
            self.save()

    async def loop(self):
        sent = 0.0
        while True:
            await asyncio.sleep(1)
            now = time.time()
            due = [t for t in self.items.values() if not t["paused"] and t["end"] <= now]
            for t in due:
                self.items.pop(t["id"], None)
                self.save()
                try:
                    await self.done(t)
                except Exception:  # noqa: BLE001  (jeden zly minutnik nie zatrzymuje pozostalych)
                    log.exception("Minutnik %s", t["label"])
            if due or (self.items and now - sent >= self.REFRESH):
                sent = now
                await self.hub.broadcast()

    async def done(self, t: dict):
        act = t.get("action") or {}
        msg = f"{t['label']}: koniec."
        if act.get("type") == "device" and act.get("id"):
            err = await self.hub.devices.set_many([act["id"]], on=bool(act.get("on", False)))
            name = next((e["name"] for e in self.hub.devices.entities() if e["id"] == act["id"]), act["id"])
            msg += f" {name} {'włączone' if act.get('on') else 'wyłączone'}." if not err else f" Nie udało się przełączyć: {name}."
        elif act.get("type") == "set" and act.get("ids"):        # "za 10 minut zgas swiatlo", "wlacz na 15 minut"
            err = await self.hub.devices.set_many(act["ids"], **{k: act[k] for k in ("on", "brightness", "temp", "color") if k in act})
            names = ", ".join(e["name"] for e in self.hub.catalog.entities() if e["id"] in act["ids"])
            verb = "Wyłączone" if act.get("on") is False else "Włączone"
            log.info("Zaplanowane: %s %s%s", verb.lower(), names, f" - bledy: {err}" if err else "")
            await self.hub.notify(f"⏰ {verb}: {names}." if not err else f"⏰ {names}: nie odpowiada, spróbuj jeszcze raz.", "info" if not err else "err")
            return
        log.info("Minutnik %s zakonczony", t["label"])
        await self.hub.notify(msg, "timer")
        asyncio.create_task(self.hub.sound.beep("timer"))

    @staticmethod
    def when_seconds(when: dict, now: datetime | None = None) -> tuple[int, str]:
        """-> (za ile sekund, tekst po polsku)."""
        if "after" in when:
            m = round(when["after"] / 60)
            return int(when["after"]), "za " + (automations.minutes_text(m) if when["after"] >= 60 else f"{when['after']} sekund")
        now = now or datetime.now()
        h, mi = when["at"]
        at = now.replace(hour=h, minute=mi, second=0, microsecond=0)
        if at <= now:
            at += timedelta(days=1)
        return max(1, round((at - now).total_seconds())), f"o {h}:{mi:02d}"

    def schedule(self, ids: list[str], names: str, args: dict, when: dict) -> str:
        sec, txt = self.when_seconds(when)
        kw = {k: args[k] for k in ("on", "brightness", "temp", "color") if args.get(k) is not None}
        verb = "wyłączę" if kw.get("on") is False else "włączę" if kw.get("on") else "ustawię"
        self.hub.timers.add(sec, f"{'Wyłącz' if kw.get('on') is False else 'Włącz'}: {names}"[:60], {"type": "set", "ids": list(ids), **kw})
        return f"Dobrze, {txt} {verb} {names}."

    def after_on(self, ids: list[str], names: str, seconds: int) -> str:
        self.hub.timers.add(seconds, f"Wyłącz: {names}"[:60], {"type": "set", "ids": list(ids), "on": False})
        return f"Dobrze, włączone na {automations.minutes_text(round(seconds / 60))}."
