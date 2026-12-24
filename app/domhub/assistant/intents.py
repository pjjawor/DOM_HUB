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
    generic = any(w.startswith(g) for w in words for g in GENERIC)
    room_known = generic and any(s[2] for s in scored)
    if generic:
        # "zapal swiatlo w kuchni" nie moze zlapac gniazdka "KACIK KUCHENNY" po kawalku nazwy; "swiatlo i komputer" - tak
        kinds = {e["id"]: e["kind"] for e in entities}
        named = [s[0] for s in scored if s[1] >= 1 and kinds[s[0]] != "bulb"]
        if named and not any(s[1] >= 0.5 and kinds[s[0]] == "bulb" for s in scored) and " i " in f" {' '.join(words)} ":
            return [i for i in kinds if kinds[i] == "bulb"] + named
        scored = [s for s in scored if kinds[s[0]] == "bulb" or s[1] >= 1]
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
    if room_known:                     # pokoj znany, ale bez zarowek: nie zapalaj swiatel w calym domu
        return []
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
                "jasno": "jasno", "jasne": "jasno", "jasny": "jasno"}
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


UNIT_S = (("godzin", 3600), ("minut", 60), ("min", 60), ("sekund", 1))
HALF = ("pol", "poltora", "poltorej")
NUM_ALIAS = {"dwie": "dwa", "jedna": "jeden", "jednej": "jeden", "dwoch": "dwa", "trzech": "trzy",
             "pieciu": "piec", "dziesieciu": "dziesiec", "pietnastu": "pietnascie", "kwadrans": "kwadrans"}


def _is_num(w: str) -> bool:
    return w.isdigit() or w in UNITS or w in TENS


def parse_duration(words: list[str], bare_minutes: bool = True) -> int | None:
    """'10 minut', 'pol godziny', 'godzine i 20 minut', '2 godziny 30 minut', 'poltorej godziny', 'kwadrans',
    '2 minuty 30 sekund' -> sekundy. bare_minutes: sama liczba bez jednostki to minuty."""
    ws = [NUM_ALIAS.get(w, w) for w in words]
    if "kwadrans" in ws:
        return 900
    total, found, nums = 0.0, False, []
    for i, w in enumerate(ws):
        if _is_num(w) or w in HALF:
            nums.append(w)
            continue
        unit = next((s for p, s in UNIT_S if w == p or (p != "min" and w.startswith(p))), None)
        if w == "minutnik" or w.startswith("minutnik"):
            unit = None
        if unit:
            plain = [x for x in nums if x not in HALF]
            n = float(parse_number(plain) or 0) if plain else 0.0
            if "pol" in nums:                       # "pol godziny", "2 i pol godziny"
                n += 0.5
            elif any(x.startswith("poltor") for x in nums):
                n = 1.5
            elif not plain:
                n = 1.0                             # "na godzine"
            total, found, nums = total + n * unit, True, []
        elif w not in ("i", "oraz"):
            nums = nums if found else []
    if not found and bare_minutes:
        n = parse_number([w for w in ws if _is_num(w)]) if any(_is_num(w) for w in ws) else None
        return n * 60 if n else None
    return int(total) if found and total >= 1 else None


CLOCK_RE = re.compile(r"\bo (?:godzinie )?(\d{1,2})(?:[ :.](\d{2}))?\b")
CLOCK_WORDS = {"polnocy": (0, 0), "poludniu": (12, 0)}
HOURS = {"pierwszej": 1, "drugiej": 2, "trzeciej": 3, "czwartej": 4, "piatej": 5, "szostej": 6, "siodmej": 7, "osmej": 8,
         "dziewiatej": 9, "dziesiatej": 10, "jedenastej": 11, "dwunastej": 12, "trzynastej": 13, "czternastej": 14,
         "pietnastej": 15, "szesnastej": 16, "siedemnastej": 17, "osiemnastej": 18, "dziewietnastej": 19,
         "dwudziestej": 20}
