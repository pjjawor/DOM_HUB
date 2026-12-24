"""Reguly i sceny jako dane: sprawdzenie tego, co przyslal edytor, przyklady i teksty. Bez zadnego dzialania (silnik: automations.py)."""
from __future__ import annotations

import logging
import re
import uuid

from domhub.devices import sensors as sensors_mod

log = logging.getLogger("domhub.auto")

WELCOME_ID = "a_powitanie"
BANNER_MINUTES = 5          # napis "Witaj w domu" znika po dotknieciu albo po tylu minutach (0 = tylko po dotknieciu)
MAX_RULES, MAX_SCENES, MAX_ITEMS, MAX_ACTIONS = 60, 40, 8, 20
HM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
DAYS = ["pn", "wt", "śr", "cz", "pt", "sb", "nd"]
WEATHER_KEYS = {"temp": ("temperatura", "°C"), "rain": ("szansa opadów", "%"), "wind": ("wiatr", "km/h"), "aqi": ("zanieczyszczenie (AQI)", "")}
SCREEN_OPS = ("wake", "saver", "off")
OFF_VERBS = {"on": "włącz", "off": "wyłącz", "toggle": "przełącz"}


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


def clean_list(raw, fn, what, limit):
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
    when = clean_list(raw.get("when"), clean_trigger, "Kiedy", MAX_ITEMS)
    do = clean_list(raw.get("do"), clean_action, "Akcja", MAX_ACTIONS)
    if not when:
        raise ValueError("Dodaj przynajmniej jeden wyzwalacz („Kiedy”).")
    if not do:
        raise ValueError("Dodaj przynajmniej jedną akcję („Zrób”).")
    return {"id": rid or "a" + uuid.uuid4().hex[:8], "name": name, "icon": str(raw.get("icon") or "⚙️")[:4], "enabled": bool(raw.get("enabled", True)),
            "when": when, "match": _choice(raw.get("match"), ("all", "any"), "all"), "if": clean_list(raw.get("if"), clean_condition, "Warunek", MAX_ITEMS),
            "do": do, "cooldown": _int(raw.get("cooldown") or 0, 0, 1440)}


def clean_scene(raw: dict, sid: str | None = None) -> dict:
    name = str(raw.get("name") or "").strip()[:30]
    if not name:
        raise ValueError("Wpisz nazwę sceny.")
    do = clean_list(raw.get("do"), clean_action, "Akcja", MAX_ACTIONS)
    if not do:
        raise ValueError("Dodaj przynajmniej jedną akcję.")
    if any(a["type"] == "scene" for a in do):
        raise ValueError("Scena nie może uruchamiać innej sceny.")
    color = str(raw.get("color") or "")
    return {"id": sid or "s" + uuid.uuid4().hex[:8], "name": name, "icon": str(raw.get("icon") or "✨")[:4],
            "color": color if re.fullmatch(r"#[0-9a-fA-F]{6}", color) else "#ffb547", "phrase": str(raw.get("phrase") or "").strip()[:60], "do": do}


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
    from domhub.assistant.intents import norm
    return re.sub(r"\s+", " ", norm(s))


def minutes_text(m: int, case: str = "") -> str:
    """135 -> "2 godziny i 15 minut" (do mowy i napisu)."""
    from domhub.assistant.llm import plural
    h, mm = divmod(max(0, int(m)), 60)
    d, hh = divmod(h, 24)
    if d:
        return f"{d} {plural(d, 'dzień', 'dni', 'dni', 'dnia')}" + (f" i {hh} {plural(hh, 'godzinę', 'godziny', 'godzin', 'godziny')}" if hh else "")
    if h and mm:
        return f"{h} {plural(h, 'godzinę', 'godziny', 'godzin', 'godziny')} i {mm} {plural(mm, 'minutę', 'minuty', 'minut', 'minuty')}"
    if h:
        return f"{h} {plural(h, 'godzinę', 'godziny', 'godzin', 'godziny')}"
    return f"{mm} {plural(mm, 'minutę', 'minuty', 'minut', 'minuty')}"
