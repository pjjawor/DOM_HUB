#!/usr/bin/env python3
"""DomHub - domowe centrum dowodzenia.

Jedna usluga: serwuje panel dotykowy, steruje urzadzeniami Tuya po sieci
lokalnej, pobiera pogode, obsluguje glos (Vosk), rozmowe (Gemini API) i mowe
(Piper / espeak-ng), podswietlenie ekranu oraz kolektor zuzycia pradu (energy.py).
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import shutil
import socket
import ssl
import sys
import threading
import time
import tomllib
import weakref
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

from aiohttp import ClientSession, ClientTimeout, WSMsgType, web

import assistant
import automations
import audio
import bluetooth
import battery
import care
import discovery
import energy
import estimates
import health
import home
import inputs
import intents
import lan_devices
import live
import news
import presence
import remote
import report
import rotation
import sensors
import status as status_mod
import transcribe
import tuya_cloud
import updater
import vad
import voice_engines
import wake
from speech import Speaker, VoiceListener

log = logging.getLogger("domhub")
HERE = Path(__file__).resolve().parent

DEFAULTS = {
    "general": {"port": 8080, "bind": "127.0.0.1", "city": "Poznań",
                "latitude": 52.4064, "longitude": 16.9252},
    "screen": {"idle_seconds": 180, "brightness_day": 80, "brightness_night": 15,
               "night_start": "22:30", "night_end": "06:30",
               "saver": "news", "saver_brightness": 30, "saver_night_off": True,
               "saver_seconds": 12, "saver_news": True, "saver_weather_every": 4, "saver_energy_every": 6,
               # zegar na wygaszaczu i Mochi miedzy slajdami
               "saver_clock_style": "bold", "saver_clock_size": 150, "saver_clock_color": "#e8edf5",
               "saver_clock_seconds": False, "saver_date": True, "saver_weather": True,
               "saver_mochi_every": 5, "saver_mochi_topics": ["pogoda", "godzina", "ciekawostka", "prad"],
               # po ilu minutach wygaszacza ekran gasnie calkowicie (0 = wygaszacz do dotkniecia)
               "saver_minutes": 10,
               # backlight = podswietlenie 0 (sprawdzone) | display_off = wylaczony wyswietlacz (xset dpms, eksperymentalnie:
               # na Yoga 11e 2026-12-15 obraz nie wrocil po dotyku). Stara wartosc "dpms" = backlight.
               "off_method": "backlight",
               "away_off": True,           # nikogo nie ma w domu (presence) -> ekran wylaczony
               "arrive": "saver"},         # powrot do domu: saver | panel | dark
    "sound": {"volume": 60, "timer": True, "notify": False, "voice": True,
              "quiet_start": "22:00", "quiet_end": "07:00"},
    "voice": {"enabled": True, "wake_words": list(wake.DEFAULT_WAKE), "wake_sensitivity": "high",
              "listen_seconds": 7, "input_device": "auto", "output_device": "auto",
              "model_dir": "/var/lib/domhub/vosk/vosk-model-small-pl-0.22",
              "tts": "piper", "piper_voice": "/var/lib/domhub/piper/pl_PL-gosia-medium.onnx",
              **transcribe.STT_DEFAULTS},   # rozpoznawanie pytania: Gemini (gdy jest klucz) z zapasem Vosk
    "gemini": {"api_key": "", "model": "gemini-3.1-flash-lite"},
    "tuya": {"devices_file": "/etc/domhub/devices.json", "poll_seconds": 20, "updatedps": True,
             "discovery": True},   # nasluch rozgloszen: urzadzenie znajduje sie samo po zmianie adresu IP
    "energy": {},
    "devices": {},
    "lan": {},                # Shelly, WLED, Tasmota, WiZ (scanner.LAN_DEFAULTS)
    "bluetooth": {},          # bluetooth.BLUETOOTH_DEFAULTS
    "battery": dict(battery.BATTERY_DEFAULTS),      # ladowanie do 80%, brak pradu
    "alerts": dict(care.ALERT_DEFAULTS),            # ostrzezenia IMGW, progi "Na teraz"
    "backup": dict(care.BACKUP_DEFAULTS),           # kopia ustawien
}


def load_config(path: Path) -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    if path.exists():
        with open(path, "rb") as fh:
            user = tomllib.load(fh)
        for section, values in user.items():
            if isinstance(values, dict) and isinstance(cfg.get(section), dict):
                cfg[section].update(values)
            else:
                cfg[section] = values
    else:
        log.warning("Brak pliku konfiguracji %s - uzywam wartosci domyslnych", path)
    cfg["energy"] = energy.merged_config(cfg.get("energy"))
    cfg["update"] = dict(updater.UPDATE_DEFAULTS, **(cfg.get("update") or {}))
    cfg["assistant"] = dict(assistant.ASSISTANT_DEFAULTS, **(cfg.get("assistant") or {}))
    cfg["input"] = dict(inputs.INPUT_DEFAULTS, **(cfg.get("input") or {}))
    cfg["news"] = news.merged_config(cfg.get("news"))
    cfg["remote"] = dict(remote.REMOTE_DEFAULTS, **(cfg.get("remote") or {}))
    cfg["presence"] = dict(presence.PRESENCE_DEFAULTS, **(cfg.get("presence") or {}))
    return cfg


# --------------------------------------------------------------------------
# Urzadzenia Tuya
# --------------------------------------------------------------------------
BULB_CATEGORIES = {"dj", "dd", "fwd", "dc", "xdd", "tgq", "tgkg"}
PLUG_CATEGORIES = {"cz", "pc"}   # gniazdka i listwy - moga miec pomiar mocy
# czujniki: temperatura, otwarcie, ruch, obecnosc (mmWave), dym, gaz, woda, CO, CO2, swiatlo, powietrze - bez wlacznika
SENSOR_CATEGORIES = {"wsdcg", "qxj", "mcs", "pir", "hps", "ywbj", "rqbj", "jwbj", "sj", "cobj", "co2bj", "ldcg", "pm2.5",
                     "hjjcy", "zd"}


class TuyaDevice:
    """Jedno fizyczne urzadzenie. Moze wystawiac kilka encji (np. listwa)."""

    def __init__(self, raw: dict, override: dict, updatedps: bool = True):
        self.id = raw["id"]
        self.key = raw.get("key", "")
        self.name = override.get("name") or raw.get("name") or self.id
        self.room = override.get("room", "")
        self.hidden = bool(override.get("hidden", False))
        self.category = raw.get("category", "")
        self.product = str(raw.get("product_name") or "")      # np. "KP... A60 14W RGB+CW" - moc do szacowania zuzycia
        self.forced_kind = override.get("type", "")
        self.ip = raw.get("ip") or None
        self.mapping = raw.get("mapping") if isinstance(raw.get("mapping"), dict) else {}
        # wyjscia (kanaly) wg mapping z devices.json: switch_1..switch_8; switch_usb1 to NIE jest kanal
        self.gang_dps = sorted((str(k) for k, m in self.mapping.items()
                                if isinstance(m, dict) and re.fullmatch(r"switch_\d+", str(m.get("code", "")))),
                               key=int)
        try:
            self.version = float(raw.get("version") or 3.3)
        except (TypeError, ValueError):
            self.version = 3.3
        self.dps: dict = {}
        self.online = False
        self.fresh = False        # ostatni odczyt sie udal (kolektor pradu nie bierze starych wartosci)
        self.misses = 0           # nieudane odczyty pod rzad (offline dopiero po MISS_LIMIT)
        self.version_sure = False  # wersja protokolu z rozgloszenia urzadzenia (nie zgadujemy innej)
        self._version_try = -1e9
        self.version_found = False  # wersja znaleziona proba - do zapisania w devices.json
        self.key_error = False    # urzadzenie odrzuca klucz (np. po ponownym sparowaniu w aplikacji)
        self.woken = 0.0          # kiedy ostatnio odczyt wymusilo rozgloszenie (discovery)
        self.kind = self.forced_kind or ("bulb" if self.category in BULB_CATEGORIES else
                                         "sensor" if self.category in SENSOR_CATEGORIES else "switch")
        self.bulb_type = "B"
        self._dev = None
        # DPS pomiaru (moc, napiecie, prad) - do prosby o swiezy odczyt przed status()
        dm = energy.TuyaSource.dps_map(self.mapping, override)
        self.meter_dps = [int(d) for d, _ in dm.values() if str(d).isdigit()]
        self.power_dps = dm["power"][0]
        self.updatedps = updatedps

    def _device(self):
        import tinytuya
        if self._dev is None:
            if self.ip:
                dev = tinytuya.Device(self.id, self.ip, self.key, version=self.version)
            else:  # brak IP w devices.json - tinytuya znajdzie urzadzenie w sieci
                dev = tinytuya.Device(self.id, None, self.key)
            dev.set_socketTimeout(3)
            dev.set_socketRetryLimit(1)
            dev.set_socketPersistent(False)
            self._dev = dev
        return self._dev

    def set_address(self, ip: str, version: str = "") -> bool:
        """Nowy adres z rozgloszenia; True, gdy cos sie zmienilo (polaczenie tworzone od nowa)."""
        changed = ip != self.ip
        self.ip = ip
        if version:
            try:
                v = float(version)
            except ValueError:
                v = self.version
            if v != self.version:
                self.version, changed = v, True
            self.version_sure = True
        if changed:
            self._dev = None
        return changed

    def _maybe_meter(self) -> bool:
        return self.power_dps in self.dps or (not self.dps and self.category in PLUG_CATEGORIES)

    # --- wywolania blokujace, uruchamiane w puli watkow -------------------
    MISS_LIMIT = 2                 # tyle nieudanych odczytow pod rzad (co ok. 20 s) = "nie odpowiada"
    VERSION_RETRY = 600            # szukanie wersji protokolu najwyzej co 10 min
    BAD_KEY = ("914", "904")       # 914: zly klucz albo wersja, 904: nieczytelna odpowiedz (zwykle wersja)

    def _status(self):
        try:
            dev = self._device()
            if self.updatedps and self.meter_dps and self._maybe_meter():
                try:  # czesc gniazdek odswieza moc dopiero na prosbe
                    dev.updatedps(self.meter_dps, nowait=True)
                except Exception:  # noqa: BLE001
                    pass
            return dev.status()
        except Exception as exc:  # noqa: BLE001
            return {"Error": str(exc)}

    @staticmethod
    def _good(res) -> bool:
        return isinstance(res, dict) and isinstance(res.get("dps"), dict)

    def _find_version(self):
        """Zly klucz albo zla wersja protokolu (tinytuya nie rozroznia): sprobuj pozostalych wersji."""
        if self.version_sure or not self.ip or time.monotonic() - self._version_try < self.VERSION_RETRY:
            return None
        self._version_try = time.monotonic()
        old = self.version
        for v in (3.5, 3.4, 3.3, 3.1):
            if v == old:
                continue
            self.version, self._dev = v, None
            res = self._status()
            if self._good(res):
                log.info("Tuya %s: protokol %.1f (w devices.json byl %.1f)", self.name, v, old)
                self.version_sure = self.version_found = True
                return res
        self.version, self._dev = old, None
        return None

    def poll(self):
        res = self._status()
        if not self._good(res) and self.online:     # zgubiony pakiet na slabym Wi-Fi: od razu druga proba
            self._dev = None
            res = self._status()
        if not self._good(res) and isinstance(res, dict) and str(res.get("Err", "")) in self.BAD_KEY:
            res = self._find_version() or res
        if self._good(res):
            self.dps.update({str(k): v for k, v in res["dps"].items()})
            self.online = self.fresh = True
            self.misses = 0
            self.key_error = False
            self._classify()
        else:
            self.fresh = False
            self.misses += 1
            # tinytuya Err 914: "Check device key or version" - zly klucz lokalny
            self.key_error = isinstance(res, dict) and str(res.get("Err", "")) == "914"
            if self.key_error or self.misses >= self.MISS_LIMIT:
                self.online = False
            self._dev = None
            log.debug("Tuya %s: brak odpowiedzi (%d): %s", self.name, self.misses, res)

    def _classify(self):
        if self.forced_kind:
            self.kind = self.forced_kind
        elif self.category in SENSOR_CATEGORIES:
            self.kind = "sensor"
        elif self.category in PLUG_CATEGORIES:
            self.kind = "switch"
        elif any(isinstance(m, dict) and m.get("code") == "switch_led" for m in self.mapping.values()):
            self.kind = "bulb"
        elif "20" in self.dps and isinstance(self.dps.get("20"), bool):
            self.kind = "bulb"
        elif self.category in BULB_CATEGORIES:
            self.kind = "bulb"
        else:
            self.kind = "switch"
        if self.kind == "bulb":
            self.bulb_type = "B" if "20" in self.dps else "A"

    def write(self, values: dict):
        err = None
        for attempt in range(2):              # pierwsza proba potrafi zginac na slabym Wi-Fi (wartosci sa stale, nie "przelacz")
            try:
                dev = self._device()
                if len(values) == 1:
                    (k, v), = values.items()
                    res = dev.set_value(k, v)
                else:
                    res = dev.set_multiple_values(values)
                if isinstance(res, dict) and res.get("Error"):
                    raise RuntimeError(res["Error"])
                self.dps.update({str(k): v for k, v in values.items()})
                self.online, self.misses = True, 0
                return
            except Exception as exc:  # noqa: BLE001
                err = exc
                self._dev = None
                if attempt == 0:
                    time.sleep(0.4)
        self.online = self.fresh = False
        self.misses = self.MISS_LIMIT
        raise RuntimeError(f"{self.name}: {err}") from err

    def sensor_values(self) -> dict:
        """Czujnik Tuya (temperatura, otwarcie, ruch...): wartosci wg "mapping" z devices.json."""
        return sensors.from_tuya(self.mapping, self.dps) if self.kind == "sensor" else {}

    # --- mapowanie na encje panelu ----------------------------------------
    def _bulb_map(self):
        if self.bulb_type == "B":
            return {"sw": "20", "bri": "22", "lo": 10, "hi": 1000, "mode": "21",
                    "temp": "23", "color": "24"}
        return {"sw": "1", "bri": "2" if isinstance(self.dps.get("2"), int) else "3",
                "lo": 25, "hi": 255, "mode": None, "temp": None, "color": None}

    def _caps(self, m) -> list[str]:
        codes = {v.get("code") for v in self.mapping.values() if isinstance(v, dict)}
        caps = ["brightness"]
        if m["temp"] and ("temp_value_v2" in codes or m["temp"] in self.dps):
            caps.append("temp")
        if m["color"] and ("colour_data_v2" in codes or m["color"] in self.dps):
            caps.append("color")
        return caps

    def entities(self) -> list[dict]:
        if self.hidden or self.kind == "sensor":      # czujniki pokazuje lista czujnikow (state.sensors), nie wlacznik
            return []
        base = {"device": self.id, "room": self.room, "online": self.online}
        if self.key_error:
            base["key_error"] = True
        if self.kind == "bulb":
            m = self._bulb_map()
            raw = self.dps.get(m["bri"])
            bri = None
            if isinstance(raw, int):
                bri = round((raw - m["lo"]) * 100 / (m["hi"] - m["lo"]))
                bri = max(1, min(100, bri))
            mode = self.dps.get(m["mode"]) if m["mode"] else "white"
            hsv = hsv_parse(self.dps.get(m["color"])) if m["color"] else None
            if mode == "colour" and hsv:
                bri = max(1, min(100, round(hsv[2] / 10)))
            temp = self.dps.get(m["temp"]) if m["temp"] else None
            return [dict(base, id=self.id, name=self.name, kind="bulb",
                         on=bool(self.dps.get(m["sw"], False)), brightness=bri,
                         mode=mode or "white", caps=self._caps(m),
                         temp=round(temp / 10) if isinstance(temp, int) else None,
                         color=hsv_to_hex(hsv[0], hsv[1]) if hsv else None)]
        gangs = self.gang_dps or [k for k in ("1", "2", "3", "4", "5", "6", "7", "8")
                                  if isinstance(self.dps.get(k), bool)] or ["1"]
        out = []
        for g in gangs:
            name = self.name if len(gangs) == 1 else f"{self.name} {g}"
            out.append(dict(base, id=f"{self.id}:{g}" if len(gangs) > 1 else self.id,
                            name=name, kind="switch", on=bool(self.dps.get(g, False)),
                            brightness=None))
        return out

    def command(self, entity_id: str, on=None, brightness=None, temp=None, color=None) -> dict:
        """Polecenie panelu -> wartosci DPS. temp: 0 (cieple) - 100 (zimne); color: "#rrggbb"."""
        values: dict = {}
        if self.kind == "bulb":
            m = self._bulb_map()
            cur_mode = self.dps.get(m["mode"]) if m["mode"] else "white"
            if color is not None and m["color"]:
                h, s, _v = hex_to_hsv(color)
                old = hsv_parse(self.dps.get(m["color"]))
                v = (old[2] if old and cur_mode == "colour" else 1000)
                if brightness is not None:
                    v = max(10, min(1000, int(brightness) * 10))
                values[m["mode"]] = "colour"
                values[m["color"]] = hsv_format(h, s, v)
                on = True if on is None else on
            else:
                if temp is not None and m["temp"]:
                    values[m["temp"]] = max(0, min(1000, int(temp) * 10))
                    values[m["mode"]] = "white"
                    on = True if on is None else on
                if brightness is not None:
                    pct = max(1, min(100, int(brightness)))
                    if cur_mode == "colour" and m["color"] and temp is None:
                        old = hsv_parse(self.dps.get(m["color"])) or (0, 0, 1000)
                        values[m["color"]] = hsv_format(old[0], old[1], pct * 10)
                    else:
                        values[m["bri"]] = round(m["lo"] + pct * (m["hi"] - m["lo"]) / 100)
                        if m["mode"] and cur_mode not in (None, "white"):
                            values[m["mode"]] = "white"
                    if on is None:
                        on = True
            if on is not None:
                values[m["sw"]] = bool(on)
        else:
            gang = entity_id.split(":", 1)[1] if ":" in entity_id else "1"
            if on is not None:
                values[gang] = bool(on)
        return values


def hsv_parse(raw) -> tuple[int, int, int] | None:
    """Tuya colour_data_v2: 12 znakow hex hhhhssssvvvv (h 0-360, s i v 0-1000)."""
    if not isinstance(raw, str) or len(raw) != 12:
        return None
    try:
        return int(raw[0:4], 16), int(raw[4:8], 16), int(raw[8:12], 16)
    except ValueError:
        return None


def hsv_format(h: int, s: int, v: int) -> str:
    return f"{int(h) % 361:04x}{max(0, min(1000, int(s))):04x}{max(0, min(1000, int(v))):04x}"


def hex_to_hsv(color: str) -> tuple[int, int, int]:
    import colorsys
    c = color.lstrip("#")
    r, g, b = (int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    return round(h * 360), round(s * 1000), round(v * 1000)


def hsv_to_hex(h: int, s: int) -> str:
    import colorsys
    r, g, b = colorsys.hsv_to_rgb((h % 360) / 360, max(0, min(1000, s)) / 1000, 1.0)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


class DemoDevice:
    """Udawane urzadzenie - panel dziala, zanim podlaczysz prawdziwe swiatla."""

    def __init__(self, dev_id, name, room, kind):
        self.id, self.name, self.room, self.kind = dev_id, name, room, kind
        self.on, self.bri, self.online, self.hidden = False, 70, True, False
        self.temp, self.color, self.mode = 30, "#ff9a3c", "white"

    def poll(self):
        pass

    def entities(self):
        e = {"device": self.id, "id": self.id, "name": self.name, "room": self.room,
             "kind": self.kind, "online": True, "on": self.on,
             "brightness": self.bri if self.kind == "bulb" else None}
        if self.kind == "bulb":
            e.update(mode=self.mode, caps=["brightness", "temp", "color"], temp=self.temp,
                     color=self.color)
        return [e]

    def command(self, entity_id, on=None, brightness=None, temp=None, color=None):
        if self.kind == "bulb":
            if color is not None:
                self.color, self.mode = color, "colour"
                on = True if on is None else on
            if temp is not None:
                self.temp, self.mode = max(0, min(100, int(temp))), "white"
                on = True if on is None else on
            if brightness is not None:
                self.bri = max(1, min(100, int(brightness)))
                on = True if on is None else on
        if on is not None:
            self.on = bool(on)
        return {}

    def write(self, values):
        pass


class Locked(Exception):
    """Urzadzenie zablokowane w panelu (ustawienia urzadzen) - nie przelaczamy go wcale."""


class DeviceManager:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="tuya")
        self.devices: dict[str, TuyaDevice | DemoDevice] = {}
        self.locks: dict[str, asyncio.Lock] = {}
        self.locked: set[str] = set()      # encje zablokowane w panelu (Hub.apply_prefs)
        self.defaults: dict[str, dict] = {}  # encja -> jasnosc/barwa/kolor po wlaczeniu (Hub.apply_prefs)
        self.on_back = None                # wolane, gdy urzadzenie wraca po braku pradu (Hub.device_back)
        self.demo = False
        self.lan = lan_devices.LanStore(Path((cfg.get("update") or updater.UPDATE_DEFAULTS)["state_dir"]) / "lan_devices.json")
        self.load()

    def load(self):
        path = Path(self.cfg["tuya"]["devices_file"])
        overrides = self.cfg.get("devices", {})
        self.devices.clear()
        raw_list = []
        if path.exists():
            try:
                raw_list = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001
                log.error("Nie moge wczytac %s: %s", path, exc)
        for raw in raw_list:
            if not isinstance(raw, dict) or not raw.get("id") or not raw.get("key"):
                continue
            if raw.get("sub"):  # urzadzenia Zigbee za bramka - nieobslugiwane lokalnie
                continue
            dev = TuyaDevice(raw, overrides.get(raw["id"], {}),
                             updatedps=bool(self.cfg["tuya"].get("updatedps", True)))
            self.devices[dev.id] = dev
        self.devices.update(self.lan.build(overrides))     # Shelly, WLED, Tasmota, WiZ
        self.demo = not self.devices
        if self.demo:
            log.warning("Brak urzadzen w %s - tryb demo", path)
            for d in (DemoDevice("demo1", "Lampa sufitowa", "Pokój", "bulb"),
                      DemoDevice("demo2", "Lampka biurko", "Pokój", "bulb"),
                      DemoDevice("demo3", "Lodówka", "Kuchnia", "switch"),
                      DemoDevice("demo4", "Komputer", "Pokój", "switch"),
                      DemoDevice("demo5", "Mikrofala", "Kuchnia", "switch")):
                self.devices[d.id] = d
        self.locks = {i: asyncio.Lock() for i in self.devices}
        log.info("Urzadzenia: %d%s", len(self.devices), " (demo)" if self.demo else "")

    def entities(self) -> list[dict]:
        out = []
        for dev in self.devices.values():
            out.extend(dev.entities())
        return out

    async def _run(self, fn, *args):
        return await asyncio.get_running_loop().run_in_executor(self.pool, fn, *args)

    async def poll_all(self):
        async def one(dev):
            async with self.locks[dev.id]:
                await self._run(dev.poll)
            self.check_back(dev)
        await asyncio.gather(*(one(d) for d in list(self.devices.values())))

    async def set(self, entity_id: str, on=None, brightness=None, temp=None, color=None):
        dev = self.devices.get(entity_id.split(":", 1)[0])
        if dev is None:
            raise KeyError(entity_id)
        if entity_id in self.locked:
            name = next((e["name"] for e in dev.entities() if e["id"] == entity_id), entity_id)
            raise Locked(f"{name} jest zablokowane w panelu")
        async with self.locks[dev.id]:
            d = self.defaults.get(entity_id)
            if d and on is True and brightness is None and temp is None and color is None:
                cur = next((e for e in dev.entities() if e["id"] == entity_id), None)
                if cur is not None and not cur.get("on"):     # wlaczenie zgaszonej: od razu ustawienie domyslne
                    brightness, temp, color = d.get("brightness"), d.get("temp"), d.get("color")
            values = dev.command(entity_id, on=on, brightness=brightness, temp=temp, color=color)
            if values:
                await self._run(dev.write, values)

    def check_back(self, dev):
        """Urzadzenie widziane juz wczesniej wraca po przerwie (np. wlaczony prad przelacznikiem)."""
        online = bool(getattr(dev, "online", False))
        was = getattr(dev, "_was_online", None)
        dev._was_online = online
        if online and was is False and self.on_back:
            self.on_back(dev)

    async def set_many(self, entity_ids, on=None, brightness=None, temp=None, color=None) -> list[str]:
        results = await asyncio.gather(
            *(self.set(e, on=on, brightness=brightness, temp=temp, color=color) for e in entity_ids),
            return_exceptions=True)
        return [str(r) for r in results if isinstance(r, Exception)]

# --------------------------------------------------------------------------
# Pogoda (Open-Meteo, bez klucza)
# --------------------------------------------------------------------------
WMO = {0: ("Bezchmurnie", "☀️"), 1: ("Prawie bezchmurnie", "🌤️"), 2: ("Częściowe zachmurzenie", "⛅"),
       3: ("Pochmurno", "☁️"), 45: ("Mgła", "🌫️"), 48: ("Mgła osadzająca szadź", "🌫️"),
       51: ("Lekka mżawka", "🌦️"), 53: ("Mżawka", "🌦️"), 55: ("Gęsta mżawka", "🌧️"),
       56: ("Marznąca mżawka", "🌧️"), 57: ("Marznąca mżawka", "🌧️"),
       61: ("Lekki deszcz", "🌦️"), 63: ("Deszcz", "🌧️"), 65: ("Ulewny deszcz", "🌧️"),
       66: ("Marznący deszcz", "🌧️"), 67: ("Marznący deszcz", "🌧️"),
       71: ("Lekki śnieg", "🌨️"), 73: ("Śnieg", "🌨️"), 75: ("Intensywny śnieg", "❄️"),
       77: ("Ziarnisty śnieg", "🌨️"), 80: ("Przelotny deszcz", "🌦️"), 81: ("Przelotny deszcz", "🌧️"),
       82: ("Gwałtowne ulewy", "⛈️"), 85: ("Przelotny śnieg", "🌨️"), 86: ("Śnieżyca", "❄️"),
       95: ("Burza", "⛈️"), 96: ("Burza z gradem", "⛈️"), 99: ("Burza z gradem", "⛈️")}
DAYS = ["pon.", "wt.", "śr.", "czw.", "pt.", "sob.", "niedz."]


def _hm(iso) -> str:
    """'2026-12-13T07:52' -> '07:52'."""
    return str(iso)[11:16] if iso and len(str(iso)) >= 16 else ""


def _r1(v):
    return None if v is None else round(float(v), 1)


AQI_LEVELS = ((20, "bardzo dobre", "#2fd16b"), (40, "dobre", "#9be15d"), (60, "umiarkowane", "#ffcc00"),
              (80, "złe", "#ff8a00"), (100, "bardzo złe", "#ff3b30"))


def aqi_label(aqi: float) -> tuple[str, str]:
    for top, label, color in AQI_LEVELS:
        if aqi <= top:
            return label, color
    return "skrajnie złe", "#bf5af2"


def hours_from(hourly: dict, now_iso: str | None, n: int = 12) -> list[dict]:
    """Prognoza godzinowa od biezacej godziny: [{h, temp, rain, icon}]."""
    times = hourly.get("time") or []
    if not times:
        return []
    start = 0
    if now_iso:
        cur = str(now_iso)[:13]
        for i, tm in enumerate(times):
            if str(tm)[:13] >= cur:
                start = i
                break
    out = []
    for i in range(start, min(len(times), start + n)):
        try:
            code = hourly["weather_code"][i]
            icon = WMO.get(code, ("", "🌡️"))[1]
            if icon == "☀️" and not hourly.get("is_day", [1] * len(times))[i]:
                icon = "🌙"
            out.append({"h": str(times[i])[11:13], "temp": round(hourly["temperature_2m"][i]),
                        "rain": hourly.get("precipitation_probability", [None] * len(times))[i], "icon": icon})
        except (KeyError, IndexError, TypeError):
            break
    return out


class Weather:
    def __init__(self, cfg):
        self.cfg = cfg["general"]
        self.data: dict | None = None
        self.fetched = 0.0

    async def refresh(self, session: ClientSession):
        params = {
            "latitude": self.cfg["latitude"], "longitude": self.cfg["longitude"],
            "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,relative_humidity_2m,is_day",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset",
            "hourly": "temperature_2m,precipitation_probability,weather_code,is_day",
            "timezone": "auto", "forecast_days": 5}
        try:
            async with session.get("https://api.open-meteo.com/v1/forecast", params=params) as resp:
                resp.raise_for_status()
                raw = await resp.json()
            cur, daily = raw["current"], raw["daily"]
            desc, icon = WMO.get(cur["weather_code"], ("", "🌡️"))
            if not cur.get("is_day", 1) and icon in ("☀️", "🌤️"):
                icon = "🌙"
            days = []
            for i, date in enumerate(daily["time"]):
                d_desc, d_icon = WMO.get(daily["weather_code"][i], ("", "🌡️"))
                wd = datetime.strptime(date, "%Y-%m-%d").weekday()
                days.append({"day": "dziś" if i == 0 else DAYS[wd], "icon": d_icon, "desc": d_desc,
                             "code": daily["weather_code"][i],
                             "max": round(daily["temperature_2m_max"][i]),
                             "min": round(daily["temperature_2m_min"][i]),
                             "rain": daily["precipitation_probability_max"][i],
                             "sunrise": _hm(daily.get("sunrise", [None] * 9)[i]),
                             "sunset": _hm(daily.get("sunset", [None] * 9)[i])})
            self.data = {"city": self.cfg["city"], "temp": round(cur["temperature_2m"]),
                         "feels": round(cur["apparent_temperature"]), "desc": desc, "icon": icon,
                         "wind": round(cur["wind_speed_10m"]), "humidity": cur["relative_humidity_2m"],
                         "days": days, "code": cur["weather_code"], "is_day": bool(cur.get("is_day", 1)),
                         "hours": hours_from(raw.get("hourly") or {}, cur.get("time")),
                         "air": self.data.get("air") if self.data else None}
            self.fetched = time.time()
        except Exception as exc:  # noqa: BLE001
            log.warning("Pogoda: %s", exc)
        await self.refresh_air(session)

    async def refresh_air(self, session: ClientSession):
        """Jakosc powietrza (Open-Meteo, darmowe, bez klucza): europejski indeks AQI i pyly."""
        params = {"latitude": self.cfg["latitude"], "longitude": self.cfg["longitude"],
                  "current": "european_aqi,pm2_5,pm10", "timezone": "auto"}
        try:
            async with session.get("https://air-quality-api.open-meteo.com/v1/air-quality", params=params) as resp:
                resp.raise_for_status()
                cur = (await resp.json())["current"]
            aqi = cur.get("european_aqi")
            if self.data is not None and aqi is not None:
                label, color = aqi_label(aqi)
                self.data["air"] = {"aqi": round(aqi), "pm25": _r1(cur.get("pm2_5")), "pm10": _r1(cur.get("pm10")),
                                    "label": label, "color": color}
        except Exception as exc:  # noqa: BLE001
            log.info("Jakosc powietrza: %s", exc)

    def spoken(self) -> str:
        w = self.data
        if not w:
            return "Nie mam teraz danych o pogodzie."
        text = f"{w['city']}: {w['temp']} stopni, odczuwalna {w['feels']}. {w['desc']}."
        if len(w["days"]) > 1:
            t = w["days"][1]
            text += f" Jutro od {t['min']} do {t['max']} stopni, {t['desc'].lower()}."
        return text


# --------------------------------------------------------------------------
# Podswietlenie ekranu
# --------------------------------------------------------------------------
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


def in_night(now: datetime, start: str, end: str) -> bool:
    cur = now.hour * 60 + now.minute
    s = int(start[:2]) * 60 + int(start[3:])
    e = int(end[:2]) * 60 + int(end[3:])
    return (s <= cur or cur < e) if s > e else (s <= cur < e)


def local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
    except OSError:
        return ""


# --------------------------------------------------------------------------
# Minutniki (po stronie uslugi - dzialaja tez po przeladowaniu panelu)
# --------------------------------------------------------------------------
class Timers:
    """Minutniki i jednorazowe polecenia "za 10 minut...". Zapisane na dysku: restart uslugi albo aktualizacja nie gubi
    "wylacz piekarnik za 30 minut" (po starcie spozniona akcja wykonuje sie od razu)."""
    LATE_OFF = 12 * 3600           # spoznione wylaczenie: zawsze (do 12 h)
    LATE_OTHER = 10 * 60           # spoznione wlaczenie / scena / mowa: tylko, gdy przerwa byla krotka
    REFRESH = 10                   # co tyle sekund pelny stan do paneli (sekundy panel odlicza sam)

    def __init__(self, hub: "Hub", path: Path | None = None):
        self.hub = hub
        self.path = path
        self.items: dict[str, dict] = {}
        self.seq = 0
        self.load()

    def load(self):
        if not self.path:
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        now = time.time()
        for t in data if isinstance(data, list) else []:
            try:
                item = {"id": str(t["id"]), "label": str(t["label"])[:60], "duration": int(t["duration"]), "end": float(t["end"]),
                        "paused": bool(t.get("paused")), "left": float(t.get("left") or 0),
                        "action": t["action"] if isinstance(t.get("action"), dict) else None}
            except (KeyError, TypeError, ValueError):
                continue
            if not item["paused"] and item["end"] < now:
                late = now - item["end"]
                if late > (self.LATE_OFF if self.turns_off(item["action"]) else self.LATE_OTHER):
                    log.warning("Minutnik %s: minal %d min temu, gdy usluga nie dzialala - pomijam", item["label"], late // 60)
                    continue
            self.items[item["id"]] = item
            num = item["id"][1:]
            self.seq = max(self.seq, int(num) if num.isdigit() else 0)

    @staticmethod
    def turns_off(action: dict | None) -> bool:
        return bool(action) and action.get("on") is False

    def save(self):
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(list(self.items.values()), ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
        except OSError as exc:
            log.warning("Minutniki: nie zapisano (%s)", exc)

    def list(self) -> list[dict]:
        now = time.time()
        out = []
        for t in self.items.values():
            left = t["left"] if t["paused"] else max(0.0, t["end"] - now)
            out.append({"id": t["id"], "label": t["label"], "duration": t["duration"],
                        "remaining": round(left), "paused": t["paused"], "action": t.get("action")})
        return sorted(out, key=lambda x: x["remaining"])

    def add(self, seconds: int, label: str = "", action: dict | None = None) -> dict:
        seconds = max(1, min(24 * 3600, int(seconds)))
        self.seq += 1
        tid = f"t{self.seq}"
        self.items[tid] = {"id": tid, "label": (label or "Minutnik")[:60], "duration": seconds,
                           "end": time.time() + seconds, "paused": False, "left": seconds,
                           "action": action if isinstance(action, dict) else None}
        self.save()
        return self.items[tid]

    def pause(self, tid: str):
        t = self.items[tid]
        if not t["paused"]:
            t["left"], t["paused"] = max(0.0, t["end"] - time.time()), True
            self.save()

    def resume(self, tid: str):
        t = self.items[tid]
        if t["paused"]:
            t["end"], t["paused"] = time.time() + t["left"], False
            self.save()

    def cancel(self, tid: str):
        if self.items.pop(tid, None):
            self.save()

    async def loop(self):
        sent = 0.0
        while True:
            await asyncio.sleep(1)
            now = time.time()
            due = [t for t in self.items.values() if not t["paused"] and t["end"] <= now]
            for t in due:
                self.items.pop(t["id"], None)
                self.save()
                try:
                    await self.hub.timer_done(t)
                except Exception:  # noqa: BLE001  (jeden zly minutnik nie zatrzymuje pozostalych)
                    log.exception("Minutnik %s", t["label"])
            if due or (self.items and now - sent >= self.REFRESH):
                sent = now
                await self.hub.broadcast()


PANEL_LIMITS = {"cols": 12, "rows": 8, "pages": 16, "modules": 160}


def clean_presets(raw) -> list[dict]:
    """Wlasne tryby swiatla z panelu: [{id 'u_...', n, e, c, v: {on, brightness, temp|color}, dev?}], najwyzej 32.
    dev = id zarowki, gdy tryb jest tylko dla niej (profil urzadzenia)."""
    out = []
    for p in raw if isinstance(raw, list) else []:
        if not isinstance(p, dict) or not str(p.get("id", "")).startswith("u_"):
            continue
        v = Hub.clean_light(p.get("v"))
        if not v:
            continue
        v.pop("name", None)
        item = {"id": str(p["id"])[:24], "n": str(p.get("n") or "Mój tryb").strip()[:24], "e": str(p.get("e") or "⭐")[:4],
                "c": v.get("color") or ("#ffb547" if v.get("temp", 0) < 50 else "#cfe3ff"), "v": dict(v, on=True)}
        dev = str(p.get("dev") or "").strip()
        if dev and len(dev) <= 48 and re.fullmatch(r"[\w:.\-]+", dev):
            item["dev"] = dev                # tryb tylko tej zarowki (pokazywany przy niej, nie we wszystkich)
        out.append(item)
        if len(out) >= 32:
            break
    return out


def validate_panel(data) -> dict:
    """Sprawdza uklad panelu przyslany z edytora. Zwraca poprawiony uklad albo rzuca ValueError."""
    if not isinstance(data, dict) or not isinstance(data.get("pages"), list):
        raise ValueError("uklad musi miec liste pages")
    pages = data["pages"][:PANEL_LIMITS["pages"]]
    if not pages:
        raise ValueError("uklad musi miec co najmniej jedna strone")
    out_pages = []
    total = 0
    for p in pages:
        if not isinstance(p, dict):
            raise ValueError("zla strona")
        mods = []
        for m in (p.get("modules") or []):
            if not isinstance(m, dict) or not isinstance(m.get("type"), str):
                continue
            x, y = int(m.get("x", 0)), int(m.get("y", 0))
            w, h = max(1, int(m.get("w", 2))), max(1, int(m.get("h", 2)))
            x = max(0, min(PANEL_LIMITS["cols"] - 1, x))
            y = max(0, min(PANEL_LIMITS["rows"] - 1, y))
            w = min(w, PANEL_LIMITS["cols"] - x)
            h = min(h, PANEL_LIMITS["rows"] - y)
            cfg = m.get("config") if isinstance(m.get("config"), dict) else {}
            mods.append({"id": str(m.get("id") or f"m{total}")[:40], "type": m["type"][:30],
                         "x": x, "y": y, "w": w, "h": h, "config": cfg})
            total += 1
            if total > PANEL_LIMITS["modules"]:
                raise ValueError("za duzo modulow")
        out_pages.append({"id": str(p.get("id") or f"p{len(out_pages)}")[:40],
                          "title": str(p.get("title") or "Strona")[:30], "modules": mods})
    theme = data.get("theme") if isinstance(data.get("theme"), dict) else {}
    out = {"version": 1, "pages": out_pages, "theme": theme, "presets": clean_presets(data.get("presets"))}
    if data.get("mig"):                   # ktore jednorazowe dodatki do ukladu juz zrobiono (migratePanel w panel3.js)
        out["mig"] = max(0, min(99, int(data["mig"])))
    if len(json.dumps(out)) > 400_000:
        raise ValueError("uklad za duzy")
    return out


SETTINGS_SCREEN = {"idle_seconds": (0, 3600), "brightness_day": (5, 100), "brightness_night": (0, 100),
                   "saver_brightness": (0, 100), "saver_seconds": (5, 120), "saver_weather_every": (0, 30),
                   "saver_energy_every": (0, 30), "saver_clock_size": (60, 320), "saver_mochi_every": (0, 30),
                   "saver_minutes": (0, 240)}
OFF_METHODS = ("backlight", "display_off")
ARRIVE = ("saver", "panel", "dark")
SAVERS = ("news", "clock", "mochi", "off")
CLOCK_STYLES = ("bold", "pixel", "thin", "digital", "analog")
MOCHI_TOPICS = ("pogoda", "godzina", "ciekawostka", "prad", "minutniki")
SCREEN_BOOLS = ("saver_night_off", "saver_news", "saver_clock_seconds", "saver_date", "saver_weather", "away_off")
SCREEN_KEYS = ("idle_seconds", "brightness_day", "brightness_night", "night_start", "night_end", "saver",
               "saver_brightness", "saver_night_off", "saver_seconds", "saver_news", "saver_weather_every",
               "saver_energy_every", "saver_clock_style", "saver_clock_size", "saver_clock_color",
               "saver_clock_seconds", "saver_date", "saver_weather", "saver_mochi_every", "saver_mochi_topics",
               "saver_minutes", "off_method", "away_off", "arrive")


# --------------------------------------------------------------------------
# Szybkie komendy (panel i telefon): tylko z tej listy, bez dowolnej powloki
# --------------------------------------------------------------------------
QUICK_COMMANDS = [
    # (id, grupa, ikona, nazwa, opis, polecenie, potwierdz)
    ("status", "Stan", "📋", "Stan usługi", "hubctl status", ["hubctl", "status"], False),
    ("logs", "Stan", "📜", "Ostatnie logi", "hubctl logs (120 linii)", ["hubctl", "logs"], False),
    ("diag", "Stan", "🩺", "Diagnostyka", "hubctl diag — do wklejenia Claude", ["hubctl", "diag"], False),
    ("energy", "Stan", "⚡", "Prąd: urządzenia", "hubctl energy", ["hubctl", "energy"], False),
    ("tuya", "Stan", "🔗", "Tuya: połączenie", "hubctl tuya-status", ["hubctl", "tuya-status"], False),
    ("version", "Stan", "🏷️", "Wersja", "hubctl version", ["hubctl", "version"], False),
    ("update_log", "Stan", "🧾", "Log aktualizacji", "hubctl update-log", ["hubctl", "update-log"], False),
    ("screen_on", "Naprawa", "💡", "Włącz ekran", "hubctl screen-on — gdy ekran jest czarny", ["hubctl", "screen-on"], False),
    ("kiosk_restart", "Naprawa", "🖥️", "Restart ekranu", "hubctl kiosk-restart (X + Chromium)", ["hubctl", "kiosk-restart"], True),
    ("restart", "Naprawa", "🔄", "Restart usługi", "hubctl restart — panel wróci po ok. 20 s",
     ["systemctl", "--user", "restart", "domhub.service"], True),
    ("energy_send", "Naprawa", "📤", "Wyślij do arkusza", "hubctl energy-send", ["hubctl", "energy-send"], False),
    ("uptime", "System", "⏱️", "Czas pracy i obciążenie", "uptime", ["uptime"], False),
    ("disk", "System", "💾", "Miejsce na dysku", "df -h", ["df", "-h", "/", "/var/lib/domhub"], False),
    ("memory", "System", "🧠", "Pamięć", "free -h", ["free", "-h"], False),
    ("temp", "System", "🌡️", "Temperatura i Wi-Fi", "czujniki i sygnał Wi-Fi", None, False),
    ("net", "System", "🌐", "Adresy sieciowe", "ip -br addr", ["ip", "-br", "addr"], False),
]
QUICK_IDS = {c[0]: c for c in QUICK_COMMANDS}
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def quick_list() -> list[dict]:
    return [{"id": c[0], "group": c[1], "icon": c[2], "name": c[3], "desc": c[4], "confirm": c[6]} for c in QUICK_COMMANDS]


def system_temps(thermal: str = "/sys/class/thermal", wireless: str = "/proc/net/wireless") -> str:
    """Temperatury z /sys/class/thermal i sila sygnalu Wi-Fi z /proc/net/wireless (bez dodatkowych programow)."""
    lines = []
    for z in sorted(Path(thermal).glob("thermal_zone*")):
        try:
            t = int((z / "temp").read_text().strip()) / 1000
            kind = (z / "type").read_text().strip()
            lines.append(f"{kind:<20} {t:5.1f} °C")
        except (OSError, ValueError):
            pass
    try:
        for ln in Path(wireless).read_text().splitlines()[2:]:
            p = ln.split()
            if len(p) >= 4:
                lines.append(f"Wi-Fi {p[0].rstrip(':'):<14} jakość {p[2].rstrip('.')}/70, sygnał {p[3].rstrip('.')} dBm")
    except OSError:
        pass
    return "\n".join(lines) or "Brak czujników temperatury i Wi-Fi w /sys i /proc."


# --------------------------------------------------------------------------
# Aplikacja
# --------------------------------------------------------------------------
class Hub(home.HomeMixin, care.CareMixin):
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.devices = DeviceManager(cfg)
        self.weather = Weather(cfg)
        self.backlight = Backlight()
        self.speaker = Speaker(cfg["voice"])
        self.listener: VoiceListener | None = None
        self.kiosk_qr = None                  # kod QR logowania Tuya uruchomiony z telefonu - pokazuje go ekran DomHuba
        self.phone_wakes: set = set()          # telefony nasluchujace slowa budzacego (/ws/wake)
        self._phone_model = None               # model Vosk dla telefonow, gdy nasluch w domu wylaczony
        self._phone_lock = asyncio.Lock()
        self._wake_claim = ("", 0.0)           # kto ostatnio uslyszal slowo budzace (dom / telefon)
        self._wake_claim_lock = threading.Lock()
        self.ws: set[web.WebSocketResponse] = set()
        self.ws_open: weakref.WeakSet = weakref.WeakSet()      # wszystkie polaczenia (panel i nasluch telefonu) - do zamkniecia
        self.voice = {"state": "off", "heard": "", "said": "", "error": ""}
        self.history: list[dict] = []
        self.session: ClientSession | None = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self.ip = local_ip()
        self.state_dir = Path(cfg["update"]["state_dir"])
        self.timers = Timers(self, self.state_dir / "timers.json")
        self.updater = updater.Updater(cfg["update"], notify=self.notify)
        self.remote = remote.Remote(cfg["remote"])
        self.tuya = tuya_cloud.TuyaCloud(cfg)
        # urzadzenia Tuya rozpoznawane po ID z rozgloszen w sieci - zmiana adresu IP ich nie gubi
        self.discovery = (discovery.Discovery(self.device_seen, need_fast=self.devices_missing)
                          if cfg["tuya"].get("discovery", True) else None)
        self._adopting: set[str] = set()
        # automatyczne dodawanie: nieznane ID w sieci / zly klucz -> chmura Tuya sama (tuya_cloud.auto_ready)
        self._auto_tried: dict[str, float] = {}      # id -> kiedy probowano (6 h przerwy dla tego samego)
        self._auto_task: asyncio.Task | None = None
        self._auto_last = 0.0
        self._auto_err_told = 0.0
        self.auto_delay = 5.0                         # sekundy: chmura i siec dostaja chwile po sparowaniu
        self._ips_task: asyncio.Task | None = None
        if self.discovery:
            scan = self.tuya.scan

            def scan_with_heard(devices, seconds=10):
                # odpowiedzi 3.5 na zapytanie trafiaja tylko do jednego gniazda - dolacz to, co slyszal nasluch
                found = scan(devices, seconds)
                for dev_id, info in self.discovery.recent().items():
                    found.setdefault(dev_id, info)
                return found
            self.tuya.scan = scan_with_heard
        # kiosk (Chromium na ekranie): czy panel naprawde sie zaladowal - pilnuje tego kiosk-session.sh
        self.kiosk_ws: set = set()
        self.kiosk_since = time.time()
        self.costs: dict = {"ok": False, "set": False}      # zlotowki z arkusza (refresh_costs)
        self.health = health.Health()                    # siec i internet do paska stanu (status.py)
        self.rotation = rotation.Rotation(self.state_dir / "rotation.json",   # obrot ekranu wg czujnika
                                          display=cfg["input"].get("display", ":0"))
        self.rotation.on_change = self.broadcast
        self.inputs = inputs.InputControl(cfg["input"])
        self.news = news.News(cfg["news"])
        self.stt = transcribe.Transcriber(cfg["voice"], cfg["gemini"], lambda: self.session, hints=self._stt_hints)
        # potwierdzenie glosem dla urzadzen z ochrona "Pytaj" (piekarnik, mikrofala...): {"ids", "args", "name",
        # "verb", "since", "until"} - wykonanie dopiero po "tak" w nastepnej wypowiedzi
        self.pending: dict | None = None
        self.last_user = ("", 0.0)             # ostatnie slowa uzytkownika (tekst, kiedy) - potwierdzenia w Live
        self.audio_block_until = 0.0           # "Jedno zapytanie" nie dziala (internet, limit) -> chwilowo przepisanie
        self.live_block_until = 0.0            # Gemini Live nie dziala -> chwilowo nizszy silnik
        self.live_error = ""
        self.live_url = live.URL                 # testy: atrapa serwera Live
        self.presence = presence.Presence(cfg["presence"], local_ip=lambda: self.ip,
                                          power_of=self._power_of, lights_on=self._lights_on,
                                          names=self._name_of, bt=bluetooth.bt_present, motion=lambda: self.motion_now(),
                                          state_file=self.state_dir / "presence.json")
        self._dpms_off = False
        self._quick_busy = False
        self.quick_timeout = 120
        self.interim_said, self._speak_now = False, False
        self.llm = assistant.LLM(cfg["assistant"], cfg["gemini"], lambda: self.session, self.tool_call,
                                 interim=self.interim)
        self.prefs_file = self.state_dir / "device_prefs.json"
        self.prefs: dict[str, dict] = {}
        self.load_prefs()
        self.cfg_path = Path(os.environ.get("DOMHUB_CONFIG", "/etc/domhub/config.toml"))
        mig = cfg["news"].pop("_save", None)
        if mig:       # jednorazowo: nowinki technologiczne dopisane do zapisanych zrodel wiadomosci
            try:
                self.write_config("news", mig)
                log.info("Wiadomosci: dopisano zrodla %s", ", ".join(mig.get("sources") or []))
            except Exception as exc:  # noqa: BLE001
                log.warning("Wiadomosci: nie zapisano zmian w config.toml: %s", exc)
        self.flash: dict | None = None
        self.panel_file = Path(cfg["general"].get("panel_file") or "/var/lib/domhub/panel.json")
        self.mascot_dir = Path(cfg["general"].get("mascot_dir") or "/var/lib/domhub/mascot")
        self.energy: energy.EnergyCollector | None = None
        ecfg = cfg["energy"]
        if ecfg.get("enabled", True):
            errors = energy.check_config(ecfg)
            if errors:
                for e in errors:
                    log.error("Konfiguracja [energy]: %s", e)
                log.error("Kolektor pradu WYLACZONY do czasu poprawy config.toml (hubctl edit)")
            else:
                # Shelly odpytuje lan_devices.py (sterowanie i pomiar jednym polaczeniem), nie stary adapter kolektora
                sh = ecfg.get("shelly") or {}
                if sh.get("hosts"):
                    cfg["lan"]["hosts"] = list(dict.fromkeys(list(cfg["lan"].get("hosts") or []) + list(sh["hosts"])))
                if not sh.get("enabled", True):
                    cfg["lan"]["auto_add"] = [x for x in cfg["lan"].get("auto_add", ["shelly"]) if x != "shelly"]
                ecfg = dict(ecfg, shelly={"enabled": False})
                self.energy = energy.EnergyCollector(
                    ecfg, get_tuya_devices=lambda: self.devices.devices.values(),
                    tuya_overrides=cfg.get("devices", {}))
        # szacowanie zuzycia urzadzen bez czujnika (estimates.py) - kolejne zrodlo kolektora
        self.estimates = estimates.Estimates(self.state_dir / "estimates.json")
        self.est_source = estimates.EstimateSource(
            self.estimates, self.entities, self._product_of, self._has_meter)
        if self.energy:
            self.energy.sources.append(lan_devices.LanSource(lambda: self.devices.devices.values()))
            self.energy.sources.append(self.est_source)
        self.home_init(cfg)
        self.check_panel = validate_panel
        self.care_init(cfg)

    def _product_of(self, dev_id: str) -> str:
        return getattr(self.devices.devices.get(dev_id), "product", "")

    def _has_meter(self, dev_id: str) -> bool:
        dev = self.devices.devices.get(dev_id)
        if isinstance(dev, lan_devices.LanDevice):
            return bool(dev.meters)
        if dev is None or not hasattr(dev, "dps"):
            return False
        tuya_src = next((s for s in (self.energy.sources if self.energy else []) if s.name == "tuya"), None)
        if tuya_src is None:
            return False
        return dev.id in tuya_src.meters or tuya_src.is_meter(dev)

    # --- urzadzenia odnajduja sie same po zmianie adresu IP (discovery.py) -----------
    def devices_missing(self) -> bool:
        return any(isinstance(d, TuyaDevice) and not d.online and not d.key_error
                   for d in self.devices.devices.values())

    def device_seen(self, dev_id: str, ip: str, version: str = ""):
        """Rozgloszenie urzadzenia (wywolywane w petli zdarzen, nawet co kilka sekund - musi byc lekkie)."""
        dev = self.devices.devices.get(dev_id)
        if dev is None:
            self.auto_add(dev_id)                      # nowe urzadzenie sparowane w aplikacji Tuya Smart?
            return
        if not isinstance(dev, TuyaDevice) or dev_id in self._adopting:
            return
        moved = ip != dev.ip
        wake = not dev.online and time.monotonic() - dev.woken > 15
        if moved or wake:
            self._adopting.add(dev_id)
            asyncio.get_running_loop().create_task(self._adopt(dev, ip, version))

    # --- automatyczne dodawanie nowych urzadzen (bez hasla, jesli Piotr to wlaczyl) -------------
    AUTO_RETRY_SAME = 6 * 3600        # to samo nieznane ID (np. urzadzenie z innego konta) - nie czesciej
    AUTO_MIN_GAP = 120                # zapytania do chmury Tuya (darmowy limit) - nie czesciej niz co 2 min

    def auto_add(self, reason: str):
        """Nieznane urzadzenie w sieci albo zly klucz: zaplanuj szukanie w chmurze (z ograniczeniami)."""
        now = time.time()
        if now - self._auto_tried.get(reason, 0) < self.AUTO_RETRY_SAME:
            return
        if self._auto_task and not self._auto_task.done():
            return
        if not self.tuya.auto_ready():
            return
        self._auto_tried[reason] = now
        delay = max(self.auto_delay, self.AUTO_MIN_GAP - (now - self._auto_last))
        self._auto_task = asyncio.get_running_loop().create_task(self._auto_sync(delay, reason))

    def check_key_errors(self):
        for dev in list(self.devices.devices.values()):
            if getattr(dev, "key_error", False):     # sparowane ponownie w aplikacji -> nowy klucz z chmury
                self.auto_add("klucz:" + dev.id)

    async def _auto_sync(self, delay: float, reason: str):
        await asyncio.sleep(delay)
        self._auto_last = time.time()
        log.info("Automatyczne dodawanie: szukam w chmurze Tuya (%s)", reason)
        try:
            res = await self.devices._run(self.tuya.sync, "")
        except tuya_cloud.TuyaCloudError as exc:
            log.warning("Automatyczne dodawanie: %s", exc)
            if exc.code in ("busy", "password", "setup"):       # trwa reczne szukanie / opcje wylaczono
                return
            if time.time() - self._auto_err_told > 86400:      # o bledzie chmury mow raz na dobe
                self._auto_err_told = time.time()
                await self.notify("Automatyczne dodawanie urządzeń: " + str(exc), "err")
            return
        except Exception:  # noqa: BLE001
            log.exception("Automatyczne dodawanie")
            return
        if res.get("changed"):
            self.devices.load()
            self.apply_prefs()
            self.apply_discovered()
            await self.devices.poll_all()
            await self.broadcast()
        added = [a["name"] for a in res.get("added", [])]
        if added:
            await self.notify("➕ Dodano: " + ", ".join(added) + ". Nazwę i pokój zmienisz w ⚙ → „Nazwy, pokoje i ochrona”.", "info")
        elif res.get("updated"):
            await self.notify("🔑 Odświeżono klucze: " + ", ".join(res["updated"]), "info")
        log.info("Automatyczne dodawanie: dodano %d, odswiezono %d", len(added), len(res.get("updated", [])))

    def apply_discovered(self):
        """Po wczytaniu devices.json od nowa: od razu adresy uslyszane w sieci."""
        if self.discovery:
            for dev_id, info in self.discovery.recent().items():
                self.device_seen(dev_id, info["ip"], info["version"])

    async def _adopt(self, dev: TuyaDevice, ip: str, version: str):
        try:
            lock = self.devices.locks.get(dev.id)
            if lock is None or self.devices.devices.get(dev.id) is not dev:
                return
            async with lock:
                old = dev.ip
                changed = dev.set_address(ip, version)
                if changed:
                    log.info("Tuya %s: nowy adres %s -> %s (z rozgloszenia)", dev.name, old or "-", ip)
                    self._schedule_ip_save()
                if changed or not dev.online:        # nowy adres albo powrot pradu: sprawdz od razu
                    was = dev.online
                    dev.woken = time.monotonic()
                    await self.devices._run(dev.poll)
                    self.devices.check_back(dev)
                    if dev.online and not was:
                        log.info("Tuya %s: znow odpowiada", dev.name)
            if changed or dev.online:
                await self.broadcast()
        except Exception:  # noqa: BLE001
            log.exception("Tuya %s: obsluga rozgloszenia", dev.name)
        finally:
            self._adopting.discard(dev.id)

    def _schedule_ip_save(self, delay: float = 10):
        if self._ips_task is None or self._ips_task.done():
            async def later():
                await asyncio.sleep(delay)
                await self.devices._run(self.save_ips)
            self._ips_task = asyncio.get_running_loop().create_task(later())

    def save_ips(self) -> int:
        """Adresy (i wersje protokolu) z pamieci do devices.json; klucze i reszta pliku bez zmian."""
        path = Path(self.cfg["tuya"]["devices_file"])
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            log.warning("Nie zapisuje adresow urzadzen: %s", exc)
            return 0
        if not isinstance(data, list):
            return 0
        n = 0
        for e in data:
            dev = self.devices.devices.get(e.get("id")) if isinstance(e, dict) else None
            if not isinstance(dev, TuyaDevice) or not dev.ip:
                continue
            ver = f"{dev.version:.1f}"
            if e.get("ip") != dev.ip:
                e["ip"] = dev.ip
                n += 1
            if str(e.get("version") or "") not in ("", ver):
                e["version"] = ver
                n += 1
        if n:
            tuya_cloud.write_devices(path, data)
            log.info("Zapisano nowe adresy urzadzen w %s", path)
        return n

    def poll_seconds(self) -> int:
        if self.energy:
            return self.energy.poll
        return int(self.cfg["tuya"]["poll_seconds"])

    # --- stan i powiadomienia ----------------------------------------------
    # --- ochrona urzadzen przed przypadkowym przelaczeniem -------------------
    PROTECT = ("none", "confirm", "lock")

    def apply_names(self, e: dict):
        p = self.prefs.get(e["id"]) or {}
        if p.get("name"):
            e["name"] = p["name"]
        if p.get("room") is not None and p.get("room") != "":
            e["room"] = p["room"]

    def protect_of(self, e: dict) -> str:
        p = (self.prefs.get(e["id"]) or {}).get("protect")
        if p in self.PROTECT:
            return p
        return "none" if e["kind"] == "bulb" else "confirm"   # gniazdka: domyslnie pytaj

    def load_prefs(self):
        try:
            data = json.loads(self.prefs_file.read_text(encoding="utf-8"))
            self.prefs = data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            self.prefs = {}
        self.apply_prefs()

    def apply_prefs(self):
        self.devices.locked = {eid for eid, p in self.prefs.items() if isinstance(p, dict) and p.get("protect") == "lock"}
        self.devices.defaults = {eid: p["default"] for eid, p in self.prefs.items()
                                 if isinstance(p, dict) and isinstance(p.get("default"), dict)}
        self.devices.on_back = self.device_back

    @staticmethod
    def clean_light(v) -> dict | None:
        """{brightness 1-100, temp 0 (cieple)-100 albo color #rrggbb, name} -> poprawione albo None."""
        import re as _re
        if not isinstance(v, dict):
            return None
        out = {}
        try:
            if v.get("brightness") not in (None, ""):
                out["brightness"] = max(1, min(100, int(float(v["brightness"]))))
            if v.get("color") and _re.fullmatch(r"#[0-9a-fA-F]{6}", str(v["color"])):
                out["color"] = str(v["color"]).lower()
            elif v.get("temp") not in (None, ""):
                out["temp"] = max(0, min(100, int(float(v["temp"]))))
        except (TypeError, ValueError):
            return None
        if not out:
            return None
        if v.get("name"):
            out["name"] = str(v["name"]).strip()[:30]
        return out

    def device_back(self, dev):
        """Zarowka wrocila po braku pradu: ustawienie domyslne, jesli wybrano "takze po wlaczeniu pradu"."""
        for e in dev.entities():
            p = self.prefs.get(e["id"]) or {}
            d = p.get("default")
            if e.get("on") and isinstance(d, dict) and p.get("default_power"):
                log.info("%s: wrocil prad - ustawienie domyslne", e["name"])
                asyncio.get_running_loop().create_task(self._apply_default(e["id"], d))

    async def _apply_default(self, eid: str, d: dict):
        try:
            await self.devices.set(eid, brightness=d.get("brightness"), temp=d.get("temp"), color=d.get("color"))
            await self.broadcast()
        except Exception as exc:  # noqa: BLE001
            log.warning("Ustawienie domyslne %s: %s", eid, exc)

    def save_prefs(self, changes: dict) -> dict:
        known = {e["id"] for e in self.devices.entities()}
        for eid, val in (changes or {}).items():
            if eid not in known or not isinstance(val, dict):
                continue
            p = val.get("protect")
            if p in self.PROTECT:
                self.prefs.setdefault(eid, {})["protect"] = p
            if "default" in val:                  # ustawienie po wlaczeniu (None = jak ostatnio swiecila)
                d = self.clean_light(val["default"])
                if d:
                    self.prefs.setdefault(eid, {})["default"] = d
                else:
                    (self.prefs.get(eid) or {}).pop("default", None)
            if "default_power" in val:
                self.prefs.setdefault(eid, {})["default_power"] = bool(val["default_power"])
            for k in ("name", "room"):
                if k in val:
                    v = str(val[k] or "").strip()[:40]
                    if v:
                        self.prefs.setdefault(eid, {})[k] = v
                    else:
                        (self.prefs.get(eid) or {}).pop(k, None)
        self.prefs_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.prefs_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.prefs, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.prefs_file)
        self.apply_prefs()
        return self.prefs

    def entities(self) -> list[dict]:
        ents = self.devices.entities()
        for e in ents:
            self.apply_names(e)
            e["protect"] = self.protect_of(e)
            p = self.prefs.get(e["id"]) or {}
            if e["kind"] == "bulb":
                e["default"] = p.get("default")
                e["default_power"] = bool(p.get("default_power"))
        if self.energy:
            for e in ents:
                uid = e.get("uid") or f"tuya:{e['device']}"
                lv = self.energy.live.get(uid)
                if lv:
                    e["power_w"] = lv["power_w"] if lv["ok"] else None
                # identyfikator w bazie pradu; urzadzenia bez licznika (zarowki) maja szacunek "szac:"
                e["uid"] = uid if lv or f"szac:{e['id']}" not in self.energy.live else f"szac:{e['id']}"
        return ents

    def state(self) -> dict:
        st = self._state()
        try:
            st["status"] = status_mod.build(self, st)
        except Exception as exc:  # noqa: BLE001  (pasek stanu nie moze zepsuc panelu)
            log.warning("Pasek stanu: %s", exc)
            st["status"] = None
        return st

    def _state(self) -> dict:
        sc = self.cfg["screen"]
        return {"devices": self.entities(), "demo": self.devices.demo,
                "timers": self.timers.list(), "flash": self.flash,
                "version": self.updater.current[:7], "update": self.updater.brief(),
                "weather": self.weather.data, "voice": dict(self.voice, engine=self.engine_status(), mic_silent=self.mic_silent()),
                "screen": {"idle_seconds": sc["idle_seconds"], "asleep": self.backlight.asleep,
                           "saver": sc.get("saver", "news"), "saver_night_off": bool(sc.get("saver_night_off", True)),
                           "slides": {k: sc.get(k) for k in SCREEN_KEYS if k.startswith("saver_")},
                           "night": in_night(datetime.now(), sc["night_start"], sc["night_end"]),
                           "mode": self.backlight.mode, "away_off": bool(sc.get("away_off", True)),
                           "arrive": sc.get("arrive", "saver")},
                "presence": self.presence.state,
                "assistant": self.llm.provider(),
                "wake_words": [w.title() for w in self.listener.report["active"]] if self.listener else [],
                "gemini": bool(self.cfg["gemini"]["api_key"]), "ip": self.ip,
                "energy": self.energy.brief() if self.energy else None,
                "key_errors": sorted({e["name"] for e in self.devices.entities() if e.get("key_error")}),
                "discovery": bool(self.discovery and self.discovery.listening),
                "tuya_auto": self.tuya.auto_ready(),
                "estimates": self.estimates.brief(),
                "kiosk_qr": self.kiosk_qr if self.kiosk_qr and self.kiosk_qr["until"] > time.time() else None,
                "costs": self.costs, "health": self.health.state, "rotation": self.rotation.brief(),
                **self.home_state(), **self.care_state(), "ts": int(time.time())}

    async def broadcast(self):
        if not self.ws:
            return
        msg = json.dumps(self.state(), ensure_ascii=False)
        for ws in list(self.ws):
            try:
                await ws.send_str(msg)
            except Exception:  # noqa: BLE001
                self.ws.discard(ws)

    async def notify(self, text: str, kind: str = "info"):
        self.flash = {"text": text, "kind": kind, "ts": time.time()}
        await self.broadcast()
        if kind not in ("timer",):
            asyncio.create_task(self.sound_beep("notify"))

    async def timer_done(self, t: dict):
        act = t.get("action") or {}
        msg = f"{t['label']}: koniec."
        if act.get("type") == "device" and act.get("id"):
            err = await self.devices.set_many([act["id"]], on=bool(act.get("on", False)))
            name = next((e["name"] for e in self.devices.entities() if e["id"] == act["id"]), act["id"])
            msg += f" {name} {'włączone' if act.get('on') else 'wyłączone'}." if not err else f" Nie udało się przełączyć: {name}."
        elif act.get("type") == "set" and act.get("ids"):        # "za 10 minut zgas swiatlo", "wlacz na 15 minut"
            err = await self.devices.set_many(act["ids"], **{k: act[k] for k in ("on", "brightness", "temp", "color") if k in act})
            names = ", ".join(e["name"] for e in self.entities() if e["id"] in act["ids"])
            verb = "Wyłączone" if act.get("on") is False else "Włączone"
            log.info("Zaplanowane: %s %s%s", verb.lower(), names, f" - bledy: {err}" if err else "")
            await self.notify(f"⏰ {verb}: {names}." if not err else f"⏰ {names}: nie odpowiada, spróbuj jeszcze raz.", "info" if not err else "err")
            return
        log.info("Minutnik %s zakonczony", t["label"])
        await self.notify(msg, "timer")
        asyncio.create_task(self.sound_beep("timer"))

    def load_panel(self) -> dict:
        for path in (self.panel_file, HERE / "web" / "default_panel.json"):
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
        return {"version": 1, "pages": [{"id": "dom", "title": "Dom", "modules": []}]}

    def save_panel(self, data) -> dict:
        panel = validate_panel(data)
        self.panel_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.panel_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(panel, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.panel_file)
        return panel

    def settings(self) -> dict:
        sc = self.cfg["screen"]
        return {"screen": {k: sc.get(k) for k in SCREEN_KEYS},
                "sound": dict(self.cfg["sound"]),
                "assistant": {"provider": self.cfg["assistant"]["provider"], "active": self.llm.provider(),
                              "route": self.cfg["assistant"].get("route", "local_first"),
                              "claude_key": bool(self.cfg["assistant"].get("claude_api_key")),
                              "gemini_key": bool(self.cfg["gemini"].get("api_key")),
                              "model": self.cfg["assistant"]["claude_model"],
                              "gemini_model": self.cfg["gemini"].get("model", "")},
                "voice": {"engine": self.voice_engine(), "engines": voice_engines.ENGINES,
                          "stt_model": str(self.cfg["voice"].get("stt_model") or transcribe.TRANSCRIBE_MODEL),
                          "live_model": str(self.cfg["voice"].get("live_model") or live.LIVE_MODELS[0]),
                          "live_voice": str(self.cfg["voice"].get("live_voice") or "Kore"), "voices": live.VOICES,
                          "stt_models": voice_engines.STT_MODELS, "live_models": voice_engines.LIVE_MODEL_OPTS,
                          "assistant_models": voice_engines.ASSISTANT_MODELS, "routes": voice_engines.ROUTES,
                          "status": self.engine_status(), "stt": self.stt.status(),
                          "audio_ok": self.llm.audio_ok()},
                "energy": {k: self.cfg["energy"][k] for k in ("poll_seconds", "sheet_resolution_minutes",
                                                              "send_minutes", "samples_keep_days")},
                "config_file": str(self.cfg_path)}

    def write_config(self, section: str, values: dict):
        """Zapis kilku wartosci do config.toml (sprawdzony TOML, prawa pliku bez zmian) i do pamieci."""
        import sheet_setup
        if values and self.cfg_path.exists():
            text = self.cfg_path.read_text(encoding="utf-8")
            for k, v in values.items():
                text = sheet_setup.set_value(text, section, k, v)
            tomllib.loads(text)
            tmp = self.cfg_path.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            os.chmod(tmp, self.cfg_path.stat().st_mode & 0o777)
            tmp.replace(self.cfg_path)
        self.cfg.setdefault(section, {}).update(values)

    def save_news_sources(self, body: dict) -> dict:
        ids = [i for i in (body.get("sources") or []) if i in news.CATALOG_IDS]
        custom = news.parse_custom([f"{c.get('name', '')}|{c.get('url', '')}" for c in (body.get("custom") or [])
                                    if isinstance(c, dict)])
        if not ids and not custom:
            raise ValueError("Wybierz co najmniej jedno źródło wiadomości.")
        vals = {"sources": ids, "custom": [f"{c['name']}|{c['url']}" for c in custom], "tech_added": True}
        if "hide_sad" in body:
            vals["hide_sad"] = bool(body["hide_sad"])
        if "sad_words" in body:
            words = body["sad_words"]
            if isinstance(words, str):
                words = words.split(",")
            vals["sad_words"] = [w for w in (re.sub(r'["\\\n]', "", str(x)).strip()[:30] for x in words or []) if w][:40]
        self.write_config("news", vals)
        active = {f["url"] for f in news.resolve_feeds(self.cfg["news"])}
        self.news.errors = {u: e for u, e in self.news.errors.items() if u in active}
        return self.news.sources()

    def save_update_settings(self, body: dict) -> dict:
        import re as _re
        import sheet_setup
        new = {}
        if "auto" in body:
            new["auto"] = bool(body["auto"])
        if "auto_time" in body:
            if not _re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(body["auto_time"])):
                raise ValueError("auto_time: format GG:MM")
            new["auto_time"] = str(body["auto_time"])
        if new and self.cfg_path.exists():
            text = self.cfg_path.read_text(encoding="utf-8")
            for k, v in new.items():
                text = sheet_setup.set_value(text, "update", k, v)
            tomllib.loads(text)
            tmp = self.cfg_path.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            os.chmod(tmp, self.cfg_path.stat().st_mode & 0o777)
            tmp.replace(self.cfg_path)
        self.cfg["update"].update(new)
        return self.updater.status()

    def save_settings(self, body: dict) -> dict:
        import re as _re
        import sheet_setup
        new = {}
        for k, v in (body.get("screen") or {}).items():
            if k in SETTINGS_SCREEN:
                lo, hi = SETTINGS_SCREEN[k]
                new[k] = max(lo, min(hi, int(v)))
            elif k in ("night_start", "night_end"):
                if not _re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(v)):
                    raise ValueError(f"{k}: format GG:MM")
                new[k] = str(v)
            elif k == "saver":
                if v not in SAVERS:
                    raise ValueError("saver: news | clock | mochi | off")
                new[k] = v
            elif k in SCREEN_BOOLS:
                new[k] = bool(v)
            elif k == "saver_clock_style":
                if v not in CLOCK_STYLES:
                    raise ValueError("saver_clock_style: " + " | ".join(CLOCK_STYLES))
                new[k] = v
            elif k == "saver_clock_color":
                if not _re.fullmatch(r"#[0-9a-fA-F]{6}", str(v)):
                    raise ValueError("saver_clock_color: #rrggbb")
                new[k] = str(v).lower()
            elif k == "saver_mochi_topics":
                new[k] = [x for x in MOCHI_TOPICS if x in (v or [])]
            elif k == "off_method":
                v = "backlight" if v == "dpms" else v
                if v not in OFF_METHODS:
                    raise ValueError("off_method: " + " | ".join(OFF_METHODS))
                new[k] = v
            elif k == "arrive":
                if v not in ARRIVE:
                    raise ValueError("arrive: " + " | ".join(ARRIVE))
                new[k] = v
        if new and self.cfg_path.exists():
            text = self.cfg_path.read_text(encoding="utf-8")
            for k, v in new.items():
                text = sheet_setup.set_value(text, "screen", k, v)
            tomllib.loads(text)
            tmp = self.cfg_path.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            os.chmod(tmp, self.cfg_path.stat().st_mode & 0o777)  # config ma sekrety: zostaje 640
            tmp.replace(self.cfg_path)
        self.cfg["screen"].update(new)
        if not self.backlight.asleep:
            self.screen_wake()
        snd = {}
        for k, v in (body.get("sound") or {}).items():
            if k == "volume":
                snd[k] = max(0, min(100, int(v)))
            elif k in ("timer", "notify", "voice"):
                snd[k] = bool(v)
            elif k in ("quiet_start", "quiet_end"):
                if not _re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(v)):
                    raise ValueError(f"{k}: format GG:MM")
                snd[k] = str(v)
        if snd:
            self.save_section("sound", snd)
        prov = (body.get("assistant") or {}).get("provider")
        if prov is not None:
            if prov not in ("auto", "local", "claude", "gemini"):
                raise ValueError("provider: auto | local | claude | gemini")
            self.save_section("assistant", {"provider": prov})
        route = (body.get("assistant") or {}).get("route")
        if route is not None:
            if route not in ("local_first", "llm_only"):
                raise ValueError("route: local_first | llm_only")
            self.save_section("assistant", {"route": route})
        gm = (body.get("assistant") or {}).get("gemini_model")
        if gm is not None:
            if not _re.fullmatch(r"[a-z0-9][a-z0-9.\-]{2,60}", str(gm)):
                raise ValueError("gemini_model: nazwa modelu, np. gemini-3.5-flash-lite")
            self.save_section("gemini", {"model": str(gm)})
        vo = body.get("voice") or {}
        vnew = {}
        if "engine" in vo:
            if vo["engine"] not in voice_engines.ENGINE_IDS:
                raise ValueError("engine: " + " | ".join(voice_engines.ENGINE_IDS))
            vnew["engine"] = vo["engine"]
            if self.cfg["voice"].get("stt") == "vosk" and vo["engine"] != "local":
                vnew["stt"] = "auto"          # stary wybor "tylko Vosk" nie moze blokowac nowego silnika
            self.audio_block_until = self.live_block_until = 0.0
            self.live_error = ""
        for k in ("stt_model", "live_model"):
            if k in vo:
                if not _re.fullmatch(r"[a-z0-9][a-z0-9.\-]{2,60}", str(vo[k])):
                    raise ValueError(f"{k}: nazwa modelu")
                vnew[k] = str(vo[k])
        if "live_voice" in vo:
            if vo["live_voice"] not in live.VOICES:
                raise ValueError("live_voice: " + ", ".join(live.VOICES))
            vnew["live_voice"] = vo["live_voice"]
        if vnew:
            self.save_section("voice", vnew)
            if "stt_model" in vnew:
                self.stt.alt_until, self.stt.vocab_ok = 0.0, True
        return self.settings()

    async def set_voice(self, **kw):
        self.voice.update(kw)
        await self.broadcast()

    # --- ekran --------------------------------------------------------------
    def screen_wake(self):
        sc = self.cfg["screen"]
        night = in_night(datetime.now(), sc["night_start"], sc["night_end"])
        self.display_power(True)
        self.backlight.set_percent(sc["brightness_night"] if night else sc["brightness_day"])
        self.backlight.asleep = False
        self.backlight.mode = "on"

    def display_power(self, on: bool):
        """Wylaczenie samego wyswietlacza (DPMS przez xset w sesji X kiosku): gasnie podswietlenie i matryca,
        czego nie daje samo podswietlenie 0. Dotyk budzi ekran sam (X wlacza go przy kazdym zdarzeniu)."""
        if on:
            if not self._dpms_off:
                return
            self._dpms_off = False
            # "force on" i znow "-dpms": force off wlacza DPMS, a z nim domyslne 10-minutowe wygaszanie X
            args = [["dpms", "force", "on"], ["-dpms"]]
        else:
            if self._dpms_off or self.cfg["screen"].get("off_method", "backlight") != "display_off":
                return
            self._dpms_off = True
            args = [["dpms", "force", "off"]]
        try:
            asyncio.get_running_loop().create_task(self._xset(args))
        except RuntimeError:          # bez petli zdarzen (testy jednostkowe)
            pass

    async def _xset(self, calls):
        if not shutil.which("xset"):
            return
        for args in calls:
            try:
                proc = await asyncio.create_subprocess_exec("xset", *args, env=self.inputs.env(),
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

    def screen_dim(self):
        """Wygaszacz z zegarem/wiadomosciami: przyciemnij zamiast wylaczac (w nocy wylacz, jesli tak ustawiono)."""
        sc = self.cfg["screen"]
        night = in_night(datetime.now(), sc["night_start"], sc["night_end"])
        if sc.get("away_off", True) and not self.presence.state.get("home", True):
            self.screen_sleep()              # nikogo nie ma: wylaczony, powrot do domu go obudzi (presence_changed)
            return
        if sc.get("saver", "news") == "off" or (night and sc.get("saver_night_off", True) and not self.banner_now()):   # powitanie widac tez w nocy
            self.screen_sleep()
            self.backlight.mode = "dim"      # zgaszony przez wygaszacz: rano wraca wygaszacz, nie pelny ekran
            return
        self.display_power(True)
        self.backlight.set_percent(min(int(sc.get("saver_brightness", 30)),
                                       sc["brightness_night"] if night else sc["brightness_day"]))
        self.backlight.asleep = False
        self.backlight.mode = "dim"

    def quiet_now(self) -> bool:
        so = self.cfg["sound"]
        return in_night(datetime.now(), so.get("quiet_start", "22:00"), so.get("quiet_end", "07:00"))

    async def sound_beep(self, kind: str):
        """kind: timer | notify. Domyslnie cicho: dzwiek powiadomien wylaczony, w cichych godzinach nic."""
        so = self.cfg["sound"]
        if not so.get(kind, False) or self.quiet_now():
            return
        await self.speaker.beep()

    async def apply_volume(self):
        vol = max(0, min(100, int(self.cfg["sound"].get("volume", 60))))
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

    def save_section(self, section: str, values: dict):
        """Zapis wartosci do [section] w config.toml (z komentarzami) i do pamieci."""
        import sheet_setup
        if values and self.cfg_path.exists():
            text = self.cfg_path.read_text(encoding="utf-8")
            for k, v in values.items():
                text = sheet_setup.set_value(text, section, k, v)
            tomllib.loads(text)
            tmp = self.cfg_path.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            os.chmod(tmp, self.cfg_path.stat().st_mode & 0o777)
            tmp.replace(self.cfg_path)
        self.cfg[section].update(values)

    def screen_sleep(self):
        self.backlight.set_percent(0)
        self.display_power(False)
        self.backlight.asleep = True
        self.backlight.mode = "off"

    # --- szybkie komendy ----------------------------------------------------------------------
    async def run_quick(self, cid: str) -> dict:
        c = QUICK_IDS.get(cid)
        if not c:
            return {"ok": False, "error": "Nieznana komenda."}
        if self._quick_busy:
            return {"ok": False, "id": cid, "error": "Poprzednia komenda jeszcze działa — chwila."}
        cmd = c[5]
        t0 = time.time()
        if cmd is None:
            return {"ok": True, "id": cid, "code": 0, "output": system_temps(), "seconds": 0}
        if cid == "restart":       # usluga restartuje sama siebie: najpierw odpowiedz, potem restart
            async def later():
                await asyncio.sleep(0.8)
                await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.DEVNULL,
                                                     stderr=asyncio.subprocess.DEVNULL, start_new_session=True)
            self.restart_task = asyncio.create_task(later())
            return {"ok": True, "id": cid, "code": 0, "output": "Usługa uruchamia się ponownie. Panel wróci za ok. 20 s.",
                    "seconds": 0}
        exe = shutil.which(cmd[0]) or next((f"{d}/{cmd[0]}" for d in ("/usr/local/bin", "/usr/bin")
                                            if Path(f"{d}/{cmd[0]}").exists()), None)
        if not exe:
            return {"ok": False, "id": cid, "error": f"Brak programu {cmd[0]} na tym komputerze."}
        self._quick_busy = True
        try:
            env = dict(os.environ, TERM="dumb", NO_COLOR="1", SYSTEMD_COLORS="0", SYSTEMD_PAGER="cat", PAGER="cat")
            env.setdefault("DISPLAY", self.cfg["input"].get("display", ":0"))
            proc = await asyncio.create_subprocess_exec(exe, *cmd[1:], stdout=asyncio.subprocess.PIPE,
                                                        stderr=asyncio.subprocess.STDOUT, stdin=asyncio.subprocess.DEVNULL,
                                                        env=env, start_new_session=True)
            try:
                out, _ = await asyncio.wait_for(proc.communicate(), timeout=self.quick_timeout)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                return {"ok": False, "id": cid, "error": "Komenda trwała za długo i została przerwana."}
            text = ANSI_RE.sub("", out[-200_000:].decode("utf-8", "replace")).strip()
            return {"ok": True, "id": cid, "code": proc.returncode, "output": text or "(brak wyniku)",
                    "seconds": round(time.time() - t0, 1)}
        finally:
            self._quick_busy = False

    # --- obecnosc w domu: ekran nie swieci do pustego mieszkania ----------------------------
    def _power_of(self, uid: str):
        if not self.energy:
            return None
        lv = self.energy.live.get(uid) or self.energy.live.get(f"tuya:{uid}")
        return lv["power_w"] if lv and lv.get("ok") else None

    def _lights_on(self) -> list[str]:
        return [e["name"] for e in self.devices.entities() if e["kind"] == "bulb" and e.get("on") and e.get("online")]

    def _name_of(self, uid: str) -> str:
        if self.energy and uid in self.energy.live:
            return self.energy.live[uid]["name"]
        dev = self.devices.devices.get(uid.split(":", 1)[-1])
        return dev.name if dev else uid

    async def presence_tick(self, probe: bool = True) -> dict:
        was = self.presence.state.get("home", True)
        if probe and (self.presence.phones() or self.presence.bt_phones() or self.presence.bt_watches()):
            await asyncio.gather(self.presence.probe(), self.presence.probe_bt())
        st = self.presence.evaluate()
        if st["home"] != was:
            await self.presence_changed(st)
        return st

    async def presence_changed(self, st: dict):
        sc = self.cfg["screen"]
        if not st["home"]:
            log.info("Obecnosc: nikogo nie ma (%s)", "; ".join(st.get("away_reasons") or []))
            if sc.get("away_off", True) and self.backlight.mode != "off":
                self.screen_sleep()
        else:
            log.info("Obecnosc: ktos jest (%s)", "; ".join(st.get("reasons") or []))
            arrive = "dark" if st.get("quiet") else sc.get("arrive", "saver")     # krotkie wyjscie: ekran czeka na dotyk
            if self.backlight.mode == "off" and sc.get("away_off", True):
                if arrive == "panel":
                    self.screen_wake()
                elif arrive == "saver":
                    self.screen_dim()
        await self.broadcast()
        await self.presence_event(st)

    async def presence_loop(self):
        await asyncio.sleep(15)
        while True:
            try:
                await self.presence_tick()
            except Exception:  # noqa: BLE001
                log.exception("presence_loop")
            await asyncio.sleep(max(10, int(self.cfg["presence"].get("probe_seconds", 30))))

    def presence_info(self) -> dict:
        pc = self.cfg["presence"]
        devs = []
        if self.energy:
            for uid, lv in sorted(self.energy.live.items(), key=lambda x: x[1]["name"]):
                if lv.get("source") != estimates.SOURCE:
                    devs.append({"id": uid, "name": lv["name"], "power_w": lv["power_w"] if lv["ok"] else None})
        chosen = {d["id"]: d["watts"] for d in presence.parse_devices(pc.get("devices"))}
        for d in devs:
            d["watts"] = chosen.get(d["id"])
        return {"ok": True, "state": self.presence.evaluate(), "enabled": bool(pc.get("enabled", True)),
                "phones": self.presence.phone_status(), "bt": self.presence.bt_status(), "watch_hours": float(pc.get("watch_hours", 3)),
                "motion": bool(pc.get("motion", True)), "motion_now": self.motion_now(), "away_minutes": int(pc.get("away_minutes", 15)),
                "touch_minutes": int(pc.get("touch_minutes", 30)), "lights": bool(pc.get("lights")),
                "schedule": self.presence.schedule(), "devices": devs, "greet": self.greet_info(),
                "screen": {k: self.cfg["screen"].get(k) for k in ("away_off", "arrive", "saver_minutes", "off_method")}}

    def save_presence(self, body: dict) -> dict:
        new: dict = {}
        if "enabled" in body:
            new["enabled"] = bool(body["enabled"])
        for k in ("lights", "motion"):
            if k in body:
                new[k] = bool(body[k])
        if "watch_hours" in body:
            new["watch_hours"] = max(1, min(48, int(float(body["watch_hours"]))))
        for k, what in (("bt_phones", "telefonu"), ("bt_watches", "zegarka")):
            if k in body:
                lines = []
                for p in body[k] or []:
                    mac = presence.norm_mac(p.get("mac", "")) if isinstance(p, dict) else ""
                    if not mac:
                        raise ValueError(f"Zły adres Bluetooth {what} (6 par znaków, np. A4:5E:60:12:34:56).")
                    lines.append(re.sub(r"[|\"\n]", " ", str(p.get("name") or "Telefon")).strip()[:30] + "|" + mac)
                new[k] = [f"{p['name']}|{p['mac']}" for p in presence.parse_phones(lines)]
        gaps = presence.parse_gaps(self.cfg["presence"].get("greet_gap"))
        for p in [p for k in ("phones", "bt_phones", "bt_watches") for p in body.get(k) or [] if isinstance(p, dict) and p.get("gap") is not None]:
            gaps.update(presence.parse_gaps([f"{p.get('mac', '')}|{p['gap']}"]))
        for k, lo, hi in (("away_minutes", 3, 240), ("touch_minutes", 1, 240)):
            if k in body:
                new[k] = max(lo, min(hi, int(body[k])))
        if "phones" in body:
            lines = []
            for p in body["phones"] or []:
                mac = presence.norm_mac(p.get("mac", "")) if isinstance(p, dict) else ""
                if not mac:
                    raise ValueError("Zły adres MAC telefonu (6 par znaków, np. a4:5e:60:12:34:56).")
                name = re.sub(r"[|\"\n]", " ", str(p.get("name") or "Telefon")).strip()[:30] or "Telefon"
                lines.append(f"{name}|{mac}")
            new["phones"] = [f"{p['name']}|{p['mac']}" for p in presence.parse_phones(lines)]
        if "devices" in body:
            new["devices"] = [f"{d['id']}|{d['watts']:g}" for d in presence.parse_devices(
                [f"{d.get('id')}|{d.get('watts', 20)}" for d in body["devices"] or [] if isinstance(d, dict)])]
        if "schedule" in body:
            rules = []
            for r in body["schedule"] or []:
                days = sorted({int(x) for x in (r.get("days") or []) if str(x).isdigit() and 1 <= int(x) <= 7})
                name = re.sub(r"[|\"\n]", " ", str(r.get("name") or "")).strip()[:24]
                line = ",".join(str(x) for x in days) + f" {r.get('start', '')}-{r.get('end', '')}" + (f"|{name}" if name else "")
                parsed = presence.parse_schedule([line])
                if not parsed:
                    raise ValueError("Harmonogram: wybierz dni i dwie różne godziny (GG:MM).")
                rules.append(presence.schedule_text(parsed[0]))
            new["schedule"] = rules
        kept = {p["mac"] for k in ("phones", "bt_phones", "bt_watches")
                for p in presence.parse_phones(new.get(k, self.cfg["presence"].get(k)))}
        gaps = [f"{m}|{v}" for m, v in gaps.items() if m in kept]
        if gaps != list(self.cfg["presence"].get("greet_gap") or []):
            new["greet_gap"] = gaps
        self.write_config("presence", new)
        if isinstance(body.get("greet"), dict):
            self.greet_save(body["greet"])
        scr = {k: v for k, v in (body.get("screen") or {}).items() if k in ("away_off", "arrive")}
        if scr:
            self.save_settings({"screen": scr})
        return self.presence_info()

    # --- koszty w zl: liczy arkusz Google (cennik z datami), Chromebook tylko pyta -----------
    async def cost_loop(self):
        await asyncio.sleep(25)
        while True:
            try:
                await self.refresh_costs()
            except Exception:  # noqa: BLE001
                log.exception("Koszty z arkusza")
            await asyncio.sleep(1800 if self.costs.get("ok") else 600)

    async def refresh_costs(self) -> dict:
        if not self.energy or not self.energy.sheet["configured"]:
            self.costs = {"ok": False, "set": False, "error": "arkusz Google nie jest połączony (hubctl sheet-setup)"}
            return self.costs
        now = datetime.now().astimezone()
        out: dict = {"ok": True, "set": True, "at": int(time.time())}
        for key, period in (("today", "today"), ("month", "month"), ("prev", "last_month")):
            frm, to = assistant.period_range(period, now)
            r = await self.energy.sheet_cost(frm, to, [])
            if not r.get("ok"):
                old = {k: v for k, v in self.costs.items() if k in ("today", "month", "prev", "forecast", "devices")}
                self.costs = dict(old, ok=False, set=True, error=r.get("error") or "błąd arkusza", at=int(time.time()))
                await self.broadcast()
                return self.costs
            out[key] = {"zl": round(float(r.get("zl") or 0), 2), "kwh": round(float(r.get("kwh") or 0), 2),
                        "no_rate": int(r.get("bez_stawki") or 0)}
            if key == "month":
                devs = [{"id": k, "name": v.get("nazwa") or k, "zl": round(float(v.get("zl") or 0), 2),
                         "kwh": round(float(v.get("kwh") or 0), 2)} for k, v in (r.get("urzadzenia") or {}).items()]
                out["devices"] = sorted(devs, key=lambda d: -d["zl"])[:15]
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        nxt = (start + timedelta(days=32)).replace(day=1)
        frac = (now - start).total_seconds() / (nxt - start).total_seconds()
        out["forecast"] = round(out["month"]["zl"] / frac, 2) if frac > 0.05 and out["month"]["zl"] > 0 else None
        out["no_rate"] = out["month"]["no_rate"] + out["today"]["no_rate"]
        self.costs = out
        await self.broadcast()
        return out

    async def screen_loop(self):
        """Poczatek i koniec nocy: jasnosc dzienna/nocna bez dotykania ekranu, wygaszacz <-> zgaszony ekran."""
        sc = self.cfg["screen"]
        was = in_night(datetime.now(), sc["night_start"], sc["night_end"])
        while True:
            await asyncio.sleep(30)
            try:
                sc = self.cfg["screen"]
                night = in_night(datetime.now(), sc["night_start"], sc["night_end"])
                if night != was:
                    was = night
                    log.info("Ekran: %s", "noc" if night else "dzien")
                    if self.backlight.mode == "on":
                        self.screen_wake()
                    elif self.backlight.mode == "dim":
                        self.screen_dim()
                    await self.broadcast()
            except Exception:  # noqa: BLE001
                log.exception("screen_loop")

    # --- polecenia ----------------------------------------------------------
    async def say(self, text: str):
        if not text:
            return
        await self.set_voice(state="speaking", said=text)
        if self.listener:
            self.listener.muted = True
        try:
            await self.speaker.say(text)
        finally:
            if self.listener:
                await asyncio.sleep(0.3)
                self.listener.muted = False
            await self.set_voice(state="idle" if self.listener else "off")

    async def interim(self, text: str):
        """Krotka odpowiedz w trakcie dluzszego sprawdzania ("Chwileczke, sprawdzam")."""
        if self.interim_said or not self._speak_now:
            return
        self.interim_said = True
        await self.set_voice(state="speaking", said=text)
        if self.cfg["sound"].get("voice", True):
            await self.speaker.say(text)
        await self.set_voice(state="thinking")

    # --- silniki glosu (voice_engines.py) i potwierdzenia ------------------------------------------------
    def voice_engine(self) -> str:
        """Silnik wybrany w ustawieniach (stary zapis stt = "vosk" znaczy "tylko lokalnie")."""
        v = self.cfg["voice"]
        e = str(v.get("engine", "transcribe"))
        if e not in voice_engines.ENGINE_IDS:
            e = "transcribe"
        if str(v.get("stt", "auto")) == "vosk" and e == "transcribe":
            e = "local"
        return e

    def engine_now(self, source: str = "phone") -> str:
        """Silnik, ktory zadziala teraz: wybrany albo nizszy, gdy wybrany nie moze (patrz voice_engines.py)."""
        e = self.voice_engine()
        now = time.time()
        if e == "local":
            return e
        if self.pending and now < self.pending["until"]:
            return "transcribe" if self.stt.enabled() else "local"   # "tak"/"nie" - tekst do sprawdzenia
        if e == "live" and (source != "phone" or not self.cfg["gemini"].get("api_key") or now < self.live_block_until):
            e = "audio"
        if e == "audio" and (not self.llm.audio_ok() or now < self.audio_block_until):
            e = "transcribe"
        if e == "transcribe" and (not self.stt.enabled() or now < self.stt.block_until):
            e = "local"
        return e

    def mic_silent(self) -> bool:
        """Mikrofon DomHuba od 3 minut nie slyszy niczego (martwy albo wyciszony) - podpowiedz w panelu."""
        lis = self.listener
        return bool(lis and hasattr(lis, "silent_for") and lis.silent_for() > 180)

    def engine_status(self) -> dict:
        return {"engine": self.voice_engine(), "now_phone": self.engine_now("phone"), "now_home": self.engine_now("home"),
                "live_error": self.live_error, "pending": bool(self.pending and time.time() < self.pending["until"])}

    YES = re.compile(r"^\s*(?:tak|no tak|tak tak|tak,? proszę|potwierdzam|zgoda|dobrze|ok|okej|jasne|pewnie|"
                     r"śmiało|zrób to|dawaj|na pewno|oczywiście)\b", re.I)
    NO = re.compile(r"^\s*(?:nie|anuluj|stop|zostaw|nie trzeba|nie rób|nie włączaj|nie wyłączaj|jednak nie|"
                    r"rezygnuję|odwołaj)\b", re.I)

    def _needs_confirm(self, entity_ids, on) -> list[dict]:
        """Urzadzenia z ochrona "Pytaj", ktore polecenie przelaczyloby (wlacz/wylacz). Jasnosc i barwa nie pytaja."""
        if on is None:
            return []
        out = []
        for e in self.entities():
            if e["id"] in entity_ids and e.get("protect") == "confirm" and bool(e.get("on")) != bool(on):
                out.append(e)
        return out

    def _ask_confirm(self, ents: list[dict], args: dict) -> str:
        names = ", ".join(e["name"] for e in ents)
        verb = "włączyć" if args.get("on") else "wyłączyć"
        when = args.get("when")
        if when:
            verb = (f"{self.when_seconds(when)[1]} {verb}" if "for" not in when else verb)
        self.pending = {"ids": [e["id"] for e in ents], "args": dict(args), "name": names, "verb": verb,
                        "since": time.time(), "until": time.time() + 45}
        log.info("Glos: potwierdzenie - %s %s?", verb, names)
        return f"Czy na pewno {verb} {names}?"

    async def _do_pending(self) -> str:
        p, self.pending = self.pending, None
        a = p["args"]
        when = a.get("when")
        if when and "for" not in when:
            out = self.schedule(p["ids"], p["name"], a, when)
            await self.broadcast()
            return out
        errors = await self.devices.set_many(p["ids"], on=a.get("on"), brightness=a.get("brightness"),
                                             temp=a.get("temp"), color=a.get("color"))
        await self.broadcast()
        if errors:
            return "Urządzenie nie odpowiada."
        if when and a.get("on"):
            return self.after_on(p["ids"], p["name"], when["for"])
        return f"Gotowe, {'włączyłam' if a.get('on') else 'wyłączyłam'} {p['name']}."

    def _confirmed_by_user(self, ids, on) -> bool:
        """Live: model wola narzedzie drugi raz - wykonaj tylko, gdy ostatnie slowa uzytkownika (po pytaniu) to "tak"."""
        p = self.pending
        if not p or time.time() > p["until"] or set(ids) - set(p["ids"]) or bool(p["args"].get("on")) != bool(on):
            return False
        text, ts = self.last_user
        return ts > p["since"] and bool(self.YES.match(text or "")) and not self.NO.match(text or "")

    async def handle_text(self, text: str, speak: bool = True) -> str:
        """Glowna sciezka: tekst polecenia -> akcja -> odpowiedz. Gdy trwa dluzej, mowi "chwileczke"."""
        text = (text or "").strip()
        log.info("Polecenie: %r", text)
        self.last_user = (text, time.time())
        await self.set_voice(state="thinking", heard=text)
        reply = ""
        self.interim_said, self._speak_now = False, speak
        try:
            if not text:
                reply = ""
            elif self.pending and time.time() < self.pending["until"] and self.NO.match(text):
                self.pending = None
                reply = "Dobrze, zostawiam bez zmian."
            elif self.pending and time.time() < self.pending["until"] and self.YES.match(text):
                reply = await self._do_pending()
            else:
                self.pending = None             # inne polecenie = pytanie o potwierdzenie przepada
                said = self.auto.voice(text)     # haslo automatyzacji albo sceny ("dobranoc")
                if said:
                    return await self._voice_rule(said, text, speak)
                local_only = self.voice_engine() == "local"
                if (not local_only and self.cfg["assistant"].get("route") == "llm_only"
                        and self.llm.provider() in ("claude", "gemini")):
                    task = asyncio.create_task(self.llm_first(text))
                else:
                    intent = intents.parse(text, self.entities())
                    task = asyncio.create_task(self.run_intent(intent, text, use_llm=not local_only))
                wait_s = float(self.cfg["assistant"]["interim_seconds"])
                if self.cfg["assistant"].get("route") == "llm_only":
                    wait_s = max(wait_s, 3.0)          # model odpowiada zwykle w 2-3 s - "chwileczke" tylko przy dluzszym
                done, _ = await asyncio.wait({task}, timeout=wait_s)
                if not done:
                    await self.interim("Chwileczkę, sprawdzam.")
                reply = await task
        except Exception as exc:  # noqa: BLE001
            log.exception("Blad obslugi polecenia")
            reply = f"Wystąpił błąd: {exc}"
        await self.broadcast()
        if speak and reply and self.cfg["sound"].get("voice", True):
            await self.say(reply)
        else:
            await self.set_voice(state="idle" if self.listener else "off", said=reply)
        return reply

    async def _voice_rule(self, item: dict, text: str, speak: bool) -> str:
        scene = "when" not in item
        ok = (await self.auto.run_scene(item["id"], f"głos: „{text}”"))["ok"] if scene else self.auto.fire(item, f"głos: „{text}”")
        talks = any(a["type"] == "say" and a["where"] != "phone" for a in item["do"])
        reply = ("" if talks and speak else f"Dobrze: {item['name']}.") if ok else f"{item['name']}: warunki nie są teraz spełnione."
        await self.broadcast()
        if speak and reply and self.cfg["sound"].get("voice", True):
            await self.say(reply)
        else:
            await self.set_voice(state="idle" if self.listener else "off", said=reply)
        return reply

    async def voice_question(self, pcm: bytes, vosk_text: str, source: str = "phone") -> dict:
        """Wypowiedz po slowie budzacym -> co uslyszal i (silnik "audio") od razu odpowiedz.
        {"q": tekst, "a": odpowiedz albo None (tekst trzeba jeszcze obsluzyc: handle_text), "via": zrodlo}."""
        eng = self.engine_now(source)
        if eng in ("audio", "live") and pcm:
            if not vosk_text and not vad.has_speech(pcm):
                log.info("Glos: w nagraniu nie ma mowy (%s) - nic nie wysylam", vad.analyze(pcm))
                return {"q": "", "a": "", "via": "silence"}
            await self.set_voice(state="thinking", heard="…")
            self.interim_said, self._speak_now = False, source == "home"
            wav = base64.b64encode(transcribe.pcm_to_wav(pcm)).decode("ascii")
            task = asyncio.create_task(self.llm.ask_audio(wav, self.llm_context()))
            done, _ = await asyncio.wait({task}, timeout=max(3.0, float(self.cfg["assistant"]["interim_seconds"])))
            if not done:
                await self.interim("Chwileczkę, sprawdzam.")
            heard, reply = await task
            if not self.llm.last_failed:
                log.info("Polecenie (nagranie, jedno zapytanie): %r -> %r", heard, reply)
                self.last_user = (heard, time.time())
                await self.set_voice(state="idle" if self.listener else "off", heard=heard, said=reply, stt="audio")
                await self.broadcast()
                return {"q": heard, "a": reply, "via": "audio"}
            self.audio_block_until = time.time() + 60
            log.warning("Jedno zapytanie nie wyszlo (%s) - przez minute przepisanie + asystent", reply)
        if eng == "local" or not pcm:
            return {"q": vosk_text, "a": None, "via": "vosk"}
        res = await self.stt.transcribe(pcm, vosk_text, self.wake_words())
        return {"q": res["text"], "a": None, "via": res["source"]}

    async def llm_first(self, text: str) -> str:
        """Tryb "wszystko model" (np. tylko Gemini): odpowiada model z narzedziami (swiatla, zuzycie, koszty,
        minutnik). Gdy model nie odpowie (brak internetu, limit, klucz), polecenie wykonuje parser lokalny."""
        reply = await self.llm.ask(text, self.llm_context())
        if reply and not self.llm.last_failed:
            return reply
        log.warning("Model nie odpowiedzial (%s) - polecenie lokalnie", reply)
        local = await self.run_intent(intents.parse(text, self.entities()), text, use_llm=False)
        if local and local not in ("Nie zrozumiałem polecenia.", "Nie znalazłem takiego urządzenia."):
            return local
        return reply or local

    async def run_intent(self, intent: dict, text: str, use_llm: bool = True) -> str:
        kind = intent["kind"]
        if kind == "silent":
            return ""
        if kind == "negated":
            return "Dobrze, niczego nie zmieniam."
        if kind == "list":
            return await self.list_intent(intent)
        if kind == "time":
            now = datetime.now()
            return f"Jest {now.hour}:{now.minute:02d}."
        if kind == "weather":
            return f"{self.weather.spoken()} {self.imgw.spoken()}".strip()
        if kind == "warnings":
            return self.imgw.spoken() or "Nie ma teraz ostrzeżeń pogodowych."
        if kind == "attention":
            return self.attention.spoken()
        if kind == "report":
            self.reports.mark()
            return report.spoken(self.reports.latest())
        if kind == "presence":
            return self.presence_text()
        if kind == "energy":
            names = {e["id"]: e["name"] for e in self.entities()}
            if intent["metric"] == "cost":
                await self.interim("Chwileczkę, sprawdzam koszty w arkuszu.")
            return await assistant.Energy(self.energy, self.energy.tz if self.energy else None, self._uid_map()).answer(intent, names)
        if kind == "timer":
            self.timers.add(int(intent["seconds"]), "Minutnik")
            await self.broadcast()
            m, sec = divmod(int(intent["seconds"]), 60)
            return f"Minutnik na {m} min{f' {sec} s' if sec else ''} uruchomiony." if m else f"Minutnik na {sec} sekund."
        if kind == "state":                                      # "czy komputer jest wylaczony": sama odpowiedz
            ents = [e for e in self.entities() if e["id"] in intent["targets"]]
            groups = [("Włączone", [e["name"] for e in ents if e.get("online", True) and e["on"]]),
                      ("Wyłączone", [e["name"] for e in ents if e.get("online", True) and not e["on"]]),
                      ("Nie odpowiada", [e["name"] for e in ents if not e.get("online", True)])]
            return " ".join(f"{k}: {', '.join(v)}." for k, v in groups if v)
        if kind == "status":
            if intent.get("on") is False:                       # "co jest wylaczone"
                off = [e["name"] for e in self.entities() if not e["on"]]
                return ("Wyłączone: " + ", ".join(off) + ".") if off else "Wszystko jest włączone."
            on = [e["name"] for e in self.entities() if e["on"]]
            return ("Włączone: " + ", ".join(on) + ".") if on else "Wszystko jest wyłączone."
        if kind == "lights" and intent["targets"]:
            ents = {e["id"]: e for e in self.devices.entities()}
            targets = [t for t in intent["targets"] if t not in self.devices.locked]
            if not targets:
                return "To urządzenie jest zablokowane w panelu."
            when, args = intent.get("when"), {k: intent.get(k) for k in ("on", "brightness", "temp", "color")}
            names = ", ".join(e["name"] for e in self.entities() if e["id"] in targets)
            # na pozniej: stan za 10 minut moze byc inny, wiec "Pytaj" dotyczy kazdego chronionego urzadzenia
            ask = [e for e in self.entities() if e["id"] in targets and e["protect"] == "confirm"] if when and "for" not in when \
                else self._needs_confirm(targets, intent.get("on"))
            if ask:
                return self._ask_confirm(ask, dict(args, **({"when": when} if when else {})))
            if when and "for" not in when:
                out = self.schedule(targets, names, args, when)
                await self.broadcast()
                return out
            bri = intent.get("brightness")
            if intent.get("delta"):
                errors = []
                for t in targets:
                    cur = ents[t].get("brightness") or 50
                    errors += await self.devices.set_many(
                        [t], brightness=max(1, min(100, cur + intent["delta"])))
            else:
                errors = await self.devices.set_many(targets, on=intent.get("on"), brightness=bri,
                                                     temp=intent.get("temp"), color=intent.get("color"))
            if errors:
                log.warning("Bledy urzadzen: %s", errors)
                return "Część urządzeń nie odpowiada."
            if when and intent.get("on") is not False:
                out = self.after_on(targets, names, when["for"])
                await self.broadcast()
                return out
            return "Gotowe."
        if use_llm and self.llm.provider() in ("claude", "gemini"):
            return await self.llm.ask(text, self.llm_context()) or "Nie zrozumiałem polecenia."
        if kind == "lights":
            return "Nie znalazłem takiego urządzenia."
        return "Nie zrozumiałem polecenia."

    def llm_context(self) -> str:
        e = self.energy.brief() if self.energy else {}
        days = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]
        now = datetime.now()
        devs = "\n".join(
            f'- id="{x["id"]}" {x["name"]} ({x["kind"]}{", " + x["room"] if x["room"] else ""}): '
            f'{"włączone" if x["on"] else "wyłączone"}'
            + (" ZABLOKOWANE" if x["protect"] == "lock" else "")
            + ("" if x.get("online", True) else " NIE ODPOWIADA")
            + (f', {x["power_w"]} W' if x.get("power_w") is not None else "") for x in self.entities())
        return (f"Teraz: {days[now.weekday()]} {now:%Y-%m-%d %H:%M} (Poznań). Pogoda: {self.weather.spoken()} "
                f"Moc całego domu teraz: {e.get('power_w', 'brak pomiaru')} W.\nUrządzenia:\n{devs}" + self._llm_extra())

    def _llm_extra(self) -> str:
        sens = "; ".join(f"{s['name']}: " + ", ".join(s["text"].values()) for s in self.sensors.list() if s["online"] and s["text"])
        scenes = ", ".join(s["name"] for s in self.auto.scenes)
        return (f"\nObecność (jedyne źródło, nie wnioskuj z włączonych urządzeń): {self.presence_text()}"
                + (f"\n{self.imgw.spoken()}" if self.imgw.current() else "") + f"\nCo wymaga uwagi: {self.attention.spoken()}"
                + (f"\nCzujniki: {sens}" if sens else "") + (f"\nSceny (narzędzie uruchom_scene): {scenes}" if scenes else ""))

    def _uid_map(self) -> dict[str, str]:
        """encja panelu -> identyfikator w bazie pradu (Tuya, Shelly albo szacunek zarowki)."""
        return {e["id"]: e["uid"] for e in self.entities() if e.get("uid")}

    async def tool_call(self, name: str, args: dict) -> dict:
        """Narzedzia dla modelu jezykowego (assistant.TOOLS)."""
        en = assistant.Energy(self.energy, self.energy.tz, self._uid_map()) if self.energy else None
        if name == "uruchom_scene":
            want = automations.norm_text(str(args.get("nazwa") or ""))
            s = next((x for x in self.auto.scenes if automations.norm_text(x["name"]) == want or x["id"] == args.get("nazwa")), None)
            return await self.auto.run_scene(s["id"], "asystent") if s else {"ok": False, "blad": "nie ma takiej sceny",
                                                                               "sceny": [x["name"] for x in self.auto.scenes]}
        if name == "lista":
            op = {"dodaj": "add", "pokaz": "read", "skresl": "done", "wyczysc": "clear"}.get(str(args.get("operacja")), "read")
            which = "zadania" if args.get("lista") == "zadania" else "zakupy"
            items = [str(x) for x in args.get("pozycje") or [] if str(x).strip()]
            if op in ("add", "done") and not items:
                return {"ok": False, "blad": "podaj pozycje"}
            return {"ok": True, "wynik": await self.list_intent({"op": op, "list": which, "items": items})}
        if name == "lista_urzadzen":
            return {"urzadzenia": [{"id": e["id"], "nazwa": e["name"], "pokoj": e["room"], "rodzaj": e["kind"],
                                    "wlaczone": e["on"], "zablokowane": e["protect"] == "lock",
                                    "moc_w": e.get("power_w")} for e in self.entities()]}
        if name == "ustaw_urzadzenie":
            if args.get("id") not in {e["id"] for e in self.devices.entities()}:
                return {"ok": False, "blad": f"nie ma urządzenia o id {args.get('id')}"}
            if args["id"] in self.devices.locked:
                return {"ok": False, "bledy": ["urządzenie zablokowane w panelu"]}
            when = {"after": max(60, int(float(args["za_minut"]) * 60))} if args.get("za_minut") else None
            if not when and re.fullmatch(r"\d{1,2}:\d{2}", str(args.get("o_godzinie") or "")):
                hh, mm = (int(x) for x in args["o_godzinie"].split(":"))
                when = {"at": (hh, mm)} if hh < 24 and mm < 60 else None
            if when:
                args = dict(args, when=when)
            ask = self._needs_confirm([args["id"]], args.get("on")) if not when else \
                [e for e in self.entities() if e["id"] == args["id"] and e["protect"] == "confirm"]
            if ask and not self._confirmed_by_user([args["id"]], args.get("on")):
                question = self._ask_confirm(ask, args)
                return {"ok": False, "wymaga_potwierdzenia": True,
                        "polecenie": f"Nic nie zmieniono. Zapytaj użytkownika dokładnie: {question} "
                                     "i poczekaj na odpowiedź. Nie wołaj tego narzędzia ponownie, zanim powie „tak”."}
            if ask:
                self.pending = None
            if when:
                nm = next(e["name"] for e in self.entities() if e["id"] == args["id"])
                out = self.schedule([args["id"]], nm, args, when)
                await self.broadcast()
                return {"ok": True, "zaplanowano": out}
            err = await self.devices.set_many([args["id"]], on=args.get("on"), brightness=args.get("brightness"),
                                              temp=args.get("temp"), color=args.get("color"))
            await self.broadcast()
            return {"ok": not err, "bledy": err}
        if name == "zuzycie_pradu":
            if not en:
                return {"blad": "pomiar prądu wyłączony"}
            if args.get("okres") == "now":
                return await en.power(args.get("ids") or [])
            return await en.kwh(args.get("ids") or [], args.get("okres", "today"))
        if name == "koszt_pradu":
            if not en:
                return {"blad": "pomiar prądu wyłączony"}
            return await en.cost(args.get("ids") or [], args.get("okres", "month"))
        if name == "minutnik":
            t = self.timers.add(int(args["sekundy"]), str(args.get("nazwa") or "Minutnik"))
            await self.broadcast()
            return {"ok": True, "id": t["id"]}
        raise ValueError(f"nieznane narzędzie {name}")

    # --- glos ---------------------------------------------------------------
    def voice_event(self, event: str, text: str = ""):
        """Wywolywane z watku nasluchu."""
        async def run():
            if event == "wake":
                self.interaction("voice")
                self.screen_wake()
                await self.speaker.beep()
                await self.set_voice(state="listening", heard="", said="")
            elif event == "command":
                pcm = self.listener.last_pcm if self.listener else b""
                await self.set_voice(state="thinking", heard=(text + " …") if text else "…")
                r = await self.voice_question(pcm, text, "home")
                self.voice["stt"] = r["via"]
                if r["a"] is not None:
                    if r["a"] and self.cfg["sound"].get("voice", True):
                        await self.say(r["a"])
                    else:
                        await self.set_voice(state="idle" if self.listener else "off")
                else:
                    await self.handle_text(r["q"])
            elif event == "ready":
                await self.set_voice(state="idle", error="")
            elif event == "error":
                await self.set_voice(state="off", error=text)
        asyncio.run_coroutine_threadsafe(run(), self.loop)

    # --- petle w tle --------------------------------------------------------
    async def poll_loop(self):
        """Jeden odczyt wszystkich urzadzen co poll_seconds: panel i kolektor pradu
        korzystaja z tego samego odczytu (bez drugiego polaczenia z gniazdkiem)."""
        period = self.poll_seconds()
        nxt = time.monotonic()
        while True:
            ts = time.time()
            try:
                self.ip = local_ip() or self.ip      # adres Chromebooka tez potrafi sie zmienic (Stan systemu)
                await self.devices.poll_all()
                self.check_key_errors()
                self.sensors_from_devices()
                if any(getattr(d, "version_found", False) for d in self.devices.devices.values()):
                    for d in self.devices.devices.values():
                        d.version_found = False
                    self._schedule_ip_save()          # znaleziona wersja protokolu -> devices.json
                if self.energy:
                    await self.energy.tick(ts)
                await self.broadcast()
            except Exception:  # noqa: BLE001
                log.exception("poll_loop")
            nxt += period
            delay = nxt - time.monotonic()
            if delay < 0:   # odczyt trwal dluzej niz okres - nie nadrabiaj seriami
                nxt = time.monotonic()
                delay = 0
            await asyncio.sleep(delay)

    async def weather_loop(self):
        while True:
            await self.weather.refresh(self.session)
            await self.broadcast()
            await asyncio.sleep(900 if self.weather.data else 60)

    async def on_startup(self, app):
        self.loop = asyncio.get_running_loop()
        self.session = ClientSession(timeout=ClientTimeout(total=15))
        self.screen_wake()
        if self.energy:
            try:
                await self.energy.start(self.session)
            except Exception:  # noqa: BLE001
                log.exception("Kolektor pradu nie wystartowal")
                self.energy = None
        app["tasks"] = [asyncio.create_task(self.timers.loop()), asyncio.create_task(self.poll_loop()),
                        asyncio.create_task(self.inputs.loop()), asyncio.create_task(self.news.loop(self.session)),
                        asyncio.create_task(self.updater.loop(self.session)),
                        asyncio.create_task(self.weather_loop())]
        app["tasks"].append(asyncio.create_task(self.audio_loop()))
        app["tasks"].append(asyncio.create_task(self.screen_loop()))
        app["tasks"].append(asyncio.create_task(self.cost_loop()))
        app["tasks"].append(asyncio.create_task(self.presence_loop()))
        app["tasks"].append(asyncio.create_task(self.health.loop(on_change=self.broadcast)))
        app["tasks"].append(asyncio.create_task(self.rotation.loop()))
        if self.discovery:
            await self.discovery.start()
            app["tasks"].append(asyncio.create_task(self.discovery.loop()))
        await self.home_start(app)
        self.care_start(app)
        self.start_listener()

    def start_listener(self):
        self.listener = None
        self.voice["error"] = ""
        if not self.cfg["voice"]["enabled"]:
            self.voice["state"] = "off"
            return
        lis = VoiceListener(self.cfg["voice"], self.voice_event)
        lis.allow_wake = lambda: self.claim_wake("dom")
        if lis.available():
            lis.start()
            self.listener = lis
            self.voice["state"] = "idle"
        else:
            self.voice.update(state="off", error=lis.problem)
            log.warning("Glos wylaczony: %s", lis.problem)

    def _stt_hints(self) -> list[str]:
        names = []
        for e in self.entities():
            for n in (e.get("name"), e.get("room")):
                if n and n not in names:
                    names.append(n)
        return names + ["Mochi", "kWh", "zużycie prądu"]

    async def stt_text(self, pcm: bytes, vosk_text: str) -> tuple[str, str]:
        """Tekst pytania: Gemini (gdy wlaczone i jest nagranie), inaczej / przy bledzie tekst z Vosk."""
        if not pcm or not self.stt.enabled() or self.voice_engine() == "local":
            return vosk_text, "vosk"
        res = await self.stt.transcribe(pcm, vosk_text, self.wake_words())
        return res["text"], res["source"]

    def wake_words(self) -> list[str]:
        return [wake.canonical(w) for w in self.cfg["voice"].get("wake_words", []) if str(w).strip()]

    async def live_open(self, on_event) -> live.LiveSession:
        """Nowa sesja Gemini Live: wybrany model, potem zapasowe (live.LIVE_MODELS). Blad -> przerwa 5 min
        (wtedy odpowiada nizszy silnik) i powod w ustawieniach."""
        key = self.cfg["gemini"].get("api_key")
        if not key:
            raise live.LiveError("brak klucza Gemini")
        first = str(self.cfg["voice"].get("live_model") or live.LIVE_MODELS[0])
        models = [first] + [m for m in live.LIVE_MODELS if m != first]
        system = assistant.SYSTEM + "\n" + live.SYSTEM_LIVE + "\n" + self.llm_context()
        vocab = transcribe.vocabulary(self._stt_hints(), self.wake_words())
        err = ""
        for m in models[:2]:
            sess = live.LiveSession(lambda: self.session, key, m, str(self.cfg["voice"].get("live_voice") or "Kore"),
                                    system, vocab, self.live_tool, on_event, url=self.live_url)
            try:
                await sess.start()
                self.live_error = ""
                return sess
            except live.LiveError as exc:
                err = str(exc)
                log.warning("Gemini Live (%s): %s", m, err)
                if "połączenia" in err:          # brak internetu - inny model nic nie zmieni
                    break
        self.live_block_until = time.time() + 300
        self.live_error = err
        raise live.LiveError(err)

    async def live_tool(self, name: str, args: dict) -> dict:
        """Narzedzia w Gemini Live. Potwierdzenie "tak" przychodzi transkrypcja - czasem chwile po wywolaniu."""
        args = assistant.clean_args(name, args)
        if name == "ustaw_urzadzenie" and self.pending:
            for _ in range(15):
                if self.last_user[1] > self.pending["since"]:
                    break
                await asyncio.sleep(0.1)
        return await self.tool_call(name, args)

    def claim_wake(self, source: str, window: float = 1.5) -> bool:
        """Jedno slowo budzace = jedna odpowiedz. Gdy "Hej Mochi" uslysza naraz glosnik w domu i telefon,
        odpowiada ten, kto uslyszal pierwszy (jak w Home Assistant), drugi milczy. Wolane tez z watku nasluchu."""
        with self._wake_claim_lock:
            now = time.monotonic()
            who, when = self._wake_claim
            if who and who != source and now - when < window:
                return False
            self._wake_claim = (source, now)
            return True

    async def phone_wake(self, level: str = "normal"):
        """Wykrywacz slowa budzacego dla dzwieku z telefonu: ten sam model Vosk i te same slowa co w domu.
        RuntimeError z opisem po polsku, gdy sie nie da (pokazywany na telefonie)."""
        import speech
        lis = self.listener
        if lis is not None and getattr(lis, "model", None) is not None and lis.built:
            model, built = lis.model, lis.built
        else:
            async with self._phone_lock:
                if self._phone_model is None:
                    mdir = str(self.cfg["voice"].get("model_dir", ""))
                    if not Path(mdir).is_dir():
                        raise RuntimeError("Na DomHubie nie ma modelu rozpoznawania mowy (Vosk). "
                                           "Zainstaluje go: sudo ./install.sh")
                    words = self.wake_words()

                    def load():
                        import vosk
                        vosk.SetLogLevel(-1)
                        m = vosk.Model(mdir)
                        return m, speech.wake_grammar(m, words)
                    try:
                        self._phone_model = await asyncio.get_running_loop().run_in_executor(None, load)
                    except ImportError as exc:
                        raise RuntimeError("Na DomHubie brakuje biblioteki vosk (rozpoznawanie mowy). "
                                           "Zainstaluje ja: sudo ./install.sh") from exc
                    except Exception as exc:  # noqa: BLE001 - zly/uszkodzony model: telefon dostaje opis, nie zerwane polaczenie
                        log.warning("Model Vosk dla telefonu (%s): %s", mdir, exc)
                        raise RuntimeError("Nie udało się wczytać modelu rozpoznawania mowy na DomHubie. "
                                           "Zainstaluje go od nowa: sudo ./install.sh") from exc
                model, built = self._phone_model
        if not built.get("map"):
            raise RuntimeError("Żadnego słowa budzącego nie ma w słowniku rozpoznawania mowy. "
                               "Wybierz inne w Ustawieniach → Słowa budzące i mikrofon.")
        return speech.StreamWake(model, built, level)

    async def restart_listener(self):
        self._phone_model = None               # nowe slowa budzace -> telefony zbuduja gramatyke od nowa
        old = self.listener
        if old:
            old.stop()
            await asyncio.get_running_loop().run_in_executor(None, old.join, 4)
        self.start_listener()
        await self.broadcast()

    async def audio_loop(self):
        """Glosnik 'auto': gdy podlaczony glosnik USB, dzwieki ida do niego (sprawdzane co 30 s)."""
        while True:
            try:
                if str(self.cfg["voice"].get("output_device", "auto")) == audio.AUTO:
                    await audio.apply_sink(audio.AUTO)
            except Exception as exc:  # noqa: BLE001
                log.debug("audio_loop: %s", exc)
            await asyncio.sleep(30)

    async def voice_info(self) -> dict:
        v = self.cfg["voice"]
        rep_ = self.listener.report if self.listener else {"active": {}, "missing": [], "device": ""}
        sinks = await audio.list_sinks()
        inputs = await audio.list_inputs_async()
        return {"ok": True, "enabled": bool(v["enabled"]), "running": bool(self.listener),
                "state": self.voice["state"], "problem": self.voice.get("error", ""),
                "wake_words": [wake.canonical(w) for w in v["wake_words"]], "presets": ["hej mochi", "hej domu", "komputer"],
                "wake_active": rep_["active"], "wake_missing": rep_["missing"], "mic_in_use": rep_.get("device", ""),
                "input_device": str(v.get("input_device", "auto")), "output_device": str(v.get("output_device", "auto")),
                "inputs": inputs, "outputs": sinks["sinks"], "listen_seconds": v.get("listen_seconds", 7),
                "wake_sensitivity": str(v.get("wake_sensitivity", "high")), "stt": self.stt.status(),
                "phones": len(self.phone_wakes), "engine": self.engine_status(), "mic_silent": self.mic_silent()}

    async def save_voice(self, body: dict) -> dict:
        changes = {}
        if "enabled" in body:
            changes["enabled"] = bool(body["enabled"])
        if "wake_words" in body:
            changes["wake_words"] = wake.check_phrases(body["wake_words"])
        for k in ("input_device", "output_device"):
            if k in body:
                val = str(body[k] or "").strip()
                if len(val) > 120 or any(c in val for c in "\n\r\"\\"):
                    raise ValueError(f"{k}: niepoprawna nazwa")
                changes[k] = val
        if "listen_seconds" in body:
            changes["listen_seconds"] = max(3, min(15, int(body["listen_seconds"])))
        if "wake_sensitivity" in body:
            if body["wake_sensitivity"] not in ("high", "normal", "low"):
                raise ValueError("czułość: high, normal albo low")
            changes["wake_sensitivity"] = body["wake_sensitivity"]
        if "stt" in body:
            if body["stt"] not in ("auto", "gemini", "vosk"):
                raise ValueError("rozpoznawanie: auto, gemini albo vosk")
            changes["stt"] = body["stt"]
        self.save_section("voice", changes)
        if "output_device" in changes:
            await audio.apply_sink(changes["output_device"])
            await self.apply_volume()
        if set(changes) & {"enabled", "wake_words", "input_device", "listen_seconds", "wake_sensitivity"}:
            await self.restart_listener()
            await asyncio.sleep(1.5)       # chwila na zaladowanie modelu i raport slow budzacych
        return await self.voice_info()

    async def on_shutdown(self, app):
        """Zamyka polaczenia paneli i telefonow. Bez tego aiohttp czekal na nie dluzej niz TimeoutStopSec (20 s) i systemd zabijal
        usluge, zanim on_cleanup cokolwiek zapisal (tak bylo przy prawie kazdym restarcie do 2026-12-23)."""
        async def bye(ws):
            try:
                await asyncio.wait_for(ws.close(code=1001, message=b"restart"), 2)
            except Exception:  # noqa: BLE001  (martwe polaczenie telefonu)
                pass
        await asyncio.gather(*(bye(ws) for ws in list(self.ws_open)))

    async def on_cleanup(self, app):
        for t in app["tasks"]:
            t.cancel()
        if self.listener:
            self.listener.stop()
        if self.discovery:
            self.discovery.stop()
        self.home_stop()
        self.battery.release()          # nigdy nie zostawiaj rozladowywania baterii bez nadzoru
        if self._ips_task and not self._ips_task.done():   # nowe adresy nie moga przepasc przy restarcie
            self._ips_task.cancel()
            try:
                self.save_ips()
            except Exception:  # noqa: BLE001
                log.exception("Zapis adresow urzadzen")
        if self.energy:
            await self.energy.stop()
        await self.session.close()