ORD = {"pierwszej": 1, "drugiej": 2, "trzeciej": 3}


def parse_when(n: str) -> tuple[dict | None, str]:
    """"za 10 minut ..." -> ({"after": 600}, reszta); "o 22 30 ..." -> ({"at": (22, 30)}, reszta);
    "... na 15 minut" -> ({"for": 900}, reszta). n = tekst po norm()."""
    dur = r"((?:\w+ ){0,4}?(?:godzin\w*|minut[ya]?|min|sekund\w*|kwadrans)(?: (?:i )?(?:\w+ ){1,2}?(?:minut[ya]?|min|sekund\w*))?)"
    m = re.search(r"\bza " + dur + r"\b", n)
    if m:
        sec = parse_duration(m.group(1).split(), bare_minutes=False)
        if sec:
            return {"after": sec}, (n[:m.start()] + " " + n[m.end():]).strip()
    m = CLOCK_RE.search(n)
    if m and int(m.group(1)) < 24 and int(m.group(2) or 0) < 60:
        return {"at": (int(m.group(1)), int(m.group(2) or 0))}, (n[:m.start()] + " " + n[m.end():]).strip()
    m = re.search(r"\bo (?:godzinie )?(polnocy|dwudziestej (?:pierwszej|drugiej|trzeciej)|" + "|".join(HOURS) + r")\b", n)
    if m:
        w = m.group(1).split()
        hm = CLOCK_WORDS.get(w[0]) or (HOURS[w[0]] + (ORD.get(w[1], 0) if len(w) > 1 else 0), 0)
        return {"at": hm}, (n[:m.start()] + " " + n[m.end():]).strip()
    m = re.search(r"\bna " + dur + r"\b", n)
    if m:
        sec = parse_duration(m.group(1).split(), bare_minutes=False)
        if sec:
            return {"for": sec}, (n[:m.start()] + " " + n[m.end():]).strip()
    return None, n


LIST_NAMES = {"zakup": "zakupy", "zadan": "zadania", "spraw": "zadania", "rzeczy do": "zadania"}


def parse_list(text: str) -> dict | None:
    """Lista zakupow / zadan: "dodaj mleko i chleb do listy zakupow", "co jest na liscie zakupow",
    "usun mleko z listy", "wyczysc liste zakupow". Nazwy produktow zostaja z ogonkami."""
    t = re.sub(r"[.!?]+$", "", text.strip())
    n = norm(t)
    which = "zadania" if re.search(r"\b(?:zadan|spraw)\w*", n) else "zakupy"
    m = re.match(r"(?i)^(?:dodaj|dopisz|wpisz|zapisz|dorzuć|dorzuc)\s+(?:mi\s+)?(?:do|na)\s+list\w+(?:\s+(?:zakup\w*|zada\w*))?\s*[:,]?\s+(.+)$", t) or \
        re.match(r"(?i)^(?:dodaj|dopisz|wpisz|zapisz|dorzuć|dorzuc)\s+(?:mi\s+)?(.+?)\s+(?:do|na)\s+list\w+(?:\s+(?:zakup\w*|zada\w*))?$", t)
    if m:
        items = [x.strip(" ,.") for x in re.split(r"\s*,\s*|\s+(?:i|oraz)\s+", m.group(1)) if x.strip(" ,.")]
        return {"kind": "list", "op": "add", "list": which, "items": items[:20]} if items else None
    if re.search(r"\b(?:wyczysc|oproznij|skasuj|usun) (?:cala )?liste\b", n):
        return {"kind": "list", "op": "clear", "list": which}
    m = re.match(r"(?i)^(?:usuń|usun|skreśl|skresl|wykreśl|wykresl|kupiłem|kupilem|kupiłam|kupilam)\s+(.+?)(?:\s+z\s+list\w+(?:\s+\w+)?)?$", t)
    if m and ("list" in n or n.startswith("kupil") or n.startswith(("skresl", "wykresl"))):
        return {"kind": "list", "op": "done", "list": which, "items": [m.group(1).strip()]}
    if re.search(r"\b(?:co|jaka|jakie|przeczytaj|pokaz)\b.*\blis(?:t|c)\w*", n) or re.search(r"\bco (?:mam|trzeba) kupic\b", n):
        return {"kind": "list", "op": "read", "list": which}
    return None


