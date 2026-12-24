"""Glos w domu: nasluch, wybor silnika, pytanie -> tekst albo odpowiedz, mowienie."""
from __future__ import annotations

import asyncio
import base64
import logging
import time

from domhub.assistant import llm as assistant
from domhub.voice import audio, engines as voice_engines, live, transcribe, vad, wake
from domhub.voice.speech import VoiceListener

log = logging.getLogger("domhub.voice")


class VoiceService:
    def __init__(self, hub):
        self.hub = hub
        self.listener: VoiceListener | None = None
        self.state = {"state": "off", "heard": "", "said": "", "error": ""}
        self.interim_said, self.speak_now = False, False
        self.audio_block_until = 0.0           # "Jedno zapytanie" nie dziala (internet, limit) -> chwilowo przepisanie
        self.live_block_until = 0.0            # Gemini Live nie dziala -> chwilowo nizszy silnik
        self.live_error = ""
        self.live_url = live.URL                 # testy: atrapa serwera Live

    @property
    def resting(self) -> str:
        """Stan, gdy nic sie nie dzieje: "idle" (nasluch) albo "off"."""
        return "idle" if self.listener else "off"

    @property
    def speaks(self) -> bool:
        return bool(self.hub.cfg["sound"].get("voice", True))

    def block_live(self, seconds: float = 300, why: str | None = None):
        self.live_block_until = time.time() + seconds
        if why is not None:
            self.live_error = why

    def unblock(self):
        """Nowy wybor silnika: zapomnij o przerwach po bledach."""
        self.audio_block_until = self.live_block_until = 0.0
        self.live_error = ""

    def brief(self) -> dict:
        return dict(self.state, engine=self.engine_status(), mic_silent=self.mic_silent())

    async def update(self, **kw):
        self.state.update(kw)
        await self.hub.broadcast()

    async def say(self, text: str):
        if not text:
            return
        await self.update(state="speaking", said=text)
        if self.listener:
            self.listener.muted = True
        try:
            await self.hub.sound.speaker.say(text)
        finally:
            if self.listener:
                await asyncio.sleep(0.3)
                self.listener.muted = False
            await self.update(state=self.resting)

    async def deliver(self, reply: str, speak: bool = True):
        """Gotowa odpowiedz: na glos albo tylko na ekran."""
        if speak and reply and self.speaks:
            await self.say(reply)
        else:
            await self.update(state=self.resting, said=reply)

    async def with_interim(self, work, seconds: float):
        """Wynik pracy; gdy trwa dluzej niz `seconds`, Mochi mowi "chwileczke"."""
        task = asyncio.create_task(work)
        done, _ = await asyncio.wait({task}, timeout=seconds)
        if not done:
            await self.interim("Chwileczkę, sprawdzam.")
        return await task

    async def interim(self, text: str):
        """Krotka odpowiedz w trakcie dluzszego sprawdzania ("Chwileczke, sprawdzam")."""
        if self.interim_said or not self.speak_now:
            return
        self.interim_said = True
        await self.update(state="speaking", said=text)
        if self.speaks:
            await self.hub.sound.speaker.say(text)
        await self.update(state="thinking")

    def engine(self) -> str:
        """Silnik wybrany w ustawieniach (stary zapis stt = "vosk" znaczy "tylko lokalnie")."""
        v = self.hub.cfg["voice"]
        e = str(v.get("engine", "transcribe"))
        if e not in voice_engines.ENGINE_IDS:
            e = "transcribe"
        if str(v.get("stt", "auto")) == "vosk" and e == "transcribe":
            e = "local"
        return e

    def engine_now(self, source: str = "phone") -> str:
        """Silnik, ktory zadziala teraz: wybrany albo nizszy, gdy wybrany nie moze (patrz voice_engines.py)."""
        e = self.engine()
        now = time.time()
        if e == "local":
            return e
        if self.hub.confirm.waiting:
            return "transcribe" if self.hub.stt.enabled() else "local"   # "tak"/"nie" - tekst do sprawdzenia
        if e == "live" and (source != "phone" or not self.hub.cfg["gemini"].get("api_key") or now < self.live_block_until):
            e = "audio"
        if e == "audio" and (not self.hub.llm.audio_ok() or now < self.audio_block_until):
            e = "transcribe"
        if e == "transcribe" and (not self.hub.stt.enabled() or now < self.hub.stt.block_until):
            e = "local"
        return e

    def mic_silent(self) -> bool:
        """Mikrofon DomHuba od 3 minut nie slyszy niczego (martwy albo wyciszony) - podpowiedz w panelu."""
        lis = self.listener
        return bool(lis and hasattr(lis, "silent_for") and lis.silent_for() > 180)

    def engine_status(self) -> dict:
        return {"engine": self.engine(), "now_phone": self.engine_now("phone"), "now_home": self.engine_now("home"),
                "live_error": self.live_error, "pending": self.hub.confirm.waiting}

    async def question(self, pcm: bytes, vosk_text: str, source: str = "phone") -> dict:
        """Wypowiedz po slowie budzacym -> co uslyszal i (silnik "audio") od razu odpowiedz.
        {"q": tekst, "a": odpowiedz albo None (tekst trzeba jeszcze obsluzyc: handle_text), "via": zrodlo}."""
        eng = self.engine_now(source)
        if eng in ("audio", "live") and pcm:
            if not vosk_text and not vad.has_speech(pcm):
                log.info("Glos: w nagraniu nie ma mowy (%s) - nic nie wysylam", vad.analyze(pcm))
                return {"q": "", "a": "", "via": "silence"}
            await self.update(state="thinking", heard="…")
            self.interim_said, self.speak_now = False, source == "home"
            wav = base64.b64encode(transcribe.pcm_to_wav(pcm)).decode("ascii")
            heard, reply = await self.with_interim(self.hub.llm.ask_audio(wav, self.hub.dialog.llm_context()),
                                                   max(3.0, float(self.hub.cfg["assistant"]["interim_seconds"])))
            if not self.hub.llm.last_failed:
                log.info("Polecenie (nagranie, jedno zapytanie): %r -> %r", heard, reply)
                self.hub.confirm.heard(heard)
                await self.update(state=self.resting, heard=heard, said=reply, stt="audio")
                await self.hub.broadcast()
                return {"q": heard, "a": reply, "via": "audio"}
            self.audio_block_until = time.time() + 60
            log.warning("Jedno zapytanie nie wyszlo (%s) - przez minute przepisanie + asystent", reply)
        if eng == "local" or not pcm:
            return {"q": vosk_text, "a": None, "via": "vosk"}
        res = await self.hub.stt.transcribe(pcm, vosk_text, self.wake_words())
        return {"q": res["text"], "a": None, "via": res["source"]}

    def on_event(self, event: str, text: str = ""):
        """Wywolywane z watku nasluchu."""
        async def run():
            if event == "wake":
                self.hub.occupancy.interaction("voice")
                self.hub.screen.wake()
                await self.hub.sound.speaker.beep()
                await self.update(state="listening", heard="", said="")
            elif event == "command":
                pcm = self.listener.last_pcm if self.listener else b""
                await self.update(state="thinking", heard=(text + " …") if text else "…")
                r = await self.question(pcm, text, "home")
                self.state["stt"] = r["via"]
                if r["a"] is None:
                    await self.hub.dialog.handle_text(r["q"])
                else:
                    await self.deliver(r["a"])
            elif event == "ready":
                await self.update(state="idle", error="")
            elif event == "error":
                await self.update(state="off", error=text)
        asyncio.run_coroutine_threadsafe(run(), self.hub.loop)

    def start_listener(self):
        self.listener = None
        self.state["error"] = ""
        if not self.hub.cfg["voice"]["enabled"]:
            self.state["state"] = "off"
            return
        lis = VoiceListener(self.hub.cfg["voice"], self.on_event)
        lis.allow_wake = lambda: self.hub.phones.claim("dom")
        if lis.available():
            lis.start()
            self.listener = lis
            self.state["state"] = "idle"
        else:
            self.state.update(state="off", error=lis.problem)
            log.warning("Glos wylaczony: %s", lis.problem)

    def hints(self) -> list[str]:
        names = []
        for e in self.hub.catalog.entities():
            for n in (e.get("name"), e.get("room")):
                if n and n not in names:
                    names.append(n)
        return names + ["Mochi", "kWh", "zużycie prądu"]

    def wake_words(self) -> list[str]:
        return [wake.canonical(w) for w in self.hub.cfg["voice"].get("wake_words", []) if str(w).strip()]

    async def live_open(self, on_event) -> live.LiveSession:
        """Nowa sesja Gemini Live: wybrany model, potem zapasowe (live.LIVE_MODELS). Blad -> przerwa 5 min
        (wtedy odpowiada nizszy silnik) i powod w ustawieniach."""
        key = self.hub.cfg["gemini"].get("api_key")
        if not key:
            raise live.LiveError("brak klucza Gemini")
        first = str(self.hub.cfg["voice"].get("live_model") or live.LIVE_MODELS[0])
        models = [first] + [m for m in live.LIVE_MODELS if m != first]
        system = assistant.SYSTEM + "\n" + live.SYSTEM_LIVE + "\n" + self.hub.dialog.llm_context()
        vocab = transcribe.vocabulary(self.hints(), self.wake_words())
        err = ""
        for m in models[:2]:
            sess = live.LiveSession(lambda: self.hub.session, key, m, str(self.hub.cfg["voice"].get("live_voice") or "Kore"),
                                    system, vocab, self.hub.tools.live_call, on_event, url=self.live_url)
            try:
                await sess.start()
                self.live_error = ""
                return sess
            except live.LiveError as exc:
                err = str(exc)
                log.warning("Gemini Live (%s): %s", m, err)
                if "połączenia" in err:          # brak internetu - inny model nic nie zmieni
                    break
        self.block_live(why=err)
        raise live.LiveError(err)

    async def restart_listener(self):
        self.hub.phones._model = None               # nowe slowa budzace -> telefony zbuduja gramatyke od nowa
        old = self.listener
        if old:
            old.stop()
            await asyncio.get_running_loop().run_in_executor(None, old.join, 4)
        self.start_listener()
        await self.hub.broadcast()

    async def info(self) -> dict:
        v = self.hub.cfg["voice"]
        rep_ = self.listener.report if self.listener else {"active": {}, "missing": [], "device": ""}
        sinks = await audio.list_sinks()
        inputs = await audio.list_inputs_async()
        return {"ok": True, "enabled": bool(v["enabled"]), "running": bool(self.listener),
                "state": self.state["state"], "problem": self.state.get("error", ""),
                "wake_words": [wake.canonical(w) for w in v["wake_words"]], "presets": ["hej mochi", "hej domu", "komputer"],
                "wake_active": rep_["active"], "wake_missing": rep_["missing"], "mic_in_use": rep_.get("device", ""),
                "input_device": str(v.get("input_device", "auto")), "output_device": str(v.get("output_device", "auto")),
                "inputs": inputs, "outputs": sinks["sinks"], "listen_seconds": v.get("listen_seconds", 7),
                "wake_sensitivity": str(v.get("wake_sensitivity", "high")), "stt": self.hub.stt.status(),
                "phones": len(self.hub.phones.listening), "engine": self.engine_status(), "mic_silent": self.mic_silent()}

    async def save(self, body: dict) -> dict:
        changes = {}
        if "enabled" in body:
            changes["enabled"] = bool(body["enabled"])
        if "wake_words" in body:
            changes["wake_words"] = wake.check_phrases(body["wake_words"])
        for k in ("input_device", "output_device"):
            if k in body:
                val = str(body[k] or "").strip()
                if len(val) > 120 or any(c in val for c in "\n\r\"\\"):
                    raise ValueError(f"{k}: niepoprawna nazwa")
                changes[k] = val
        if "listen_seconds" in body:
            changes["listen_seconds"] = max(3, min(15, int(body["listen_seconds"])))
        if "wake_sensitivity" in body:
            if body["wake_sensitivity"] not in ("high", "normal", "low"):
                raise ValueError("czułość: high, normal albo low")
            changes["wake_sensitivity"] = body["wake_sensitivity"]
        if "stt" in body:
            if body["stt"] not in ("auto", "gemini", "vosk"):
                raise ValueError("rozpoznawanie: auto, gemini albo vosk")
            changes["stt"] = body["stt"]
        self.hub.config.write("voice", changes)
        if "output_device" in changes:
            await audio.apply_sink(changes["output_device"])
            await self.hub.sound.apply_volume()
        if set(changes) & {"enabled", "wake_words", "input_device", "listen_seconds", "wake_sensitivity"}:
            await self.restart_listener()
            await asyncio.sleep(1.5)       # chwila na zaladowanie modelu i raport slow budzacych
        return await self.info()
