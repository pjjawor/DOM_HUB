"""Rozpoznawanie pytania po "Hej Mochi": nagranie -> Gemini Transcribe (dokladnie, cale zdanie), zapas Vosk.

Jak to dziala (dom i telefon, silnik "Przepisanie + asystent"):
1. Vosk na Chromebooku wykrywa slowo budzace i koniec wypowiedzi (cisza) oraz daje tekst zapasowy.
2. Rownolegle zbiera sie surowy dzwiek pytania (speech.Utterance); gdy Vosk uslyszal "Hej Mochi" w nagraniu,
   dzwiek jest przyciety tuz za nim, wiec rozmowa / telewizor sprzed wolania nie trafia do modelu.
3. Bramka glosu (vad.py): nagranie bez mowy (sam szum) nie idzie nigdzie - model nie ma z czego "zgadywac".
4. Dzwiek (WAV 16 kHz mono) idzie do modelu gemini-transcribe-1 (Google: model tylko do przepisywania mowy, pl-PL,
   slownik wlasnych slow customVocabulary: Mochi, nazwy urzadzen i pokoi). Gdy ten model jest niedostepny dla
   klucza (400/404), zapasowo ogolny model Gemini z poleceniem "przepisz" (jak do 2026-12-17).
5. Brak klucza, brak internetu, limit, blad albo za dlugo (stt_timeout) -> tekst z Vosk. Pytanie nie przepada.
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

from domhub.voice import vad, wake as wakewords

log = logging.getLogger("domhub.stt")

RATE = 16000
TRANSCRIBE_MODEL = "gemini-transcribe-1"
STT_DEFAULTS = {
    "stt": "auto",          # auto = Gemini, gdy jest klucz (inaczej Vosk) | gemini | vosk
    "stt_timeout": 6.0,     # sekundy czekania na Gemini, potem tekst z Vosk
    "stt_model": TRANSCRIBE_MODEL,   # model do przepisywania; ogolny model (np. gemini-3.5-flash-lite) = z poleceniem
    # Jak Mochi slucha i rozumie (voice_engine.ENGINES): transcribe | audio | live | local
    "engine": "transcribe",
    "live_model": "gemini-live-1",   # rozmowa na zywo (Live API), zapasowo LIVE_MODELS
    "live_voice": "Kore",            # glos Gemini Live (prebuiltVoiceConfig)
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


_FILLERS = re.compile(r"(?<![\w])(?:y{2,}|e{2,}m*|e+m{1,}|hm+|mhm|yhm|eh)(?![\w])[,.]?\s*", re.I)


def clean(text: str, phrases=()) -> str:
    t = re.sub(r"\s+", " ", str(text or "")).strip().strip('"„”“\'')
    if re.fullmatch(r"[\[(]?(cisza|brak mowy|niezrozumiałe|pusty tekst|nic|silence|no speech)[\])]?\.?", t, re.I):
        return ""
    t = _FILLERS.sub("", t).strip()          # "yyy", "eee" z przepisu dokladnego (VERBATIM)
    return wakewords.cut_through(t, phrases).strip()


def vocabulary(hints, phrases) -> list[str]:
    """Slownik dla customVocabulary: slowa budzace w zapisie z wielkiej litery ("Hej Mochi"), nazwy urzadzen
    (z wielkiej litery jak w zdaniu, bo w aplikacji Tuya sa wersalikami: "LODÓWKA" -> "lodówka"), pokoje."""
    out: list[str] = []

    def add(x: str):
        x = re.sub(r"\s+", " ", str(x or "")).strip()
        if x and len(x) <= 60 and x.lower() not in (o.lower() for o in out):
            out.append(x)
    for p in phrases or ():
        add(" ".join(w.capitalize() for w in str(p).split()))
    add("Mochi")
    for h in hints or ():
        h = str(h)
        add(h.lower() if h.isupper() and len(h) > 3 else h)
    return out[:200]


class Transcriber:
    def __init__(self, voice_cfg: dict, gemini_cfg: dict, session_getter, hints=lambda: []):
        self.vcfg = voice_cfg
        self.gcfg = gemini_cfg
        self.session = session_getter
        self.hints = hints                    # () -> nazwy urzadzen i pokoi (slownik dla modelu)
        self.block_until = 0.0                # po limicie / zlym kluczu / braku internetu: chwilowo tylko Vosk
        self.thinking = True                  # "thinkingLevel: minimal"; gdy model go nie zna - wylaczane na stale
        self.alt_until = 0.0                  # model przepisywania niedostepny -> chwilowo ogolny model z poleceniem
        self.vocab_ok = True                  # customVocabulary odrzucone -> bez slownika
        self.stats = {"gemini": 0, "vosk": 0, "silence": 0, "last_error": "", "last_ms": 0, "last_model": ""}

    def mode(self) -> str:
        m = str(self.vcfg.get("stt", "auto"))
        return m if m in ("auto", "gemini", "vosk") else "auto"

    def enabled(self) -> bool:
        return self.mode() != "vosk" and bool(self.gcfg.get("api_key"))

    def model(self) -> str:
        m = str(self.vcfg.get("stt_model") or TRANSCRIBE_MODEL)
        if "transcribe" in m and time.time() < self.alt_until:
            return self.gcfg.get("model") or "gemini-3.1-flash-lite"
        return m

    def status(self) -> dict:
        return {"mode": self.mode(), "enabled": self.enabled(), "key": bool(self.gcfg.get("api_key")),
                "model": self.model(), "paused_s": max(0, int(self.block_until - time.time())), **self.stats}

    def _fallback(self, text: str, why: str = "") -> dict:
        self.stats["vosk"] += 1
        if why:
            self.stats["last_error"] = why
        return {"text": text, "source": "vosk", "error": why}

    def _body(self, model: str, audio: dict, phrases) -> dict:
        if "transcribe" in model:          # model tylko do mowy: bez polecenia, konfiguracja przepisywania
            conf: dict = {"languageCodes": ["pl-PL"], "mode": "VERBATIM"}
            if self.vocab_ok:
                conf["customVocabulary"] = vocabulary(self.hints(), phrases)
            return {"contents": [{"role": "user", "parts": [audio]}], "generationConfig": {"audioTranscriptionConfig": conf}}
        hints = [h for h in (self.hints() or []) if h][:40]
        prompt = PROMPT + (" Nazwy, które mogą paść: " + ", ".join(hints) + "." if hints else "")
        gen: dict = {"temperature": 0}
        if self.thinking:                 # przepisanie nie wymaga "myslenia" - krocej czekamy
            gen["thinkingConfig"] = {"thinkingLevel": "minimal"}
        return {"contents": [{"role": "user", "parts": [audio, {"text": prompt}]}], "generationConfig": gen}

    async def transcribe(self, pcm: bytes, fallback: str, phrases=()) -> dict:
        """Tekst pytania: z Gemini, a gdy sie nie da - `fallback` (Vosk). Nie rzuca wyjatkow.
        source: gemini | vosk | silence (w nagraniu nie bylo mowy - nic nie wyslano)."""
        if not self.enabled():
            return self._fallback(fallback)
        if len(pcm) < MIN_BYTES:
            return self._fallback(fallback)
        if not fallback and not vad.has_speech(pcm):
            self.stats["silence"] += 1      # Vosk nic nie slyszal i nie ma glosu: nie dajemy modelowi szumu do zgadywania
            log.info("Mowa: w nagraniu nie ma glosu (%s) - nic nie wysylam", vad.analyze(pcm))
            return {"text": "", "source": "silence", "error": ""}
        if time.time() < self.block_until:
            return self._fallback(fallback, "Gemini chwilowo niedostępne (limit albo klucz)")
        audio = {"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(pcm_to_wav(pcm)).decode("ascii")}}
        t0 = time.monotonic()
        limit = float(self.vcfg.get("stt_timeout", 6.0))
        for attempt in range(4):
            model = self.model()
            left = limit - (time.monotonic() - t0)
            if left < 0.5:
                return self._fallback(fallback, "Gemini nie zdążyło")
            try:
                async with self.session().post(URL.format(model=model), json=self._body(model, audio, phrases),
                                               headers={"x-goog-api-key": self.gcfg["api_key"]},
                                               timeout=ClientTimeout(total=left)) as r:
                    raw, status = await r.text(), r.status
            except Exception as exc:  # noqa: BLE001  (brak internetu, za dlugo)
                self.block_until = time.time() + 30   # kolejne pytania od razu z Vosk, bez czekania
                log.warning("Gemini (mowa): %s - tekst z Vosk", exc or type(exc).__name__)
                return self._fallback(fallback, f"Gemini nie odpowiedziało ({type(exc).__name__})")
            low = raw.lower()
            if status == 400 and "transcribe" in model and self.vocab_ok and "vocabulary" in low:
                self.vocab_ok = False              # slownik odrzucony - bez niego (zapamietane)
                log.warning("Gemini (mowa): slownik odrzucony - przepisuje bez niego: %s", raw[:200])
                continue
            if status in (400, 404) and "transcribe" in model:
                self.alt_until = time.time() + 3600   # model przepisywania niedostepny - godzine ogolnym modelem
                log.warning("Gemini (mowa): model %s niedostepny (HTTP %s: %s) - ogolny model z poleceniem",
                            model, status, raw[:200])
                continue
            if status == 400 and self.thinking and "think" in low and "transcribe" not in model:
                self.thinking = False             # model nie zna tego ustawienia - ponow bez niego
                log.info("Gemini (mowa): model bez thinkingLevel - ponawiam bez niego")
                continue
            break
        self.stats["last_ms"] = int((time.monotonic() - t0) * 1000)
        self.stats["last_model"] = model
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
            bits = []
            for p in parts:
                at = p.get("audioTranscription")
                if isinstance(at, dict) and at.get("text"):
                    bits.append(at["text"])
                elif p.get("text") and not p.get("thought"):
                    bits.append(p["text"])
            text = " ".join(bits)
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
        log.info("Mowa: %s %r (Vosk: %r, %d ms)", model, text, fallback, self.stats["last_ms"])
        return {"text": text, "source": "gemini", "error": ""}