NEGATED = re.compile(r"\bnie (?:trzeba |musisz )?(?:wlacz|zapal|zaswiec|odpal|zalacz|gas|zgas|wylacz|rozjasn|przyciemn|sciemn|przygas)")


def match_named(words: list[str], entities: list[dict]) -> list[str]:
    """Tylko urzadzenia wymienione z nazwy (bez 'wszystko' i ogolnego 'swiatlo')."""
    stems = {stem(w) for w in words}
    out = []
    for e in entities:
        name_stems = [stem(w) for w in norm(e["name"]).split() if len(w) > 1]
        if name_stems and sum(1 for s in name_stems if s in stems) / len(name_stems) >= 0.5:
            out.append(e["id"])
    return out


# Pytania i opowiadanie o stanie to nie polecenia. Dawniej "czy komputer jest wylaczony" i "zapomnialem wylaczyc piekarnik"
# przelaczaly urzadzenie (gniazdka po "czy na pewno?", zarowke od razu; 2026-12-22).
ORDER = re.compile(r"\b(?:wlacz|wylacz|zapal|zgas|zaswiec|odpal|zalacz|gasimy|wlaczyc|wylaczyc|zapalic|zgasic|zaswiecic|odpalic|zalaczyc)\b"
                   r"|\b(?:ustaw|zrob|zmien|daj)\b")
STATE_FORM = re.compile(r"\b(?:wlaczon|wylaczon|zapalon|zgaszon|zaswiecon|zalaczon)\w*")
PAST_FORM = re.compile(r"\b(?:wlaczy|wylaczy|zapali|zgasi|zaswieci|zalaczy|odpali)l\w*")
TALK = re.compile(r"^(?:a |hej )?(?:jak|czemu|dlaczego|kiedy|kto|co|czy (?:warto|mam|mamy|trzeba|powin\w*|moge|mozna|nalezy|oplaca))\b"
                  r"|\b(?:zapomnia\w+|przypomnij\w*|pamieta\w*)\b")


def question(n: str, words: list[str], entities: list[dict]) -> dict | None:
    """Pytanie o stan -> {"kind": "state", "targets"} / {"kind": "status"}; zdanie, ktore nie jest poleceniem ->
    {"kind": "unknown"} (odpowie model); polecenie -> None."""
    state, past = STATE_FORM.search(n), PAST_FORM.search(n)
    if (state or past) and not ORDER.search(n):
        off = (state or past).group(0).startswith(("wylacz", "zgas"))
        if {"co", "ktore", "cos"} & set(words) or ("czy" in words and any(w.startswith(ALL_WORDS) for w in words)):
            return {"kind": "status", "on": False} if off and "czy" not in words else {"kind": "status"}
        if "czy" in words:
            targets = match_targets(words, entities)
            return {"kind": "state", "targets": targets} if targets else {"kind": "unknown"}
        if past or {"jest", "sa", "byl", "byla", "bylo", "juz", "ile", "zostal", "zostalo"} & set(words):
            return {"kind": "unknown"}
    if TALK.search(n) and any(w.startswith(OFF_WORDS + ON_WORDS) for w in words):
        return {"kind": "unknown"}
    return None


# "czy ktos jest w domu", "od kiedy nikogo nie ma": tylko zdania zlozone z tych slow (reszta, np. "czy w domu jest
# cieplo", idzie dalej). Dawniej odpowiadal model i zgadywal po wlaczonych urzadzeniach (2026-12-22).
PRESENCE_WORDS = set("a czy kto ktos ktokolwiek nikt nikogo jest jestem jestesmy sa ma nie mnie nas w domu mieszkaniu dom pusty tam tu teraz "
                     "aktualnie obecnie od kiedy dawna jak dlugo byl byla ostatnio juz jeszcze sprawdz powiedz mi prosze".split())


