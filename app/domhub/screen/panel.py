"""Uklad panelu (strony, moduly, motyw, wlasne tryby swiatla): sprawdzenie i zapis."""
from __future__ import annotations

import json
import re
from pathlib import Path

from domhub.devices.light import clean_light

WEB_DIR = Path(__file__).resolve().parents[2] / "web"
PANEL_LIMITS = {"cols": 12, "rows": 8, "pages": 16, "modules": 160}


def clean_presets(raw) -> list[dict]:
    """Wlasne tryby swiatla z panelu: [{id 'u_...', n, e, c, v: {on, brightness, temp|color}, dev?}], najwyzej 32.
    dev = id zarowki, gdy tryb jest tylko dla niej (profil urzadzenia)."""
    out = []
    for p in raw if isinstance(raw, list) else []:
        if not isinstance(p, dict) or not str(p.get("id", "")).startswith("u_"):
            continue
        v = clean_light(p.get("v"))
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


class PanelStore:
    def __init__(self, hub):
        self.hub = hub
        self.path = Path(hub.cfg["general"].get("panel_file") or "/var/lib/domhub/panel.json")
        self.mascot_dir = Path(hub.cfg["general"].get("mascot_dir") or "/var/lib/domhub/mascot")

    def load(self) -> dict:
        for path in (self.path, WEB_DIR / "default_panel.json"):
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
        return {"version": 1, "pages": [{"id": "dom", "title": "Dom", "modules": []}]}

    def save(self, data) -> dict:
        panel = validate_panel(data)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(panel, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)
        return panel
