"""Obracanie ekranu DomHuba wedlug czujnika przyspieszenia w pokrywie (Lenovo Yoga 11e: cros-ec-accel, location=lid).

Dlaczego wlasne, a nie iio-sensor-proxy: kiosk to goly X bez pulpitu (nikt nie slucha proxy), a Yoga 11e nie zglasza
trybu tabletu (jadro wylaczylo SW_TABLET_MODE). Czujnik czytamy wprost z /sys/bus/iio (in_accel_{x,y,z}_raw).

Algorytm jak iio-sensor-proxy (orientation.c): grawitacja rzutowana na plaszczyzne ekranu; os dominujaca daje jedna z
4 pozycji czujnika (raw 0..3: 0 = y w dol "normalnie", 1 = x w gore "prawa", 2 = y w gore "do gory nogami",
3 = x w dol "lewa"). Ekran plasko (grawitacja prostopadle) albo blisko przekatnej = bez zmiany. Nowa pozycja musi
trwac `delay` s (polozenie w trakcie obracania nie przelacza obrazu).

Pozycja czujnika -> obrot obrazu: rot = (znak * raw + przesuniecie) mod 4, kolejnosc obrotow xrandr
normal, right, inverted, left. Domyslnie znak +1, przesuniecie 0 (konwencja iio-sensor-proxy). Czujniki bywaja
zamontowane inaczej (to powod "zle wykrywa"), wiec Piotr kalibruje: stawia DomHuba w danej pozycji i wybiera, jak ma
wygladac obraz. Kazda taka probka trafia do calib {raw: obrot}; wybieramy (znak, przesuniecie) zgodne z
najwieksza liczba probek (przy remisie z nowsza). Jedna probka ustawia przesuniecie, dwie sasiednie - takze znak.

Tryby: auto_landscape (domyslny: tylko poziomo, normalnie albo do gory nogami - panel jest poziomy),
auto (wszystkie 4; w pionie panel sam przechodzi na widok prosty), fixed (zawsze `fixed`), off (DomHub nie rusza
obrotu - zostaje ROTATE z kiosk.env).
Obraz: xrandr --output X --rotate R, potem `xinput map-to-output` dla ekranu dotykowego (dotyk obraca sie z obrazem).
Ustawienia i kalibracja: /var/lib/domhub/rotation.json. Testy podmieniaja iio_dir i run (bez prawdziwego X).
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
import shutil
import time
from pathlib import Path

log = logging.getLogger("domhub.rotation")

ROTS = ("normal", "right", "inverted", "left")          # kolejnosc obrotu zgodnie z ruchem wskazowek
NAMES = {"normal": "normalnie", "right": "obrócony w prawo", "inverted": "do góry nogami", "left": "obrócony w lewo"}
MODES = ("auto_landscape", "auto", "fixed", "off")
DEFAULTS = {"mode": "auto_landscape", "fixed": "normal", "delay": 1.5, "calib": {}, "sensor": "auto"}
TOUCH = re.compile(r"touch|elan|atmel|goodix|raydium|wacom", re.I)
NOT_TOUCH = re.compile(r"pad|keyboard|pen|stylus|eraser", re.I)


def raw_position(x: float, y: float, z: float, prev: int | None = None) -> int | None:
    """Pozycja czujnika 0..3 albo None (plasko / niejednoznacznie -> bez zmiany)."""
    g = math.sqrt(x * x + y * y + z * z)
    if g <= 0:
        return None
    plane = math.sqrt(x * x + y * y)
    if plane < 0.45 * g:                  # ekran prawie poziomo (lezy) - czujnik nie wie, gdzie gora
        return None
    ang = math.degrees(math.atan2(y, x))  # kierunek grawitacji w plaszczyznie ekranu
    k = round((ang + 90) / 90) % 4        # -90 -> 0 (y w dol), 0 -> 1, 90 -> 2, 180 -> 3
    centre = k * 90 - 90
    off = abs((ang - centre + 180) % 360 - 180)
    if off > 30 and prev is not None:     # blisko przekatnej (45 st.): zostaje poprzednia pozycja
        return prev
    if off > 40:
        return None
    return k


def fit(calib: dict) -> tuple[int, int]:
    """(znak, przesuniecie) najlepiej zgodne z probkami kalibracji {raw: obrot} (kolejnosc = od najstarszej)."""
    items = [(int(k), ROTS.index(v)) for k, v in calib.items() if str(k).isdigit() and v in ROTS]
    if not items:
        return 1, 0
    best, best_score = (1, 0), (-1, -1)
    for sign in (1, -1):
        for off in range(4):
            hits = [i for i, (r, rot) in enumerate(items) if (sign * r + off) % 4 == rot]
            score = (len(hits), max(hits) if hits else -1)       # remis: wygrywa zgodnosc z nowsza probka
            if score > best_score or (score == best_score and sign == 1 and best[0] == -1):
                best, best_score = (sign, off), score
    return best


def rotation_for(raw: int, calib: dict) -> str:
    sign, off = fit(calib)
    return ROTS[(sign * raw + off) % 4]


async def run_cmd(prog: str, *args: str, env=None, timeout: float = 6.0) -> tuple[int, str]:
    if not shutil.which(prog):
        return 127, f"brak programu {prog}"
    try:
        p = await asyncio.create_subprocess_exec(prog, *args, env=env, stdout=asyncio.subprocess.PIPE,
                                                 stderr=asyncio.subprocess.STDOUT)
        out, _ = await asyncio.wait_for(p.communicate(), timeout)
        return p.returncode, out.decode("utf-8", "replace")
    except asyncio.TimeoutError:
        return 124, f"{prog} nie odpowiada"
    except OSError as exc:
        return 126, str(exc)


class Rotation:
    POLL = 0.5             # s, odczyt czujnika w trybie automatycznym
    CHECK = 15             # s, sprawdzenie, czy obrot na ekranie dalej taki, jak trzeba (restart X)

    def __init__(self, path: Path, iio_dir: str = "/sys/bus/iio/devices", display: str = ":0", run=run_cmd):
        self.path = Path(path)
        self.iio_dir = Path(iio_dir)
        self.display = display
        self.run = run
        self.cfg = dict(DEFAULTS)
        self.load()
        self.raw: int | None = None          # stabilna pozycja czujnika
        self._cand: tuple[int | None, float] = (None, 0.0)
        self.accel: tuple[float, float, float] | None = None
        self.current = ""                   # obrot obrazu (xrandr)
        self.output = ""
        self.error = ""
        self._checked = 0.0
        self.on_change = None               # async: panel dostaje nowy stan
        self.last_auto = 0.0

    # --- ustawienia -------------------------------------------------------------------------------------
    def load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self.cfg.update({k: data[k] for k in DEFAULTS if k in data})
        except (OSError, ValueError):
            pass
        self.cfg["calib"] = {str(k): v for k, v in (self.cfg.get("calib") or {}).items()
                             if str(k) in ("0", "1", "2", "3") and v in ROTS}

    def save(self, changes: dict) -> dict:
        new = dict(self.cfg)
        if changes.get("mode") in MODES:
            new["mode"] = changes["mode"]
        if changes.get("fixed") in ROTS:
            new["fixed"] = changes["fixed"]
        if "delay" in changes:
            new["delay"] = max(0.5, min(10.0, float(changes["delay"])))
        if "sensor" in changes:
            new["sensor"] = str(changes["sensor"] or "auto")[:40]
        if changes.get("calib_reset"):
            new["calib"] = {}
        self.cfg = new
        self._write()
        return self.cfg

    def _write(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.cfg, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    # --- czujnik ----------------------------------------------------------------------------------------
    def sensors(self) -> list[dict]:
        out = []
        try:
            devs = sorted(self.iio_dir.iterdir())
        except OSError:
            return out
        for d in devs:
            if not (d / "in_accel_x_raw").exists():
                continue
            rd = lambda f: (d / f).read_text().strip() if (d / f).exists() else ""  # noqa: E731
            try:
                name, loc = rd("name"), rd("location") or rd("label")
            except OSError:
                name, loc = "", ""
            out.append({"id": d.name, "name": name, "location": loc})
        return out

    def sensor(self) -> dict | None:
        found = self.sensors()
        want = self.cfg.get("sensor", "auto")
        for s in found:
            if want != "auto" and s["id"] == want:
                return s
        for s in found:                     # pokrywa (ekran) - ta obraca sie razem z obrazem
            if "lid" in s["location"].lower() or "lid" in s["name"].lower() or "display" in s["location"].lower():
                return s
        return next((s for s in found if "base" not in s["location"].lower()), found[0] if found else None)

    def read(self, s: dict) -> tuple[float, float, float] | None:
        d = self.iio_dir / s["id"]
        try:
            v = [float((d / f"in_accel_{a}_raw").read_text().strip()) for a in "xyz"]
        except (OSError, ValueError):
            return None
        for f in ("in_accel_mount_matrix", "mount_matrix"):   # macierz montazu z jadra (gdy jest)
            p = d / f
            if p.exists():
                try:
                    rows = [[float(x) for x in r.split(",")] for r in p.read_text().strip().split(";")]
                    if len(rows) == 3 and all(len(r) == 3 for r in rows):
                        v = [sum(rows[i][j] * v[j] for j in range(3)) for i in range(3)]
                except (OSError, ValueError):
                    pass
                break
        return v[0], v[1], v[2]

    def sample(self, now: float | None = None) -> int | None:
        """Jeden odczyt czujnika; zwraca stabilna pozycje (po `delay` s bez zmiany)."""
        now = time.monotonic() if now is None else now
        s = self.sensor()
        if s is None:
            self.accel = None
            return self.raw
        acc = self.read(s)
        self.accel = acc
        if acc is None:
            return self.raw
        k = raw_position(*acc, prev=self.raw)
        if k is None:
            self._cand = (None, now)
            return self.raw
        if k != self._cand[0]:
            self._cand = (k, now)
        if k != self.raw and now - self._cand[1] >= float(self.cfg.get("delay", 1.5)):
            self.raw = k
        elif self.raw is None:
            self.raw = k
        return self.raw

    def wanted(self) -> str | None:
        """Obrot, ktory powinien byc teraz na ekranie (None = nie ruszaj)."""
        mode = self.cfg.get("mode", "auto_landscape")
        if mode == "off":
            return None
        if mode == "fixed":
            return self.cfg.get("fixed", "normal")
        if self.raw is None:
            return None
        rot = rotation_for(self.raw, self.cfg["calib"])
        if mode == "auto_landscape" and rot in ("left", "right"):
            return None                      # na boku: w tym trybie zostaje obecny poziomy obraz
        return rot

    # --- ekran (X) --------------------------------------------------------------------------------------
    def env(self) -> dict:
        e = dict(os.environ)
        e.setdefault("DISPLAY", self.display)
        e.setdefault("XAUTHORITY", str(Path.home() / ".Xauthority"))
        return e

    async def query(self) -> str:
        rc, out = await self.run("xrandr", "--query", env=self.env())
        if rc != 0:
            self.error = "Brak sesji ekranu (X) albo programu xrandr"
            return ""
        self.error = ""
        for line in out.splitlines():
            m = re.match(r"^(\S+) connected(?: primary)?(?: \d+x\d+\+\d+\+\d+)?(?: (normal|left|inverted|right))? \(", line)
            if m:
                self.output = m.group(1)
                self.current = m.group(2) or "normal"
                return self.current
        self.error = "xrandr nie pokazuje podlaczonego ekranu"
        return ""

    async def apply(self, rot: str) -> bool:
        if rot not in ROTS:
            return False
        if not self.output:
            await self.query()
        if not self.output:
            return False
        rc, out = await self.run("xrandr", "--output", self.output, "--rotate", rot, env=self.env())
        if rc != 0:
            self.error = f"xrandr: {out.strip()[:120]}"
            log.warning("Obrot ekranu %s: %s", rot, self.error)
            return False
        self.current = rot
        await self.map_touch()
        log.info("Ekran: %s", rot)
        return True

    async def map_touch(self):
        """Dotyk podaza za obrazem: map-to-output liczy macierz z obrotu wyjscia (jak w kiosk-session.sh)."""
        rc, out = await self.run("xinput", "list", "--name-only", env=self.env())
        if rc != 0:
            return
        for name in out.splitlines():
            name = name.strip()
            if not name or not TOUCH.search(name) or NOT_TOUCH.search(name):
                continue
            rc2, ids = await self.run("xinput", "list", "--id-only", f"pointer:{name}", env=self.env())
            for i in ids.split():
                if i.isdigit():
                    await self.run("xinput", "map-to-output", i, self.output, env=self.env())

    # --- akcje z panelu ---------------------------------------------------------------------------------
    async def set_now(self, rot: str, learn: bool = True) -> dict:
        """Przycisk "tak ma byc": obraz od razu; w trybie automatycznym zapamietuje te pozycje czujnika."""
        learned = False
        if learn and self.cfg["mode"] in ("auto", "auto_landscape") and self.raw is not None:
            calib = {k: v for k, v in self.cfg["calib"].items() if k != str(self.raw)}
            calib[str(self.raw)] = rot                     # nowsza probka na koncu (fit: remis = nowsza)
            self.cfg["calib"] = calib
            self._write()
            learned = True
            log.info("Obrot: kalibracja pozycja %s -> %s (%s)", self.raw, rot, fit(calib))
        elif self.cfg["mode"] == "fixed":
            self.cfg["fixed"] = rot
            self._write()
        ok = await self.apply(rot)
        return {"ok": ok, "learned": learned}

    def status(self) -> dict:
        s = self.sensor()
        sign, off = fit(self.cfg["calib"])
        sensor_rot = rotation_for(self.raw, self.cfg["calib"]) if self.raw is not None else None
        return {"mode": self.cfg["mode"], "fixed": self.cfg["fixed"], "delay": self.cfg["delay"],
                "sensor": self.cfg.get("sensor", "auto"), "sensors": self.sensors(), "using": s["id"] if s else None,
                "sensor_location": s["location"] if s else "", "accel": [round(a) for a in self.accel] if self.accel else None,
                "raw": self.raw, "sensor_rot": sensor_rot, "current": self.current, "output": self.output,
                "calib": self.cfg["calib"], "calibrated": bool(self.cfg["calib"]), "mirror": sign == -1, "offset": off,
                "error": self.error, "names": NAMES}

    def brief(self) -> dict:
        return {"mode": self.cfg["mode"], "current": self.current or "normal", "sensor": self.raw is not None}

    async def loop(self):
        while True:
            try:
                await self.tick()
            except Exception as exc:  # noqa: BLE001
                log.debug("Obrot: %s", exc)
            await asyncio.sleep(self.POLL if self.cfg["mode"] in ("auto", "auto_landscape") else 5)

    async def tick(self, now: float | None = None):
        mode = self.cfg["mode"]
        if mode in ("auto", "auto_landscape"):
            self.sample(now)
        if mode == "off":
            return
        t = time.monotonic()
        if not self.current or t - self._checked > self.CHECK:      # po restarcie X obrot wraca do kiosk.env
            self._checked = t
            await self.query()
        want = self.wanted()
        if want and self.current and want != self.current:
            if await self.apply(want) and self.on_change:
                await self.on_change()
