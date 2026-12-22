""""Na teraz": jedna lista rzeczy, ktore wymagaja uwagi (state.now) - dom mowi, co wazne, zamiast kazac szukac.

Pozycja: {"id", "level": bad|warn|info, "icon", "title", "text", "go", "tell"}
- id jest stale, dopoki trwa ta sama sprawa (np. "long:tuya:x"): "Wiem" (dismiss) chowa ja, az zniknie i pojawi sie od nowa;
- tell: przy pierwszym pojawieniu sie takze powiadomienie na ekranie (raz, pamietane w attention.json, wiec nie po restarcie);
- go: ktore okno otworzyc (NOW_GO w panel4.js).
Zrodla danych daje Hub przez CareMixin.now_sources() - ten modul nie zna Hub. Test: tests/test_care.py.
"""
from __future__ import annotations

import json
import logging
import statistics
import time
from pathlib import Path

from battery import minutes as mins
from report import pl

log = logging.getLogger("domhub.attention")

ORDER = {"bad": 0, "warn": 1, "info": 2}
OFFLINE_AFTER = 300          # s: krotsze zniknięcie urzadzenia to jeszcze nie sprawa
LONG_HOLD = 600              # piekarnik grzeje z przerwami (termostat) - przerwa do 10 min to dalej jedna praca
GONE_AFTER = 180             # sprawa musi zniknac na tyle, zeby "Wiem" przestalo ja chowac


def item(id_, level, icon, title, text="", go="", tell=False) -> dict:
    return {"id": id_, "level": level, "icon": icon, "title": title, "text": text, "go": go, "tell": tell}


