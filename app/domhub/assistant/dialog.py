"""Rozmowa: tekst polecenia -> haslo automatyzacji, polecenie lokalne albo model -> odpowiedz glosem lub na ekranie."""
from __future__ import annotations

import logging
from datetime import datetime

from domhub.assistant import intents
from domhub.assistant.answers import NO_DEVICE, NOT_UNDERSTOOD
from domhub.home.house import DAYS_FULL

log = logging.getLogger("domhub.dialog")


class Dialog:
    def __init__(self, hub):
        self.hub = hub

    async def handle_text(self, text: str, speak: bool = True) -> str:
        """Glowna sciezka: tekst polecenia -> akcja -> odpowiedz. Gdy trwa dluzej, mowi "chwileczke"."""
        text = (text or "").strip()
        log.info("Polecenie: %r", text)
        voice = self.hub.voice
        self.hub.confirm.heard(text)
        await voice.update(state="thinking", heard=text)
        voice.interim_said, voice.speak_now = False, speak
        try:
            reply = await self._answer(text, speak) if text else ""
        except Exception as exc:  # noqa: BLE001
            log.exception("Blad obslugi polecenia")
            reply = f"Wystąpił błąd: {exc}"
        await self.hub.broadcast()
        await voice.deliver(reply, speak)
        return reply

    async def _answer(self, text: str, speak: bool) -> str:
        reply = await self.hub.confirm.reply(text)
        if reply is not None:
            return reply
        said = self.hub.auto.voice(text)          # haslo automatyzacji albo sceny ("dobranoc")
        if said:
            return await self._voice_rule(said, text, speak)
        cfg, llm_only = self.hub.cfg["assistant"], self.hub.cfg["assistant"].get("route") == "llm_only"
        local_only = self.hub.voice.engine() == "local"
        if llm_only and not local_only and self.hub.llm.provider() in ("claude", "gemini"):
            work = self.llm_first(text)
        else:
            work = self.hub.answers.run(intents.parse(text, self.hub.catalog.entities()), text, use_llm=not local_only)
        # model odpowiada zwykle w 2-3 s - "chwileczke" tylko przy dluzszym
        return await self.hub.voice.with_interim(work, max(float(cfg["interim_seconds"]), 3.0 if llm_only else 0.0))

    async def _voice_rule(self, item: dict, text: str, speak: bool) -> str:
        source, scene = f"głos: „{text}”", "when" not in item
        ok = (await self.hub.auto.run_scene(item["id"], source))["ok"] if scene else self.hub.auto.fire(item, source)
        if not ok:
            return f"{item['name']}: warunki nie są teraz spełnione."
        talks = any(a["type"] == "say" and a["where"] != "phone" for a in item["do"])
        return "" if talks and speak else f"Dobrze: {item['name']}."

    async def llm_first(self, text: str) -> str:
        """Tryb "wszystko model" (np. tylko Gemini): odpowiada model z narzedziami (swiatla, zuzycie, koszty,
        minutnik). Gdy model nie odpowie (brak internetu, limit, klucz), polecenie wykonuje parser lokalny."""
        reply = await self.hub.llm.ask(text, self.llm_context())
        if reply and not self.hub.llm.last_failed:
            return reply
        log.warning("Model nie odpowiedzial (%s) - polecenie lokalnie", reply)
        local = await self.hub.answers.run(intents.parse(text, self.hub.catalog.entities()), text, use_llm=False)
        if local and local not in (NOT_UNDERSTOOD, NO_DEVICE):
            return local
        return reply or local

    def llm_context(self) -> str:
        e = self.hub.energy.brief() if self.hub.energy else {}
        now = datetime.now()
        devs = "\n".join(
            f'- id="{x["id"]}" {x["name"]} ({x["kind"]}{", " + x["room"] if x["room"] else ""}): '
            f'{"włączone" if x["on"] else "wyłączone"}'
            + (" ZABLOKOWANE" if x["protect"] == "lock" else "")
            + ("" if x.get("online", True) else " NIE ODPOWIADA")
            + (f', {x["power_w"]} W' if x.get("power_w") is not None else "") for x in self.hub.catalog.entities())
        return (f"Teraz: {DAYS_FULL[now.weekday()]} {now:%Y-%m-%d %H:%M} (Poznań). Pogoda: {self.hub.weather.spoken()} "
                f"Moc całego domu teraz: {e.get('power_w', 'brak pomiaru')} W.\nUrządzenia:\n{devs}" + self._llm_extra())

    def _llm_extra(self) -> str:
        sens = "; ".join(f"{s['name']}: " + ", ".join(s["text"].values()) for s in self.hub.sensors.list() if s["online"] and s["text"])
        scenes = ", ".join(s["name"] for s in self.hub.auto.scenes)
        return (f"\nObecność (jedyne źródło, nie wnioskuj z włączonych urządzeń): {self.hub.occupancy.text()}"
                + (f"\n{self.hub.imgw.spoken()}" if self.hub.imgw.current() else "") + f"\nCo wymaga uwagi: {self.hub.attention.spoken()}"
                + (f"\nCzujniki: {sens}" if sens else "") + (f"\nSceny (narzędzie uruchom_scene): {scenes}" if scenes else ""))
