"""Polecenia rozpoznane lokalnie (intents.py) -> dzialanie i odpowiedz po polsku. Jeden rodzaj polecenia = jedna metoda."""
from __future__ import annotations

import logging
from datetime import datetime

from domhub.assistant import llm as assistant
from domhub.energy import report
from domhub.home.lists import LIST_TITLES

log = logging.getLogger("domhub.dialog")
NOT_UNDERSTOOD = "Nie zrozumiałem polecenia."
NO_DEVICE = "Nie znalazłem takiego urządzenia."


class Answers:
    def __init__(self, hub):
        self.hub = hub
        self.by_kind = {"silent": self.silent, "negated": self.negated, "list": self.shopping, "time": self.clock, "weather": self.weather,
                        "warnings": self.warnings, "attention": self.attention, "report": self.weekly, "presence": self.presence,
                        "energy": self.energy, "timer": self.timer, "state": self.state, "status": self.status}

    async def run(self, intent: dict, text: str, use_llm: bool = True) -> str:
        kind = intent["kind"]
        if kind in self.by_kind:
            return await self.by_kind[kind](intent)
        if kind == "lights" and intent["targets"]:
            return await self.lights(intent)
        if use_llm and self.hub.llm.provider() in ("claude", "gemini"):
            return await self.hub.llm.ask(text, self.hub.dialog.llm_context()) or NOT_UNDERSTOOD
        return NO_DEVICE if kind == "lights" else NOT_UNDERSTOOD

    async def silent(self, _) -> str:
        return ""

    async def negated(self, _) -> str:
        return "Dobrze, niczego nie zmieniam."

    async def clock(self, _) -> str:
        now = datetime.now()
        return f"Jest {now.hour}:{now.minute:02d}."

    async def weather(self, _) -> str:
        return f"{self.hub.weather.spoken()} {self.hub.imgw.spoken()}".strip()

    async def warnings(self, _) -> str:
        return self.hub.imgw.spoken() or "Nie ma teraz ostrzeżeń pogodowych."

    async def attention(self, _) -> str:
        return self.hub.attention.spoken()

    async def weekly(self, _) -> str:
        self.hub.reports.mark()
        return report.spoken(self.hub.reports.latest())

    async def presence(self, _) -> str:
        return self.hub.occupancy.text()

    async def energy(self, intent: dict) -> str:
        names = {e["id"]: e["name"] for e in self.hub.catalog.entities()}
        if intent["metric"] == "cost":
            await self.hub.voice.interim("Chwileczkę, sprawdzam koszty w arkuszu.")
        en = self.hub.energy
        return await assistant.Energy(en, en.tz if en else None, self.hub.catalog.uid_map()).answer(intent, names)

    async def timer(self, intent: dict) -> str:
        self.hub.timers.add(int(intent["seconds"]), "Minutnik")
        await self.hub.broadcast()
        m, sec = divmod(int(intent["seconds"]), 60)
        return f"Minutnik na {m} min{f' {sec} s' if sec else ''} uruchomiony." if m else f"Minutnik na {sec} sekund."

    async def state(self, intent: dict) -> str:
        """"Czy komputer jest wylaczony": sama odpowiedz, bez przelaczania."""
        ents = [e for e in self.hub.catalog.entities() if e["id"] in intent["targets"]]
        groups = [("Włączone", [e["name"] for e in ents if e.get("online", True) and e["on"]]),
                  ("Wyłączone", [e["name"] for e in ents if e.get("online", True) and not e["on"]]),
                  ("Nie odpowiada", [e["name"] for e in ents if not e.get("online", True)])]
        return " ".join(f"{k}: {', '.join(v)}." for k, v in groups if v)

    async def status(self, intent: dict) -> str:
        """"Co jest wlaczone" / "co jest wylaczone"."""
        want = intent.get("on") is not False
        names = [e["name"] for e in self.hub.catalog.entities() if bool(e["on"]) == want]
        if not names:
            return "Wszystko jest wyłączone." if want else "Wszystko jest włączone."
        return ("Włączone: " if want else "Wyłączone: ") + ", ".join(names) + "."

    async def lights(self, intent: dict) -> str:
        hub = self.hub
        targets = [t for t in intent["targets"] if t not in hub.devices.locked]
        if not targets:
            return "To urządzenie jest zablokowane w panelu."
        when, args = intent.get("when"), {k: intent.get(k) for k in ("on", "brightness", "temp", "color")}
        later = bool(when) and "for" not in when
        ask = hub.confirm.to_ask(targets, intent.get("on"), later)
        if ask:
            return hub.confirm.ask(ask, dict(args, **({"when": when} if when else {})))
        names = ", ".join(e["name"] for e in hub.catalog.entities() if e["id"] in targets)
        if later:
            out = hub.timers.schedule(targets, names, args, when)
            await hub.broadcast()
            return out
        errors = await self._dim_by(targets, intent["delta"]) if intent.get("delta") else await hub.devices.set_many(targets, **args)
        if errors:
            log.warning("Bledy urzadzen: %s", errors)
            return "Część urządzeń nie odpowiada."
        if when and intent.get("on") is not False:
            out = hub.timers.after_on(targets, names, when["for"])
            await hub.broadcast()
            return out
        return "Gotowe."

    async def _dim_by(self, targets, delta: int) -> list[str]:
        """"Jasniej" / "ciemniej": kazda zarowka od swojej obecnej jasnosci."""
        now = {e["id"]: e.get("brightness") or 50 for e in self.hub.devices.entities()}
        errors = []
        for t in targets:
            errors += await self.hub.devices.set_many([t], brightness=max(1, min(100, now[t] + delta)))
        return errors

    async def shopping(self, i: dict) -> str:
        """Listy zakupow i zadan: "dodaj mleko do listy zakupow"."""
        lists, name, title = self.hub.lists, i["list"], LIST_TITLES[i["list"]]
        if i["op"] == "add":
            reply = f"Dopisane: {', '.join(lists.add(name, i['items']))}."
        elif i["op"] == "clear":
            lists.op(name, "clear")
            reply = f"{title} jest teraz pusta."
        elif i["op"] == "done":
            it = lists.match(name, i["items"][0])
            if not it:
                return "Nie mam tego na liście."
            lists.op(name, "toggle", it["id"])
            reply = f"Skreślone: {it['text']}."
        else:
            left = [x["text"] for x in lists.data[name] if not x["done"]]
            return f"{title}: {', '.join(left)}." if left else f"{title} jest pusta."
        await self.hub.broadcast()
        return reply
