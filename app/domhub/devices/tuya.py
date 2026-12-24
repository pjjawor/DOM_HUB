"""Urzadzenie Tuya sterowane po sieci lokalnej (tinytuya)."""
from __future__ import annotations

import logging
import re
import time

from domhub.devices import sensors
from domhub.devices.light import hex_to_hsv, hsv_format, hsv_parse, hsv_to_hex
from domhub.energy import collector as energy

log = logging.getLogger("domhub.tuya")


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
