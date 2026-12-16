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
from collections import deque
from pathlib import Path

import audio as audiodev
import wake as wakewords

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


PRE_SECONDS = 2.0   # tyle dzwieku sprzed wykrycia slowa budzacego trafia do rozpoznawania pytania


def cut_wake(text: str, built: dict) -> str:
    """Tekst pytania bez slowa budzacego na poczatku ("hej moczy jakie jest zuzycie" -> "jakie jest zuzycie")."""
    return wakewords.strip_wake(text, list((built or {}).get("map", {}).keys()))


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
        self.cmd = None
        self.deadline = 0.0
        self.recent: deque[bytes] = deque()
        self.recent_bytes = 0

    def _remember(self, pcm: bytes):
        self.recent.append(pcm)
        self.recent_bytes += len(pcm)
        while self.recent and self.recent_bytes - len(self.recent[0]) >= int(PRE_SECONDS * RATE * 2):
            self.recent_bytes -= len(self.recent.popleft())

    def feed(self, pcm: bytes) -> str | None:
        """Zwraca fraze kanoniczna, gdy padlo slowo budzace (z uwzglednieniem czulosci)."""
        self._remember(pcm)
        final = self.rec.AcceptWaveform(pcm)
        heard = json.loads(self.rec.Result()).get("text", "") if final else json.loads(self.rec.PartialResult()).get("partial", "")
        hit = wakewords.match(heard, self.map) if heard else None
        if self.gate.check(bool(hit), final):
            self.rec.Reset()
            return hit
        return None

    def reset(self):
        self.rec.Reset()
        self.gate.reset()
        self.cmd = None

    def listen(self, seconds: float = 7.0, pre: bool = False):
        """Od teraz rozpoznawaj pytanie (dowolne slowa), najwyzej przez `seconds` bez wyniku.
        pre=True (zaraz po slowie budzacym): najpierw ostatnie ~2 s dzwieku, zeby "Hej Mochi, jakie jest zuzycie"
        powiedziane jednym tchem nie tracilo poczatku pytania (slowo budzace jest potem odcinane z tekstu)."""
        self.cmd = self._vosk.KaldiRecognizer(self.model, RATE)
        self.deadline = time.monotonic() + seconds
        self.pending = ""
        if pre:
            for chunk in list(self.recent):
                if self.cmd.AcceptWaveform(chunk):
                    self.pending = (self.pending + " " + json.loads(self.cmd.Result()).get("text", "")).strip()
        self.recent.clear()
        self.recent_bytes = 0

    def feed_command(self, pcm: bytes) -> tuple[str | None, str]:
        """(tekst pytania albo None, gdy jeszcze trwa; tekst czesciowy do podgladu). Jak nasluch w domu:
        cisza bez slow nie konczy sluchania przed czasem."""
        if self.cmd is None:
            return "", ""
        pending = getattr(self, "pending", "")
        if self.cmd.AcceptWaveform(pcm):
            text = cut_wake((pending + " " + json.loads(self.cmd.Result()).get("text", "")).strip(), self.built)
            if text or time.monotonic() > self.deadline:      # samo "hej mochi" + pauza: sluchaj dalej
                self.cmd, self.pending = None, ""
                return text, ""
            self.pending = ""
            return None, ""
        if time.monotonic() > self.deadline:
            text = cut_wake((pending + " " + json.loads(self.cmd.FinalResult()).get("text", "")).strip(), self.built)
            self.cmd, self.pending = None, ""
            return text, ""
        return None, cut_wake((pending + " " + json.loads(self.cmd.PartialResult()).get("partial", "")).strip(), self.built)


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
        self.allow_wake = lambda: True   # Hub.claim_wake: czy inne urzadzenie (telefon) juz nie odpowiada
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
            cmd, deadline, pending = None, 0.0, ""
            recent: deque[bytes] = deque(maxlen=max(1, int(PRE_SECONDS * RATE / 4000)))   # bloki po 0,25 s
            while not self._halt.is_set():
                try:
                    data = audio.get(timeout=1)
                except queue.Empty:
                    continue
                if self.muted:
                    continue
                if cmd is None:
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
                        # "zuzycie". Teraz pytanie rozpoznaje sie od ~2 s przed wykryciem slowa budzacego (z kolejki
                        # nic nie ginie), a slowo budzace jest odcinane z tekstu (cut_wake).
                        cmd = vosk.KaldiRecognizer(model, RATE)
                        pending = ""
                        if not ptt:
                            for chunk in list(recent):
                                if cmd.AcceptWaveform(chunk):
                                    pending = (pending + " " + json.loads(cmd.Result()).get("text", "")).strip()
                        recent.clear()
                        deadline = time.time() + float(self.cfg.get("listen_seconds", 7))
                else:
                    text = None
                    if cmd.AcceptWaveform(data):
                        text = cut_wake((pending + " " + json.loads(cmd.Result()).get("text", "")).strip(), built)
                        pending = ""
                        if not text and time.time() < deadline:
                            text = None
                            continue  # cisza albo samo "hej mochi" - sluchaj dalej
                    elif time.time() > deadline:
                        text = cut_wake((pending + " " + json.loads(cmd.FinalResult()).get("text", "")).strip(), built)
                    if text is not None:
                        cmd, pending = None, ""
                        self.callback("command", text)
