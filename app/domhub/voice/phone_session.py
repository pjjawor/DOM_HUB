"""Jedno polaczenie telefonu na /ws/wake: dzwiek z mikrofonu -> slowo budzace -> pytanie -> odpowiedz.

Telefon przysyla PCM 16 kHz int16 w porcjach po ~100 ms (cisze odcina sam). Zapytanie: ?level=high|normal|low (czulosc),
?stt=hub|gemini (pytanie rozpoznaje DomHub; gemini = silnik z ustawien, hub = tylko Vosk), ?home=1 (odpowiedz takze
z glosnika w domu).
Do telefonu: ready, wake, dup (odpowiada inne urzadzenie), partial (podglad), text (pytanie - telefon wysyla je do
/api/command), answer {q, a} (silnik "jedno zapytanie": odpowiedz gotowa), error.
Silnik "live": live_start, ramki binarne = glos odpowiedzi (PCM 16 bit, 24 kHz), live_out (tekst odpowiedzi),
live_done {q, a} (koniec odpowiedzi), live_end (sesja zamknieta).
Od telefonu (tekst): {"op": "pause" | "resume" | "listen", "seconds": 8}.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time

from aiohttp import web, WSMsgType

from domhub.voice import live, vad, wake

log = logging.getLogger("domhub.phones")
MAX_PHONES = 3
PARTIAL_EVERY = 0.25          # s miedzy podgladami tekstu


class LiveTalk:
    """Rozmowa z Gemini Live w jednym polaczeniu: sesja trwa przez kilka pytan i zamyka sie po ciszy."""

    def __init__(self, hub, send, send_bytes):
        self.hub, self.send, self.send_bytes = hub, send, send_bytes
        self.session: live.LiveSession | None = None
        self.on = False                              # trwa wypowiedz, ktora idzie do Live
        self.waiting: list[bytes] = []               # dzwiek, ktory przyszedl w trakcie laczenia
        self.opening: asyncio.Task | None = None
        self.idle: asyncio.Task | None = None

    async def on_event(self, kind, data=None):
        if kind == "in":
            self.hub.confirm.heard(data)
            await self.send({"ev": "partial", "text": data})
        elif kind == "out":
            await self.send({"ev": "live_out", "text": data})
        elif kind == "audio":
            await self.send_bytes(data)
        elif kind == "turn":
            q = wake.cut_through(data["q"], self.hub.voice.wake_words()) or data["q"]
            log.info("Gemini Live: %r -> %r", q, data["a"])
            await self.hub.voice.update(state=self.hub.voice.resting, heard=q, said=data["a"], stt="live")
            await self.send({"ev": "live_done", "q": q, "a": data["a"]})
        elif kind == "closed":
            await self.send({"ev": "live_end", "why": data or ""})

    def start(self, pre: bytes):
        self.on = True
        self.waiting.clear()
        self.opening = asyncio.create_task(self._open(pre))

    async def _open(self, pre: bytes):
        """Po "Hej Mochi": sesja (nowa albo z poprzedniego pytania) + poczatek wypowiedzi + dzwiek sprzed wolania."""
        try:
            if self.session is None or self.session.closed:
                self.session = None
                self.session = await self.hub.voice.live_open(self.on_event)
            await self.session.begin()
            await self.session.audio(pre)
            while self.waiting:                      # bez przerwy w dzwieku
                await self.session.audio(self.waiting.pop(0))
        except live.LiveError:
            self.session, self.on = None, False
            self.waiting.clear()

    async def feed(self, data: bytes):
        if self.opening is not None and self.opening.done() and self.session is not None:
            try:
                await self.session.audio(data)
            except live.LiveError:
                self.session = None
        else:
            self.waiting.append(data)

    async def finish(self, text: str, pcm: bytes) -> bool:
        """Koniec wypowiedzi. True = Live odpowiada (albo nie bylo pytania), False = odpowiedz nizszym silnikiem."""
        self.on = False
        if self.opening is not None:
            await self.opening
        sess = self.session
        if sess is not None and not sess.closed:
            if not text and not vad.has_speech(pcm):
                log.info("Gemini Live: w nagraniu nie ma mowy - zamykam sesje bez pytania")
                await self._close("cisza")
                await self.send({"ev": "text", "text": "", "via": "silence"})
                return True
            try:
                await sess.end()
                await self.send({"ev": "live_start"})
                if self.idle is None or self.idle.done():
                    self.idle = asyncio.create_task(self._close_when_idle())
                return True
            except live.LiveError as exc:
                log.warning("Gemini Live: %s - odpowiada nizszy silnik", exc)
                self.session = None
        self.hub.voice.block_live()
        return False

    async def _close(self, why: str):
        sess, self.session = self.session, None
        await sess.close(why)

    async def _close_when_idle(self):
        while self.session is not None and not self.session.closed:
            await asyncio.sleep(5)
            if self.session is not None and self.session.idle_for() > live.IDLE_CLOSE:
                await self._close("cisza")

    async def stop(self):
        if self.opening is not None and not self.opening.done():
            self.opening.cancel()
        if self.session is not None:
            await self.session.close("telefon rozłączony")
        if self.idle is not None:
            self.idle.cancel()


class PhoneSession:
    def __init__(self, hub, ws: web.WebSocketResponse, query):
        self.hub, self.ws = hub, ws
        level, stt = query.get("level", "normal"), query.get("stt")
        self.level = level if level in ("high", "normal", "low") else "normal"
        self.use_gemini = stt == "gemini"            # silnik z ustawien, Vosk = zapas
        self.hub_stt = stt in ("hub", "gemini")      # pytanie rozpoznaje DomHub, nie przegladarka
        self.home = query.get("home") == "1"
        self.name = f"telefon-{id(ws)}"
        self.mode = "wake"                           # wake | command | paused
        self.listen_seconds = float(hub.cfg["voice"].get("listen_seconds", 7))
        self.last_partial, self.last_sent = "", 0.0
        self.live = LiveTalk(hub, self.send, self.send_bytes)
        self.det = None

    # --- wysylanie (telefon moze zniknac w kazdej chwili) ---------------------------------------
    async def send(self, obj: dict):
        await self._send(self.ws.send_json, obj)

    async def send_bytes(self, data: bytes):
        await self._send(self.ws.send_bytes, data)

    async def _send(self, how, what):
        if not self.ws.closed:
            try:
                await how(what)
            except (ConnectionError, RuntimeError):
                pass

    async def refuse(self, why: str):
        await self.ws.send_json({"ev": "error", "error": why})
        await self.ws.close()

    # --- przebieg --------------------------------------------------------------------------------
    async def run(self):
        phones = self.hub.phones.listening
        if len(phones) >= MAX_PHONES:
            return await self.refuse(f"Nasłuchuje już {MAX_PHONES} telefony – to najwięcej naraz.")
        try:
            self.det = await self.hub.phones.detector(self.level)
        except RuntimeError as exc:
            return await self.refuse(str(exc))
        phones.add(self.ws)
        asyncio.create_task(self.hub.broadcast())             # pasek stanu: "Nasluch: telefon"
        log.info("Telefon nasluchuje slowa budzacego (%d, czulosc %s%s)", len(phones), self.det.gate.level,
                 ", pytanie na DomHubie" if self.hub_stt else "")
        try:
            await self.ws.send_json({"ev": "ready", "words": self.hub.voice.wake_words(), "level": self.det.gate.level,
                                     "stt": ("gemini" if self.use_gemini else "hub") if self.hub_stt else "browser",
                                     "gemini": self.hub.stt.enabled(), "engine": self.hub.voice.engine_now("phone")})
            async for msg in self.ws:
                if msg.type == WSMsgType.BINARY:
                    if self.mode != "paused" and msg.data and len(msg.data) % 2 == 0:
                        await (self.on_wake_audio if self.mode == "wake" else self.on_command_audio)(msg.data)
                elif msg.type == WSMsgType.TEXT:
                    self.on_text(msg.data)
                elif msg.type == WSMsgType.ERROR:
                    break
        finally:
            phones.discard(self.ws)
            asyncio.create_task(self.hub.broadcast())
            await self.live.stop()

    async def on_wake_audio(self, data: bytes):
        heard = await asyncio.get_running_loop().run_in_executor(None, self.det.feed, data)
        if not heard or self.ws.closed:
            return
        if not self.hub.phones.claim(self.name):
            log.info("Telefon: slowo budzace, ale odpowiada juz inne urzadzenie")
            self.det.reset()
            await self.ws.send_json({"ev": "dup"})
            return
        log.info("Telefon: slowo budzace (%s)", heard)
        if self.hub_stt:
            self.listen(self.listen_seconds, pre=True)    # z ~2 s sprzed: pytanie jednym tchem po "Hej Mochi"
        else:
            self.mode = "paused"                          # do "resume": pytanie rozpoznaje przegladarka
        await self.ws.send_json({"ev": "wake", "phrase": heard, "listen": self.hub_stt, **({"live": True} if self.live.on else {})})

    async def on_command_audio(self, data: bytes):
        if self.live.on:
            await self.live.feed(data)
        text, partial = await asyncio.get_running_loop().run_in_executor(None, self.det.feed_command, data)
        if text is not None:
            self.mode = "paused"
            await self.finish(text)
        elif partial and partial != self.last_partial and time.monotonic() - self.last_sent > PARTIAL_EVERY and not self.live.on:
            self.last_partial, self.last_sent = partial, time.monotonic()
            await self.ws.send_json({"ev": "partial", "text": partial})

    def on_text(self, data: str):
        try:
            cmd = json.loads(data)
            op = cmd.get("op")
        except (ValueError, AttributeError):
            return
        if op == "pause":
            self.mode = "paused"
        elif op == "resume":
            self.det.reset()
            self.mode = "wake"
        elif op == "listen":                              # pytanie bez slowa budzacego (mikrofon, dalsza rozmowa)
            try:
                secs = max(2.0, min(15.0, float(cmd.get("seconds", self.listen_seconds))))
            except (TypeError, ValueError):
                secs = self.listen_seconds
            self.det.reset()
            self.listen(secs, pre=False)
            log.info("Telefon: pytanie bez slowa budzacego (%s, %.0f s)", "dalsza rozmowa" if cmd.get("seconds") else "mikrofon", secs)

    def listen(self, seconds: float, pre: bool):
        self.det.listen(seconds, pre=pre)
        self.mode, self.last_partial = "command", ""
        if self.use_gemini and self.hub.voice.engine_now("phone") == "live":
            cmd = getattr(self.det, "cmd", None)
            self.live.start(bytes(cmd.pcm) if hasattr(cmd, "pcm") else b"")

    async def finish(self, text: str):
        """Koniec wypowiedzi: odpowiedz silnikiem, ktory teraz dziala."""
        pcm = self.det.take_audio() if (self.use_gemini or self.live.on) else b""      # stt=hub: sam tekst z Vosk
        if self.live.on and await self.live.finish(text, pcm):
            return
        if not self.use_gemini:
            await self.send({"ev": "text", "text": text, "via": "vosk"})
            return
        await self.send({"ev": "partial", "text": (text + " …") if text else "…"})
        r = await self.hub.voice.question(pcm, text, "phone")
        if r["a"] is None:
            await self.send({"ev": "text", "text": r["q"], "via": r["via"]})
            return
        await self.send({"ev": "answer", "q": r["q"], "a": r["a"], "via": r["via"]})
        if self.home and r["a"]:
            asyncio.create_task(self.hub.voice.say(r["a"]))
