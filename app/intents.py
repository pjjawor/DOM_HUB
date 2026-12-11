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
    if rooms:
        return rooms
    if any(w.startswith(g) for w in words for g in GENERIC):
        return [e["id"] for e in entities if e["kind"] == "bulb"] or [e["id"] for e in entities]
    return []


def parse(text: str, entities: list[dict]) -> dict:
    n = norm(text)
    words = n.split()
    if not words:
        return {"kind": "silent"}
    has = lambda group: any(w.startswith(g) for w in words for g in group)  # noqa: E731

    if len(words) <= 2 and (has(SILENT) or words[0] == "stop"):
        return {"kind": "silent"}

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
