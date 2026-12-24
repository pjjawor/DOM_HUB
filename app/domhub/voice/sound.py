"""Dzwiek w domu: glosnik, glosnosc, sygnaly i cisza nocna."""
from __future__ import annotations

import asyncio
import logging
import shutil
from datetime import datetime

from domhub.clock import in_night
from domhub.voice import audio
from domhub.voice.speech import Speaker

log = logging.getLogger("domhub.sound")


class SoundService:
    def __init__(self, hub):
        self.hub = hub
        self.speaker = Speaker(hub.cfg["voice"])

    def quiet(self) -> bool:
        so = self.hub.cfg["sound"]
        return in_night(datetime.now(), so.get("quiet_start", "22:00"), so.get("quiet_end", "07:00"))

    async def beep(self, kind: str):
        """kind: timer | notify. Domyslnie cicho: dzwiek powiadomien wylaczony, w cichych godzinach nic."""
        so = self.hub.cfg["sound"]
        if not so.get(kind, False) or self.quiet():
            return
        await self.speaker.beep()

    async def apply_volume(self):
        vol = max(0, min(100, int(self.hub.cfg["sound"].get("volume", 60))))
        for cmd in (["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{vol / 100:.2f}"],
                    ["amixer", "-q", "sset", "Master", f"{vol}%"]):
            if shutil.which(cmd[0]):
                proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.DEVNULL,
                                                            stderr=asyncio.subprocess.DEVNULL)
                try:
                    await asyncio.wait_for(proc.wait(), 8)       # wpctl bez PipeWire potrafi czekac
                except asyncio.TimeoutError:
                    proc.kill()
                    continue
                if proc.returncode == 0:
                    return True
        return False

    async def loop(self):
        """Glosnik 'auto': gdy podlaczony glosnik USB, dzwieki ida do niego (sprawdzane co 30 s)."""
        while True:
            try:
                if str(self.hub.cfg["voice"].get("output_device", "auto")) == audio.AUTO:
                    await audio.apply_sink(audio.AUTO)
            except Exception as exc:  # noqa: BLE001
                log.debug("audio_loop: %s", exc)
            await asyncio.sleep(30)
