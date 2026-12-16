"""Rozpoznawanie pytania po "Hej Mochi": nagranie -> Gemini (dokladnie, cale zdanie), zawsze z zapasem Vosk.

Jak to dziala (dom i telefon w trybie "DomHub + Gemini"):
1. Vosk na Chromebooku slucha jak dotad: wykrywa slowo budzace i koniec wypowiedzi (cisza) oraz daje tekst zapasowy.
2. Rownolegle zbiera sie surowy dzwiek pytania: od ok. 2 s PRZED wykryciem slowa budzacego (nic nie ginie przy
   mowieniu jednym tchem) do konca wypowiedzi.
3. Ten dzwiek (WAV 16 kHz mono) idzie do Gemini z prosba o samo przepisanie tekstu po polsku.
4. Brak klucza, brak internetu, limit, blad albo za dlugo (stt_timeout) -> uzywany jest tekst z Vosk. Pytanie
   nigdy nie przepada przez Gemini.
"""
from __future__ import annotations

import base64
import io
import json
import logging
import re
import time
import wave

from aiohttp import ClientTimeout

import wake as wakewords

log = logging.getLogger("domhub.stt")

RATE = 16000
STT_DEFAULTS = {
    "stt": "auto",          # auto = Gemini, gdy jest klucz (inaczej Vosk) | gemini | vosk
    "stt_timeout": 6.0,     # sekundy czekania na Gemini, potem tekst z Vosk
    "stt_model": "",        # pusty = model z [gemini] model
}
URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
PROMPT = (
    "Nagranie to polecenie głosowe do domowego asystenta (po polsku). Przepisz DOKŁADNIE, co powiedziała osoba, "
    "z polskimi znakami. Nie odpowiadaj na pytanie i niczego nie dopisuj — tylko przepisz. Pomiń słowo wywołujące "
    "(np. „Hej Mochi”, „Hej domu”, „Komputer”). Nagranie zaczyna się chwilę przed słowem wywołującym, więc na "
    "początku może być koniec innej rozmowy albo telewizor — przepisz tylko to, co padło PO słowie wywołującym. "
    "Zwróć wyłącznie przepisany tekst, bez cudzysłowów. Jeśli po słowie wywołującym nikt nic nie mówi albo nie da "
    "się zrozumieć, zwróć pusty tekst."
)
MIN_BYTES = int(0.4 * RATE * 2)       # krocej niz 0,4 s - nie ma czego wysylac
MAX_SECONDS = 20


def pcm_to_wav(pcm: bytes, rate: int = RATE) -> bytes:
    pcm = pcm[-MAX_SECONDS * rate * 2:]
    if len(pcm) % 2:
        pcm = pcm[:-1]
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def clean(text: str, phrases=()) -> str:
    t = re.sub(r"\s+", " ", str(text or "")).strip().strip('"„”“\'')
    if re.fullmatch(r"[\[(]?(cisza|brak mowy|niezrozumiałe|pusty tekst|nic)[\])]?\.?", t, re.I):
        return ""
    return wakewords.cut_through(t, phrases).strip()


