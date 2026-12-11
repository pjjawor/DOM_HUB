"""Lokalne rozpoznawanie polecen po polsku - bez internetu.

parse(tekst, encje) -> {"kind": "lights"|"time"|"weather"|"silent"|"unknown", ...}
"""
from __future__ import annotations

import json
import re
import unicodedata

ON_WORDS = ("zapal", "wlacz", "zaswiec", "odpal", "zalacz")
OFF_WORDS = ("zgas", "wylacz", "zgas", "gasimy")
BRIGHT_WORDS = ("jasnosc", "procent", "rozjasnij", "przyciemnij", "jasniej", "ciemniej",
                "sciemnij", "przygas")
UP_WORDS = ("rozjasnij", "jasniej")
DOWN_WORDS = ("przyciemnij", "ciemniej", "sciemnij", "przygas")
ALL_WORDS = ("wszystk", "caly", "cale", "calym", "wszedzie")
GENERIC = ("swiatl", "lamp", "oswietleni")
SILENT = ("dziekuje", "dzieki", "anuluj", "niewazne", "nic")

UNITS = {"zero": 0, "jeden": 1, "dwa": 2, "trzy": 3, "cztery": 4, "piec": 5, "szesc": 6,
         "siedem": 7, "osiem": 8, "dziewiec": 9, "dziesiec": 10, "jedenascie": 11,
         "dwanascie": 12, "trzynascie": 13, "czternascie": 14, "pietnascie": 15,
         "szesnascie": 16, "siedemnascie": 17, "osiemnascie": 18, "dziewietnascie": 19}
TENS = {"dwadziescia": 20, "trzydziesci": 30, "czterdziesci": 40, "piecdziesiat": 50,
        "szescdziesiat": 60, "siedemdziesiat": 70, "osiemdziesiat": 80,
        "dziewiecdziesiat": 90, "sto": 100}
SPECIAL = {"polowe": 50, "polowa": 50, "pol": 50, "maksimum": 100, "maksymalnie": 100,
           "maksymalna": 100, "pelna": 100, "pelnej": 100, "minimum": 5, "minimalna": 5}


def norm(text: str) -> str:
    text = text.lower().replace("ł", "l")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]+", " ", text).strip()


def stem(word: str) -> str:
    return word[:4] if len(word) > 4 else word


def parse_number(words: list[str]) -> int | None:
    for w in words:
        if w.isdigit():
            return int(w)
    total, found = 0, False
    for w in words:
        if w in TENS:
            total += TENS[w]
            found = True
        elif w in UNITS and (found or True):
            total += UNITS[w]
            found = True
        elif w in SPECIAL and not found:
            return SPECIAL[w]
        elif found:
            break
    return total if found else None


def match_targets(words: list[str], entities: list[dict]) -> list[str]:
    stems = {stem(w) for w in words}
    if any(w.startswith(a) for w in words for a in ALL_WORDS):
        # "wszystko" = wszystkie swiatla; gniazdka (lodowka, komputer) tylko wymienione z nazwy
        return [e["id"] for e in entities if e["kind"] == "bulb"]
    scored = []
    for e in entities:
        name_stems = [stem(w) for w in norm(e["name"]).split() if len(w) > 1]
        room_stems = [stem(w) for w in norm(e.get("room", "")).split() if len(w) > 1]
        hit = sum(1 for s in name_stems if s in stems)
        name_score = hit / len(name_stems) if name_stems else 0
        room_hit = bool(room_stems) and all(s in stems for s in room_stems)
        scored.append((e["id"], name_score, room_hit))
    best = max((s[1] for s in scored), default=0)
    if best >= 0.5:
        picked = [s for s in scored if s[1] == best]
        # ta sama nazwa w kilku pokojach -> zawez do wymienionego pokoju
        if len(picked) > 1 and any(s[2] for s in picked):
            picked = [s for s in picked if s[2]]
        return [s[0] for s in picked]
    rooms = [s[0] for s in scored if s[2]]
    if rooms and any(w.startswith(g) for w in words for g in GENERIC):
        # "zgas swiatlo w pokoju" = tylko lampy w pokoju, nie komputer stojacy w tym samym pokoju
        kinds = {e["id"]: e["kind"] for e in entities}
        rooms = [r for r in rooms if kinds.get(r) == "bulb"]
    if rooms:
        return rooms
    if any(w.startswith(g) for w in words for g in GENERIC):
        return [e["id"] for e in entities if e["kind"] == "bulb"] or [e["id"] for e in entities]
    return []


