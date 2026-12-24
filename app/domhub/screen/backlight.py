"""Podswietlenie ekranu przez /sys/class/backlight."""
from __future__ import annotations

import logging
from pathlib import Path

log = logging.getLogger("domhub.screen")


class Backlight:
    def __init__(self):
        self.dir = None
        base = Path("/sys/class/backlight")
        if base.exists():
            cands = sorted(base.iterdir(), key=lambda p: 0 if "intel" in p.name else 1)
            self.dir = cands[0] if cands else None
        self.max = 0
        if self.dir:
            try:
                self.max = int((self.dir / "max_brightness").read_text())
            except OSError:
                self.dir = None
        self.asleep = False
        self.mode = "on"          # on | dim (wygaszacz) | off
        self.last_pct = 0

    def set_percent(self, pct: int):
        if pct > 0:
            self.last_pct = pct
        if not self.dir or not self.max:
            return
        value = 0 if pct <= 0 else max(1, round(self.max * pct / 100))
        try:
            (self.dir / "brightness").write_text(str(value))
        except OSError as exc:
            log.warning("Podswietlenie: %s (czy uzytkownik jest w grupie video?)", exc)
