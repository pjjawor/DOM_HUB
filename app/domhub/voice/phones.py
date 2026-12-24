"""Telefony nasluchujace "Hej Mochi": wspolny model Vosk i jedna odpowiedz na jedno wolanie."""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from pathlib import Path

log = logging.getLogger("domhub.phones")


class PhoneEars:
    def __init__(self, hub):
        self.hub = hub
        self.listening: set = set()             # polaczenia /ws/wake
        self._model = None                       # model Vosk dla telefonow, gdy nasluch w domu wylaczony
        self._lock = asyncio.Lock()
        self._claim = ("", 0.0)                  # kto ostatnio uslyszal slowo budzace (dom / telefon)
        self._claim_lock = threading.Lock()

    def claim(self, source: str, window: float = 1.5) -> bool:
        """Jedno slowo budzace = jedna odpowiedz. Gdy "Hej Mochi" uslysza naraz glosnik w domu i telefon,
        odpowiada ten, kto uslyszal pierwszy (jak w Home Assistant), drugi milczy. Wolane tez z watku nasluchu."""
        with self._claim_lock:
            now = time.monotonic()
            who, when = self._claim
            if who and who != source and now - when < window:
                return False
            self._claim = (source, now)
            return True

    async def detector(self, level: str = "normal"):
        """Wykrywacz slowa budzacego dla dzwieku z telefonu: ten sam model Vosk i te same slowa co w domu.
        RuntimeError z opisem po polsku, gdy sie nie da (pokazywany na telefonie)."""
        from domhub.voice import speech
        lis = self.hub.voice.listener
        if lis is not None and getattr(lis, "model", None) is not None and lis.built:
            model, built = lis.model, lis.built
        else:
            async with self._lock:
                if self._model is None:
                    mdir = str(self.hub.cfg["voice"].get("model_dir", ""))
                    if not Path(mdir).is_dir():
                        raise RuntimeError("Na DomHubie nie ma modelu rozpoznawania mowy (Vosk). "
                                           "Zainstaluje go: sudo ./install.sh")
                    words = self.hub.voice.wake_words()

                    def load():
                        import vosk
                        vosk.SetLogLevel(-1)
                        m = vosk.Model(mdir)
                        return m, speech.wake_grammar(m, words)
                    try:
                        self._model = await asyncio.get_running_loop().run_in_executor(None, load)
                    except ImportError as exc:
                        raise RuntimeError("Na DomHubie brakuje biblioteki vosk (rozpoznawanie mowy). "
                                           "Zainstaluje ja: sudo ./install.sh") from exc
                    except Exception as exc:  # noqa: BLE001 - zly/uszkodzony model: telefon dostaje opis, nie zerwane polaczenie
                        log.warning("Model Vosk dla telefonu (%s): %s", mdir, exc)
                        raise RuntimeError("Nie udało się wczytać modelu rozpoznawania mowy na DomHubie. "
                                           "Zainstaluje go od nowa: sudo ./install.sh") from exc
                model, built = self._model
        if not built.get("map"):
            raise RuntimeError("Żadnego słowa budzącego nie ma w słowniku rozpoznawania mowy. "
                               "Wybierz inne w Ustawieniach → Słowa budzące i mikrofon.")
        return speech.StreamWake(model, built, level)