class Transcriber:
    def __init__(self, voice_cfg: dict, gemini_cfg: dict, session_getter, hints=lambda: []):
        self.vcfg = voice_cfg
        self.gcfg = gemini_cfg
        self.session = session_getter
        self.hints = hints                    # () -> nazwy urzadzen i pokoi (podpowiedz dla Gemini)
        self.block_until = 0.0                # po limicie / zlym kluczu / braku internetu: chwilowo tylko Vosk
        self.thinking = True                  # "thinkingLevel: minimal"; gdy model go nie zna - wylaczane na stale
        self.stats = {"gemini": 0, "vosk": 0, "last_error": "", "last_ms": 0}

    def mode(self) -> str:
        m = str(self.vcfg.get("stt", "auto"))
        return m if m in ("auto", "gemini", "vosk") else "auto"

    def enabled(self) -> bool:
        return self.mode() != "vosk" and bool(self.gcfg.get("api_key"))

    def status(self) -> dict:
        return {"mode": self.mode(), "enabled": self.enabled(), "key": bool(self.gcfg.get("api_key")),
                "paused_s": max(0, int(self.block_until - time.time())), **self.stats}

    def _fallback(self, text: str, why: str = "") -> dict:
        self.stats["vosk"] += 1
        if why:
            self.stats["last_error"] = why
        return {"text": text, "source": "vosk", "error": why}

    async def transcribe(self, pcm: bytes, fallback: str, phrases=()) -> dict:
        """Tekst pytania: z Gemini, a gdy sie nie da - `fallback` (Vosk). Nie rzuca wyjatkow."""
        if not self.enabled():
            return self._fallback(fallback)
        if len(pcm) < MIN_BYTES:
            return self._fallback(fallback)
        if time.time() < self.block_until:
            return self._fallback(fallback, "Gemini chwilowo niedostępne (limit albo klucz)")
        model = self.vcfg.get("stt_model") or self.gcfg.get("model") or "gemini-3.1-flash-lite"
        hints = [h for h in (self.hints() or []) if h][:40]
        prompt = PROMPT + (" Nazwy, które mogą paść: " + ", ".join(hints) + "." if hints else "")
        audio = {"inline_data": {"mime_type": "audio/wav", "data": base64.b64encode(pcm_to_wav(pcm)).decode("ascii")}}
        t0 = time.monotonic()
        limit = float(self.vcfg.get("stt_timeout", 6.0))
        for attempt in (1, 2):
            gen: dict = {"temperature": 0}
            if self.thinking:                 # przepisanie nie wymaga "myslenia" - krocej czekamy
                gen["thinkingConfig"] = {"thinkingLevel": "minimal"}
            body = {"contents": [{"role": "user", "parts": [audio, {"text": prompt}]}], "generationConfig": gen}
            left = limit - (time.monotonic() - t0)
            if left < 0.5:
                return self._fallback(fallback, "Gemini nie zdążyło")
            try:
                async with self.session().post(URL.format(model=model), json=body,
                                               headers={"x-goog-api-key": self.gcfg["api_key"]},
                                               timeout=ClientTimeout(total=left)) as r:
                    raw, status = await r.text(), r.status
            except Exception as exc:  # noqa: BLE001  (brak internetu, za dlugo)
                self.block_until = time.time() + 30   # kolejne pytania od razu z Vosk, bez czekania
                log.warning("Gemini (mowa): %s - tekst z Vosk", exc or type(exc).__name__)
                return self._fallback(fallback, f"Gemini nie odpowiedziało ({type(exc).__name__})")
            if status == 400 and self.thinking and "think" in raw.lower() and attempt == 1:
                self.thinking = False             # model nie zna tego ustawienia - ponow bez niego
                log.info("Gemini (mowa): model bez thinkingLevel - ponawiam bez niego")
                continue
            break
        self.stats["last_ms"] = int((time.monotonic() - t0) * 1000)
        if status in (401, 403, 429):
            self.block_until = time.time() + (600 if status != 429 else 120)
            log.warning("Gemini (mowa) HTTP %s: %s", status, raw[:200])
            why = "limit Gemini" if status == 429 else "Gemini odrzuca klucz (hubctl gemini-key)"
            return self._fallback(fallback, why)
        if status != 200:
            log.warning("Gemini (mowa) HTTP %s: %s", status, raw[:300])
            return self._fallback(fallback, f"Gemini HTTP {status}")
        try:
            cand = (json.loads(raw).get("candidates") or [{}])[0]
            parts = (cand.get("content") or {}).get("parts") or []
            text = " ".join(p.get("text", "") for p in parts if p.get("text") and not p.get("thought"))
        except (ValueError, AttributeError, IndexError):
            return self._fallback(fallback, "zła odpowiedź Gemini")
        text = clean(text, phrases)
        if len(text) > 400:                  # zaczal "odpowiadac" zamiast przepisywac
            return self._fallback(fallback, "za długi tekst z Gemini")
        if not text:
            # Gemini nic nie uslyszal: przy szumie / samym "Hej Mochi" Vosk zwykle zgaduje 1-2 przypadkowe slowa -
            # wtedy wierzymy Gemini (pusto = "nie uslyszalem"); dluzszy tekst z Vosk to raczej prawdziwe pytanie
            if len(str(fallback or "").split()) >= 3:
                return self._fallback(fallback, "Gemini nie rozpoznało mowy")
            self.stats["gemini"] += 1
            return {"text": "", "source": "gemini", "error": ""}
        self.stats["gemini"] += 1
        self.stats["last_error"] = ""
        log.info("Mowa: Gemini %r (Vosk: %r, %d ms)", text, fallback, self.stats["last_ms"])
        return {"text": text, "source": "gemini", "error": ""}
