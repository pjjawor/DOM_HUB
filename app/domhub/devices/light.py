"""Kolor i ustawienia swiatla: zapis Tuya (HSV), #rrggbb i sprawdzenie wartosci z panelu."""
from __future__ import annotations

import colorsys
import re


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
    c = color.lstrip("#")
    r, g, b = (int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    return round(h * 360), round(s * 1000), round(v * 1000)


def hsv_to_hex(h: int, s: int) -> str:
    r, g, b = colorsys.hsv_to_rgb((h % 360) / 360, max(0, min(1000, s)) / 1000, 1.0)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def clean_light(v) -> dict | None:
    """{brightness 1-100, temp 0 (cieple)-100 albo color #rrggbb, name} -> poprawione albo None."""
    if not isinstance(v, dict):
        return None
    out = {}
    try:
        if v.get("brightness") not in (None, ""):
            out["brightness"] = max(1, min(100, int(float(v["brightness"]))))
        if v.get("color") and re.fullmatch(r"#[0-9a-fA-F]{6}", str(v["color"])):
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
