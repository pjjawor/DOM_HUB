"""Rozmowa na zywo z Gemini (Live API, WebSocket BidiGenerateContent) - silnik "live".

Droga dzwieku: telefon -> /ws/wake (PCM 16 kHz) -> DomHub (Vosk: slowo budzace i koniec wypowiedzi) -> ta sesja
-> Google. Odpowiedz: dzwiek PCM 24 kHz z modelu -> DomHub -> telefon (odtwarza od razu, w trakcie generowania).

Ustalenia z dokumentacji Gemini API (12.2026, aistudio.google.com/docs/live-api*, api-reference/live):
- adres: wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.
  BidiGenerateContent?key=KLUCZ; pierwsza wiadomosc to {"setup": {...}}, serwer odpowiada {"setupComplete": {}};
- wejscie: {"realtimeInput": {"audio": {"data": base64, "mimeType": "audio/pcm;rate=16000"}}}, surowy PCM 16 bit LE;
- reczne wykrywanie mowy: setup.realtimeInputConfig.automaticActivityDetection.disabled = true i wiadomosci
  realtimeInput.activityStart / activityEnd. Uzywamy go, bo koniec wypowiedzi juz dobrze wykrywa Vosk
  (speech.Utterance: pauza w zdaniu nie ucina pytania), a serwerowe VAD reaguje tez na szum;
- tekst: setup.inputAudioTranscription (languageCodes, customVocabulary) i outputAudioTranscription ->
  serverContent.inputTranscription.text / outputTranscription.text;
- modele "native audio" odpowiadaja tylko dzwiekiem (AUDIO), tekst daje transkrypcja wyjscia;
- narzedzia: setup.tools[].functionDeclarations (behavior BLOCKING - rozmowa czeka na wynik), serwer:
  {"toolCall": {"functionCalls": [{"id", "name", "args"}]}}, klient: {"toolResponse": {"functionResponses":
  [{"id", "name", "response"}]}};
- serverContent: modelTurn.parts[].inlineData (audio/pcm;rate=24000), turnComplete, interrupted, generationComplete;
  goAway.timeLeft przed zamknieciem; sesja bez ruchu klienta 120 s jest zamykana (1008).
Darmowy limit (rate-limits, 12.2026): gemini-live-1 5 zapytan/min i 20 sesji dziennie - dlatego jedna sesja obsluguje
cala rozmowe (dalsze pytania w tej samej sesji) i zamyka sie dopiero po IDLE_CLOSE s ciszy.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import time

from aiohttp import ClientTimeout, WSMsgType

log = logging.getLogger("domhub.live")

URL = ("wss://generativelanguage.googleapis.com/ws/"
       "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key={key}")
LIVE_MODELS = ["gemini-live-1", "gemini-4-live", "gemini-3.8-live"]
VOICES = ["Kore", "Aoede", "Leda", "Zephyr", "Puck", "Charon", "Fenrir", "Orus"]
IDLE_CLOSE = 60.0          # tyle s bez pytania i sesja sie zamyka (nastepne "Hej Mochi" otworzy nowa)
SETUP_TIMEOUT = 8.0

SYSTEM_LIVE = ("Rozmawiasz głosem przez głośnik telefonu: mów krótko (1-2 zdania), naturalnie, po polsku. "
               "RESPOND IN POLISH. YOU MUST RESPOND UNMISTAKABLY IN POLISH. Dźwięk każdego pytania zaczyna się "
               "chwilę przed słowem wywołującym „Hej Mochi”: to, co padło przed nim (rozmowa w tle, telewizor), "
               "ignoruj. Jeśli w nagraniu nikt nie mówi do Ciebie, nic nie mów.")


class LiveError(RuntimeError):
    pass


class LiveSession:
    """Jedna sesja Live API. on_event(kind, data) - kinds: in (tekst uzytkownika, narasta), out (tekst odpowiedzi,
    narasta), audio (bajty PCM 24 kHz), turn (koniec odpowiedzi), interrupted, closed (powod)."""

    def __init__(self, session_getter, key: str, model: str, voice: str, system: str, vocab: list[str],
                 tools_impl, on_event, url: str = URL):
        self.session, self.key, self.model, self.voice = session_getter, key, model, voice
        self.system, self.vocab, self.tools, self.on_event, self.url = system, vocab, tools_impl, on_event, url
        self.ws = None
        self.reader: asyncio.Task | None = None
        self.closed = False
        self.close_reason = ""
        self.last_use = time.monotonic()
        self.in_text = ""
        self.out_text = ""
        self.active = False            # trwa wypowiedz uzytkownika (activityStart wyslane)
        self.answering = False
        self.turns = 0

    def _setup(self, full: bool) -> dict:
        tr: dict = {}
        if full:
            tr = {"languageCodes": ["pl-PL"]}
            if self.vocab:
                tr["customVocabulary"] = self.vocab[:200]
        from domhub.assistant.llm import gemini_tools          # bez cyklu importow przy starcie
        return {"setup": {
            "model": "models/" + self.model,
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": self.voice}},
                                                  "languageCode": "pl-PL"}},
            "systemInstruction": {"parts": [{"text": self.system}]},
            "tools": gemini_tools(blocking=True),
            "realtimeInputConfig": {"automaticActivityDetection": {"disabled": True}},
            "inputAudioTranscription": tr,
            "outputAudioTranscription": {}}}

    async def start(self):
        """Polaczenie i konfiguracja. Gdy serwer odrzuci rozszerzona transkrypcje (jezyk, slownik), druga proba bez nich."""
        err = ""
        for full in (True, False):
            try:
                ws = await self.session().ws_connect(self.url.format(key=self.key), heartbeat=20, max_msg_size=8 << 20,
                                                     timeout=ClientTimeout(total=SETUP_TIMEOUT))
            except Exception as exc:  # noqa: BLE001
                raise LiveError(f"brak połączenia z Gemini Live ({type(exc).__name__})") from exc
            await ws.send_str(json.dumps(self._setup(full)))
            try:
                ok = await asyncio.wait_for(self._wait_setup(ws), SETUP_TIMEOUT)
            except asyncio.TimeoutError:
                ok, err = False, "Gemini Live nie odpowiedziało na konfigurację"
            if ok is True:
                self.ws = ws
                self.reader = asyncio.create_task(self._read())
                log.info("Gemini Live: sesja %s otwarta%s", self.model, "" if full else " (bez slownika)")
                return
            err = ok if isinstance(ok, str) else err
            await ws.close()
            log.warning("Gemini Live: setup %s odrzucony: %s", self.model, err)
            if not any(w in err.lower() for w in ("transcription", "vocabulary", "language", "invalid", "unknown")):
                break
        raise LiveError(err or "Gemini Live odrzuciło konfigurację")

    async def _wait_setup(self, ws):
        while True:
            msg = await ws.receive()
            if msg.type in (WSMsgType.CLOSE, WSMsgType.CLOSING, WSMsgType.CLOSED, WSMsgType.ERROR):
                # Google zamyka polaczenie z powodem w tekscie (np. 1007 "Invalid argument: ...")
                return f"zamknięte: {msg.data if msg.data is not None else ws.close_code} {msg.extra or ''}".strip()
            m = self._decode(msg)
            if m is None:
                continue
            if "setupComplete" in m:
                return True
            if "error" in m:
                return str(m["error"])

    @staticmethod
    def _decode(msg):
        if msg.type == WSMsgType.TEXT:
            raw = msg.data
        elif msg.type == WSMsgType.BINARY:          # Google wysyla JSON w ramkach binarnych
            try:
                raw = msg.data.decode("utf-8")
            except UnicodeDecodeError:
                return None
        else:
            return None
        try:
            m = json.loads(raw)
        except ValueError:
            return None
        return m if isinstance(m, dict) else None

    async def _send(self, obj: dict):
        if self.closed or self.ws is None or self.ws.closed:
            raise LiveError(self.close_reason or "sesja Gemini Live zamknięta")
        await self.ws.send_str(json.dumps(obj))

    async def begin(self):
        """Poczatek wypowiedzi (po "Hej Mochi" albo w dalszej rozmowie)."""
        self.last_use = time.monotonic()
        self.in_text, self.out_text = "", ""
        self.active = True
        await self._send({"realtimeInput": {"activityStart": {}}})

    async def audio(self, pcm: bytes):
        if not self.active or not pcm:
            return
        await self._send({"realtimeInput": {"audio": {"data": base64.b64encode(pcm).decode("ascii"),
                                                      "mimeType": "audio/pcm;rate=16000"}}})

    async def end(self):
        """Koniec wypowiedzi - model zaczyna odpowiadac."""
        if not self.active:
            return
        self.active = False
        self.answering = True
        self.last_use = time.monotonic()
        await self._send({"realtimeInput": {"activityEnd": {}}})

    async def _read(self):
        try:
            async for msg in self.ws:
                m = self._decode(msg)
                if m is None:
                    if msg.type in (WSMsgType.CLOSE, WSMsgType.CLOSED, WSMsgType.ERROR):
                        break
                    continue
                await self._handle(m)
            self.close_reason = self.close_reason or f"Gemini Live zamknęło sesję ({self.ws.close_code})"
        except Exception as exc:  # noqa: BLE001
            self.close_reason = f"Gemini Live: {exc}"
            log.warning("Gemini Live: %s", exc)
        finally:
            self.closed = True
            await self._emit("closed", self.close_reason)

    async def _emit(self, kind: str, data=None):
        try:
            r = self.on_event(kind, data)
            if asyncio.iscoroutine(r):
                await r
        except Exception:  # noqa: BLE001
            log.exception("Gemini Live: obsluga zdarzenia %s", kind)

    async def _handle(self, m: dict):
        sc = m.get("serverContent")
        if isinstance(sc, dict):
            it = sc.get("inputTranscription") or {}
            if it.get("text"):
                self.in_text = (self.in_text + it["text"]) if self.in_text else it["text"].lstrip()
                await self._emit("in", self.in_text)
            ot = sc.get("outputTranscription") or {}
            if ot.get("text"):
                self.out_text = (self.out_text + ot["text"]) if self.out_text else ot["text"].lstrip()
                await self._emit("out", self.out_text)
            for p in ((sc.get("modelTurn") or {}).get("parts") or []):
                d = p.get("inlineData") or {}
                if d.get("data") and str(d.get("mimeType", "")).startswith("audio/"):
                    await self._emit("audio", base64.b64decode(d["data"]))
            if sc.get("interrupted"):
                await self._emit("interrupted")
            if sc.get("turnComplete"):
                self.answering = False
                self.turns += 1
                self.last_use = time.monotonic()
                await self._emit("turn", {"q": self.in_text.strip(), "a": self.out_text.strip()})
        tc = m.get("toolCall")
        if isinstance(tc, dict):
            responses = []
            for c in tc.get("functionCalls") or []:
                try:
                    out = await self.tools(c.get("name", ""), c.get("args") or {})
                except Exception as exc:  # noqa: BLE001
                    out = {"blad": str(exc)}
                fr = {"name": c.get("name", ""), "response": out if isinstance(out, dict) else {"wynik": out}}
                if c.get("id"):
                    fr["id"] = c["id"]
                responses.append(fr)
            if responses:
                await self._send({"toolResponse": {"functionResponses": responses}})
        if isinstance(m.get("goAway"), dict):
            self.close_reason = "Gemini Live kończy sesję (goAway)"
            log.info("Gemini Live: goAway %s", m["goAway"].get("timeLeft"))
        if "error" in m:
            self.close_reason = f"Gemini Live: {m['error']}"

    def idle_for(self) -> float:
        return 0.0 if (self.active or self.answering) else time.monotonic() - self.last_use

    async def close(self, why: str = "koniec rozmowy"):
        if self.closed:
            return
        self.close_reason = self.close_reason or why
        self.closed = True
        try:
            if self.ws is not None and not self.ws.closed:
                await self.ws.close()
        except Exception:  # noqa: BLE001
            pass
        if self.reader:
            try:
                await asyncio.wait_for(self.reader, 2)
            except (asyncio.TimeoutError, asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
