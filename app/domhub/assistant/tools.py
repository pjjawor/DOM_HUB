"""Narzedzia modelu jezykowego (opis dla modelu: llm.TOOLS). Jedno narzedzie = jedna metoda."""
from __future__ import annotations

import asyncio
import re

from domhub.assistant import llm as assistant
from domhub.home import automations

LIST_OPS = {"dodaj": "add", "pokaz": "read", "skresl": "done", "wyczysc": "clear"}
NO_METER = {"blad": "pomiar prądu wyłączony"}


class Tools:
    def __init__(self, hub):
        self.hub = hub
        self.by_name = {"uruchom_scene": self.scene, "lista": self.lists, "lista_urzadzen": self.devices, "ustaw_urzadzenie": self.set_device,
                        "zuzycie_pradu": self.usage, "koszt_pradu": self.cost, "minutnik": self.timer}

    async def call(self, name: str, args: dict) -> dict:
        if name not in self.by_name:
            raise ValueError(f"nieznane narzędzie {name}")
        return await self.by_name[name](args)

    async def live_call(self, name: str, args: dict) -> dict:
        """Narzedzia w Gemini Live. Potwierdzenie "tak" przychodzi transkrypcja - czasem chwile po wywolaniu."""
        args = assistant.clean_args(name, args)
        confirm = self.hub.confirm
        if name == "ustaw_urzadzenie" and confirm.pending:
            for _ in range(15):
                if confirm.last_user[1] > confirm.pending["since"]:
                    break
                await asyncio.sleep(0.1)
        return await self.call(name, args)

    async def scene(self, args: dict) -> dict:
        want, scenes = automations.norm_text(str(args.get("nazwa") or "")), self.hub.auto.scenes
        s = next((x for x in scenes if automations.norm_text(x["name"]) == want or x["id"] == args.get("nazwa")), None)
        if not s:
            return {"ok": False, "blad": "nie ma takiej sceny", "sceny": [x["name"] for x in scenes]}
        return await self.hub.auto.run_scene(s["id"], "asystent")

    async def lists(self, args: dict) -> dict:
        op = LIST_OPS.get(str(args.get("operacja")), "read")
        items = [str(x) for x in args.get("pozycje") or [] if str(x).strip()]
        if op in ("add", "done") and not items:
            return {"ok": False, "blad": "podaj pozycje"}
        which = "zadania" if args.get("lista") == "zadania" else "zakupy"
        return {"ok": True, "wynik": await self.hub.answers.shopping({"op": op, "list": which, "items": items})}

    async def devices(self, _) -> dict:
        return {"urzadzenia": [{"id": e["id"], "nazwa": e["name"], "pokoj": e["room"], "rodzaj": e["kind"], "wlaczone": e["on"],
                                "zablokowane": e["protect"] == "lock", "moc_w": e.get("power_w")} for e in self.hub.catalog.entities()]}

    @staticmethod
    def _when(args: dict) -> dict | None:
        if args.get("za_minut"):
            return {"after": max(60, int(float(args["za_minut"]) * 60))}
        if re.fullmatch(r"\d{1,2}:\d{2}", str(args.get("o_godzinie") or "")):
            hh, mm = (int(x) for x in args["o_godzinie"].split(":"))
            return {"at": (hh, mm)} if hh < 24 and mm < 60 else None
        return None

    async def set_device(self, args: dict) -> dict:
        hub, eid, on = self.hub, args.get("id"), args.get("on")
        ent = next((e for e in hub.catalog.entities() if e["id"] == eid), None)
        if not ent:
            return {"ok": False, "blad": f"nie ma urządzenia o id {eid}"}
        if eid in hub.devices.locked:
            return {"ok": False, "bledy": ["urządzenie zablokowane w panelu"]}
        when = self._when(args)
        if when:
            args = dict(args, when=when)
        ask = hub.confirm.to_ask([eid], on, later=bool(when))
        if ask and not hub.confirm.by_user([eid], on):
            question = hub.confirm.ask(ask, args)
            return {"ok": False, "wymaga_potwierdzenia": True,
                    "polecenie": f"Nic nie zmieniono. Zapytaj użytkownika dokładnie: {question} "
                                 "i poczekaj na odpowiedź. Nie wołaj tego narzędzia ponownie, zanim powie „tak”."}
        if ask:
            hub.confirm.pending = None
        if when:
            out = hub.timers.schedule([eid], ent["name"], args, when)
            await hub.broadcast()
            return {"ok": True, "zaplanowano": out}
        err = await hub.devices.set_many([eid], on=on, brightness=args.get("brightness"), temp=args.get("temp"), color=args.get("color"))
        await hub.broadcast()
        return {"ok": not err, "bledy": err}

    def _energy(self) -> assistant.Energy | None:
        en = self.hub.energy
        return assistant.Energy(en, en.tz, self.hub.catalog.uid_map()) if en else None

    async def usage(self, args: dict) -> dict:
        en = self._energy()
        if not en:
            return NO_METER
        if args.get("okres") == "now":
            return await en.power(args.get("ids") or [])
        return await en.kwh(args.get("ids") or [], args.get("okres", "today"))

    async def cost(self, args: dict) -> dict:
        en = self._energy()
        return await en.cost(args.get("ids") or [], args.get("okres", "month")) if en else NO_METER

    async def timer(self, args: dict) -> dict:
        t = self.hub.timers.add(int(args["sekundy"]), str(args.get("nazwa") or "Minutnik"))
        await self.hub.broadcast()
        return {"ok": True, "id": t["id"]}
