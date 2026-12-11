"""Klawiatura, touchpad i ekran dotykowy w sesji X (kiosk): lista urzadzen i wylaczanie z panelu.

Yoga 11e po obroceniu ekranu do tylu dalej ma wlaczona klawiature i touchpad (Linux nie dostaje
sygnalu "tryb tabletu" - w jadrze 5.10 wylaczono zepsuty SW_TABLET_MODE dla Yoga 11e), wiec
przyciski pod spodem naciskaja sie same. Dlatego:
- tryb "manual": wylaczone sa urzadzenia wybrane w ustawieniach,
- tryb "auto": jesli jest czujnik kata zawiasu (cros-ec-lid-angle w /sys/bus/iio), po obrocie
  ponad `tablet_angle` stopni wylacza klawiature i touchpad, po powrocie wlacza.
Ekranu dotykowego nie da sie wylaczyc z panelu (to jedyna droga powrotu).
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
from pathlib import Path

log = logging.getLogger("domhub.inputs")

INPUT_DEFAULTS = {
    "mode": "manual",          # manual | auto | off  (off = niczego nie wylaczaj)
    "disabled": [],            # nazwy urzadzen xinput wylaczonych w trybie manual
    "tablet_angle": 200,       # kat zawiasu (stopnie), od ktorego to tryb tabletu
    "display": ":0",
}
TOUCHSCREEN = re.compile(r"touchscreen|maxtouch|atmel|goodix|raydium|wacom|elan.*(touch|ts)|ts$", re.I)
TOUCHPAD = re.compile(r"touchpad|trackpad|synaptics|cypress|elan.*pad|glidepoint|\bpad\b", re.I)
SKIP = re.compile(r"virtual core|xtest|power button|sleep button|video bus|lid switch|intel hid|headset|"
                  r"webcam|camera|hdmi|jack|consumer control|system control|wireless hotkey", re.I)
LINE = re.compile(r"↳\s*(.+?)\s+id=(\d+)\s+\[slave\s+(pointer|keyboard)", re.I)


def classify(name: str, kind: str) -> str | None:
    if SKIP.search(name):
        return None
    if TOUCHSCREEN.search(name) and not TOUCHPAD.search(name):
        return "touchscreen"
    if kind == "pointer":
        return "touchpad" if TOUCHPAD.search(name) else "mouse"
    return "keyboard"


def parse_xinput(text: str, enabled_ids: set[int] | None = None) -> list[dict]:
    """Parsuje 'xinput list'. Jedno urzadzenie moze miec kilka id (pointer i keyboard) - laczymy po nazwie."""
    out: dict[str, dict] = {}
    for line in text.splitlines():
        m = LINE.search(line)
        if not m:
            continue
        name, did, kind = m.group(1).strip(), int(m.group(2)), m.group(3).lower()
        typ = classify(name, kind)
        if not typ:
            continue
        d = out.setdefault(name, {"name": name, "type": typ, "ids": []})
        if typ == "touchscreen" or d["type"] == "touchscreen":
            d["type"] = "touchscreen"
        elif d["type"] == "keyboard" and typ in ("touchpad", "mouse"):
            d["type"] = typ
        d["ids"].append(did)
    return list(out.values())


class InputControl:
    def __init__(self, cfg: dict, lid_dir: str = "/sys/bus/iio/devices"):
        self.cfg = cfg
        self.lid_dir = Path(lid_dir)
        self.tablet = False
        self.error = ""
        self.devices: list[dict] = []

    def env(self) -> dict:
        e = dict(os.environ)
        e.setdefault("DISPLAY", self.cfg.get("display", ":0"))
        e.setdefault("XAUTHORITY", str(Path.home() / ".Xauthority"))
        return e

    async def _run(self, *args) -> tuple[int, str]:
        if not shutil.which("xinput"):
            return 127, "brak programu xinput"
        proc = await asyncio.create_subprocess_exec("xinput", *args, env=self.env(),
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=5)
        except asyncio.TimeoutError:
            proc.kill()
            return 124, "xinput nie odpowiada"
        return proc.returncode, out.decode("utf-8", "replace")

    async def list(self) -> list[dict]:
        rc, out = await self._run("list")
        if rc != 0:
            self.error = "Brak sesji ekranu (X) albo programu xinput" if rc != 0 else ""
            return []
        self.error = ""
        devs = parse_xinput(out)
        for d in devs:
            rc2, props = await self._run("list-props", str(d["ids"][0]))
            d["enabled"] = not re.search(r"Device Enabled \(\d+\):\s*0", props or "")
        self.devices = devs
        return devs

    def lid_angle(self) -> int | None:
        try:
            for dev in self.lid_dir.iterdir():
                name = (dev / "name").read_text().strip() if (dev / "name").exists() else ""
                if "lid-angle" in name or "lid_angle" in name:
                    return int((dev / "in_angl_raw").read_text().strip())
        except (OSError, ValueError):
            pass
        return None

    def wanted_off(self, devs: list[dict]) -> set[str]:
        mode = self.cfg.get("mode", "manual")
        if mode == "off":
            return set()
        if mode == "auto":
            return {d["name"] for d in devs if d["type"] in ("keyboard", "touchpad")} if self.tablet else set()
        return {n for n in self.cfg.get("disabled", [])}

    async def apply(self) -> dict:
        devs = await self.list()
        if self.cfg.get("mode") == "auto":
            ang = self.lid_angle()
            if ang is not None:
                self.tablet = ang >= int(self.cfg.get("tablet_angle", 200))
        off = self.wanted_off(devs)
        changed = 0
        for d in devs:
            want = d["name"] not in off or d["type"] == "touchscreen"
            if want != d.get("enabled", True):
                for i in d["ids"]:
                    await self._run("enable" if want else "disable", str(i))
                d["enabled"] = want
                changed += 1
                log.info("%s: %s", "Wlaczono" if want else "Wylaczono", d["name"])
        return {"changed": changed}

    def status(self) -> dict:
        return {"mode": self.cfg.get("mode", "manual"), "disabled": list(self.cfg.get("disabled", [])),
                "tablet": self.tablet, "lid_angle": self.lid_angle(), "devices": self.devices, "error": self.error,
                "tablet_angle": int(self.cfg.get("tablet_angle", 200))}

    async def loop(self, interval: float = 3.0):
        """Co kilka sekund: nowe urzadzenia (USB), restart X, tryb tabletu - stan zawsze zgodny z ustawieniami."""
        while True:
            try:
                await self.apply()
            except Exception as exc:  # noqa: BLE001
                log.debug("Wejscia: %s", exc)
            await asyncio.sleep(interval if self.cfg.get("mode") == "auto" else 15)
