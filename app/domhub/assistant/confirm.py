"""Potwierdzenie glosem dla urzadzen z ochrona "Pytaj" (piekarnik, mikrofala...): pytanie, potem "tak" albo "nie"."""
from __future__ import annotations

import logging
import re
import time

log = logging.getLogger("domhub.dialog")
WAIT = 45          # tyle sekund czeka pytanie "Czy na pewno...?"


class Confirmations:
    YES = re.compile(r"^\s*(?:tak|no tak|tak tak|tak,? proszę|potwierdzam|zgoda|dobrze|ok|okej|jasne|pewnie|"
                     r"śmiało|zrób to|dawaj|na pewno|oczywiście)\b", re.I)
    NO = re.compile(r"^\s*(?:nie|anuluj|stop|zostaw|nie trzeba|nie rób|nie włączaj|nie wyłączaj|jednak nie|"
                    r"rezygnuję|odwołaj)\b", re.I)

    def __init__(self, hub):
        self.hub = hub
        # {"ids", "args", "name", "verb", "since", "until"} - wykonanie dopiero po "tak" w nastepnej wypowiedzi
        self.pending: dict | None = None
        self.last_user = ("", 0.0)             # ostatnie slowa uzytkownika (tekst, kiedy) - potwierdzenia w Live

    def heard(self, text: str):
        self.last_user = (text, time.time())

    @property
    def waiting(self) -> bool:
        return bool(self.pending and time.time() < self.pending["until"])

    def to_ask(self, entity_ids, on, later: bool = False) -> list[dict]:
        """Urzadzenia, o ktore trzeba zapytac. Teraz: tylko gdy polecenie zmieni stan (jasnosc i barwa nie pytaja).
        Na pozniej: kazde chronione, bo stan za 10 minut moze byc inny."""
        if on is None and not later:
            return []
        return [e for e in self.hub.catalog.entities() if e["id"] in entity_ids and e.get("protect") == "confirm"
                and (later or bool(e.get("on")) != bool(on))]

    def ask(self, ents: list[dict], args: dict) -> str:
        names = ", ".join(e["name"] for e in ents)
        verb = "włączyć" if args.get("on") else "wyłączyć"
        when = args.get("when")
        if when and "for" not in when:
            verb = f"{self.hub.timers.when_seconds(when)[1]} {verb}"
        now = time.time()
        self.pending = {"ids": [e["id"] for e in ents], "args": dict(args), "name": names, "verb": verb, "since": now, "until": now + WAIT}
        log.info("Glos: potwierdzenie - %s %s?", verb, names)
        return f"Czy na pewno {verb} {names}?"

    async def reply(self, text: str) -> str | None:
        """Odpowiedz na czekajace pytanie; None = to nie byla odpowiedz (pytanie przepada)."""
        if self.waiting and self.NO.match(text):
            self.pending = None
            return "Dobrze, zostawiam bez zmian."
        if self.waiting and self.YES.match(text):
            return await self._do_pending()
        self.pending = None
        return None

    async def _do_pending(self) -> str:
        p, self.pending = self.pending, None
        a = p["args"]
        when = a.get("when")
        if when and "for" not in when:
            out = self.hub.timers.schedule(p["ids"], p["name"], a, when)
            await self.hub.broadcast()
            return out
        errors = await self.hub.devices.set_many(p["ids"], on=a.get("on"), brightness=a.get("brightness"),
                                                 temp=a.get("temp"), color=a.get("color"))
        await self.hub.broadcast()
        if errors:
            return "Urządzenie nie odpowiada."
        if when and a.get("on"):
            return self.hub.timers.after_on(p["ids"], p["name"], when["for"])
        return f"Gotowe, {'włączyłam' if a.get('on') else 'wyłączyłam'} {p['name']}."

    def by_user(self, ids, on) -> bool:
        """Live: model wola narzedzie drugi raz - wykonaj tylko, gdy ostatnie slowa uzytkownika (po pytaniu) to "tak"."""
        p = self.pending
        if not self.waiting or set(ids) - set(p["ids"]) or bool(p["args"].get("on")) != bool(on):
            return False
        text, ts = self.last_user
        return ts > p["since"] and bool(self.YES.match(text or "")) and not self.NO.match(text or "")
