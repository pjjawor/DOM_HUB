"""Ostrzezenia pogodowe IMGW-PIB dla wybranego powiatu (danepubliczne.imgw.pl, bez klucza).

Odpowiedz to lista {id, nazwa_zdarzenia, stopien 1-3, prawdopodobienstwo, obowiazuje_od, obowiazuje_do, tresc,
teryt: [kody powiatow]}; czasy sa polskie, bez strefy. Kod powiatu: [alerts] teryt (3064 = miasto Poznan).
Zrodlo danych podajemy w panelu (wymog IMGW). Test: tests/test_care.py.
"""
from __future__ import annotations

import logging
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

log = logging.getLogger("domhub.imgw")

URL = "https://danepubliczne.imgw.pl/api/data/warningsmeteo"
ICONS = (("burz", "⛈️"), ("mgl", "🌫️"), ("wiatr", "💨"), ("snie", "🌨️"), ("zamiec", "🌨️"), ("zawiej", "🌨️"), ("oblodz", "🧊"), ("gololed", "🧊"),
         ("mroz", "🥶"), ("przymroz", "🥶"), ("upal", "🥵"), ("deszcz", "🌧️"), ("opad", "🌧️"), ("roztop", "💧"))
# "auto" w config.toml = powiat miasta z [general]
CITY_TERYT = {"Poznań": "3064", "Warszawa": "1465", "Kraków": "1261", "Łódź": "1061", "Wrocław": "0264", "Gdańsk": "2261", "Szczecin": "3262",
              "Bydgoszcz": "0461", "Lublin": "0663", "Katowice": "2469", "Białystok": "2061", "Gdynia": "2262"}
DAYS = ("pon.", "wt.", "śr.", "czw.", "pt.", "sob.", "niedz.")


def codes(value) -> list[str]:
    """"3064, 3021" -> ["3064", "3021"] (cztery cyfry: wojewodztwo i powiat)."""
    items = value if isinstance(value, (list, tuple)) else re.split(r"[\s,;]+", str(value or ""))
    return [c for c in (str(x).strip() for x in items) if re.fullmatch(r"\d{4}", c)][:6]


def _norm(text: str) -> str:
    return str(text).lower().translate(str.maketrans("ąćęłńóśźż", "acelnoszz"))


def _ts(text, tz) -> float | None:
    try:
        return datetime.strptime(str(text)[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=tz).timestamp()
    except ValueError:
        return None


def when(ts: float, now: float, tz) -> str:
    d, n = datetime.fromtimestamp(ts, tz), datetime.fromtimestamp(now, tz)
    gap = (d.date() - n.date()).days
    return ("" if gap == 0 else "jutro " if gap == 1 else DAYS[d.weekday()] + " ") + f"{d.hour}:{d.minute:02d}"


def parse(raw, wanted: list[str], now: float, tz) -> list[dict]:
    """Ostrzezenia dla naszych powiatow, ktore jeszcze trwaja albo dopiero beda; najgrozniejsze pierwsze."""
    out: dict[tuple, dict] = {}
    for w in raw if isinstance(raw, list) else []:
        if not isinstance(w, dict) or not set(wanted) & {str(c) for c in w.get("teryt") or []}:
            continue
        frm, to = _ts(w.get("obowiazuje_od"), tz), _ts(w.get("obowiazuje_do"), tz)
        if to is None or to <= now:
            continue
        try:
            level = max(1, min(3, int(w.get("stopien") or 1)))
        except (TypeError, ValueError):
            level = 1
        name = str(w.get("nazwa_zdarzenia") or "Ostrzeżenie").strip()[:60]
        item = {"id": str(w.get("id") or f"{name}{frm}")[:60], "name": name, "level": level, "from": frm or now, "to": to, "text": " ".join(str(w.get("tresc") or "").split())[:600],
                "prob": str(w.get("prawdopodobienstwo") or "")[:3], "icon": next((e for k, e in ICONS if k in _norm(name)), "⚠️")}
        out[(name, frm, to)] = item                     # to samo dla dwoch powiatow (miasto i okolice) tylko raz
    return sorted(out.values(), key=lambda x: (-x["level"], x["from"]))


class Imgw:
    EVERY = 1800
    RETRY = 300

    def __init__(self, cfg: dict, tz: str = "Europe/Warsaw", clock=time.time):
        self.cfg, self.clock, self.tz = cfg, clock, ZoneInfo(tz)
        self.items: list[dict] = []
        self.checked, self.error = 0.0, ""

    def enabled(self) -> bool:
        return bool(self.cfg.get("imgw", True)) and bool(codes(self.cfg.get("teryt")))

    async def fetch(self, session):
        async with session.get(URL, headers={"Accept": "application/json", "User-Agent": "DomHub"}) as resp:
            if resp.status == 404:                      # tak API odpowiada, gdy nie ma zadnych ostrzezen
                return []
            resp.raise_for_status()
            return await resp.json(content_type=None)

    async def refresh(self, session) -> bool:
        if not self.enabled():
            self.items, self.error = [], ""
            return True
        try:
            raw = await self.fetch(session)
        except Exception as exc:  # noqa: BLE001
            self.error = str(exc)[:120] or type(exc).__name__
            log.warning("Ostrzezenia IMGW: %s", self.error)
            return False
        self.items = parse(raw, codes(self.cfg.get("teryt")), self.clock(), self.tz)
        self.checked, self.error = self.clock(), ""
        return True

    def current(self) -> list[dict]:
        now = self.clock()
        return [dict(x, active=x["from"] <= now, when=self.span(x)) for x in self.items if x["to"] > now]

    def span(self, x: dict) -> str:
        now = self.clock()
        return (f"do {when(x['to'], now, self.tz)}" if x["from"] <= now else f"od {when(x['from'], now, self.tz)} do {when(x['to'], now, self.tz)}")

    def spoken(self) -> str:
        c = self.current()
        return " ".join(f"Ostrzeżenie IMGW: {x['name'].lower()}, stopień {x['level']}, {x['when']}." for x in c[:3])

    def brief(self) -> dict:
        return {"enabled": self.enabled(), "items": self.current(), "checked": round(self.checked), "error": self.error,
                "teryt": ", ".join(codes(self.cfg.get("teryt")))}
