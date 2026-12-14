"""Szacowanie zuzycia urzadzen bez czujnika - dodatkowe zrodlo danych kolektora (energy.py).

Dwa rodzaje:
- urzadzenia Tuya bez pomiaru (zarowki, gniazdka bez licznika): moc znamionowa x jasnosc, gdy swieci;
  zarowka wylaczona wylacznikiem na scianie jest offline = 0 W. Dla zarowek domyslnie wlaczone.
- urzadzenia reczne (pralka, router, telewizor...): "staly" pobor (W x godzin dziennie / 24, rownomiernie)
  albo "na uzycie" (kWh na jedno uzycie, rozlozone na czas trwania po dotknieciu Start).

Chromebook szacuje tylko parametry fizyczne (W, kWh); zlotowki dalej liczy arkusz. Identyfikatory sa stale:
"szac:<id encji>" i "reczne:<id>". Wylaczenie albo usuniecie szacunku zatrzymuje nowe probki od teraz -
historia (probki, przedzialy, wiersze w arkuszu) zostaje. Zmiana mocy dziala od teraz.
Konfiguracja: /var/lib/domhub/estimates.json.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import unicodedata
from pathlib import Path

from energy import Reading

log = logging.getLogger("domhub.estimates")

SOURCE = "szacunek"
SUFFIX = " (szacunek)"          # w nazwie w arkuszu i statystykach - od razu widac, ze to nie pomiar
DEFAULT_BULB_W = 10.0           # gdy nazwa produktu nie podaje mocy
STANDBY_W = 0.5                 # zarowka Wi-Fi wylaczona w aplikacji: prad jest, swiatla nie ma
MIN_FRAC = 0.08                 # przy 1% jasnosci LED i tak bierze kilka procent mocy
COLOUR_FACTOR = 0.6             # tryb koloru (RGB) zwykle bierze mniej niz pelna biel
MAX_W = 10000.0

# Podpowiedzi: typowe, orientacyjne wartosci. Najdokladniej: etykieta energetyczna (kWh/100 cykli / 100)
# albo tabliczka znamionowa. Typ "use" = kWh na jedno uzycie, "const" = W przez ile godzin dziennie.
PRESETS = [
    {"name": "Pralka (pranie 40°C)", "type": "use", "kwh": 0.7, "minutes": 60,
     "note": "Typowo 0,5–1,0 kWh, 60°C ok. 1,0–1,3 kWh. Dokładnie: etykieta energetyczna — kWh/100 cykli ÷ 100."},
    {"name": "Zmywarka (program eco)", "type": "use", "kwh": 0.85, "minutes": 180,
     "note": "Typowo 0,7–1,0 kWh; programy intensywne ok. 1,3–1,6 kWh."},
    {"name": "Suszarka bębnowa", "type": "use", "kwh": 1.8, "minutes": 150,
     "note": "Z pompą ciepła ok. 1,2–2 kWh, kondensacyjna ok. 3–4,5 kWh na pełny wsad."},
    {"name": "Czajnik (1 litr)", "type": "use", "kwh": 0.11, "minutes": 3,
     "note": "Zagotowanie 1 l wody to ok. 0,1 kWh, niezależnie od mocy czajnika."},
    {"name": "Odkurzacz", "type": "use", "kwh": 0.3, "minutes": 20, "note": "Ok. 800–1500 W × czas sprzątania."},
    {"name": "Żelazko", "type": "use", "kwh": 0.5, "minutes": 30, "note": "Grzałka 2–2,4 kW włącza się i wyłącza — średnio ok. połowy mocy."},
    {"name": "Suszarka do włosów", "type": "use", "kwh": 0.3, "minutes": 10, "note": "Ok. 1,5–2 kW × czas suszenia."},
    {"name": "Router Wi-Fi", "type": "const", "w": 8, "hours": 24, "note": "Typowo 5–12 W, cały czas."},
    {"name": "Telewizor LED", "type": "const", "w": 80, "hours": 4,
     "note": "40–55\": ok. 50–110 W podczas oglądania; wpisz średnio ile godzin dziennie."},
    {"name": "Lodówka (bez gniazdka z pomiarem)", "type": "const", "w": 35, "hours": 24,
     "note": "Średnio ok. 0,6–1 kWh na dobę, czyli 25–40 W ciągle. Dokładnie: etykieta (kWh/rok ÷ 8760 × 1000)."},
    {"name": "Ładowarka laptopa", "type": "const", "w": 45, "hours": 4, "note": "Moc z zasilacza × ile godzin dziennie ładuje."},
]


def rated_from_text(*texts: str) -> float | None:
    """Moc z nazwy produktu, np. "A60 14W RGB+CW" -> 14."""
    for t in texts:
        for m in re.finditer(r"(\d{1,3}(?:[.,]\d)?)\s*W(?![a-z])", t or "", re.IGNORECASE):
            v = float(m.group(1).replace(",", "."))
            if 1 <= v <= 200:
                return v
    return None


def bulb_power(rated: float, ent: dict) -> float:
    """Szacowana moc zarowki teraz (W) z mocy znamionowej i stanu z panelu."""
    if not ent.get("online"):
        return 0.0                                   # wylacznik na scianie = brak pradu
    if not ent.get("on"):
        return STANDBY_W
    b = ent.get("brightness")
    b = 100 if b is None else max(1, min(100, int(b)))
    f = MIN_FRAC + (1 - MIN_FRAC) * b / 100
    if ent.get("mode") == "colour":
        f *= COLOUR_FACTOR
    return round(rated * f, 2)


def slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name.replace("ł", "l").replace("Ł", "L")).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s[:40] or "urzadzenie"


def _num(v, lo: float, hi: float, name: str) -> float:
    try:
        x = float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError(f"{name}: wpisz liczbę") from None
    if not lo <= x <= hi:
        raise ValueError(f"{name}: od {lo:g} do {hi:g}")
    return x


class Estimates:
    """Konfiguracja szacunkow + uruchomione "uzycia" (pralka wlaczona do ...)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.data = {"devices": {}, "manual": [], "runs": {}}
        self.load()

    def load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                self.data = {"devices": d.get("devices") or {}, "manual": d.get("manual") or [], "runs": d.get("runs") or {}}
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as exc:
            log.warning("Szacunki: nie moge wczytac %s: %s", self.path, exc)

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    # --- urzadzenia Tuya bez pomiaru ------------------------------------------------
    def device_cfg(self, ent: dict, product: str = "") -> dict:
        """-> {"on", "w", "hint", "custom"}; zarowki domyslnie szacowane, gniazdka bez licznika dopiero po wpisaniu mocy."""
        c = self.data["devices"].get(ent["id"]) or {}
        hint = rated_from_text(product, ent.get("name", ""))
        dflt_w = hint or (DEFAULT_BULB_W if ent.get("kind") == "bulb" else None)
        w = c.get("w") or dflt_w
        on = c.get("on", ent.get("kind") == "bulb") and bool(w)
        return {"on": bool(on), "w": w, "hint": hint, "custom": "w" in c}

    def set_device(self, ent_id: str, on: bool | None = None, w=None):
        with self.lock:
            c = dict(self.data["devices"].get(ent_id) or {})
            if on is not None:
                c["on"] = bool(on)
            if w is not None and w != "":
                c["w"] = _num(w, 0.1, MAX_W, "Moc")
            elif w == "":
                c.pop("w", None)
            c["changed"] = int(time.time())
            self.data["devices"][ent_id] = c
            self.save()

    # --- urzadzenia reczne -------------------------------------------------------------
    def manual(self) -> list[dict]:
        return [dict(m) for m in self.data["manual"]]

    def find(self, mid: str) -> dict | None:
        return next((m for m in self.data["manual"] if m.get("id") == mid), None)

    def upsert(self, body: dict) -> dict:
        name = str(body.get("name") or "").strip()[:40]
        if not name:
            raise ValueError("Wpisz nazwę urządzenia")
        typ = body.get("type")
        if typ not in ("use", "const"):
            raise ValueError("Wybierz rodzaj: na użycie albo stały pobór")
        m = {"name": name, "type": typ, "active": bool(body.get("active", True))}
        if typ == "use":
            m["kwh"] = _num(body.get("kwh"), 0.001, 50, "kWh na jedno użycie")
            m["minutes"] = _num(body.get("minutes"), 1, 24 * 60, "Czas trwania (min)")
        else:
            m["w"] = _num(body.get("w"), 0.1, MAX_W, "Moc (W)")
            m["hours"] = _num(body.get("hours", 24), 0.1, 24, "Godzin dziennie")
        with self.lock:
            old = self.find(str(body.get("id") or ""))
            if old:
                old.update(m)
                old["changed"] = int(time.time())
                out = dict(old)
            else:
                base, ids = slug(name), {x.get("id") for x in self.data["manual"]}
                mid, n = base, 2
                while mid in ids:
                    mid, n = f"{base}-{n}", n + 1
                m.update(id=mid, created=int(time.time()))
                self.data["manual"].append(m)
                out = dict(m)
            self.save()
        return out

    def delete(self, mid: str) -> bool:
        with self.lock:
            n = len(self.data["manual"])
            self.data["manual"] = [m for m in self.data["manual"] if m.get("id") != mid]
            self.data["runs"].pop(mid, None)
            self.save()
            return len(self.data["manual"]) != n

    def run(self, mid: str, start: bool, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        with self.lock:
            m = self.find(mid)
            if not m or m.get("type") != "use":
                raise ValueError("Nie ma takiego urządzenia na użycie")
            if start:
                self.data["runs"][mid] = int(now + float(m["minutes"]) * 60)
            else:
                self.data["runs"].pop(mid, None)
            self.save()
            return {"id": mid, "until": self.data["runs"].get(mid)}

    def running(self, mid: str, now: float) -> int | None:
        u = self.data["runs"].get(mid)
        return u if u and u > now else None

    @staticmethod
    def manual_power(m: dict, running_until: int | None) -> float:
        if m.get("type") == "const":
            return round(float(m["w"]) * float(m.get("hours", 24)) / 24, 3)
        return round(float(m["kwh"]) * 1000 * 60 / float(m["minutes"]), 2) if running_until else 0.0

    def brief(self, now: float | None = None) -> list[dict]:
        """Do stanu panelu: reczne urzadzenia (przyciski Start na telefonie i w module)."""
        now = time.time() if now is None else now
        out = []
        for m in self.data["manual"]:
            if not m.get("active", True):
                continue
            u = self.running(m["id"], now) if m.get("type") == "use" else None
            out.append({"id": m["id"], "name": m["name"], "type": m["type"], "until": u,
                        "power_w": self.manual_power(m, u)})
        return out


class EstimateSource:
    """Adapter kolektora: co odczyt zwraca szacowana moc urzadzen bez czujnika."""
    name = SOURCE

    def __init__(self, est: Estimates, get_entities, product_of, has_meter):
        self.est = est
        self.get_entities = get_entities      # () -> encje panelu (dict)
        self.product_of = product_of          # id urzadzenia -> nazwa produktu z devices.json
        self.has_meter = has_meter            # id urzadzenia -> czy ma wlasny pomiar mocy

    def device_rows(self) -> list[tuple[dict, dict]]:
        out = []
        for e in self.get_entities():
            if e.get("kind") not in ("bulb", "switch") or self.has_meter(e.get("device", e["id"])):
                continue
            out.append((e, self.est.device_cfg(e, self.product_of(e.get("device", e["id"])))))
        return out

    async def read(self, session=None) -> list[Reading]:
        now = time.time()
        out = []
        for e, c in self.device_rows():
            if not c["on"]:
                continue
            p = bulb_power(float(c["w"]), e) if e["kind"] == "bulb" else \
                (float(c["w"]) if e.get("online") and e.get("on") else 0.0)
            out.append(Reading(f"szac:{e['id']}", e["name"] + SUFFIX, SOURCE, ok=True, power_w=p,
                               on=bool(e.get("online") and e.get("on"))))
        for m in self.est.manual():
            if not m.get("active", True):
                continue
            u = self.est.running(m["id"], now) if m["type"] == "use" else None
            p = self.est.manual_power(m, u)
            out.append(Reading(f"reczne:{m['id']}", m["name"] + SUFFIX, SOURCE, ok=True, power_w=p,
                               on=p > 0))
        return out