# --- pytania o prad, minutniki, kolory -----------------------------------------
ENERGY_WORDS = ("prad", "energi", "kwh", "kilowat", "zuzy", "zuzu", "pobier", "moc", "watow")
COST_WORDS = ("koszt", "pieniad", "pieniedz", "zaplac", "zlot", "drogo", "wydal", "zabral", "placi")
ASK_WORDS = ("ile", "jaki", "jaka", "jakie", "podaj", "powiedz", "sprawdz", "policz", "duzo")
TIMER_WORDS = ("minutnik", "timer", "odlicz", "stoper")
COLORS = {"czerwon": "#ff2d2d", "zielon": "#2fd16b", "niebiesk": "#3a4dff", "fiolet": "#b14dff",
          "rozow": "#ff2d92", "pomarancz": "#ff8a00", "zolt": "#ffcc00", "turkus": "#00c7be"}
TEMPS = {"ciepl": 0, "neutraln": 50, "zimn": 100, "dzienn": 100}
PRESET_WORDS = {"film": "film", "kino": "film", "nocn": "noc", "relaks": "relaks", "czytan": "czytanie",
                "jasn": "jasno"}
PRESETS = {"film": {"brightness": 12, "color": "#3a4dff"}, "noc": {"brightness": 3, "color": "#ff5a00"},
           "relaks": {"brightness": 35, "temp": 10}, "czytanie": {"brightness": 100, "temp": 45},
           "jasno": {"brightness": 100, "temp": 60}}


def parse_period(words: list[str], default: str) -> str:
    j = " ".join(words)
    last = any(w.startswith(("zeszl", "poprzedn", "ostatni", "uplyn")) for w in words)
    if "wczoraj" in j:
        return "yesterday"
    if "dzis" in j or "dzisiaj" in j:
        return "today"
    if any(w.startswith("tydz") or w.startswith("tygod") for w in words):
        return "last_week" if last else "week"
    if any(w.startswith("miesi") for w in words):
        return "last_month" if last else "month"
    if any(w in ("rok", "roku", "rocznie") for w in words):
        return "year"
    if any(w in ("teraz", "aktualnie", "obecnie") for w in words) or "w tej chwili" in j:
        return "now"
    return default


def parse_duration(words: list[str]) -> int | None:
    """'10 minut', 'pol godziny', 'dwie minuty', '90 sekund' -> sekundy."""
    j = " ".join(words)
    if "pol godziny" in j:
        return 1800
    nums = [w for w in words if w not in ("pol",)]
    n = parse_number([{"dwie": "dwa"}.get(w, w) for w in nums])
    if any(w.startswith("godzin") for w in words):
        return (n or 1) * 3600
    if any(w.startswith("sekund") for w in words):
        return n or 30
    if any(w.startswith("minut") for w in words) or n:
        return (n or 1) * 60
    return None


def match_named(words: list[str], entities: list[dict]) -> list[str]:
    """Tylko urzadzenia wymienione z nazwy (bez 'wszystko' i ogolnego 'swiatlo')."""
    stems = {stem(w) for w in words}
    out = []
    for e in entities:
        name_stems = [stem(w) for w in norm(e["name"]).split() if len(w) > 1]
        if name_stems and sum(1 for s in name_stems if s in stems) / len(name_stems) >= 0.5:
            out.append(e["id"])
    return out


