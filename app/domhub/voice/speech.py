"""Mowa: nasluch (Vosk) i synteza (Piper, zapasowo espeak-ng)."""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import queue
import shutil
import struct
import tempfile
import threading
import time
import wave
from array import array
from collections import deque
from pathlib import Path

from domhub.voice import audio as audiodev, vad, wake as wakewords

log = logging.getLogger("domhub.speech")
RATE = 16000


def _player() -> list[str] | None:
    if shutil.which("pw-play"):
        return ["pw-play"]
    if shutil.which("aplay"):
        return ["aplay", "-q"]
    return None


class Speaker:
    def __init__(self, cfg: dict):
        self.mode = cfg.get("tts", "piper")
        self.voice_path = Path(cfg.get("piper_voice", ""))
        self._voice = None
        self._lock = asyncio.Lock()
        self._tmp = Path(tempfile.gettempdir()) / f"domhub-{os.getuid()}"
        self._tmp.mkdir(exist_ok=True)
        self._beep = self._tmp / "beep.wav"
        self._make_beep()
        if self.mode == "piper" and not self.voice_path.exists():
            log.warning("Brak glosu Piper (%s) - uzywam espeak-ng", self.voice_path)
            self.mode = "espeak"

    def _make_beep(self):
        with wave.open(str(self._beep), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(22050)
            n = int(22050 * 0.12)
            frames = b"".join(
                struct.pack("<h", int(9000 * math.sin(2 * math.pi * 880 * i / 22050)
                                      * min(1, i / 300, (n - i) / 300)))
                for i in range(n))
            w.writeframes(frames)

    async def _play(self, path: Path):
        cmd = _player()
        if not cmd:
            log.warning("Brak odtwarzacza (pw-play/aplay)")
            return
        proc = await asyncio.create_subprocess_exec(
            *cmd, str(path), stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL)
        try:
            await asyncio.wait_for(proc.wait(), timeout=60)
        except asyncio.TimeoutError:
            proc.kill()

    async def beep(self):
        await self._play(self._beep)

    def _synth_piper(self, text: str, out: Path):
        from piper import PiperVoice
        if self._voice is None:
            self._voice = PiperVoice.load(str(self.voice_path))
        with wave.open(str(out), "wb") as wav:
            self._voice.synthesize_wav(text, wav)

    async def synth(self, text: str) -> bytes | None:
        """Ten sam glos Mochi jako plik WAV (odpowiedz odtwarzana na telefonie). None, gdy mowa wylaczona."""
        if self.mode == "off" or not text:
            return None
        async with self._lock:
            out = self._tmp / "web.wav"
            if self.mode == "piper":
                try:
                    await asyncio.get_running_loop().run_in_executor(None, self._synth_piper, text, out)
                    return out.read_bytes()
                except Exception as exc:  # noqa: BLE001
                    log.error("Piper (telefon): %s - przechodze na espeak-ng", exc)
                    self.mode = "espeak"
            if shutil.which("espeak-ng"):
                proc = await asyncio.create_subprocess_exec(
                    "espeak-ng", "-v", "pl", "-s", "150", "-w", str(out), text,
                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
                await proc.wait()
                if proc.returncode == 0 and out.exists():
                    return out.read_bytes()
        return None

    async def say(self, text: str):
        if self.mode == "off" or not text:
            return
        async with self._lock:
            out = self._tmp / "say.wav"
            try:
                if self.mode == "piper":
                    await asyncio.get_running_loop().run_in_executor(
                        None, self._synth_piper, text, out)
                    await self._play(out)
                    return
            except Exception as exc:  # noqa: BLE001
                log.error("Piper: %s - przechodze na espeak-ng", exc)
                self.mode = "espeak"
            if shutil.which("espeak-ng"):
                proc = await asyncio.create_subprocess_exec(
                    "espeak-ng", "-v", "pl", "-s", "150", "-w", str(out), text,
                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
                await proc.wait()
                await self._play(out)
            else:
                log.warning("Brak espeak-ng - nie moge mowic")


def wake_grammar(model, phrases) -> dict:
    """Gramatyka Vosk ze slow, ktore model zna (Mochi -> moczi/moczy/...), patrz wake.build."""
    def has_word(w: str) -> bool:
        try:
            return model.vosk_model_find_word(w) >= 0
        except Exception:  # noqa: BLE001  (starszy vosk bez find_word - zakladamy, ze jest)
            return True
    return wakewords.build([wakewords.canonical(p) for p in phrases if str(p).strip()], has_word)


class WakeGate:
    """Ile pewnosci przed obudzeniem (jak "trigger level" w openWakeWord):
    high   - pierwsze dopasowanie, takze czesciowe (najszybciej; tak dzialal nasluch od poczatku),
    normal - dopasowanie w dwoch kolejnych porcjach dzwieku albo w wyniku koncowym,
    low    - tylko wynik koncowy (po krotkiej ciszy za slowem budzacym; najmniej falszywych alarmow)."""
    LEVELS = ("high", "normal", "low")

    def __init__(self, level: str = "high"):
        self.level = level if level in self.LEVELS else "high"
        self.streak = 0

    def check(self, hit: bool, final: bool) -> bool:
        if not hit:
            self.streak = 0
            return False
        if self.level == "high" or (final and self.level in ("normal", "low")):
            self.streak = 0
            return True
        if self.level == "low":
            return False
        self.streak += 1
        if self.streak >= 2:
            self.streak = 0
            return True
        return False

    def reset(self):
        self.streak = 0


MAX_CMD_BYTES = 20 * RATE * 2     # najwyzej 20 s nagrania pytania (dla Gemini)
PRE_SECONDS = 2.0
# Przy nizszej czulosci slowo budzace potwierdza dopiero wynik koncowy Vosk, czyli PO calej wypowiedzi
# ("Hej Mochi, jakie jest teraz zuzycie" + cisza). Wtedy bierzemy dluzszy kawalek sprzed wykrycia.
PRE_FINAL_SECONDS = 6.0   # tyle dzwieku sprzed wykrycia slowa budzacego trafia do rozpoznawania pytania


def cut_wake(text: str, built: dict) -> str:
    """Tekst pytania bez slowa budzacego ("hej moczy jakie jest zuzycie" -> "jakie jest zuzycie") i bez tego, co
    padlo przed nim (nagranie zaczyna sie ~2 s przed wykryciem, moze objac koniec innej rozmowy)."""
    return wakewords.cut_through(text, list((built or {}).get("map", {}).keys()))


class Utterance:
    """Jedno pytanie po slowie budzacym (dom i telefon): tekst z Vosk, nagranie dla Gemini i koniec wypowiedzi.

    Zabezpieczenia na naturalna mowe:
    - poczatek: najpierw dzwiek sprzed wykrycia slowa budzacego (pre), "Hej Mochi, jakie..." jednym tchem;
    - samo "Hej Mochi" i pauza: czeka na pytanie (do `seconds`);
    - pauza w srodku zdania ("jakie jest... teraz zuzycie"): Vosk konczy zdanie po krotkiej ciszy, wiec po jego
      wyniku czekamy jeszcze GRACE s - jesli mowa wraca, laczymy obie czesci;
    - dlugie pytanie: termin przesuwa sie, dopoki ktos mowi (najwyzej MAX_SECONDS od poczatku).
    """
    GRACE = 0.7
    MAX_SECONDS = 20.0
    TAIL = 2.5           # po ostatnim slyszanym slowie jeszcze tyle czekamy na reszte
    # Zapas na halas (2026-12-18): gdy Vosk nie konczy zdania (szum lodowki, wentylator, AGC telefonu wzmacnia tlo),
    # tekst czesciowy stoi w miejscu, a w dzwieku od QUIET_END s nie ma glosu (vad.py) - to tez koniec wypowiedzi.
    # Pauza w zdaniu z mowa wracajaca szybciej niz QUIET_END nadal laczy obie czesci.
    QUIET_END = 1.5

    def __init__(self, rec, built: dict, seconds: float, pre=(), clock=time.monotonic):
        self.rec, self.built, self.clock = rec, built, clock
        self.t0 = clock()
        self.deadline = self.t0 + seconds
        self.text = ""
        self.end_at = None
        self.pcm = bytearray()
        self.words: list[dict] = []          # slowa z czasami (Vosk SetWords) - do przyciecia nagrania za wolaniem
        self.tail = bytearray()              # ostatnie QUIET_END s dzwieku (czy ktos jeszcze mowi)
        self._part, self._part_at = "", self.t0
        try:
            rec.SetWords(True)
        except Exception:  # noqa: BLE001  (atrapa w testach / stary vosk)
            pass
        for chunk in pre:
            self._accept(chunk)
        if cut_wake(self.text, built):           # cale pytanie bylo juz w dzwieku sprzed wykrycia
            self.end_at = clock() + self.GRACE

    def _accept(self, pcm: bytes) -> tuple[bool, str]:
        if len(self.pcm) < MAX_CMD_BYTES:
            self.pcm.extend(pcm)
        self.tail.extend(pcm)
        keep = int(self.QUIET_END * RATE) * 2
        if len(self.tail) > keep:
            del self.tail[: len(self.tail) - keep]
        if self.rec.AcceptWaveform(pcm):
            res = json.loads(self.rec.Result())
            t = res.get("text", "")
            if t:
                self.text = (self.text + " " + t).strip()
            self._words(res)
            return True, ""
        return False, json.loads(self.rec.PartialResult()).get("partial", "")

    def feed(self, pcm: bytes) -> tuple[bool, str]:
        """(koniec?, podglad). Po koncu: result() daje tekst, audio() nagranie."""
        now = self.clock()
        final, partial = self._accept(pcm)
        if final:
            if cut_wake(self.text, self.built):
                self.end_at = now + self.GRACE
        elif partial and now <= self.deadline:  # po terminie juz nie przedluzamy (np. telewizor w tle)
            self.end_at = None                   # mowa trwa (takze po pauzie w zdaniu)
            self.deadline = min(self.t0 + self.MAX_SECONDS, max(self.deadline, now + self.TAIL))
        if self.end_at is not None and now >= self.end_at:
            return True, ""
        if partial != self._part:
            self._part, self._part_at = partial, now
        elif (partial and self.end_at is None and now - self._part_at >= self.QUIET_END
              and len(self.tail) >= int(self.QUIET_END * RATE) * 2 - 2 and not vad.has_speech(bytes(self.tail), 0.15, 0.1)):
            now = self.deadline + 1                  # Vosk nie skonczyl zdania, ale nikt juz nie mowi
        if now > self.deadline:
            res = json.loads(self.rec.FinalResult())
            t = res.get("text", "")
            if t:
                self.text = (self.text + " " + t).strip()
            self._words(res)
            return True, ""
        return False, cut_wake((self.text + " " + partial).strip(), self.built)

    def _words(self, res: dict):
        for w in res.get("result") or ():
            if isinstance(w, dict) and "word" in w:
                self.words.append(w)

    def result(self) -> str:
        return cut_wake(self.text, self.built)

    def wake_end(self) -> float | None:
        """Sekunda nagrania, w ktorej konczy sie "Hej Mochi" (None, gdy Vosk go w nagraniu nie uslyszal)."""
        return wakewords.call_end(self.words, list((self.built or {}).get("map", {}).keys()))

    def audio(self) -> bytes:
        """Nagranie pytania. Gdy wiadomo, gdzie skonczylo sie wolanie, zaczyna sie tuz za nim (0,12 s zapasu):
        rozmowa i telewizor sprzed "Hej Mochi" nie trafiaja do modelu, ktory inaczej potrafi je "dopisac"."""
        end = self.wake_end()
        if end is None:
            return bytes(self.pcm)
        cut = max(0, int((end - 0.12) * RATE)) * 2
        if cut >= len(self.pcm) - int(0.3 * RATE * 2):     # za wolaniem prawie nic - zostaw cale
            return bytes(self.pcm)
        return bytes(self.pcm[cut:])


class StreamWake:
    """Slowo budzace w dzwieku przyslanym z przegladarki (telefon): PCM 16 kHz, int16, mono.
    Ten sam model i ta sama gramatyka co nasluch w domu; kazdy telefon ma wlasny rozpoznawacz.
    Po obudzeniu moze tez rozpoznac samo pytanie (tryb "DomHub": bez internetu, bez Google)."""

    def __init__(self, model, built: dict, level: str = "normal"):
        import vosk
        self._vosk = vosk
        self.model = model
        self.map = built["map"]
        self.gate = WakeGate(level)
        self.built = built
        self.rec = vosk.KaldiRecognizer(model, RATE, json.dumps(built["grammar"], ensure_ascii=False))
        self.cmd: Utterance | None = None
        self.last_audio = b""
        self.recent: deque[bytes] = deque()
        self.recent_bytes = 0

    def _remember(self, pcm: bytes):
        self.recent.append(pcm)
        self.recent_bytes += len(pcm)
        while self.recent and self.recent_bytes - len(self.recent[0]) >= int(PRE_FINAL_SECONDS * RATE * 2):
            self.recent_bytes -= len(self.recent.popleft())

    def feed(self, pcm: bytes) -> str | None:
        """Zwraca fraze kanoniczna, gdy padlo slowo budzace (z uwzglednieniem czulosci)."""
        self._remember(pcm)
        final = self.rec.AcceptWaveform(pcm)
        heard = json.loads(self.rec.Result()).get("text", "") if final else json.loads(self.rec.PartialResult()).get("partial", "")
        hit = wakewords.match(heard, self.map) if heard else None
        if self.gate.check(bool(hit), final):
            self.rec.Reset()
            self.wake_final = bool(final)
            return hit
        return None

    def reset(self):
        self.rec.Reset()
        self.gate.reset()
        self.cmd = None

    def take_audio(self) -> bytes:
        """Nagranie ostatniego pytania (od ~2 s przed slowem budzacym do konca wypowiedzi)."""
        out, self.last_audio = self.last_audio, b""
        return out

    def listen(self, seconds: float = 7.0, pre: bool = False):
        """Od teraz rozpoznawaj pytanie (dowolne slowa). pre=True (zaraz po slowie budzacym): najpierw ostatnie
        ~2 s dzwieku, zeby pytanie jednym tchem po "Hej Mochi" nie tracilo poczatku."""
        chunks = []
        if pre:
            need = int((PRE_FINAL_SECONDS if getattr(self, "wake_final", False) else PRE_SECONDS) * RATE * 2)
            for c in reversed(self.recent):
                if need <= 0:
                    break
                chunks.insert(0, c)
                need -= len(c)
        self.recent.clear()
        self.recent_bytes = 0
        self.cmd = Utterance(self._vosk.KaldiRecognizer(self.model, RATE), self.built, seconds, chunks)
        self.last_audio = b""

    @property
    def pending(self) -> str:
        return self.cmd.text if isinstance(self.cmd, Utterance) else ""

    def feed_command(self, pcm: bytes) -> tuple[str | None, str]:
        """(tekst pytania albo None, gdy jeszcze trwa; tekst czesciowy do podgladu)."""
        if self.cmd is None:
            return "", ""
        done, preview = self.cmd.feed(pcm)
        if not done:
            return None, preview
        text, self.last_audio = self.cmd.result(), self.cmd.audio()
        self.cmd = None
        return text, ""


class VoiceListener(threading.Thread):
    """Ciagly nasluch: slowo budzace (gramatyka Vosk, warianty z wake.py) -> polecenie (pelny slownik)."""

    def __init__(self, cfg: dict, callback):
        super().__init__(daemon=True, name="voice")
        self.cfg = cfg
        self.callback = callback
        self.wake_words = [wakewords.canonical(w) for w in cfg.get("wake_words", []) if str(w).strip()]
        self.muted = False
        self.problem = ""
        self.report: dict = {"active": {}, "missing": [], "device": ""}
        # czy mikrofon w ogole cos slyszy: martwy mikrofon (Yoga 11e, 2026-12-17) daje sama cisze - panel to pokazuje
        self.started_at = 0.0
        self.heard_at = 0.0
        self.allow_wake = lambda: True   # Hub.claim_wake: czy inne urzadzenie (telefon) juz nie odpowiada
        self.last_pcm = b""        # nagranie ostatniego pytania (Hub wysyla je do Gemini, Vosk to zapas)
        self.model = None          # zaladowany model Vosk - korzysta z niego tez nasluch z telefonu (StreamWake)
        self.built: dict = {}
        self._halt = threading.Event()
        self._ptt = threading.Event()

    def available(self) -> bool:
        if not Path(self.cfg["model_dir"]).is_dir():
            self.problem = f"brak modelu Vosk w {self.cfg['model_dir']}"
            return False
        try:
            import sounddevice  # noqa: F401
            import vosk  # noqa: F401
        except Exception as exc:  # noqa: BLE001
            self.problem = f"brak bibliotek glosu: {exc}"
            return False
        return True

    def silent_for(self) -> float:
        """Ile sekund mikrofon daje sama cisze (0, gdy cos slychac albo nasluch nie dziala)."""
        if not self.started_at:
            return 0.0
        return max(0.0, time.time() - self.heard_at)

    def push_to_talk(self):
        self._ptt.set()

    def stop(self):
        self._halt.set()

    def _wake_setup(self, model) -> dict:
        built = wake_grammar(model, self.wake_words)
        self.report.update(active=built["active"], missing=built["missing"])
        for m in built["missing"]:
            log.warning("Slowo budzace '%s' nie da sie rozpoznac: brak w slowniku modelu Vosk", m)
        return built

    def run(self):
        while not self._halt.is_set():
            try:
                self._listen()
            except Exception as exc:  # noqa: BLE001
                log.error("Nasluch przerwany: %s - ponawiam za 15 s", exc)
                self.callback("error", f"mikrofon: {exc}")
                time.sleep(15)

    def _listen(self):
        import sounddevice as sd
        import vosk
        vosk.SetLogLevel(-1)
        model = vosk.Model(self.cfg["model_dir"])
        built = self._wake_setup(model)
        self.model, self.built = model, built
        grammar = json.dumps(built["grammar"], ensure_ascii=False)
        wake = vosk.KaldiRecognizer(model, RATE, grammar)
        gate = WakeGate(str(self.cfg.get("wake_sensitivity", "high")))
        audio: queue.Queue[bytes] = queue.Queue(maxsize=200)

        def on_audio(indata, frames, t, status):  # noqa: ARG001
            try:
                audio.put_nowait(bytes(indata))
            except queue.Full:
                pass

        device = audiodev.pick_input(str(self.cfg.get("input_device", audiodev.AUTO)), audiodev.list_inputs())
        self.report["device"] = device if isinstance(device, str) else ("domyślny" if device is None else str(device))
        with sd.RawInputStream(samplerate=RATE, blocksize=4000, dtype="int16", channels=1,
                               device=device, callback=on_audio):
            log.info("Nasluch aktywny (%s), slowa budzace: %s", self.report["device"],
                     ", ".join(f"{k} = {'/'.join(v)}" for k, v in built["active"].items()) or "brak (tylko przycisk)")
            self.callback("ready")
            self.started_at = self.heard_at = time.time()
            utt: Utterance | None = None
            recent: deque[bytes] = deque(maxlen=max(1, int(PRE_FINAL_SECONDS * RATE / 4000)))   # bloki po 0,25 s
            while not self._halt.is_set():
                try:
                    data = audio.get(timeout=1)
                except queue.Empty:
                    continue
                pk = array("h", data[: len(data) - len(data) % 2])
                if pk and max(max(pk), -min(pk)) > 330:          # ok. -40 dBFS: cokolwiek slychac (glos, kroki, szum)
                    self.heard_at = time.time()
                if self.muted:
                    continue
                if utt is None:
                    recent.append(data)
                    final = wake.AcceptWaveform(data)
                    if final:
                        heard = json.loads(wake.Result()).get("text", "")
                    else:
                        heard = json.loads(wake.PartialResult()).get("partial", "")
                    hit = bool(heard and wakewords.match(heard, built["map"]))
                    ptt = self._ptt.is_set()
                    if ptt or gate.check(hit, final):
                        self._ptt.clear()
                        wake.Reset()
                        gate.reset()
                        if not ptt and not self.allow_wake():
                            log.info("Slowo budzace uslyszal tez telefon - odpowiada telefon")
                            continue
                        self.callback("wake")
                        # Dawniej: 0,25 s przerwy i wyrzucenie dzwieku z kolejki (zeby nie nagrac sygnalu). Przy
                        # "Hej Mochi, jakie jest zuzycie" jednym tchem ginal wtedy poczatek pytania i zostawalo samo
                        # "zuzycie". Teraz pytanie zaczyna sie ~2 s przed wykryciem slowa budzacego (Utterance).
                        keep = int((PRE_FINAL_SECONDS if final else PRE_SECONDS) * RATE / 4000)
                        utt = Utterance(vosk.KaldiRecognizer(model, RATE), built,
                                        float(self.cfg.get("listen_seconds", 7)), [] if ptt else list(recent)[-keep:])
                        recent.clear()
                else:
                    done, _ = utt.feed(data)
                    if done:
                        text, self.last_pcm = utt.result(), utt.audio()
                        utt = None
                        self.callback("command", text)
