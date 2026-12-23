"""Automatyzacje "gdy ... jesli ... to ..." i sceny (zestawy akcji na jeden przycisk albo haslo glosowe).

Automatyzacja: {"id", "name", "icon", "enabled", "when": [wyzwalacze], "match": "all"|"any", "if": [warunki],
                "do": [akcje], "cooldown": min}
Scena:         {"id", "name", "icon", "color", "phrase", "do": [akcje]}

Zasady (sprawdzone wzorce, m.in. Home Assistant):
- wyzwalacz to CHWILA, w ktorej cos sie zmienia (wybila godzina, ktos wrocil, moc spadla na 3 min); warunek to pytanie
  "czy teraz tak jest". Po starcie uslugi stan zastany niczego nie wyzwala.
- jedna reguła naraz: gdy jej akcje jeszcze trwaja (np. "odczekaj"), ponowny wyzwalacz jest pomijany.
- zapetlenie (regula A wlacza, B wylacza...): ponad LOOP_RUNS uruchomien w minute wylacza regule i mowi o tym.
- urzadzenia zablokowane w panelu nie przelaczaja sie nigdy; "Pytaj" - tak, bo regule ustawil sam uzytkownik.
- dziennik: kiedy reguła ruszyla, a kiedy nie i DLACZEGO (ktory warunek nie byl spelniony).
Zapis: /var/lib/domhub/automations.json. Edytor: panel3.js. Test: tests/test_automations.py.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path

import sensors as sensors_mod

log = logging.getLogger("domhub.auto")

LOOP_RUNS = 12
WELCOME_ID = "a_powitanie"
BANNER_MINUTES = 5          # napis "Witaj w domu" znika po dotknieciu albo po tylu minutach (0 = tylko po dotknieciu)
MAX_RULES, MAX_SCENES, MAX_ITEMS, MAX_ACTIONS = 60, 40, 8, 20
HM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
DAYS = ["pn", "wt", "śr", "cz", "pt", "sb", "nd"]
WEATHER_KEYS = {"temp": ("temperatura", "°C"), "rain": ("szansa opadów", "%"), "wind": ("wiatr", "km/h"), "aqi": ("zanieczyszczenie (AQI)", "")}
SCREEN_OPS = ("wake", "saver", "off")
OFF_VERBS = {"on": "włącz", "off": "wyłącz", "toggle": "przełącz"}


# --- sprawdzanie i poprawianie danych z edytora -----------------------------------------------------
def _int(v, lo, hi, dflt=None):
    try:
        return max(lo, min(hi, int(float(v))))
    except (TypeError, ValueError):
        if dflt is None:
            raise ValueError("Wpisz liczbę.") from None
        return dflt


def _num(v, lo, hi):
    try:
        x = float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError("Wpisz liczbę.") from None
    return max(lo, min(hi, x))


def _days(v) -> list[int]:
    d = sorted({int(x) for x in (v or []) if str(x).isdigit() and 1 <= int(x) <= 7}) if isinstance(v, list) else []
    return d or [1, 2, 3, 4, 5, 6, 7]


def _hm(v, what="godzinę") -> str:
    if not HM.match(str(v or "")):
        raise ValueError(f"Podaj {what} w formacie GG:MM.")
    return str(v)


def _id(v, what="urządzenie") -> str:
    s = str(v or "").strip()
    if not s or len(s) > 120:
        raise ValueError(f"Wybierz {what}.")
    return s


def _choice(v, allowed, dflt):
    return v if v in allowed else dflt


def _sensor_cmp(t: dict) -> dict:
    m = str(t.get("measure") or "")
    if m not in sensors_mod.MEASURES:
        raise ValueError("Wybierz, co mierzy czujnik.")
    if t.get("op") == "is" or isinstance(t.get("value"), bool):
        v = t.get("value")
        return {"measure": m, "op": "is", "value": v if isinstance(v, bool) else str(v)[:20]}
    return {"measure": m, "op": _choice(t.get("op"), ("above", "below"), "above"), "value": _num(t.get("value"), -1000, 100000)}


def clean_trigger(t: dict) -> dict:
    typ = t.get("type")
    f = lambda: {"for": _int(t.get("for") or 0, 0, 1440)}  # noqa: E731
    if typ == "time":
        return {"type": typ, "at": _hm(t.get("at")), "days": _days(t.get("days"))}
    if typ == "sun":
        return {"type": typ, "event": _choice(t.get("event"), ("sunrise", "sunset"), "sunset"), "offset": _int(t.get("offset") or 0, -240, 240),
                "days": _days(t.get("days"))}
    if typ == "interval":
        return {"type": typ, "minutes": _int(t.get("minutes"), 1, 1440)}
    if typ == "arrive":
        return {"type": typ, "min_away": _int(t.get("min_away") or 0, 0, 10080), "window": str(t.get("window") or "")[:24], **({"gap": True} if t.get("gap") else {})}
    if typ in ("leave", "start"):
        return {"type": typ}
    if typ == "touch":
        return {"type": typ, "idle": _int(t.get("idle"), 1, 1440, 60)}
    if typ == "device":
        return dict({"type": typ, "id": _id(t.get("id")), "to": _choice(t.get("to"), ("on", "off"), "on")}, **f())
    if typ == "offline":
        return {"type": typ, "id": _id(t.get("id")), "for": _int(t.get("for") or 5, 1, 1440)}
    if typ == "power":
        return dict({"type": typ, "id": _id(t.get("id")), "op": _choice(t.get("op"), ("above", "below"), "above"),
                     "watts": _num(t.get("watts"), 0, 20000)}, **f())
    if typ == "finished":
        return {"type": typ, "id": _id(t.get("id")), "watts": _num(t.get("watts") or 10, 0.5, 5000), "for": _int(t.get("for") or 3, 1, 240)}
    if typ == "sensor":
        return dict({"type": typ, "id": _id(t.get("id"), "czujnik")}, **_sensor_cmp(t), **f())
    if typ == "button":
        return {"type": typ, "id": _id(t.get("id"), "przycisk"), "event": _choice(t.get("event"), tuple(sensors_mod.BUTTON_EVENTS), "press")}
    if typ == "voice":
        p = re.sub(r"\s+", " ", str(t.get("phrase") or "")).strip(" .,!?")[:60]
        if len(p) < 3:
            raise ValueError("Wpisz hasło (co najmniej 3 znaki), np. „dobranoc”.")
        return {"type": typ, "phrase": p}
    if typ == "weather":
        k = t.get("key")
        if k not in WEATHER_KEYS:
            raise ValueError("Wybierz parametr pogody.")
        return {"type": typ, "key": k, "op": _choice(t.get("op"), ("above", "below"), "above"), "value": _num(t.get("value"), -100, 1000)}
    raise ValueError("Nieznany wyzwalacz.")


def clean_condition(c: dict) -> dict:
    typ, neg = c.get("type"), {"not": True} if c.get("not") else {}
    if typ == "hours":
        a, b = _hm(c.get("from")), _hm(c.get("to"))
        if a == b:
            raise ValueError("Godziny „od” i „do” muszą się różnić.")
        return {"type": typ, "from": a, "to": b, **neg}
    if typ == "days":
        return {"type": typ, "days": _days(c.get("days")), **neg}
    if typ == "dark":
        return {"type": typ, **neg}
    if typ == "presence":
        return {"type": typ, "is": _choice(c.get("is"), ("home", "away"), "home"), **neg}
    if typ == "device":
        return {"type": typ, "id": _id(c.get("id")), "is": _choice(c.get("is"), ("on", "off"), "on"), **neg}
    if typ == "power":
        return {"type": typ, "id": _id(c.get("id")), "op": _choice(c.get("op"), ("above", "below"), "above"), "watts": _num(c.get("watts"), 0, 20000), **neg}
    if typ == "sensor":
        return dict({"type": typ, "id": _id(c.get("id"), "czujnik")}, **_sensor_cmp(c), **neg)
    if typ == "weather":
        k = c.get("key")
        if k not in WEATHER_KEYS:
            raise ValueError("Wybierz parametr pogody.")
        return {"type": typ, "key": k, "op": _choice(c.get("op"), ("above", "below"), "above"), "value": _num(c.get("value"), -100, 1000), **neg}
    if typ == "elapsed":
        return {"type": typ, "of": _choice(c.get("of"), ("run", "touch", "arrive", "leave", "start"), "run"),
                "op": _choice(c.get("op"), ("more", "less"), "more"), "minutes": _int(c.get("minutes"), 1, 43200), **neg}
    if typ == "away_for":
        return {"type": typ, "op": _choice(c.get("op"), ("more", "less"), "more"), "minutes": _int(c.get("minutes"), 1, 43200), **neg}
    raise ValueError("Nieznany warunek.")


def clean_action(a: dict) -> dict:
    typ = a.get("type")
    text = lambda k, n: re.sub(r"[\x00-\x08\x0b-\x1f]", " ", str(a.get(k) or "")).strip()[:n]  # noqa: E731
    if typ == "light":
        out = {"type": typ, "target": _id(a.get("target") or "bulbs")}
        out["op"] = _choice(a.get("op"), ("on", "off", "toggle"), "on")
        if out["op"] == "on":
            if a.get("brightness") not in (None, ""):
                out["brightness"] = _int(a["brightness"], 1, 100)
            if re.fullmatch(r"#[0-9a-fA-F]{6}", str(a.get("color") or "")):
                out["color"] = str(a["color"]).lower()
            elif a.get("temp") not in (None, ""):
                out["temp"] = _int(a["temp"], 0, 100)
        return out
    if typ == "device":
        return {"type": typ, "id": _id(a.get("id")), "op": _choice(a.get("op"), ("on", "off", "toggle"), "on")}
    if typ == "say":
        if not text("text", 300):
            raise ValueError("Wpisz, co Mochi ma powiedzieć.")
        return {"type": typ, "text": text("text", 300), "where": _choice(a.get("where"), ("home", "phone", "both"), "home"),
                **({"loud": True} if a.get("loud") else {})}
    if typ == "banner":
        if not text("title", 60):
            raise ValueError("Wpisz tekst powitania.")
        m = a.get("minutes")
        return {"type": typ, "title": text("title", 60), "text": text("text", 160), "minutes": _int(BANNER_MINUTES if m in (None, "") else m, 0, 360)}
    if typ == "notify":
        if not text("text", 200):
            raise ValueError("Wpisz treść powiadomienia.")
        return {"type": typ, "text": text("text", 200)}
    if typ == "screen":
        return {"type": typ, "op": _choice(a.get("op"), SCREEN_OPS, "wake")}
    if typ == "wait":
        return {"type": typ, "seconds": _int(a.get("seconds"), 1, 7200)}
    if typ == "timer":
        return {"type": typ, "minutes": _int(a.get("minutes"), 1, 1440), "label": text("label", 40)}
    if typ == "page":
        return {"type": typ, "page": _int(a.get("page"), 1, 16)}
    if typ == "scene":
        return {"type": typ, "id": _id(a.get("id"), "scenę")}
    if typ == "command":
        if not text("text", 200):
            raise ValueError("Wpisz polecenie.")
        return {"type": typ, "text": text("text", 200)}
    raise ValueError("Nieznana akcja.")


def _list(raw, fn, what, limit):
    out = []
    for i, x in enumerate(raw if isinstance(raw, list) else []):
        if not isinstance(x, dict):
            continue
        try:
            out.append(fn(x))
        except ValueError as exc:
            raise ValueError(f"{what} {i + 1}: {exc}") from None
    if len(out) > limit:
        raise ValueError(f"{what}: najwyżej {limit}.")
    return out


def clean_rule(raw: dict, rid: str | None = None) -> dict:
    name = str(raw.get("name") or "").strip()[:50]
    if not name:
        raise ValueError("Wpisz nazwę automatyzacji.")
    when = _list(raw.get("when"), clean_trigger, "Kiedy", MAX_ITEMS)
    do = _list(raw.get("do"), clean_action, "Akcja", MAX_ACTIONS)
    if not when:
        raise ValueError("Dodaj przynajmniej jeden wyzwalacz („Kiedy”).")
    if not do:
        raise ValueError("Dodaj przynajmniej jedną akcję („Zrób”).")
    return {"id": rid or "a" + uuid.uuid4().hex[:8], "name": name, "icon": str(raw.get("icon") or "⚙️")[:4], "enabled": bool(raw.get("enabled", True)),
            "when": when, "match": _choice(raw.get("match"), ("all", "any"), "all"), "if": _list(raw.get("if"), clean_condition, "Warunek", MAX_ITEMS),
            "do": do, "cooldown": _int(raw.get("cooldown") or 0, 0, 1440)}


def clean_scene(raw: dict, sid: str | None = None) -> dict:
    name = str(raw.get("name") or "").strip()[:30]
    if not name:
        raise ValueError("Wpisz nazwę sceny.")
    do = _list(raw.get("do"), clean_action, "Akcja", MAX_ACTIONS)
    if not do:
        raise ValueError("Dodaj przynajmniej jedną akcję.")
    if any(a["type"] == "scene" for a in do):
        raise ValueError("Scena nie może uruchamiać innej sceny.")
    color = str(raw.get("color") or "")
    return {"id": sid or "s" + uuid.uuid4().hex[:8], "name": name, "icon": str(raw.get("icon") or "✨")[:4],
            "color": color if re.fullmatch(r"#[0-9a-fA-F]{6}", color) else "#ffb547", "phrase": str(raw.get("phrase") or "").strip()[:60], "do": do}


# --- gotowe przyklady -------------------------------------------------------------------------------
def migrate_welcome(r: dict) -> bool:
    """Niezmienione powitanie z pierwszej wersji (po godzinie, tylko 7:00-22:30) -> cala dobe, przerwa ustawiana przy telefonie."""
    if r["when"] != [{"type": "arrive", "min_away": 60, "window": ""}] or [(c["type"], c.get("from"), c.get("to")) for c in r["if"]] != [("hours", "07:00", "22:30")]:
        return False
    r.update(when=[clean_trigger({"type": "arrive", "gap": True})], cooldown=0)
    r["if"] = []
    return True


def default_data() -> dict:
    """Pierwsze uruchomienie: powitanie (wlaczone) i cztery sceny - wszystko do zmiany w panelu."""
    welcome = clean_rule(TEMPLATES[0]["rule"], WELCOME_ID)
    return {"rules": [welcome], "scenes": [
        clean_scene({"name": "Dobranoc", "icon": "🌙", "color": "#7a5cff", "phrase": "dobranoc", "do": [
            {"type": "light", "target": "bulbs", "op": "off"}, {"type": "say", "text": "Dobranoc! Jutro {pogoda_jutro}.", "loud": True}, {"type": "screen", "op": "off"}]}, "s_dobranoc"),
        clean_scene({"name": "Film", "icon": "🎬", "color": "#3a4dff", "phrase": "włącz film", "do": [
            {"type": "light", "target": "bulbs", "op": "on", "brightness": 12, "color": "#3a4dff"}]}, "s_film"),
        clean_scene({"name": "Wychodzę", "icon": "🚪", "color": "#34d3a6", "phrase": "wychodzę", "do": [
            {"type": "light", "target": "bulbs", "op": "off"}, {"type": "say", "text": "Miłego dnia! Na dworze {temp} stopni, {pogoda}."}, {"type": "wait", "seconds": 20},
            {"type": "screen", "op": "off"}]}, "s_wychodze"),
        clean_scene({"name": "Dzień dobry", "icon": "☀️", "color": "#ffb547", "phrase": "dzień dobry", "do": [
            {"type": "light", "target": "bulbs", "op": "on", "brightness": 80, "temp": 60}, {"type": "say", "text": "{powitanie} Jest {godzina}, {temp} stopni, {pogoda}."}]}, "s_dzien")]}


# need: co musi byc ustawione, zeby przyklad mial sens (panel podpowiada); pola "" uzupelnia uzytkownik w edytorze
TEMPLATES = [
    {"id": "welcome", "icon": "🏠", "name": "Witaj w domu", "desc": "Wracasz do domu: napis pod zegarem i głos (w ciszy nocnej sam napis). Po jakiej przerwie — ustawisz przy telefonie w „Obecność w domu”.", "need": "presence",
     "rule": {"name": "Witaj w domu", "icon": "🏠", "when": [{"type": "arrive", "gap": True}], "if": [],
              "do": [{"type": "banner", "title": "Witaj w domu!", "text": "Nie było Cię {nieobecnosc}"},
                     {"type": "say", "text": "Witaj w domu! Nie było cię {nieobecnosc}."}], "cooldown": 0}},
    {"id": "welcome_dark", "icon": "💡", "name": "Światło po powrocie, gdy ciemno", "desc": "Wracasz po zmroku: zapala ciepłe światło.", "need": "presence",
     "rule": {"name": "Światło po powrocie", "icon": "💡", "when": [{"type": "arrive", "min_away": 20}], "if": [{"type": "dark"}],
              "do": [{"type": "light", "target": "bulbs", "op": "on", "brightness": 70, "temp": 15}], "cooldown": 10}},
    {"id": "leave_off", "icon": "🚪", "name": "Wychodzę: zgaś światła", "desc": "Nikogo nie ma w domu: gasi wszystkie światła.", "need": "presence",
     "rule": {"name": "Zgaś, gdy nikogo nie ma", "icon": "🚪", "when": [{"type": "leave"}], "if": [], "do": [{"type": "light", "target": "bulbs", "op": "off"}]}},
    {"id": "morning", "icon": "☀️", "name": "Dzień dobry", "desc": "Pierwszy dotyk ekranu rano: pogoda i plan dnia głosem.", "need": "",
     "rule": {"name": "Dzień dobry", "icon": "☀️", "when": [{"type": "touch", "idle": 180}], "if": [{"type": "hours", "from": "05:30", "to": "10:00"}],
              "do": [{"type": "banner", "title": "Dzień dobry!", "text": "{temp}°, {pogoda}. {deszcz}"}, {"type": "say", "text": "Dzień dobry! Jest {godzina}, {temp} stopni, {pogoda}. {deszcz}"}],
              "cooldown": 360}},
    {"id": "wakeup", "icon": "⏰", "name": "Pobudka światłem", "desc": "O wybranej godzinie w dni robocze: światło rozjaśnia się w trzech krokach.", "need": "",
     "rule": {"name": "Pobudka światłem", "icon": "⏰", "when": [{"type": "time", "at": "06:30", "days": [1, 2, 3, 4, 5]}], "if": [{"type": "presence", "is": "home"}],
              "do": [{"type": "light", "target": "bulbs", "op": "on", "brightness": 5, "temp": 0}, {"type": "wait", "seconds": 300},
                     {"type": "light", "target": "bulbs", "op": "on", "brightness": 35, "temp": 20}, {"type": "wait", "seconds": 300},
                     {"type": "light", "target": "bulbs", "op": "on", "brightness": 90, "temp": 60}]}},
    {"id": "sunset", "icon": "🌇", "name": "Światło o zmierzchu", "desc": "Pół godziny po zachodzie słońca, gdy ktoś jest w domu.", "need": "",
     "rule": {"name": "Światło o zmierzchu", "icon": "🌇", "when": [{"type": "sun", "event": "sunset", "offset": 30}], "if": [{"type": "presence", "is": "home"}],
              "do": [{"type": "light", "target": "bulbs", "op": "on", "brightness": 60, "temp": 10}]}},
    {"id": "evening", "icon": "🌙", "name": "Późny wieczór: przyciemnij", "desc": "O 22:30 przyciemnia światło, jeśli się świeci.", "need": "",
     "rule": {"name": "Przyciemnij późnym wieczorem", "icon": "🌙", "when": [{"type": "time", "at": "22:30"}], "if": [{"type": "device", "id": "bulbs", "is": "on"}],
              "do": [{"type": "light", "target": "bulbs", "op": "on", "brightness": 20, "temp": 0}]}},
    {"id": "washer", "icon": "🧺", "name": "Pranie skończone", "desc": "Moc gniazdka spadła na kilka minut: powiadomienie i głos.", "need": "meter",
     "rule": {"name": "Pranie skończone", "icon": "🧺", "when": [{"type": "finished", "id": "", "watts": 10, "for": 3}], "if": [],
              "do": [{"type": "notify", "text": "🧺 Pranie skończone — wyjmij, zanim się pogniecie."}, {"type": "say", "text": "Pranie skończone!", "where": "both"}], "cooldown": 10}},
    {"id": "oven", "icon": "🔥", "name": "Piekarnik włączony za długo", "desc": "Pobiera prąd ponad 2 godziny: przypomnienie.", "need": "meter",
     "rule": {"name": "Piekarnik włączony za długo", "icon": "🔥", "when": [{"type": "power", "id": "", "op": "above", "watts": 50, "for": 120}], "if": [],
              "do": [{"type": "notify", "text": "🔥 Piekarnik działa już ponad 2 godziny."}, {"type": "say", "text": "Uwaga, piekarnik działa już ponad dwie godziny.", "where": "both", "loud": True}],
              "cooldown": 60}},
    {"id": "fridge", "icon": "🧊", "name": "Lodówka nie odpowiada", "desc": "Gniazdko lodówki zniknęło na 10 minut — brak prądu albo wyjęta wtyczka.", "need": "meter",
     "rule": {"name": "Lodówka nie odpowiada", "icon": "🧊", "when": [{"type": "offline", "id": "", "for": 10}], "if": [],
              "do": [{"type": "notify", "text": "🧊 Lodówka nie odpowiada od 10 minut — sprawdź prąd i wtyczkę."}, {"type": "say", "text": "Lodówka nie odpowiada. Sprawdź prąd.", "loud": True}],
              "cooldown": 120}},
    {"id": "pc_off", "icon": "🖥️", "name": "Komputer w trybie czuwania", "desc": "W nocy bierze mniej niż 15 W przez pół godziny: wyłącza gniazdko.", "need": "meter",
     "rule": {"name": "Odetnij czuwanie komputera", "icon": "🖥️", "when": [{"type": "power", "id": "", "op": "below", "watts": 15, "for": 30}],
              "if": [{"type": "hours", "from": "23:30", "to": "06:00"}], "do": [{"type": "device", "id": "", "op": "off"}]}},
    {"id": "door", "icon": "🚪", "name": "Drzwi lub okno otwarte za długo", "desc": "Czujnik otwarcia (np. Shelly BLU Door/Window): przypomnienie po 10 minutach.", "need": "sensor",
     "rule": {"name": "Okno otwarte za długo", "icon": "🪟", "when": [{"type": "sensor", "id": "", "measure": "contact", "op": "is", "value": True, "for": 10}],
              "if": [{"type": "weather", "key": "temp", "op": "below", "value": 10}], "do": [{"type": "say", "text": "Okno jest otwarte od dziesięciu minut, a na dworze {temp} stopni."}]}},
    {"id": "button", "icon": "🔘", "name": "Przycisk przy łóżku", "desc": "Przycisk Bluetooth (np. Shelly BLU Button): jedno naciśnięcie przełącza światło.", "need": "sensor",
     "rule": {"name": "Przycisk przy łóżku", "icon": "🔘", "when": [{"type": "button", "id": "", "event": "press"}], "if": [], "do": [{"type": "light", "target": "bulbs", "op": "toggle"}]}},
    {"id": "umbrella", "icon": "☂️", "name": "Weź parasol", "desc": "Rano w dni robocze, gdy zapowiadają deszcz.", "need": "",
     "rule": {"name": "Weź parasol", "icon": "☂️", "when": [{"type": "time", "at": "07:30", "days": [1, 2, 3, 4, 5]}], "if": [{"type": "weather", "key": "rain", "op": "above", "value": 60}, {"type": "presence", "is": "home"}],
              "do": [{"type": "say", "text": "Weź parasol. {deszcz}"}, {"type": "notify", "text": "☂️ {deszcz}"}]}},
]

PLACEHOLDERS = [["{godzina}", "która godzina"], ["{dzien}", "dzień tygodnia"], ["{data}", "data"], ["{powitanie}", "Dzień dobry / Dobry wieczór"], ["{nieobecnosc}", "jak długo Cię nie było"],
                ["{temp}", "temperatura na dworze"], ["{pogoda}", "opis pogody"], ["{deszcz}", "zdanie o deszczu"], ["{pogoda_jutro}", "pogoda jutro"], ["{moc}", "pobór domu teraz (W)"],
                ["{zakupy}", "ile rzeczy na liście zakupów"]]


def norm_text(s: str) -> str:
    from intents import norm
    return re.sub(r"\s+", " ", norm(s))


def minutes_text(m: int, case: str = "") -> str:
    """135 -> "2 godziny i 15 minut" (do mowy i napisu)."""
    from assistant import plural
    h, mm = divmod(max(0, int(m)), 60)
    d, hh = divmod(h, 24)
    if d:
        return f"{d} {plural(d, 'dzień', 'dni', 'dni', 'dnia')}" + (f" i {hh} {plural(hh, 'godzinę', 'godziny', 'godzin', 'godziny')}" if hh else "")
    if h and mm:
        return f"{h} {plural(h, 'godzinę', 'godziny', 'godzin', 'godziny')} i {mm} {plural(mm, 'minutę', 'minuty', 'minut', 'minuty')}"
    if h:
        return f"{h} {plural(h, 'godzinę', 'godziny', 'godzin', 'godziny')}"
    return f"{mm} {plural(mm, 'minutę', 'minuty', 'minut', 'minuty')}"


# --- silnik -----------------------------------------------------------------------------------------
class Automations:
    """home: obiekt z danymi i akcjami domu (Hub albo atrapa w tescie), patrz metody uzywane przez self.h."""
    TICK = 5

    def __init__(self, home, path: Path | None = None, clock=time.time):
        self.h, self.path, self.clock = home, path, clock
        self.rules: list[dict] = []
        self.scenes: list[dict] = []
        self.log: deque = deque(maxlen=60)
        self.last: dict[str, float] = {}               # id reguly -> kiedy ostatnio ruszyla
        self.count: dict[str, int] = {}
        self.marks: dict[str, float] = {"start": clock()}   # touch / arrive / leave / start -> kiedy ostatnio
        self.recent: dict[str, deque] = {}
        self.track: dict[tuple, dict] = {}             # (regula, nr) -> stan wyzwalacza (od kiedy spelniony, czy juz ruszyl)
        self.running: dict[str, asyncio.Task] = {}
        self.prev_tick: float | None = None
        self.load()

    # --- zapis ---------------------------------------------------------------------------
    def load(self):
        data, fresh = None, False
        try:
            data = json.loads(self.path.read_text(encoding="utf-8")) if self.path else {}
        except FileNotFoundError:
            data, fresh = default_data(), True
        except (OSError, ValueError) as exc:
            log.error("Automatyzacje: nie moge wczytac %s (%s) - plik zostaje jako .zly", self.path, exc)
            try:
                self.path.replace(self.path.with_suffix(".zly"))
            except OSError:
                pass
            data = {}
        data = data if isinstance(data, dict) else {}
        self.rules, self.scenes = [], []
        for raw, fn, dest in [(r, clean_rule, self.rules) for r in data.get("rules") or []] + [(s, clean_scene, self.scenes) for s in data.get("scenes") or []]:
            try:
                dest.append(fn(raw, str(raw["id"])))
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                log.warning("Automatyzacje: pomijam uszkodzony wpis (%s)", exc)
        runs = data.get("runs") if isinstance(data.get("runs"), dict) else {}
        self.last = {k: float(v) for k, v in runs.items() if isinstance(v, (int, float))}
        old = self.rule(WELCOME_ID) if not data.get("mig") else None
        if fresh or (old and migrate_welcome(old)):
            self.save()

    def save(self):
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        ids = {r["id"] for r in self.rules}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"mig": 1, "rules": self.rules, "scenes": self.scenes, "runs": {k: round(v) for k, v in self.last.items() if k in ids}},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def rule(self, rid) -> dict | None:
        return next((r for r in self.rules if r["id"] == rid), None)

    def scene(self, sid) -> dict | None:
        return next((s for s in self.scenes if s["id"] == sid), None)

    def put_rule(self, raw: dict) -> dict:
        old = self.rule(str(raw.get("id") or ""))
        r = clean_rule(raw, old["id"] if old else None)
        if old:
            self.rules[self.rules.index(old)] = r
        else:
            if len(self.rules) >= MAX_RULES:
                raise ValueError(f"Najwyżej {MAX_RULES} automatyzacji.")
            self.rules.append(r)
        self.forget(r["id"])
        self.save()
        return r

    def put_scene(self, raw: dict) -> dict:
        old = self.scene(str(raw.get("id") or ""))
        s = clean_scene(raw, old["id"] if old else None)
        if old:
            self.scenes[self.scenes.index(old)] = s
        else:
            if len(self.scenes) >= MAX_SCENES:
                raise ValueError(f"Najwyżej {MAX_SCENES} scen.")
            self.scenes.append(s)
        self.save()
        return s

    def delete(self, item_id: str) -> bool:
        n = len(self.rules) + len(self.scenes)
        self.rules = [r for r in self.rules if r["id"] != item_id]
        self.scenes = [s for s in self.scenes if s["id"] != item_id]
        self.forget(item_id)
        self.save()
        return len(self.rules) + len(self.scenes) != n

    def enable(self, rid: str, on: bool) -> bool:
        r = self.rule(rid)
        if not r:
            return False
        r["enabled"] = bool(on)
        self.forget(rid)
        self.save()
        return True

    def forget(self, rid: str):
        """Po zmianie reguly: stan zastany znowu niczego nie wyzwala, trwajace akcje sa przerywane."""
        self.track = {k: v for k, v in self.track.items() if k[0] != rid}
        t = self.running.pop(rid, None)
        if t and not t.done():
            t.cancel()

    # --- warunki -------------------------------------------------------------------------
    def now(self) -> datetime:
        return datetime.fromtimestamp(self.clock())

    def ents(self, target: str) -> list[dict]:
        """bulbs = wszystkie swiatla, room:<pokoj>, id urzadzenia."""
        es = self.h.entities()
        if target == "bulbs":
            return [e for e in es if e["kind"] == "bulb"]
        if target.startswith("room:"):
            r = target[5:].strip().lower()
            return [e for e in es if e["kind"] == "bulb" and (e.get("room") or "").strip().lower() == r]
        return [e for e in es if e["id"] == target]

    def dark(self) -> bool:
        rise, sset = self.h.sun()
        cur = self.now().strftime("%H:%M")
        return cur < (rise or "06:30") or cur >= (sset or "18:30")

    def cmp(self, value, op, want) -> bool:
        if value is None:
            return False
        if op == "is":
            return value == want
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        return value > want if op == "above" else value < want

    def device_is(self, target: str, want: str) -> bool | None:
        es = [e for e in self.ents(target) if e.get("online")]
        if not es:
            return None if target not in ("bulbs",) and not target.startswith("room:") else want == "off"
        return any(e["on"] for e in es) if want == "on" else not any(e["on"] for e in es)

    def test(self, c: dict, rid: str = "") -> bool:
        ok = self._test(c, rid)
        return not ok if c.get("not") else ok

    def _test(self, c: dict, rid: str) -> bool:
        t = c["type"]
        if t == "hours":
            cur, a, b = self.now().strftime("%H:%M"), c["from"], c["to"]
            return a <= cur < b if a < b else cur >= a or cur < b
        if t == "days":
            return self.now().isoweekday() in c["days"]
        if t == "dark":
            return self.dark()
        if t == "presence":
            return self.h.is_home() == (c["is"] == "home")
        if t == "device":
            return bool(self.device_is(c["id"], c["is"]))
        if t == "power":
            return self.cmp(self.h.power(c["id"]), c["op"], c["watts"])
        if t == "sensor":
            return self.cmp(self.h.sensor(c["id"], c["measure"]), c["op"], c["value"])
        if t == "weather":
            return self.cmp(self.h.weather_value(c["key"]), c["op"], c["value"])
        if t == "elapsed":
            at = self.last.get(rid) if c["of"] == "run" else self.marks.get(c["of"])
            mins = (self.clock() - at) / 60 if at else float("inf")          # nigdy = dawno temu
            return mins >= c["minutes"] if c["op"] == "more" else mins < c["minutes"]
        if t == "away_for":
            mins = self.h.away_minutes()
            return mins >= c["minutes"] if c["op"] == "more" else mins < c["minutes"]
        return False

    def check(self, r: dict) -> tuple[bool, str]:
        """(czy warunki spelnione, ktory nie) - powod trafia do dziennika."""
        if not r["if"]:
            return True, ""
        res = [(self.test(c, r["id"]), c) for c in r["if"]]
        if r["match"] == "any":
            return (True, "") if any(x[0] for x in res) else (False, "żaden warunek nie był spełniony")
        bad = next((c for ok, c in res if not ok), None)
        return (True, "") if bad is None else (False, "warunek: " + self.describe(bad))

    # --- opisy po polsku (dziennik, lista w panelu) -----------------------------------------------
    def dname(self, target: str) -> str:
        if target == "bulbs":
            return "światła"
        if target.startswith("room:"):
            return "światła: " + target[5:]
        return next((e["name"] for e in self.h.entities() if e["id"] == target), None) or self.h.sensor_name(target) or "urządzenie"

    def describe(self, x: dict) -> str:
        t, neg = x["type"], "nie: " if x.get("not") else ""
        days = lambda d: "" if len(d) == 7 else " (" + ("pn–pt" if d == [1, 2, 3, 4, 5] else "weekend" if d == [6, 7] else ", ".join(DAYS[i - 1] for i in d)) + ")"  # noqa: E731
        cmp_ = lambda op: {"above": "powyżej", "below": "poniżej"}.get(op, "")  # noqa: E731
        dur = f" przez {x['for']} min" if x.get("for") else ""
        if t == "time":
            return f"o {x['at']}{days(x['days'])}"
        if t == "sun":
            o = x["offset"]
            return ("wschód" if x["event"] == "sunrise" else "zachód") + " słońca" + (f" {o:+d} min" if o else "") + days(x["days"])
        if t == "interval":
            return f"co {x['minutes']} min"
        if t == "arrive":
            return "ktoś wraca do domu" + (f" po ≥ {minutes_text(x['min_away'])}" if x["min_away"] else "") + (f" (okno: {x['window']})" if x.get("window") else "") + (" (z przerwą ustawioną przy telefonie)" if x.get("gap") else "")
        if t == "leave":
            return "wszyscy wyszli"
        if t == "start":
            return "start DomHuba"
        if t == "touch":
            return f"pierwszy dotyk ekranu po {x['idle']} min"
        if t == "voice":
            return f"mówisz „{x['phrase']}”"
        if t == "button":
            return f"{self.dname(x['id'])}: {sensors_mod.BUTTON_EVENTS[x['event']]}"
        if t == "offline":
            return f"{self.dname(x['id'])} nie odpowiada {x['for']} min"
        if t == "finished":
            return f"{self.h.power_name(x['id'])} skończył pracę (< {x['watts']:g} W przez {x['for']} min)"
        if t == "device":
            on = x.get("to", x.get("is")) == "on"
            return f"{neg}{self.dname(x['id'])} {'włączone' if on else 'wyłączone'}{dur}"
        if t == "power":
            return f"{neg}{self.h.power_name(x['id'])} {cmp_(x['op'])} {x['watts']:g} W{dur}"
        if t == "sensor":
            v = sensors_mod.value_text(x["measure"], x["value"])
            return f"{neg}{self.dname(x['id'])}: {sensors_mod.MEASURES[x['measure']][0].lower()} {cmp_(x['op'])} {v}{dur}".replace("  ", " ")
        if t == "weather":
            n, u = WEATHER_KEYS[x["key"]]
            return f"{neg}{n} {cmp_(x['op'])} {x['value']:g}{u}"
        if t == "hours":
            return f"{neg}godziny {x['from']}–{x['to']}"
        if t == "days":
            return f"{neg}{', '.join(DAYS[i - 1] for i in x['days'])}"
        if t == "dark":
            return "jest jasno na dworze" if neg else "jest ciemno na dworze"
        if t == "presence":
            return neg + ("ktoś jest w domu" if x["is"] == "home" else "nikogo nie ma w domu")
        if t == "elapsed":
            what = {"run": "ostatniego uruchomienia", "touch": "ostatniego dotyku", "arrive": "powrotu", "leave": "wyjścia", "start": "startu DomHuba"}[x["of"]]
            return f"{neg}od {what} minęło {'co najmniej' if x['op'] == 'more' else 'mniej niż'} {minutes_text(x['minutes'])}"
        if t == "away_for":
            return f"{neg}nieobecność trwała {'co najmniej' if x['op'] == 'more' else 'mniej niż'} {minutes_text(x['minutes'])}"
        return t

    def describe_action(self, a: dict) -> str:
        t = a["type"]
        if t in ("light", "device"):
            s = f"{OFF_VERBS[a['op']]} {self.dname(a.get('target') or a.get('id'))}"
            if a.get("brightness"):
                s += f" {a['brightness']}%"
            return s + (" (kolor)" if a.get("color") else "")
        return {"say": lambda: f"powiedz „{a['text']}”", "banner": lambda: f"napis „{a['title']}”" + (f" przez {a['minutes']} min" if a.get("minutes") else " do dotknięcia"), "notify": lambda: f"powiadom „{a['text']}”",
                "screen": lambda: {"wake": "włącz ekran", "saver": "pokaż wygaszacz", "off": "wyłącz ekran"}[a["op"]], "wait": lambda: f"odczekaj {a['seconds']} s",
                "timer": lambda: f"minutnik {a['minutes']} min", "page": lambda: f"otwórz stronę {a['page']}",
                "scene": lambda: f"scena {(self.scene(a['id']) or {}).get('name', '?')}", "command": lambda: f"polecenie „{a['text']}”"}[t]()

    # --- wyzwalacze stanu: "przez N minut" -----------------------------------------------------
    def level(self, t: dict) -> bool | None:
        """Czy stan z wyzwalacza jest teraz spelniony (None = nie wiadomo, np. urzadzenie nie odpowiada)."""
        k = t["type"]
        if k == "device":
            return self.device_is(t["id"], t["to"])
        if k == "offline":
            es = self.ents(t["id"])
            return None if not es else not any(e.get("online") for e in es)
        if k in ("power", "finished"):
            w = self.h.power(t["id"])
            return None if w is None else (w < t["watts"] if k == "finished" else self.cmp(w, t["op"], t["watts"]))
        if k == "sensor":
            v = self.h.sensor(t["id"], t["measure"])
            return None if v is None else self.cmp(v, t["op"], t["value"])
        if k == "weather":
            v = self.h.weather_value(t["key"])
            return None if v is None else self.cmp(v, t["op"], t["value"])
        return None

    def due(self, r: dict, i: int, t: dict, now: float, prev: float) -> bool:
        """Czy wyzwalacz ruszyl miedzy poprzednim a tym sprawdzeniem."""
        k = t["type"]
        if k in ("time", "sun"):
            if k == "time":
                hm = t["at"]
            else:
                rise, sset = self.h.sun()
                hm = rise if t["event"] == "sunrise" else sset
                if not hm:
                    return False
            for base in (datetime.fromtimestamp(now), datetime.fromtimestamp(now) - timedelta(days=1)):
                at = base.replace(hour=int(hm[:2]), minute=int(hm[3:]), second=0, microsecond=0) + timedelta(minutes=t.get("offset", 0))
                if prev < at.timestamp() <= now and at.isoweekday() in t["days"]:
                    return now - at.timestamp() < 180            # po dluzszym zawieszeniu nie nadrabiaj starych godzin
            return False
        key = (r["id"], i)
        if k == "interval":
            st = self.track.setdefault(key, {"at": now})
            if now - st["at"] >= t["minutes"] * 60:
                st["at"] = now
                return True
            return False
        lvl = self.level(t) if k in ("device", "offline", "power", "finished", "sensor", "weather") else None
        if lvl is None:
            return False
        st = self.track.get(key)
        if st is None:                                 # pierwszy odczyt po starcie/zmianie: stan zastany nie wyzwala od razu
            self.track[key] = {"on": lvl, "since": now, "fired": lvl and not t.get("for") and k != "finished", "worked": 0.0}
            return False
        if k == "finished":                            # najpierw musi popracowac (2 min ponad progiem), potem ucichnac
            if not lvl:
                if st["on"]:
                    st["since"] = now
                st.update(on=False, worked=max(st["worked"], now - st["since"]))
                return False
            if not st["on"]:
                st.update(on=True, since=now)
            if st["worked"] >= 120 and now - st["since"] >= t["for"] * 60:
                st["worked"] = 0.0
                return True
            return False
        if lvl != st["on"]:
            st.update(on=lvl, since=now, fired=False)
        if lvl and not st["fired"] and now - st["since"] >= t.get("for", 0) * 60:
            st["fired"] = True
            return True
        return False

    async def tick(self):
        now = self.clock()
        prev = self.prev_tick if self.prev_tick is not None and self.prev_tick <= now else now
        self.prev_tick = now
        for r in list(self.rules):
            if not r["enabled"]:
                continue
            for i, t in enumerate(r["when"]):
                try:
                    hit = self.due(r, i, t, now, prev)
                except Exception:  # noqa: BLE001
                    log.exception("Automatyzacja %s: wyzwalacz %d", r["name"], i + 1)
                    hit = False
                if hit:
                    self.fire(r, self.describe(t))

    async def loop(self):
        await asyncio.sleep(3)
        await self.event("start")
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001
                log.exception("Automatyzacje")
            await asyncio.sleep(self.TICK)

    async def event(self, kind: str, **data) -> int:
        """Zdarzenia: arrive(minutes, window, gap, gap_ok), leave, touch(idle_minutes), start, button(id, event), sensor(id)."""
        now, n = self.clock(), 0
        if kind == "sensor":                            # drzwi, ruch: od razu, nie dopiero przy nastepnym sprawdzeniu
            await self.tick()
            return 0
        for r in list(self.rules):
            if not r["enabled"]:
                continue
            for t in r["when"]:
                if t["type"] != kind:
                    continue
                if kind == "arrive" and (data.get("minutes", 0) < t["min_away"] or (t.get("window") and t["window"].lower() != str(data.get("window") or "").lower())):
                    continue
                if kind == "arrive" and t.get("gap") and not data.get("gap_ok", True):
                    self.note(r, "skip", self.describe(t), f"nie było nikogo {data.get('minutes', 0)} min, a przerwa przy telefonie to {data.get('gap', 0)} min")
                    continue
                if kind == "touch" and data.get("idle_minutes", 0) < t["idle"]:
                    continue
                if kind == "button" and (t["id"] != data.get("id") or t["event"] != data.get("event")):
                    continue
                n += bool(self.fire(r, self.describe(t)))
                break
        if kind in ("arrive", "leave", "touch"):        # po sprawdzeniu warunkow: "od ostatniego powrotu" = poprzedniego
            self.marks[kind] = now
        return n

    def voice(self, text: str) -> dict | None:
        """Haslo glosowe: cala wypowiedz (bez "Hej Mochi") rowna haslu reguly albo sceny."""
        said = norm_text(text)
        if not said:
            return None
        for r in self.rules:
            if r["enabled"] and any(t["type"] == "voice" and norm_text(t["phrase"]) == said for t in r["when"]):
                return r
        for s in self.scenes:
            nm = norm_text(s["name"])
            if said in {norm_text(s.get("phrase") or "")} - {""} or said in {f"{v} {nm}" for v in ("scena", "wlacz scene", "uruchom scene", "uruchom", "scene")}:
                return s
        return None

    # --- wykonanie ----------------------------------------------------------------------------
    def note(self, r: dict, result: str, why: str, detail: str = ""):
        self.log.appendleft({"ts": int(self.clock()), "id": r["id"], "name": r["name"], "icon": r.get("icon", ""), "result": result, "why": why, "detail": detail})

    def fire(self, r: dict, why: str, force: bool = False) -> bool:
        now, rid = self.clock(), r["id"]
        if not force:
            if r.get("cooldown") and now - self.last.get(rid, 0) < r["cooldown"] * 60:
                self.note(r, "skip", why, f"przerwa {r['cooldown']} min od poprzedniego uruchomienia")
                return False
            ok, reason = self.check(r)
            if not ok:
                self.note(r, "skip", why, reason)
                return False
        t = self.running.get(rid)
        if t and not t.done():
            self.note(r, "skip", why, "poprzednie uruchomienie jeszcze trwa")
            return False
        rec = self.recent.setdefault(rid, deque(maxlen=LOOP_RUNS + 1))
        rec.append(now)
        if not force and len(rec) > LOOP_RUNS and now - rec[0] < 60:
            r["enabled"] = False
            self.save()
            self.note(r, "error", why, "zapętlenie — automatyzacja wyłączona")
            asyncio.get_running_loop().create_task(self.h.auto_notify(f"⚠️ Automatyzacja „{r['name']}” zapętliła się i została wyłączona."))
            return False
        self.last[rid] = now
        self.count[rid] = self.count.get(rid, 0) + 1
        if self.rule(rid):
            self.save()
        log.info("Automatyzacja %s: %s", r["name"], why)
        self.running[rid] = asyncio.get_running_loop().create_task(self._run(r, why))
        return True

    async def _run(self, r: dict, why: str):
        errors = []
        try:
            errors = await self.run_actions(r["do"])
        except asyncio.CancelledError:
            self.note(r, "skip", why, "przerwana (zmiana automatyzacji)")
            raise
        except Exception as exc:  # noqa: BLE001
            log.exception("Automatyzacja %s", r["name"])
            errors = [str(exc)]
        self.note(r, "error" if errors else "ok", why, "; ".join(errors)[:200])
        await self.h.broadcast()

    async def run_actions(self, actions: list[dict], depth: int = 0) -> list[str]:
        errors = []
        for a in actions:
            try:
                if a["type"] == "wait":
                    await self.h.sleep(a["seconds"])
                elif a["type"] == "scene":
                    s = self.scene(a["id"])
                    if not s:
                        raise ValueError("nie ma takiej sceny")
                    if depth == 0:
                        errors += await self.run_actions(s["do"], 1)
                elif a["type"] in ("light", "device"):
                    err = await self.switch(a)
                    if err:
                        errors.append(err)
                else:
                    await self.h.auto_action({k: self.h.fill(v) if k in ("text", "title") else v for k, v in a.items()})
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001  (jedna nieudana akcja nie zatrzymuje reszty)
                errors.append(f"{self.describe_action(a)}: {exc}")
        return errors

    async def switch(self, a: dict) -> str:
        es = self.ents(a.get("target") or a["id"])
        if not es:
            return f"{self.describe_action(a)}: nie ma takiego urządzenia"
        locked = [e["name"] for e in es if e.get("protect") == "lock"]
        es = [e for e in es if e.get("protect") != "lock"]
        on = a["op"] == "on" if a["op"] != "toggle" else not any(e["on"] for e in es)
        kw = {k: a[k] for k in ("brightness", "temp", "color") if k in a} if on else {}
        err = await self.h.set_many([e["id"] for e in es], on=on, **kw) if es else []
        out = list(err)
        if locked:
            out.append("zablokowane: " + ", ".join(locked))
        return "; ".join(out)

    async def run_scene(self, sid: str, why: str = "przycisk") -> dict:
        s = self.scene(sid)
        if not s:
            raise ValueError("Nie ma takiej sceny.")
        if not self.fire(s, why, force=True):
            return {"ok": False, "error": "Ta scena jeszcze działa."}
        return {"ok": True, "name": s["name"]}

    # --- dla panelu -----------------------------------------------------------------------------
    def brief(self) -> dict:
        """Do stanu panelu (krotko: moduly i telefon)."""
        return {"rules": [{"id": r["id"], "name": r["name"], "icon": r["icon"], "enabled": r["enabled"], "last": int(self.last.get(r["id"], 0)),
                           "when": self.describe(r["when"][0]) + (f" (+{len(r['when']) - 1})" if len(r["when"]) > 1 else "")} for r in self.rules],
                "scenes": [{"id": s["id"], "name": s["name"], "icon": s["icon"], "color": s["color"], "running": bool((t := self.running.get(s["id"])) and not t.done())}
                           for s in self.scenes]}

    def full(self) -> dict:
        rules = []
        for r in self.rules:
            ok = [self.test(c, r["id"]) for c in r["if"]]
            rules.append(dict(r, last=int(self.last.get(r["id"], 0)), runs=self.count.get(r["id"], 0), now=ok,
                              text={"when": [self.describe(t) for t in r["when"]], "if": [self.describe(c) for c in r["if"]],
                                    "do": [self.describe_action(a) for a in r["do"]]}))
        return {"ok": True, "rules": rules, "scenes": [dict(s, text=[self.describe_action(a) for a in s["do"]]) for s in self.scenes], "log": list(self.log)[:40],
                "templates": TEMPLATES, "placeholders": PLACEHOLDERS}
