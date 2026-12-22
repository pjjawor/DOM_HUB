"""Czujniki: jedna lista niezaleznie od tego, skad przyszedl odczyt (Tuya, Shelly, Bluetooth BTHome/ATC).

Czujnik = {"id", "name", "room", "source", "values": {miara: wartosc}, "ts", "rssi", "hidden"}.
Miary (MEASURES) maja stale nazwy, zeby automatyzacje i panel nie wiedzialy, jakiej firmy jest czujnik.
Nazwy, pokoje i lista dodanych czujnikow Bluetooth: /var/lib/domhub/sensors.json (historii nie zapisujemy - arkusz
i baza sa od pradu).
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

log = logging.getLogger("domhub.sensors")

# miara -> (nazwa, jednostka, miejsca po przecinku, ikona, tekst dla True, tekst dla False)
MEASURES = {
    "temperature": ("Temperatura", "°C", 1, "🌡️", "", ""),
    "humidity": ("Wilgotność", "%", 0, "💧", "", ""),
    "pressure": ("Ciśnienie", "hPa", 0, "🧭", "", ""),
    "illuminance": ("Jasność", "lx", 0, "☀️", "", ""),
    "co2": ("CO₂", "ppm", 0, "🫧", "", ""),
    "pm25": ("Pył PM2.5", "µg/m³", 0, "🌫️", "", ""),
    "moisture": ("Wilgotność gleby", "%", 0, "🌱", "", ""),
    "battery": ("Bateria", "%", 0, "🔋", "", ""),
    "voltage": ("Napięcie", "V", 2, "⚡", "", ""),
    "power": ("Moc", "W", 0, "⚡", "", ""),
    "rotation": ("Kąt", "°", 0, "📐", "", ""),
    "contact": ("Otwarcie", "", 0, "🚪", "otwarte", "zamknięte"),
    "motion": ("Ruch", "", 0, "🏃", "ruch", "bez ruchu"),
    "occupancy": ("Obecność", "", 0, "🧍", "ktoś jest", "nikogo"),
    "smoke": ("Dym", "", 0, "🔥", "DYM!", "brak dymu"),
    "gas": ("Gaz", "", 0, "🔥", "GAZ!", "brak gazu"),
    "co": ("Czad", "", 0, "☠️", "CZAD!", "brak czadu"),
    "water": ("Woda", "", 0, "💦", "ZALANIE!", "sucho"),
    "vibration": ("Wibracje", "", 0, "📳", "wibracje", "spokój"),
    "battery_low": ("Słaba bateria", "", 0, "🪫", "słaba bateria", "bateria OK"),
    "button": ("Przycisk", "", 0, "🔘", "", ""),
}
ALARMS = ("smoke", "gas", "co", "water")
BUTTON_EVENTS = {"press": "naciśnięcie", "double": "podwójne", "triple": "potrójne", "long": "długie"}
STALE_S = {"ble": 3 * 3600, "shelly": 900, "tuya": 900}      # po tylu sekundach bez odczytu: "brak sygnalu"

# kody Tuya -> (miara, domyslny dzielnik, wartosci oznaczajace "tak" albo None dla liczb)
TUYA_CODES = {
    "temp_current": ("temperature", 10, None), "va_temperature": ("temperature", 10, None),
    "humidity_value": ("humidity", 1, None), "va_humidity": ("humidity", 1, None), "humidity_current": ("humidity", 1, None),
    "battery_percentage": ("battery", 1, None), "va_battery": ("battery", 1, None),
    "bright_value": ("illuminance", 1, None), "illuminance_value": ("illuminance", 1, None),
    "co2_value": ("co2", 1, None), "pm25_value": ("pm25", 1, None),
    "doorcontact_state": ("contact", 0, (True, "open")), "pir": ("motion", 0, ("pir", True)),
    "pir_state": ("motion", 0, ("pir", True)), "presence_state": ("occupancy", 0, ("presence", "peaceful", "small_move",
                                                                                "large_move", "present", "move", True)),
    "watersensor_state": ("water", 0, ("alarm", "1", True)), "smoke_sensor_state": ("smoke", 0, ("alarm", "1", True)),
    "smoke_sensor_status": ("smoke", 0, ("alarm", "1", True)), "gas_sensor_state": ("gas", 0, ("alarm", "1", True)),
    "gas_sensor_status": ("gas", 0, ("alarm", "1", True)), "co_state": ("co", 0, ("alarm", "1", True)),
    "co_status": ("co", 0, ("alarm", "1", True)), "shock_state": ("vibration", 0, ("vibration", "drop", "tilt", True)),
}


def from_tuya(mapping: dict, dps: dict) -> dict:
    out = {}
    for dp, m in (mapping or {}).items():
        if not isinstance(m, dict) or str(dp) not in dps:
            continue
        spec = TUYA_CODES.get(str(m.get("code", "")))
        if not spec:
            continue
        measure, div, yes = spec
        raw = dps[str(dp)]
        if yes is not None:
            out[measure] = raw in yes
            continue
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            continue
        scale = (m.get("values") or {}).get("scale") if isinstance(m.get("values"), dict) else None
        out[measure] = round(raw / (10 ** scale if isinstance(scale, int) else div), 2)
    return out


def value_text(measure: str, value) -> str:
    n = MEASURES.get(measure)
    if n is None or value is None:
        return str(value)
    if measure == "button":
        return BUTTON_EVENTS.get(str(value), str(value))
    if isinstance(value, bool):
        return n[4] if value else n[5]
    return f"{value:.{n[2]}f}".replace(".", ",") + (f" {n[1]}" if n[1] else "")


class Sensors:
    def __init__(self, path: Path | None = None):
        self.path = path
        self.live: dict[str, dict] = {}       # id -> {"name", "source", "values", "ts", "rssi"}
        self.cfg: dict[str, dict] = {}        # id -> {"name", "room", "hidden", "added"}
        self.on_event = None                  # (id, miara, wartosc, poprzednia) - automatyzacje
        self.load()

    def load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8")) if self.path else {}
            self.cfg = {str(k): v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}
        except (OSError, ValueError):
            self.cfg = {}

    def save(self):
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.cfg, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def added(self, prefix: str = "") -> list[str]:
        return [k for k, v in self.cfg.items() if v.get("added") and k.startswith(prefix)]

    def update(self, sid: str, name: str, source: str, values: dict, rssi: int | None = None, room: str = "",
               ts: float | None = None):
        """Nowy odczyt. Miary dochodza osobnymi pakietami (np. BLE), wiec laczymy je z poprzednimi."""
        if not values:
            return
        cur = self.live.setdefault(sid, {"name": name, "source": source, "values": {}, "times": {}, "ts": 0, "rssi": None, "room": room})
        ts = ts or time.time()
        cur.update(name=name or cur["name"], ts=ts, room=room or cur.get("room", ""))
        if rssi is not None:
            cur["rssi"] = rssi
        for k, v in values.items():
            old = cur["values"].get(k)
            if k == "button":                       # zdarzenie, nie stan: kazde nacisniecie sie liczy
                cur["values"][k], cur["times"][k] = v, ts
                self._event(sid, k, v, None)
                continue
            if v != old:
                cur["values"][k], cur["times"][k] = v, ts
                self._event(sid, k, v, old)

    def _event(self, sid, measure, value, old):
        if self.on_event:
            try:
                self.on_event(sid, measure, value, old)
            except Exception:  # noqa: BLE001
                log.exception("Obsluga zdarzenia czujnika %s", sid)

    def fresh(self, sid: str, now: float | None = None) -> bool:
        s = self.live.get(sid)
        return bool(s) and (now or time.time()) - s["ts"] < STALE_S.get(s["source"], 3600)

    def get(self, sid: str, measure: str):
        """Aktualna wartosc albo None (brak czujnika / brak sygnalu)."""
        s = self.live.get(sid)
        return s["values"].get(measure) if s and self.fresh(sid) else None

    def name(self, sid: str) -> str:
        return (self.cfg.get(sid) or {}).get("name") or (self.live.get(sid) or {}).get("name") or sid

    def set(self, sid: str, body: dict) -> dict:
        c = self.cfg.setdefault(sid, {})
        for k in ("name", "room"):
            if k in body:
                v = str(body[k] or "").strip()[:40]
                if v:
                    c[k] = v
                else:
                    c.pop(k, None)
        for k in ("hidden", "added"):
            if k in body:
                c[k] = bool(body[k])
        self.save()
        return c

    def remove(self, sid: str):
        self.cfg.pop(sid, None)
        self.live.pop(sid, None)
        self.save()

    def list(self) -> list[dict]:
        now = time.time()
        out = []
        for sid in dict.fromkeys(list(self.live) + self.added()):
            c, s = self.cfg.get(sid) or {}, self.live.get(sid)
            if c.get("hidden"):
                continue
            row = {"id": sid, "name": self.name(sid), "room": c.get("room") or (s or {}).get("room", ""),
                   "source": (s or {}).get("source", "ble"), "online": self.fresh(sid, now), "ts": int((s or {}).get("ts", 0)),
                   "rssi": (s or {}).get("rssi"), "values": dict((s or {}).get("values") or {})}
            row["text"] = {k: value_text(k, v) for k, v in row["values"].items()}
            out.append(row)
        return sorted(out, key=lambda r: (r["room"] or "~", r["name"].lower()))
