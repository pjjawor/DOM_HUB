"""Ekran DomHuba: wlaczony, wygaszacz albo zgaszony; jasnosc dzienna i nocna."""
from __future__ import annotations

import asyncio
import logging
import shutil
from datetime import datetime

from domhub.clock import in_night
from domhub.screen.backlight import Backlight
from domhub.settings import SCREEN_KEYS

log = logging.getLogger("domhub.screen")


class ScreenService:
    def __init__(self, hub):
        self.hub = hub
        self.backlight = Backlight()
        self._dpms_off = False

    def night(self) -> bool:
        sc = self.hub.cfg["screen"]
        return in_night(datetime.now(), sc["night_start"], sc["night_end"])

    def brief(self) -> dict:
        sc, bl = self.hub.cfg["screen"], self.backlight
        return {"idle_seconds": sc["idle_seconds"], "asleep": bl.asleep, "mode": bl.mode, "night": self.night(),
                "saver": sc.get("saver", "news"), "saver_night_off": bool(sc.get("saver_night_off", True)),
                "slides": {k: sc.get(k) for k in SCREEN_KEYS if k.startswith("saver_")},
                "away_off": bool(sc.get("away_off", True)), "arrive": sc.get("arrive", "saver")}

    def wake(self):
        sc = self.hub.cfg["screen"]
        night = self.night()
        self.power(True)
        self.backlight.set_percent(sc["brightness_night"] if night else sc["brightness_day"])
        self.backlight.asleep = False
        self.backlight.mode = "on"

    def power(self, on: bool):
        """Wylaczenie samego wyswietlacza (DPMS przez xset w sesji X kiosku): gasnie podswietlenie i matryca,
        czego nie daje samo podswietlenie 0. Dotyk budzi ekran sam (X wlacza go przy kazdym zdarzeniu)."""
        if on:
            if not self._dpms_off:
                return
            self._dpms_off = False
            # "force on" i znow "-dpms": force off wlacza DPMS, a z nim domyslne 10-minutowe wygaszanie X
            args = [["dpms", "force", "on"], ["-dpms"]]
        else:
            if self._dpms_off or self.hub.cfg["screen"].get("off_method", "backlight") != "display_off":
                return
            self._dpms_off = True
            args = [["dpms", "force", "off"]]
        try:
            asyncio.get_running_loop().create_task(self.run_xset(args))
        except RuntimeError:          # bez petli zdarzen (testy jednostkowe)
            pass

    async def run_xset(self, calls):
        if not shutil.which("xset"):
            return
        for args in calls:
            try:
                proc = await asyncio.create_subprocess_exec("xset", *args, env=self.hub.inputs.env(),
                                                            stdout=asyncio.subprocess.DEVNULL,
                                                            stderr=asyncio.subprocess.PIPE)
                _, err = await asyncio.wait_for(proc.communicate(), timeout=5)
                if proc.returncode:
                    log.warning("xset %s: %s", " ".join(args), err.decode("utf-8", "replace").strip()[:200])
            except Exception as exc:  # noqa: BLE001
                log.warning("xset %s: %s", " ".join(args), exc)
        if calls and calls[0][-1] == "on" and self.backlight.mode != "off":
            # jasnosc ustawiona przy wylaczonym panelu sterownik moze zgubic: ustaw jeszcze raz po wlaczeniu
            for _ in range(2):
                await asyncio.sleep(0.5)
                if self.backlight.mode == "off":
                    break
                self.backlight.set_percent(self.backlight.last_pct or 50)

    def dim(self):
        """Wygaszacz z zegarem/wiadomosciami: przyciemnij zamiast wylaczac (w nocy wylacz, jesli tak ustawiono)."""
        sc = self.hub.cfg["screen"]
        night = self.night()
        if sc.get("away_off", True) and not self.hub.presence.state.get("home", True):
            self.sleep()              # nikogo nie ma: wylaczony, powrot do domu go obudzi (presence_changed)
            return
        if sc.get("saver", "news") == "off" or (night and sc.get("saver_night_off", True) and not self.hub.greeting.now()):   # powitanie widac tez w nocy
            self.sleep()
            self.backlight.mode = "dim"      # zgaszony przez wygaszacz: rano wraca wygaszacz, nie pelny ekran
            return
        self.power(True)
        self.backlight.set_percent(min(int(sc.get("saver_brightness", 30)),
                                       sc["brightness_night"] if night else sc["brightness_day"]))
        self.backlight.asleep = False
        self.backlight.mode = "dim"

    def sleep(self):
        self.backlight.set_percent(0)
        self.power(False)
        self.backlight.asleep = True
        self.backlight.mode = "off"

    async def loop(self):
        """Poczatek i koniec nocy: jasnosc dzienna/nocna bez dotykania ekranu, wygaszacz <-> zgaszony ekran."""
        sc = self.hub.cfg["screen"]
        was = self.night()
        while True:
            await asyncio.sleep(30)
            try:
                sc = self.hub.cfg["screen"]
                night = self.night()
                if night != was:
                    was = night
                    log.info("Ekran: %s", "noc" if night else "dzien")
                    if self.backlight.mode == "on":
                        self.wake()
                    elif self.backlight.mode == "dim":
                        self.dim()
                    await self.hub.broadcast()
            except Exception:  # noqa: BLE001
                log.exception("screen_loop")