def parse(text: str, entities: list[dict]) -> dict:
    n = norm(text)
    words = n.split()
    if not words:
        return {"kind": "silent"}
    has = lambda group: any(w.startswith(g) for w in words for g in group)  # noqa: E731

    if len(words) <= 2 and (has(SILENT) or words[0] == "stop"):
        return {"kind": "silent"}

    # pytania o zuzycie i koszty: "ile pradu zuzyla lodowka w tym miesiacu", "ile kosztowal piekarnik"
    cost = has(COST_WORDS)
    if (has(ENERGY_WORDS) or cost) and (has(ASK_WORDS) or cost) and not has(OFF_WORDS + ON_WORDS):
        if cost:
            metric, default = "cost", "month"
        elif (has(("pobier", "moc")) or "teraz" in words) and not any(
                w.startswith(("zuzy", "zuzu")) for w in words):
            metric, default = "power", "now"
        else:
            metric, default = "kwh", "today"
        period = parse_period(words, default)
        if period == "now" and metric == "kwh":
            metric = "power"
        return {"kind": "energy", "metric": metric, "period": period, "targets": match_named(words, entities)}

    if has(TIMER_WORDS):
        secs = parse_duration(words)
        return {"kind": "timer", "seconds": secs} if secs else {"kind": "unknown"}

    if ("co" in words or "ktore" in words) and any(w.startswith(("wlaczon", "zapalon", "dziala")) for w in words):
        return {"kind": "status"}

    color = next((c for k, c in COLORS.items() if has((k,))), None)
    temp = next((t for k, t in TEMPS.items() if has((k,))), None)
    preset = next((p for k, p in PRESET_WORDS.items() if has((k,))), None) if has(("tryb", "swiatl", "ustaw")) else None
    if (color or temp is not None or preset) and has(("ustaw", "zmien", "zrob", "daj", "kolor", "barw", "tryb",
                                                      "swiatl", "lamp", "wlacz", "zapal")):
        targets = match_targets(words, entities)
        bulbs = {e["id"] for e in entities if e["kind"] == "bulb"}
        targets = [t for t in targets if t in bulbs] or [e["id"] for e in entities if e["kind"] == "bulb"]
        intent = {"kind": "lights", "targets": targets, "on": True}
        if preset:
            intent.update(PRESETS[preset])
        elif color:
            intent["color"] = color
        else:
            intent["temp"] = temp
        number = parse_number(words)
        if number is not None and has(("procent",)):
            intent["brightness"] = max(1, min(100, number))
        return intent

    off, on, bright = has(OFF_WORDS), has(ON_WORDS), has(BRIGHT_WORDS)
    if off or on or bright:
        targets = match_targets(words, entities)
        intent = {"kind": "lights", "targets": targets}
        if bright:
            number = parse_number(words)
            if number is not None:
                intent["brightness"] = max(1, min(100, number))
            elif has(UP_WORDS):
                intent["delta"] = 25
            elif has(DOWN_WORDS):
                intent["delta"] = -25
            else:
                intent["on"] = True
            if targets:
                bulbs = {e["id"] for e in entities if e["kind"] == "bulb"}
                intent["targets"] = [t for t in targets if t in bulbs] or targets
        elif off:
            intent["on"] = False
        else:
            intent["on"] = True
        return intent

    if "godzin" in n and ("ktora" in n or "jaka" in n) or n in ("ktora godzina", "czas"):
        return {"kind": "time"}
    if any(k in n for k in ("pogod", "temperatur", "ile stopni", "ile jest stopni")):
        return {"kind": "weather"}
    return {"kind": "unknown"}


def parse_model_json(raw: str) -> tuple[str, list[dict]]:
    """Wyciaga {"say", "actions"} z odpowiedzi modelu; toleruje ozdobniki."""
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", text).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        try:
            data = json.loads(m.group(0)) if m else None
        except json.JSONDecodeError:
            data = None
    if isinstance(data, list) and data and isinstance(data[0], dict):
        data = data[0]
    if not isinstance(data, dict):
        return raw.strip(), []
    actions = [a for a in (data.get("actions") or []) if isinstance(a, dict)]
    clean = []
    for a in actions:
        item = {"id": a.get("id")}
        if isinstance(a.get("on"), bool):
            item["on"] = a["on"]
        if isinstance(a.get("brightness"), (int, float)):
            item["brightness"] = int(a["brightness"])
        clean.append(item)
    return str(data.get("say") or "").strip(), clean