def make_app(hub: Hub) -> web.Application:
    rem = getattr(hub, "remote", None)

    @web.middleware
    async def safe_api(request, handler):
        """Zle zapytanie (nie JSON, nie obiekt, tekst zamiast liczby) = 400 z opisem, a nie "500 Server got itself in
        trouble". Bledy w kodzie trafiaja z pelnym sladem do logu (hubctl logs)."""
        if not request.path.startswith("/api/"):
            return await handler(request)
        try:
            if request.method in ("POST", "PUT", "DELETE") and request.can_read_body and (await request.read()).strip():
                if not isinstance(await request.json(), dict):
                    return web.json_response({"ok": False, "error": "Zapytanie musi być obiektem JSON."}, status=400)
            return await handler(request)
        except web.HTTPException:
            raise
        except json.JSONDecodeError:
            return web.json_response({"ok": False, "error": "Zapytanie nie jest poprawnym JSON."}, status=400)
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            log.warning("API %s %s: zle dane (%s: %s)", request.method, request.path, type(exc).__name__, exc, exc_info=True)
            return web.json_response({"ok": False, "error": f"Niepoprawne dane: {exc}"}, status=400)
        except (asyncio.CancelledError, ConnectionError):
            raise
        except Exception as exc:  # noqa: BLE001
            log.exception("API %s %s", request.method, request.path)
            return web.json_response({"ok": False, "error": f"Błąd usługi: {exc}"}, status=500)

    app = web.Application(middlewares=([rem.middleware()] if rem else []) + [safe_api])
    app.on_startup.append(hub.on_startup)
    app.on_shutdown.append(hub.on_shutdown)
    app.on_cleanup.append(hub.on_cleanup)
    r = web.RouteTableDef()

    @r.get("/")
    async def index(_):
        web_dir = HERE / "web"
        ver = str(int(max((web_dir / f).stat().st_mtime for f in ("panel.js", "panel2.js", "panel3.js", "panel4.js", "panel.css", "panel3.css", "wake-worklet.js"))))
        html = (web_dir / "index.html").read_text(encoding="utf-8").replace("__V__", ver)
        return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "no-store"})

    # --- dostep zdalny: logowanie, kto jest zalogowany, sesje ----------------
    @r.get("/login")
    async def login_page(request):
        if not hub.remote.is_remote(request):
            raise web.HTTPFound("/")
        return web.Response(text=remote.LOGIN_HTML, content_type="text/html", headers={"Cache-Control": "no-store"})

    @r.post("/api/login")
    async def login(request):
        return await hub.remote.login(request)

    @r.post("/api/logout")
    async def logout(request):
        return await hub.remote.logout(request)

    @r.get("/api/whoami")
    async def whoami(request):
        a = request.get("auth") or {"local": True}
        u = a.get("user") or {}
        return web.json_response({"ok": True, "local": a.get("local", True), "name": u.get("name"),
                                  "kind": u.get("kind"), "ip": a.get("ip")})

    @r.get("/api/remote")
    async def remote_status(_):
        st = hub.remote.status()
        st["addresses"] = [ip for ip in [hub.ip] if ip]
        return web.json_response(dict(st, ok=True))

    @r.post("/api/remote/revoke")
    async def remote_revoke(request):
        body = await request.json()
        n = hub.remote.sessions.revoke(sid=str(body.get("id") or ""))
        return web.json_response({"ok": True, "removed": n})

    @r.get("/manifest.webmanifest")
    async def manifest(_):
        return web.json_response({"name": "DomHub", "short_name": "DomHub", "start_url": "/", "display": "standalone",
                                  "background_color": "#0b0e13", "theme_color": "#0b0e13", "lang": "pl",
                                  "icons": [{"src": "/static/icon.svg", "sizes": "any", "type": "image/svg+xml"}],
                                  # przytrzymanie ikony na telefonie -> "Zapytaj Mochi" (od razu slucha)
                                  "shortcuts": [{"name": "Zapytaj Mochi", "short_name": "Mochi",
                                                 "url": "/?view=simple&ask=1",
                                                 "icons": [{"src": "/static/icon.svg", "sizes": "any"}]}]},
                                 content_type="application/manifest+json")

    @r.get("/api/state")
    async def state(_):
        return web.json_response(hub.state())

    @r.post("/api/health/check")
    async def health_check(_):
        """Przycisk "Sprawdz teraz" w oknie Stan systemu: siec i internet od razu, nie za 30 s."""
        await hub.health.check()
        await hub.broadcast()
        return web.json_response({"ok": True, "status": hub.state()["status"]})

    @r.get("/ws")
    async def ws_handler(request):
        ws = web.WebSocketResponse(heartbeat=30)
        hub.ws_open.add(ws)
        await ws.prepare(request)
        hub.ws.add(ws)
        kiosk = not (rem and rem.is_remote(request)) and remote.Remote.client_ip(request) in ("127.0.0.1", "::1")
        if kiosk:
            hub.kiosk_ws.add(ws)
        elif rem and rem.is_remote(request):
            hub.interaction("remote")
        await ws.send_str(json.dumps(hub.state(), ensure_ascii=False))
        try:
            async for msg in ws:
                if msg.type == WSMsgType.ERROR:
                    break
        finally:
            hub.ws.discard(ws)
            if kiosk:
                hub.kiosk_ws.discard(ws)
                if not hub.kiosk_ws:
                    hub.kiosk_since = time.time()
        return ws

    @r.post("/api/costs/refresh")
    async def costs_refresh(_):
        return web.json_response(await hub.refresh_costs())

    @r.get("/api/kiosk")
    async def kiosk_alive(_):
        # kiosk-session.sh: panel na ekranie zyje, gdy ma otwarte polaczenie WebSocket z tego komputera
        n = len(hub.kiosk_ws)
        return web.json_response({"clients": n, "idle": 0 if n else int(time.time() - hub.kiosk_since)})

    @r.get("/api/devices/prefs")
    async def prefs_get(_):
        return web.json_response({"ok": True, "devices": [
            {"id": e["id"], "name": e["name"], "kind": e["kind"], "room": e["room"], "protect": e["protect"]}
            for e in hub.entities()]})

    @r.put("/api/devices/prefs")
    async def prefs_put(request):
        try:
            hub.save_prefs(await request.json())
        except (ValueError, TypeError, OSError) as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        await hub.broadcast()
        return web.json_response({"ok": True})

    # --- aktualizacje z GitHuba ---------------------------------------------
    @r.get("/api/update")
    async def update_get(_):
        return web.json_response(dict(hub.updater.status(), ok=True))

    @r.post("/api/update/check")
    async def update_check(_):
        if hub.updater.session is None:
            hub.updater.session = hub.session
        st = await hub.updater.check()
        await hub.broadcast()
        return web.json_response(dict(st, ok=not st["error"]))

    @r.post("/api/update/install")
    async def update_install(request):
        try:
            body = await request.json()
        except ValueError:
            body = {}
        if not hub.updater.current:
            return web.json_response({"ok": False, "error": "Ta instalacja nie pochodzi z GitHuba (brak /opt/domhub/REVISION). Uruchom raz: hubctl update"}, status=409)
        res = hub.updater.request(str(body.get("sha") or ""))
        await hub.broadcast()
        return web.json_response(res, status=200 if res["ok"] else 409)

    @r.put("/api/update/settings")
    async def update_settings(request):
        try:
            st = hub.save_update_settings(await request.json())
        except (ValueError, TypeError, OSError) as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        return web.json_response(dict(st, ok=True))

    @r.get("/api/update/log")
    async def update_log(_):
        try:
            lines = (hub.state_dir / "update.log").read_text(encoding="utf-8", errors="replace").splitlines()[-80:]
        except OSError:
            lines = []
        return web.json_response({"ok": True, "lines": lines})

    @r.post("/api/device/{eid}")
    async def device(request):
        body = await request.json()
        try:
            color = body.get("color")
            if color is not None and not (isinstance(color, str) and len(color) == 7 and color.startswith("#")):
                return web.json_response({"ok": False, "error": "kolor w formacie #rrggbb"}, status=400)
            await hub.devices.set(request.match_info["eid"], on=body.get("on"),
                                  brightness=body.get("brightness"), temp=body.get("temp"), color=color)
            ok, err = True, ""
        except KeyError:
            return web.json_response({"ok": False, "error": "nieznane urządzenie"}, status=404)
        except Locked as exc:
            return web.json_response({"ok": False, "error": str(exc), "locked": True}, status=423)
        except Exception as exc:  # noqa: BLE001
            ok, err = False, str(exc)
        await hub.broadcast()
        return web.json_response({"ok": ok, "error": err})

    @r.post("/api/all")
    async def all_devices(request):
        body = await request.json()
        # domyslnie tylko swiatla: "zgas wszystko" nie moze wylaczyc lodowki ani komputera
        kind = body.get("kind") or "bulb"
        ids = body.get("ids") if isinstance(body.get("ids"), list) else \
            [e["id"] for e in hub.devices.entities()
             if (kind == "any" or e["kind"] == kind) and e["id"] not in hub.devices.locked]
        color = body.get("color")
        if color is not None and not (isinstance(color, str) and len(color) == 7 and color.startswith("#")):
            return web.json_response({"ok": False, "error": "kolor w formacie #rrggbb"}, status=400)
        on = body.get("on")
        errors = await hub.devices.set_many(ids, on=None if on is None else bool(on),
                                            brightness=body.get("brightness"), temp=body.get("temp"),
                                            color=color)
        await hub.broadcast()
        return web.json_response({"ok": not errors, "errors": errors})

    @r.post("/api/command")
    async def command(request):
        body = await request.json()
        raw = str(body.get("text", ""))[:500]
        text = wake.strip_wake(raw, hub.wake_words())       # "Hej Mochi, zgas swiatlo" / "emoji ..." -> samo polecenie
        if raw.strip() and not text:
            return web.json_response({"reply": "Słucham? Powiedz albo wpisz, co mam zrobić.", "wake_only": True})
        reply = await hub.handle_text(text, speak=bool(body.get("speak", True)))
        return web.json_response({"reply": reply, "heard": text})

    @r.get("/api/tts")
    async def tts(request):
        # glos Mochi (Piper z DomHuba) jako WAV - odpowiedz czytana na telefonie
        text = request.query.get("text", "").strip()[:500]
        if not text:
            return web.json_response({"ok": False, "error": "pusty tekst"}, status=400)
        try:
            data = await hub.speaker.synth(text)
        except Exception as exc:  # noqa: BLE001
            log.warning("Synteza dla telefonu: %s", exc)
            data = None
        if not data:
            return web.json_response({"ok": False, "error": "mowa na DomHubie wyłączona"}, status=503)
        return web.Response(body=data, content_type="audio/wav", headers={"Cache-Control": "no-store"})

    @r.get("/ws/wake")
    async def ws_wake(request):
        """Telefon przysyla dzwiek z mikrofonu (PCM 16 kHz int16, porcje po ~100 ms, cisze odcina sam), DomHub szuka
        w nim slowa budzacego. Zapytanie: ?level=high|normal|low (czulosc), ?stt=hub|gemini (pytanie rozpoznaje DomHub;
        gemini = silnik z ustawien, hub = tylko Vosk), ?home=1 (odpowiedz takze z glosnika w domu).
        Do telefonu: ready, wake, dup (odpowiada inne urzadzenie), partial (podglad), text (pytanie - telefon wysyla je
        do /api/command), answer {q, a} (silnik "jedno zapytanie": odpowiedz gotowa), error.
        Silnik "live": live_start, ramki binarne = glos odpowiedzi (PCM 16 bit, 24 kHz), live_out (tekst odpowiedzi),
        live_done {q, a} (koniec odpowiedzi), live_end (sesja zamknieta).
        Od telefonu (tekst): {"op": "pause" | "resume" | "listen", "seconds": 8}."""
        ws = web.WebSocketResponse(heartbeat=30, max_msg_size=1 << 16)
        hub.ws_open.add(ws)
        await ws.prepare(request)
        if len(hub.phone_wakes) >= 3:
            await ws.send_json({"ev": "error", "error": "Nasłuchuje już 3 telefony – to najwięcej naraz."})
            await ws.close()
            return ws
        level = request.query.get("level", "normal")
        # stt=hub: pytanie rozpoznaje Vosk na DomHubie; stt=gemini: silnik z ustawien (Vosk = zapas)
        stt_q = request.query.get("stt")
        use_gemini = stt_q == "gemini"
        hub_stt = stt_q in ("hub", "gemini")
        home = request.query.get("home") == "1"
        try:
            det = await hub.phone_wake(level if level in ("high", "normal", "low") else "normal")
        except RuntimeError as exc:
            await ws.send_json({"ev": "error", "error": str(exc)})
            await ws.close()
            return ws
        hub.phone_wakes.add(ws)
        asyncio.create_task(hub.broadcast())             # pasek stanu: "Nasluch: telefon"
        me = f"telefon-{id(ws)}"
        loop = asyncio.get_running_loop()
        mode = "wake"                                    # wake | command | paused
        last_partial, last_sent = "", 0.0
        listen_s = float(hub.cfg["voice"].get("listen_seconds", 7))
        L: dict = {"s": None, "opening": None, "buf": [], "on": False, "idle": None}   # sesja Gemini Live

        async def send(obj):
            if not ws.closed:
                try:
                    await ws.send_json(obj)
                except (ConnectionError, RuntimeError):
                    pass

        async def live_event(kind, data=None):
            if kind == "in":
                hub.last_user = (data, time.time())
                await send({"ev": "partial", "text": data})
            elif kind == "out":
                await send({"ev": "live_out", "text": data})
            elif kind == "audio":
                if not ws.closed:
                    try:
                        await ws.send_bytes(data)
                    except (ConnectionError, RuntimeError):
                        pass
            elif kind == "turn":
                q = wake.cut_through(data["q"], hub.wake_words()) or data["q"]
                log.info("Gemini Live: %r -> %r", q, data["a"])
                await hub.set_voice(state="idle" if hub.listener else "off", heard=q, said=data["a"], stt="live")
                await send({"ev": "live_done", "q": q, "a": data["a"]})
            elif kind == "closed":
                await send({"ev": "live_end", "why": data or ""})

        async def live_start(pre: bytes):
            """Po "Hej Mochi": sesja (nowa albo z poprzedniego pytania) + poczatek wypowiedzi + dzwiek sprzed wolania."""
            sess = L["s"]
            if sess is None or sess.closed:
                L["s"] = None
                try:
                    sess = await hub.live_open(live_event)
                except live.LiveError:
                    L["buf"].clear()
                    L["on"] = False
                    return
                L["s"] = sess
            try:
                await sess.begin()
                await sess.audio(pre)
                while L["buf"]:                  # to, co przyszlo w trakcie laczenia (bez przerwy w dzwieku)
                    await sess.audio(L["buf"].pop(0))
            except live.LiveError:
                L["s"] = None
                L["on"] = False
                L["buf"].clear()

        async def live_idle_close():
            while L["s"] is not None and not L["s"].closed:
                await asyncio.sleep(5)
                if L["s"] is not None and L["s"].idle_for() > live.IDLE_CLOSE:
                    await L["s"].close("cisza")
                    L["s"] = None

        async def finish(text: str):
            """Koniec wypowiedzi: odpowiedz silnikiem, ktory teraz dziala."""
            pcm = det.take_audio() if (use_gemini or L["on"]) else b""      # stt=hub: sam tekst z Vosk
            if L["on"]:
                L["on"] = False
                if L["opening"] is not None:
                    await L["opening"]
                sess = L["s"]
                if sess is not None and not sess.closed:
                    if not text and not vad.has_speech(pcm):
                        log.info("Gemini Live: w nagraniu nie ma mowy - zamykam sesje bez pytania")
                        await sess.close("cisza")
                        L["s"] = None
                        await send({"ev": "text", "text": "", "via": "silence"})
                        return
                    try:
                        await sess.end()
                        await send({"ev": "live_start"})
                        if L["idle"] is None or L["idle"].done():
                            L["idle"] = asyncio.create_task(live_idle_close())
                        return
                    except live.LiveError as exc:
                        log.warning("Gemini Live: %s - odpowiada nizszy silnik", exc)
                        L["s"] = None
                hub.live_block_until = time.time() + 300
            if not use_gemini:
                await send({"ev": "text", "text": text, "via": "vosk"})
                return
            await send({"ev": "partial", "text": (text + " …") if text else "…"})
            r = await hub.voice_question(pcm, text, "phone")
            if r["a"] is not None:
                await send({"ev": "answer", "q": r["q"], "a": r["a"], "via": r["via"]})
                if home and r["a"]:
                    asyncio.create_task(hub.say(r["a"]))
            else:
                await send({"ev": "text", "text": r["q"], "via": r["via"]})

        def start_listening(seconds: float, pre: bool):
            det.listen(seconds, pre=pre)
            if use_gemini and hub.engine_now("phone") == "live":
                L["on"] = True
                L["buf"].clear()
                first = bytes(det.cmd.pcm) if getattr(det, "cmd", None) is not None and hasattr(det.cmd, "pcm") else b""
                L["opening"] = asyncio.create_task(live_start(first))

        log.info("Telefon nasluchuje slowa budzacego (%d, czulosc %s%s)", len(hub.phone_wakes), det.gate.level,
                 ", pytanie na DomHubie" if hub_stt else "")
        try:
            await ws.send_json({"ev": "ready", "words": hub.wake_words(), "level": det.gate.level,
                                "stt": ("gemini" if use_gemini else "hub") if hub_stt else "browser",
                                "gemini": hub.stt.enabled(), "engine": hub.engine_now("phone")})
            async for msg in ws:
                if msg.type == WSMsgType.BINARY:
                    if mode == "paused" or not msg.data or len(msg.data) % 2:
                        continue
                    if mode == "wake":
                        heard = await loop.run_in_executor(None, det.feed, msg.data)
                        if not heard or ws.closed:
                            continue
                        if not hub.claim_wake(me):
                            log.info("Telefon: slowo budzace, ale odpowiada juz inne urzadzenie")
                            det.reset()
                            await ws.send_json({"ev": "dup"})
                            continue
                        log.info("Telefon: slowo budzace (%s)", heard)
                        if hub_stt:
                            start_listening(listen_s, True)    # z ~2 s sprzed: pytanie jednym tchem po "Hej Mochi"
                            mode, last_partial = "command", ""
                        else:
                            mode = "paused"              # do "resume": pytanie rozpoznaje przegladarka
                        await ws.send_json({"ev": "wake", "phrase": heard, "listen": hub_stt,
                                            **({"live": True} if L["on"] else {})})
                    else:
                        if L["on"]:
                            if L["opening"] is not None and L["opening"].done() and L["s"] is not None:
                                try:
                                    await L["s"].audio(msg.data)
                                except live.LiveError:
                                    L["s"] = None
                            else:
                                L["buf"].append(msg.data)
                        text, partial = await loop.run_in_executor(None, det.feed_command, msg.data)
                        if text is not None:
                            mode = "paused"
                            await finish(text)
                        elif partial and partial != last_partial and time.monotonic() - last_sent > 0.25 and not L["on"]:
                            last_partial, last_sent = partial, time.monotonic()
                            await ws.send_json({"ev": "partial", "text": partial})
                elif msg.type == WSMsgType.TEXT:
                    try:
                        cmd = json.loads(msg.data)
                        op = cmd.get("op")
                    except (ValueError, AttributeError):
                        continue
                    if op == "pause":
                        mode = "paused"
                    elif op == "resume":
                        det.reset()
                        mode = "wake"
                    elif op == "listen":                   # pytanie bez slowa budzacego (mikrofon, dalsza rozmowa)
                        try:
                            secs = max(2.0, min(15.0, float(cmd.get("seconds", listen_s))))
                        except (TypeError, ValueError):
                            secs = listen_s
                        det.reset()
                        start_listening(secs, False)
                        mode, last_partial = "command", ""
                        log.info("Telefon: pytanie bez slowa budzacego (%s, %.0f s)",
                                 "dalsza rozmowa" if cmd.get("seconds") else "mikrofon", secs)
                elif msg.type == WSMsgType.ERROR:
                    break
        finally:
            hub.phone_wakes.discard(ws)
            asyncio.create_task(hub.broadcast())
            if L["opening"] is not None and not L["opening"].done():
                L["opening"].cancel()
            if L["s"] is not None:
                await L["s"].close("telefon rozłączony")
            if L["idle"] is not None:
                L["idle"].cancel()
        return ws

    @r.post("/api/say")
    async def say(request):
        body = await request.json()
        asyncio.create_task(hub.say(body.get("text", "")))
        return web.json_response({"ok": True})

    @r.post("/api/voice/listen")
    async def listen(_):
        if not hub.listener:
            return web.json_response({"ok": False, "error": hub.voice.get("error") or "głos wyłączony"})
        hub.listener.push_to_talk()
        return web.json_response({"ok": True})

    @r.get("/api/inputs")
    async def inputs_get(_):
        await hub.inputs.list()
        return web.json_response(dict(hub.inputs.status(), ok=True))

    @r.put("/api/inputs")
    async def inputs_put(request):
        body = await request.json()
        new = {}
        if body.get("mode") in ("manual", "auto", "off"):
            new["mode"] = body["mode"]
        if isinstance(body.get("disabled"), list):
            ts = {d["name"] for d in hub.inputs.devices if d["type"] == "touchscreen"}
            new["disabled"] = [str(n)[:80] for n in body["disabled"] if str(n) not in ts][:20]
        if "tablet_angle" in body:
            new["tablet_angle"] = max(90, min(359, int(body["tablet_angle"])))
        try:
            hub.save_section("input", new)
        except (ValueError, OSError) as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        if "disabled" in new and any(d["type"] == "keyboard" and d["name"] not in new["disabled"] for d in hub.inputs.devices):
            hub.inputs.clear_kiosk_keyboard()
        await hub.inputs.apply()
        return web.json_response(dict(hub.inputs.status(), ok=True))

    @r.get("/api/rotation")
    async def rotation_get(_):
        await hub.rotation.query()
        return web.json_response(dict(hub.rotation.status(), ok=True))

    @r.put("/api/rotation")
    async def rotation_put(request):
        body = await request.json()
        try:
            hub.rotation.save(body if isinstance(body, dict) else {})
        except (ValueError, TypeError, OSError) as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        hub.rotation._checked = 0
        await hub.rotation.tick()
        await hub.broadcast()
        return web.json_response(dict(hub.rotation.status(), ok=True))

    @r.post("/api/rotation/set")
    async def rotation_set(request):
        """Przycisk "tak ma byc": obraz od razu (i nauka pozycji czujnika w trybie automatycznym)."""
        body = await request.json()
        rot = str(body.get("rot", ""))
        if rot not in rotation.ROTS:
            return web.json_response({"ok": False, "error": "nieznany obrót"}, status=400)
        res = await hub.rotation.set_now(rot, learn=body.get("learn", True) is not False)
        await hub.broadcast()
        return web.json_response(dict(hub.rotation.status(), **res))

    @r.get("/api/news")
    async def news_get(_):
        if not hub.news.items and hub.news.cfg.get("enabled", True) and time.time() - hub.news.updated > 60:
            hub.news.session = hub.news.session or hub.session
            hub.news.updated = time.time()          # nie odpytuj kanalow przy kazdym odswiezeniu panelu
            await hub.news.refresh()
        return web.json_response(dict(hub.news.status(), ok=True))

    @r.post("/api/news/refresh")
    async def news_refresh(_):
        if hub.news.session is None:
            hub.news.session = hub.session
        await hub.news.refresh()
        return web.json_response(dict(hub.news.status(), ok=True))

    @r.get("/api/news/sources")
    async def news_sources(_):
        return web.json_response(hub.news.sources())

    @r.put("/api/news/sources")
    async def news_sources_put(request):
        try:
            res = hub.save_news_sources(await request.json())
        except (ValueError, TypeError, OSError) as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        if hub.news.session is None:
            hub.news.session = hub.session
        asyncio.create_task(hub.news.refresh())
        return web.json_response(dict(res, ok=True))

    @r.post("/api/news/test")
    async def news_test(request):
        body = await request.json()
        if hub.news.session is None:
            hub.news.session = hub.session
        return web.json_response(await hub.news.test_feed(str(body.get("url", "")).strip()))

    @r.get("/api/news/article")
    async def news_article(request):
        try:
            return web.json_response(dict(await hub.news.article(request.query.get("url", "")), ok=True))
        except PermissionError as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=403)
        except Exception as exc:  # noqa: BLE001
            return web.json_response({"ok": False, "error": f"Nie udało się pobrać artykułu: {exc}"}, status=502)

    @r.get("/api/voice")
    async def voice_get(_):
        return web.json_response(await hub.voice_info())

    @r.put("/api/voice")
    async def voice_put(request):
        body = await body_of(request)
        try:
            return web.json_response(await hub.save_voice(body))
        except (ValueError, TypeError) as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)

    @r.post("/api/voice/test-mic")
    async def voice_test_mic(_):
        import tempfile
        dev = audio.pick_input(str(hub.cfg["voice"].get("input_device", "auto")), await audio.list_inputs_async())
        out = Path(tempfile.gettempdir()) / "domhub-mic-test.wav"
        if hub.listener:
            hub.listener.muted = True
        try:
            res = await asyncio.get_running_loop().run_in_executor(None, audio.record_test, dev, 3.0, out)
        except Exception as exc:  # noqa: BLE001
            return web.json_response({"ok": False, "error": f"Nie mogę nagrywać: {exc}"}, status=500)
        finally:
            if hub.listener:
                hub.listener.muted = False
        await hub.speaker._play(out)
        return web.json_response(dict(res, ok=True, device=dev if isinstance(dev, str) else "domyślny"))

    @r.post("/api/sound/test")
    async def sound_test(_):
        ok = await hub.apply_volume()
        await hub.speaker.beep()
        return web.json_response({"ok": True, "volume_set": ok})

    @r.post("/api/screen")
    async def screen(request):
        body = await request.json()
        if body.get("action") == "sleep":
            hub.screen_sleep()
        elif body.get("action") == "dim":
            hub.screen_dim()
        else:
            was_home, away = hub.presence.state.get("home", True), bool(rem and rem.is_remote(request))
            hub.interaction("remote" if away else "touch")     # ekran wlaczony zdalnie nie znaczy, ze ktos jest w domu
            hub.screen_wake()
            if not was_home and not away:
                await hub.presence_tick(probe=False)
        if "brightness" in body:
            hub.backlight.set_percent(int(body["brightness"]))
        return web.json_response({"ok": True, "asleep": hub.backlight.asleep})

    # --- szybkie komendy (lista stala w QUICK_COMMANDS; zdalnie tylko po zalogowaniu) ---------
    @r.get("/api/commands")
    async def commands_get(_):
        return web.json_response({"ok": True, "commands": quick_list()})

    @r.post("/api/commands/run")
    async def commands_run(request):
        try:
            body = await request.json()
        except ValueError:
            body = {}
        cid = str(body.get("id") or "")
        a = request.get("auth") or {}
        log.info("Komenda z panelu: %s (%s)", cid, f"zdalnie {a.get('ip', '')}" if a.get("local") is False else "ekran")
        res = await hub.run_quick(cid)
        return web.json_response(res, status=200 if "id" in res else 400)

    # --- obecnosc w domu ------------------------------------------------------------------------
    @r.get("/api/presence")
    async def presence_get(_):
        return web.json_response(hub.presence_info())

    @r.put("/api/presence")
    async def presence_put(request):
        try:
            hub.save_presence(await request.json())
        except (ValueError, TypeError) as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        st = await hub.presence_tick(probe=False)
        if not st["home"] and hub.cfg["screen"].get("away_off", True) and hub.backlight.mode != "off":
            await hub.presence_changed(st)
        return web.json_response(hub.presence_info())

    @r.post("/api/presence/touch")
    async def presence_touch(request):
        if rem and rem.is_remote(request):
            return web.json_response({"ok": True})
        was = hub.presence.state.get("home", True)
        hub.interaction()
        if not was:                      # dotyk pierwszy zauwazyl powrot: powitanie i automatyzacje jak przy telefonie
            await hub.presence_tick(probe=False)
        return web.json_response({"ok": True})

    @r.post("/api/presence/check")
    async def presence_check(_):
        await hub.presence_tick()
        return web.json_response(hub.presence_info())

    @r.get("/api/presence/network")
    async def presence_network(_):
        """Urzadzenia w sieci domowej (do wyboru telefonu): szturchniecie podsieci, potem tablica ARP."""
        nb = hub.presence.nb
        nb.poke(presence.subnet_hosts(hub.ip))
        await asyncio.sleep(hub.presence.scan_wait)
        tuya_ips = {getattr(d, "ip", None) for d in hub.devices.devices.values()}
        rows = []
        for r in await nb.table():
            if r["mac"] and r["state"] not in ("FAILED", "INCOMPLETE"):
                rows.append({"ip": r["ip"], "mac": r["mac"], "state": r["state"], "tuya": r["ip"] in tuya_ips,
                             "random": presence.is_random_mac(r["mac"])})
        loop = asyncio.get_running_loop()

        def name(ip):
            try:
                return socket.gethostbyaddr(ip)[0]
            except OSError:
                return ""
        names = await asyncio.gather(*(asyncio.wait_for(loop.run_in_executor(None, name, x["ip"]), 2)
                                       for x in rows), return_exceptions=True)
        for x, n in zip(rows, names):
            x["name"] = n if isinstance(n, str) else ""
        rows.sort(key=lambda x: (x["tuya"], [int(p) for p in x["ip"].split(".")]))
        return web.json_response({"ok": True, "devices": rows})

    @r.get("/api/presence/whoami")
    async def presence_whoami(request):
        """Telefon otwierajacy panel zdalnie: jego adres MAC z tablicy ARP (do "Dodaj ten telefon")."""
        ip = remote.Remote.client_ip(request)
        if not ip or ip.startswith("127.") or ip == hub.ip:
            return web.json_response({"ok": False, "error": "To jest ekran DomHuba, a nie telefon."})
        hub.presence.nb.poke([ip])
        await asyncio.sleep(hub.presence.scan_wait / 2)
        mac = next((r["mac"] for r in await hub.presence.nb.table() if r["ip"] == ip and r["mac"]), "")
        if not mac:
            return web.json_response({"ok": False, "ip": ip, "error": "Nie widzę adresu MAC tego urządzenia "
                                      "(połączenie spoza sieci domowej, np. przez VPN?)."})
        return web.json_response({"ok": True, "ip": ip, "mac": mac, "random": presence.is_random_mac(mac)})

    # --- nowe urzadzenia Tuya z chmury (sejf z haslem) ---------------------------
    def tuya_err(exc: Exception):
        code = getattr(exc, "code", "cloud")
        status = {"password": 403, "blocked": 429, "busy": 409, "input": 400, "setup": 400}.get(code, 502)
        return web.json_response({"ok": False, "error": str(exc), "code": code}, status=status)

    async def tuya_run(fn, *args):
        try:
            return await asyncio.get_running_loop().run_in_executor(None, fn, *args), None
        except tuya_cloud.TuyaCloudError as exc:
            return None, tuya_err(exc)

    async def body_of(request) -> dict:
        try:
            body = await request.json()
        except ValueError:
            body = {}
        return body if isinstance(body, dict) else {}

    @r.get("/api/tuya/cloud")
    async def tuya_status(_):
        st = hub.tuya.status()
        st["key_errors"] = hub.state()["key_errors"]
        return web.json_response(st)

    @r.post("/api/tuya/cloud/setup")
    async def tuya_setup(request):
        res, err = await tuya_run(hub.tuya.setup, await body_of(request))
        return err or web.json_response(res)

    @r.post("/api/tuya/cloud/forget")
    async def tuya_forget(request):
        res, err = await tuya_run(hub.tuya.forget, str((await body_of(request)).get("password") or ""))
        return err or web.json_response(res)

    @r.post("/api/tuya/auto")
    async def tuya_auto(request):
        body = await body_of(request)
        res, err = await tuya_run(hub.tuya.set_auto, bool(body.get("on")), str(body.get("password") or ""))
        return err or web.json_response(res)

    # --- logowanie aplikacja Tuya kodem QR (bez projektu iot.tuya.com) -------------
    @r.post("/api/tuya/app/start")
    async def tuya_app_start(request):
        body = await body_of(request)
        res, err = await tuya_run(hub.tuya.app_start, str(body.get("user_code") or ""))
        if not err and body.get("kiosk"):          # z telefonu: kod QR pokazuje ekran DomHuba (telefon nim skanuje)
            hub.kiosk_qr = {"svg": res.get("svg", ""), "until": time.time() + float(res.get("seconds") or 170), "ts": time.time()}
            await hub.broadcast()
        return err or web.json_response(res)

    @r.get("/api/tuya/app/poll")
    async def tuya_app_poll(_):
        res, err = await tuya_run(hub.tuya.app_poll)
        if res and res.get("state") in ("ok", "expired"):
            hub.kiosk_qr = None
        if res and res.get("state") == "ok":
            a = hub.tuya.app.status()
            # wyrazne potwierdzenie na ekranie DomHuba i na telefonie (wczesniej znikal tylko kod QR)
            await hub.notify("✅ Połączono z aplikacją Tuya" + (f" ({a['user']})" if a.get("user") else "") +
                             (". Nowe urządzenia z aplikacji dodadzą się same." if a.get("auto") else "."))
        elif res and res.get("state") == "expired":
            await hub.broadcast()
        return err or web.json_response(res)

    @r.post("/api/tuya/app/cancel")
    async def tuya_app_cancel(_):
        res = hub.tuya.app_cancel()
        if hub.kiosk_qr:
            hub.kiosk_qr = None
            await hub.broadcast()
        return web.json_response(res)

    @r.post("/api/tuya/app/logout")
    async def tuya_app_logout(_):
        res, err = await tuya_run(hub.tuya.app_logout)
        await hub.broadcast()
        return err or web.json_response(res)

    @r.post("/api/tuya/app/auto")
    async def tuya_app_auto(request):
        res, err = await tuya_run(hub.tuya.app_auto, bool((await body_of(request)).get("on")))
        await hub.broadcast()
        return err or web.json_response(res)

    @r.post("/api/tuya/sync")
    async def tuya_sync(request):
        res, err = await tuya_run(hub.tuya.sync, str((await body_of(request)).get("password") or ""))
        if err:
            return err
        if res.get("changed"):
            hub.devices.load()
            hub.apply_prefs()
            hub.apply_discovered()
            await hub.devices.poll_all()
            await hub.broadcast()
        res["devices"] = len(hub.devices.devices)
        return web.json_response(res)

    @r.post("/api/reload")
    async def reload(_):
        hub.devices.load()
        hub.apply_prefs()
        hub.apply_discovered()
        await hub.devices.poll_all()
        await hub.broadcast()
        return web.json_response({"ok": True, "devices": len(hub.devices.devices),
                                  "demo": hub.devices.demo})

    home.add_routes(r, hub, body_of)
    care.add_routes(r, hub, body_of)

    # --- kolektor pradu -------------------------------------------------------
    def no_energy():
        return web.json_response({"ok": False, "error": "kolektor pradu wylaczony (sprawdz [energy] i logi)"},
                                 status=503)

    # --- szacowanie zuzycia urzadzen bez czujnika ------------------------------------
    def est_view():
        now = time.time()
        devs = []
        for e, c in hub.est_source.device_rows():
            p = None
            if c["on"]:
                p = estimates.bulb_power(float(c["w"]), e) if e["kind"] == "bulb" else (float(c["w"]) if e.get("online") and e.get("on") else 0.0)
            devs.append({"id": e["id"], "name": e["name"], "kind": e["kind"], "on": c["on"], "w": c["w"], "hint": c["hint"],
                         "custom": c["custom"], "power_w": p, "online": bool(e.get("online")), "lit": bool(e.get("on"))})
        man = []
        for m in hub.estimates.manual():
            u = hub.estimates.running(m["id"], now) if m["type"] == "use" else None
            man.append(dict(m, until=u, power_w=hub.estimates.manual_power(m, u) if m.get("active", True) else 0.0))
        return {"ok": True, "devices": devs, "manual": man, "presets": estimates.PRESETS,
                "energy": bool(hub.energy), "suffix": estimates.SUFFIX.strip()}

    async def est_do(fn, *args):
        try:
            res = fn(*args)
        except ValueError as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        await hub.broadcast()
        out = est_view()
        if isinstance(res, dict):
            out["item"] = res
        return web.json_response(out)

    @r.get("/api/estimates")
    async def est_get(_):
        return web.json_response(est_view())

    @r.put("/api/estimates/device")
    async def est_device(request):
        b = await body_of(request)
        ent = next((e for e in hub.entities() if e["id"] == str(b.get("id"))), None)
        if not ent:
            return web.json_response({"ok": False, "error": "Nie ma takiego urządzenia"}, status=404)
        return await est_do(hub.estimates.set_device, ent["id"], b.get("on"), b.get("w"))

    @r.post("/api/estimates/manual")
    async def est_manual(request):
        return await est_do(hub.estimates.upsert, await body_of(request))

    @r.post("/api/estimates/manual/delete")
    async def est_delete(request):
        return await est_do(hub.estimates.delete, str((await body_of(request)).get("id") or ""))

    @r.post("/api/estimates/run")
    async def est_run(request):
        b = await body_of(request)
        return await est_do(hub.estimates.run, str(b.get("id") or ""), b.get("op", "start") == "start")

    @r.get("/api/energy/status")
    async def energy_status(_):
        if not hub.energy:
            return no_energy()
        return web.json_response(dict(await hub.energy.status(), ok=True))

    @r.post("/api/energy/send")
    async def energy_send(_):
        if not hub.energy:
            return no_energy()
        return web.json_response(dict(await hub.energy.sync(), ok=True))

    @r.post("/api/energy/rebuild")
    async def energy_rebuild(_):
        if not hub.energy:
            return no_energy()
        return web.json_response(dict(await hub.energy.rebuild(), ok=True))

    def range_args(request):
        q = request.query
        now = int(time.time())
        return q.get("id", ""), int(q.get("from", now - 3600)), int(q.get("to", now + 1))

    @r.get("/api/energy/samples")
    async def energy_samples(request):
        if not hub.energy:
            return no_energy()
        uid, frm, to = range_args(request)
        rows = await hub.energy.samples(uid, frm, to)
        return web.json_response({"ok": True, "id": uid, "columns": ["ts", "ok", "p", "v", "sw"],
                                  "rows": rows})

    @r.get("/api/energy/buckets")
    async def energy_buckets(request):
        if not hub.energy:
            return no_energy()
        uid, frm, to = range_args(request)
        kind = "h" if request.query.get("kind") == "h" else "m"
        rows = await hub.energy.buckets(kind, uid, frm, to)
        return web.json_response({"ok": True, "id": uid, "kind": kind,
                                  "columns": ["start", "wh", "avg_w", "max_w", "on_s", "cover_s"],
                                  "rows": rows})

    # --- panel: uklad, ustawienia, minutniki ---------------------------------
    @r.get("/api/panel")
    async def panel_get(_):
        return web.json_response(hub.load_panel(), headers={"Cache-Control": "no-store"})

    @r.put("/api/panel")
    async def panel_put(request):
        try:
            panel = hub.save_panel(await request.json())
        except (ValueError, TypeError, OSError) as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        return web.json_response({"ok": True, "panel": panel})

    @r.post("/api/panel/reset")
    async def panel_reset(_):
        # domyslny uklad modulow, ale wlasne tryby swiatla i motyw zostaja (to ustawienia, nie uklad)
        old = hub.load_panel()
        hub.panel_file.unlink(missing_ok=True)
        panel = hub.load_panel()
        keep = {k: old[k] for k in ("presets", "theme", "mig") if old.get(k)}
        if keep:
            try:
                panel = hub.save_panel(dict(panel, **keep))
            except (ValueError, TypeError, OSError) as exc:
                log.warning("Domyslny panel: nie zachowalem trybow/motywu: %s", exc)
        return web.json_response({"ok": True, "panel": panel})

    @r.get("/api/settings")
    async def settings_get(_):
        return web.json_response(hub.settings())

    @r.put("/api/settings")
    async def settings_put(request):
        try:
            return web.json_response(dict(hub.save_settings(await request.json()), ok=True))
        except (ValueError, TypeError, OSError) as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        finally:
            asyncio.create_task(hub.apply_volume())

    @r.post("/api/timers")
    async def timer_add(request):
        body = await request.json()
        t = hub.timers.add(int(body.get("seconds", 60)), str(body.get("label", "")), body.get("action"))
        await hub.broadcast()
        return web.json_response({"ok": True, "id": t["id"]})

    @r.post("/api/timers/{tid}/{op}")
    async def timer_op(request):
        tid, op = request.match_info["tid"], request.match_info["op"]
        if tid not in hub.timers.items:
            return web.json_response({"ok": False, "error": "nie ma takiego minutnika"}, status=404)
        {"pause": hub.timers.pause, "resume": hub.timers.resume, "cancel": hub.timers.cancel}.get(
            op, lambda _t: None)(tid)
        await hub.broadcast()
        return web.json_response({"ok": True})

    @r.get("/api/energy/summary")
    async def energy_summary(_):
        if not hub.energy:
            return no_energy()
        return web.json_response(dict(await hub.energy.summary(), ok=True))

    @r.get("/api/energy/total")
    async def energy_total(request):
        if not hub.energy:
            return no_energy()
        _, frm, to = range_args(request)
        kind = "h" if request.query.get("kind") == "h" else "m"
        rows = await hub.energy.series_total(kind, frm, to)
        return web.json_response({"ok": True, "kind": kind, "columns": ["start", "avg_w", "wh"], "rows": rows})

    @r.get("/mascot/{name}")
    async def mascot(request):
        name = request.match_info["name"]
        f = (hub.mascot_dir / name).resolve()
        if hub.mascot_dir.resolve() not in f.parents or not f.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(f)

    @r.get("/api/mascot")
    async def mascot_list(_):
        files = sorted(p.name for p in hub.mascot_dir.glob("*") if p.suffix.lower() in (".png", ".gif", ".webp", ".svg")) \
            if hub.mascot_dir.is_dir() else []
        return web.json_response({"ok": True, "files": files})

    app.router.add_static("/static/", HERE / "web", show_index=False)
    app.add_routes(r)
    return app