def is_presence(words: list[str]) -> bool:
    w = set(words)
    return (w <= PRESENCE_WORDS and bool(w & {"czy", "kto", "kiedy", "dlugo", "dawna", "sprawdz", "powiedz"})
            and ({"dom", "pusty"} <= w or (bool(w & {"domu", "mieszkaniu"}) or {"nikogo", "ma"} <= w)
                 and bool(w & {"kto", "ktos", "ktokolwiek", "nikt", "nikogo", "jestem", "jestesmy", "mnie", "nas"})))


def parse(text: str, entities: list[dict]) -> dict:
    n = norm(text)
    words = n.split()
    if not words:
        return {"kind": "silent"}
    if NEGATED.search(n):                   # "nie wlaczaj swiatla" - dawniej je ZAPALALO
        return {"kind": "negated"}
    lst = parse_list(text)
    if lst:
        return lst
    if is_presence(words):
        return {"kind": "presence"}
    if re.search(r"\b(?:raport|podsumowanie)\w*(?: \w+){0,2} tygod\w*|\b(?:tygodniow\w+) (?:raport|podsumowani)\w*", n):
        return {"kind": "report"}
    if re.search(r"\bco (?:teraz )?wymaga(?: teraz)?(?: mojej)? uwagi\b|\bczy (?:w domu |jest |teraz )?(?:wszystko|cos)(?: \w+){0,3} (?:w porzadku|wymaga(?: \w+)? uwagi)\b", n):
        return {"kind": "attention"}
    q = question(n, words, entities)
    if q:
        return q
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

    # "za 10 minut zgas swiatlo", "o 22:30 wylacz komputer", "wlacz swiatlo na 15 minut" - dawniej wykonywalo sie od razu
    if has(OFF_WORDS + ON_WORDS + BRIGHT_WORDS):
        when, rest = parse_when(n)
        if when:
            inner = parse(rest, entities)
            if inner.get("kind") == "lights" and inner.get("targets"):
                if "for" not in when or inner.get("on") is not None or inner.get("brightness"):
                    return dict(inner, when=when)

    if ("co" in words or "ktore" in words) and any(w.startswith(("wlaczon", "zapalon", "dziala")) for w in words):
        return {"kind": "status"}

    color = next((c for k, c in COLORS.items() if has((k,))), None)
    temp = next((t for k, t in TEMPS.items() if has((k,))), None)
    # "ustaw jasnosc na 40 procent" to jasnosc, a nie tryb "Jasno" (zmienial barwe zarowki)
    preset = next((p for k, p in PRESET_WORDS.items() if any(w.startswith(k) and not w.startswith("jasnosc") for w in words)),
                  None) if has(("tryb", "swiatl", "ustaw")) else None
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

    if has(("ustaw", "daj", "zmien")) and has(GENERIC) and parse_number(words) is not None and not has(BRIGHT_WORDS):
        words = words + ["procent"]          # "ustaw swiatlo na 30"
        has = lambda group: any(w.startswith(g) for w in words for g in group)  # noqa: E731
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
            if not targets and not any(w in words for w in ("w", "we", "przy")):     # "ustaw jasnosc na 40 procent"
                targets = intent["targets"] = [e["id"] for e in entities if e["kind"] == "bulb"]
            if targets:
                bulbs = {e["id"] for e in entities if e["kind"] == "bulb"}
                intent["targets"] = [t for t in targets if t in bulbs] or targets
        elif off:
            intent["on"] = False
        else:
            intent["on"] = True
        return intent

    if any(w.startswith("ostrzezen") for w in words) or "imgw" in words or re.search(r"\balert\w* pogod", n):
        return {"kind": "warnings"}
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