def usage(rows, names: dict, now: float) -> list[dict]:
    """Urzadzenia pracujace codziennie podobnie (lodowka): ile w ostatniej dobie wobec zwyklej doby, i czy w ogole pracuja.
    rows: (uid, start, wh, cover_s) z przedzialow godzinowych. Porownanie dopiero po 4 pelnych dobach."""
    end = int(now) // 3600 * 3600
    dev: dict[str, dict[int, tuple]] = {}
    for uid, start, wh, cover in rows:
        if not uid.startswith(("szac:", "reczne:")) and end - 8 * 86400 <= start < end:
            dev.setdefault(uid, {})[(end - 3600 - start) // 3600] = (wh or 0, cover or 0)      # 0 = ostatnia pelna godzina
    out = []
    for uid, h in dev.items():
        days = []
        for d in range(8):
            part = [h.get(i, (0, 0)) for i in range(d * 24, d * 24 + 24)]
            cover = sum(c for _w, c in part) / 86400
            days.append(sum(w for w, _c in part) / 1000 / cover if cover >= 0.8 else None)
        base = [x for x in days[1:] if x is not None]
        if len(base) < 4:
            continue
        med = statistics.median(base)
        if med < 0.3 or max(base) > 1.6 * max(min(base), 0.01):      # komputer, mikrofala: co dzien inaczej, nie ma "zwykle"
            continue
        last3 = [h.get(i, (0, 0)) for i in range(3)]
        name = names.get(uid, uid)
        if all(c >= 3000 for _w, c in last3) and sum(w for w, _c in last3) < 0.1 * med * 1000 / 8:
            out.append(item(f"silent:{uid}", "bad", "🧊", f"{name} prawie nie bierze prądu", "Od 3 godzin pobiera dużo mniej niż zwykle. Sprawdź, czy działa.", "energy", True))
        elif days[0] is not None and days[0] > 1.3 * med and days[0] - med > 0.3:
            out.append(item(f"usage:{uid}", "warn", "📈", f"{name} bierze więcej niż zwykle",
                            f"Ostatnia doba: {pl(days[0])} kWh, zwykle {pl(med)}. Sprawdź drzwi, uszczelkę i ustawienia.", "energy", True))
    return out


class Attention:
    def __init__(self, path: Path, cfg: dict, clock=time.time):
        self.path, self.cfg, self.clock = Path(path), cfg, clock
        self.items: list[dict] = []
        self.usage_items: list[dict] = []
        self.hidden: dict[str, float] = {}         # id -> kiedy ostatnio sprawa jeszcze trwala
        self.told: dict[str, float] = {}
        self.off: dict[str, float] = {}
        self.runs: dict[str, dict] = {}
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            self.hidden = {str(k): float(v) for k, v in (d.get("hidden") or {}).items()}
            self.told = {str(k): float(v) for k, v in (d.get("told") or {}).items()}
        except (OSError, ValueError, AttributeError, TypeError):
            pass

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"hidden": self.hidden, "told": self.told}), encoding="utf-8")
            tmp.replace(self.path)
        except OSError as exc:
            log.warning("Na teraz: nie zapisano: %s", exc)

    # --- obserwacja w czasie -------------------------------------------------------------------
    def offline(self, devices: list[dict], outage: bool) -> list[dict]:
        now, out = self.clock(), []
        gone = {e["device"] if e.get("device") else e["id"]: e for e in devices if not e.get("online")}
        for k in list(self.off):
            if k not in gone:
                del self.off[k]
        for k, e in gone.items():
            since = self.off.setdefault(k, now)
            if e.get("key_error"):
                out.append(item(f"key:{k}", "bad", "🔑", f"{e['name']}: zły klucz", "Napraw w ⚙ → Dodaj urządzenia.", "tuya"))
            elif not outage and now - since >= OFFLINE_AFTER:
                bulb = e.get("kind") == "bulb"             # zarowka zgaszona wlacznikiem na scianie to codziennosc
                out.append(item(f"off:{k}", "info" if bulb else "warn", "🔌", f"{e['name']} nie odpowiada",
                                "Pewnie wyłączona włącznikiem na ścianie." if bulb else f"Od {mins(now - since)}. Sprawdź prąd i wtyczkę.", "devices"))
        return out

    def long_runs(self, live: dict) -> list[dict]:
        """Mocne urzadzenie (piekarnik, grzejnik, zelazko) pracuje dluzej niz long_minutes."""
        now, out = self.clock(), []
        limit_w, limit_s = float(self.cfg.get("long_watts") or 0), float(self.cfg.get("long_minutes") or 0) * 60
        if limit_w <= 0 or limit_s <= 0:
            self.runs.clear()
            return out
        for uid, lv in live.items():
            if uid.startswith(("szac:", "reczne:")):
                continue
            r, w = self.runs.get(uid), (lv.get("power_w") if lv.get("ok") else None)
            if w is not None and w >= limit_w:
                if r is None:
                    r = self.runs[uid] = {"from": now, "last": now, "w": w}
                r.update(last=now, w=w)
            elif r and now - r["last"] > LONG_HOLD:
                del self.runs[uid]
                r = None
            if r and r["last"] - r["from"] >= limit_s:
                out.append(item(f"long:{uid}", "warn", "🔥", f"{lv.get('name') or uid} działa od {mins(now - r['from'])}",
                                f"Pobiera ok. {round(r['w'])} W. Na pewno ma być włączone?", "energy", True))
        return out

    # --- lista ---------------------------------------------------------------------------------
    def update(self, items: list[dict]) -> list[dict]:
        """Nowa lista; zwraca pozycje, o ktorych trzeba teraz powiedziec."""
        now, dirty = self.clock(), False
        ids = {i["id"] for i in items}
        for k, ts in list(self.hidden.items()):
            if k in ids:
                self.hidden[k] = now
            elif now - ts > GONE_AFTER:
                del self.hidden[k]
                dirty = True
        for k, ts in list(self.told.items()):
            if k in ids:
                self.told[k] = now
            elif now - ts > 86400:                       # wrocilo po dobie = nowa sprawa
                del self.told[k]
                dirty = True
        tell = [i for i in items if i["tell"] and i["id"] not in self.told]
        for i in tell:
            self.told[i["id"]] = now
        self.items = sorted(items, key=lambda i: ORDER.get(i["level"], 3))
        if dirty or tell:
            self.save()
        return [i for i in tell if i["id"] not in self.hidden]

    def visible(self) -> list[dict]:
        return [{k: v for k, v in i.items() if k != "tell"} for i in self.items if i["id"] not in self.hidden]

    def dismiss(self, id_: str) -> bool:
        if not any(i["id"] == id_ for i in self.items):
            return False
        self.hidden[id_] = self.clock()
        self.save()
        return True

    def restore(self):
        self.hidden.clear()
        self.save()

    def brief(self) -> dict:
        v = self.visible()
        return {"items": v, "hidden": len(self.items) - len(v), "level": v[0]["level"] if v else "ok"}

    def spoken(self) -> str:
        v = [i for i in self.visible() if i["level"] != "info"]
        return " ".join(f"{i['title']}. {i['text']}".strip() for i in v[:4]) if v else "Nic nie wymaga teraz uwagi."