def main():
    logging.basicConfig(level=os.environ.get("DOMHUB_LOG", "INFO"),
                        format="%(levelname)s %(name)s: %(message)s", stream=sys.stdout)
    cfg_path = Path(os.environ.get("DOMHUB_CONFIG", "/etc/domhub/config.toml"))
    cfg = load_config(cfg_path)
    hub = Hub(cfg)
    hub.cfg_path = cfg_path
    hub.battery.armed = True          # tylko prawdziwa usluga steruje ladowaniem (testy na Chromebooku nie)
    asyncio.run(serve(hub))


async def serve(hub: Hub):
    """Port lokalny (kiosk, bez hasla) i - gdy [remote] enabled - osobny port zdalny z logowaniem."""
    cfg = hub.cfg
    runner = web.AppRunner(make_app(hub), access_log=None, shutdown_timeout=5)
    await runner.setup()
    await web.TCPSite(runner, cfg["general"]["bind"], cfg["general"]["port"]).start()
    log.info("Panel: http://%s:%s", cfg["general"]["bind"], cfg["general"]["port"])
    rc = cfg["remote"]
    if rc.get("enabled"):
        try:
            ctx = hub.remote.ssl_context()
            if not rc.get("password_hash"):
                log.warning("Dostep zdalny wlaczony, ale bez hasla - logowanie niemozliwe (hubctl remote-password)")
            await web.TCPSite(runner, rc["listen"], int(rc["port"]), ssl_context=ctx).start()
            log.info("Dostep zdalny: %s://%s:%s", "https" if ctx else "http", hub.ip or rc["listen"], rc["port"])
        except (OSError, ssl.SSLError) as exc:
            hub.remote.remote_port = None
            log.error("Dostep zdalny nie wystartowal: %s (hubctl remote-cert)", exc)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    import signal
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):
            pass
    try:
        await stop.wait()
    finally:
        log.info("Zatrzymuje usluge")
        await runner.cleanup()


if __name__ == "__main__":
    main()
