"""Okno "Obecnosc w domu": wartosci z formularza -> [presence] w config.toml (ValueError = powod do pokazania)."""
from __future__ import annotations

import re

from domhub.home.presence import norm_mac, parse_devices, parse_gaps, parse_phones, parse_schedule, schedule_text

PEOPLE = {"phones": "Zły adres MAC telefonu (6 par znaków, np. a4:5e:60:12:34:56).",
          "bt_phones": "Zły adres Bluetooth telefonu (6 par znaków, np. A4:5E:60:12:34:56).",
          "bt_watches": "Zły adres Bluetooth zegarka (6 par znaków, np. A4:5E:60:12:34:56)."}
NUMBERS = {"watch_hours": (1, 48), "away_minutes": (3, 240), "touch_minutes": (1, 240)}


def _plain(text, limit: int) -> str:
    """Nazwa bez znakow, ktore rozdzielaja pola w config.toml."""
    return re.sub(r"[|\"\n]", " ", str(text)).strip()[:limit]


def _people(rows, wrong: str) -> list[str]:
    lines = []
    for p in rows or []:
        mac = norm_mac(p.get("mac", "")) if isinstance(p, dict) else ""
        if not mac:
            raise ValueError(wrong)
        lines.append(f"{_plain(p.get('name') or 'Telefon', 30) or 'Telefon'}|{mac}")
    return [f"{p['name']}|{p['mac']}" for p in parse_phones(lines)]


def _schedule(rows) -> list[str]:
    out = []
    for r in rows or []:
        days = sorted({int(x) for x in (r.get("days") or []) if str(x).isdigit() and 1 <= int(x) <= 7})
        name = _plain(r.get("name") or "", 24)
        parsed = parse_schedule([",".join(str(x) for x in days) + f" {r.get('start', '')}-{r.get('end', '')}" + (f"|{name}" if name else "")])
        if not parsed:
            raise ValueError("Harmonogram: wybierz dni i dwie różne godziny (GG:MM).")
        out.append(schedule_text(parsed[0]))
    return out


def _gaps(body: dict, new: dict, cfg: dict) -> list[str]:
    """Przerwy w powitaniach: zmienione z formularza, tylko dla telefonow i zegarkow, ktore zostaja."""
    gaps = parse_gaps(cfg.get("greet_gap"))
    for p in [p for k in PEOPLE for p in body.get(k) or [] if isinstance(p, dict) and p.get("gap") is not None]:
        gaps.update(parse_gaps([f"{p.get('mac', '')}|{p['gap']}"]))
    kept = {p["mac"] for k in PEOPLE for p in parse_phones(new.get(k, cfg.get(k)))}
    return [f"{m}|{v}" for m, v in gaps.items() if m in kept]


def check(body: dict, cfg: dict) -> dict:
    new: dict = {k: bool(body[k]) for k in ("enabled", "lights", "motion") if k in body}
    new.update({k: max(lo, min(hi, int(float(body[k])))) for k, (lo, hi) in NUMBERS.items() if k in body})
    new.update({k: _people(body[k], wrong) for k, wrong in PEOPLE.items() if k in body})
    if "devices" in body:
        new["devices"] = [f"{d['id']}|{d['watts']:g}" for d in parse_devices(
            [f"{d.get('id')}|{d.get('watts', 20)}" for d in body["devices"] or [] if isinstance(d, dict)])]
    if "schedule" in body:
        new["schedule"] = _schedule(body["schedule"])
    gaps = _gaps(body, new, cfg)
    if gaps != list(cfg.get("greet_gap") or []):
        new["greet_gap"] = gaps
    return new
