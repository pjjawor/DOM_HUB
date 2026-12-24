"""Asystent DomHub: odpowiedzi o pradzie i kosztach oraz opcjonalny model jezykowy z narzedziami.

Warstwy (od najtanszej):
1. intents.py - lokalne rozpoznawanie polecen (bez internetu, natychmiast, za darmo),
2. Energy - odpowiedzi o mocy i kWh z bazy na Chromebooku; koszty w zlotowkach pyta arkusz Google
   (Chromebook nie liczy zlotowek - zasada projektu),
3. LLM (opcjonalnie) - Claude (API, platne za uzycie) albo Gemini (darmowy limit); oba dostaja te same
   narzedzia (lista urzadzen, przelaczanie, zuzycie, koszty, minutnik) i same decyduja, co wywolac.
   Gemini: function calling w generateContent; tresc odpowiedzi modelu (z thoughtSignature) wraca do
   modelu bez zmian, odpowiedzi narzedzi niosa id wywolania - wymagane przez modele Gemini 3.x.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta

from aiohttp import ClientTimeout

log = logging.getLogger("domhub.assistant")

ASSISTANT_DEFAULTS = {
    "provider": "auto",            # auto | local | claude | gemini
    "route": "local_first",        # local_first = proste polecenia lokalnie, reszta model | llm_only = wszystko model
    "claude_api_key": "",
    "claude_model": "claude-haiku-5-5",
    "claude_url": "https://api.anthropic.com/v1/messages",
    "interim_seconds": 1.8,        # po tym czasie bez odpowiedzi: "Chwileczke, sprawdzam."
    "max_tool_rounds": 4,
    "gemini_url": "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
}

GEMINI_KEEP = {"type", "description", "properties", "required", "enum", "items", "minimum", "maximum"}

PERIOD_NAMES = {"now": "teraz", "today": "dzisiaj", "yesterday": "wczoraj", "week": "w tym tygodniu",
                "last_week": "w zeszłym tygodniu", "month": "w tym miesiącu",
                "last_month": "w zeszłym miesiącu", "year": "w tym roku"}


def period_range(period: str, now: datetime) -> tuple[int, int]:
    """Zakres [od, do) w sekundach UTC dla okresu w czasie lokalnym (now ze strefa)."""
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "yesterday":
        a, b = day - timedelta(days=1), day
    elif period == "week":
        a, b = day - timedelta(days=day.weekday()), now
    elif period == "last_week":
        b = day - timedelta(days=day.weekday())
        a = b - timedelta(days=7)
    elif period == "month":
        a, b = day.replace(day=1), now
    elif period == "last_month":
        b = day.replace(day=1)
        a = (b - timedelta(days=1)).replace(day=1)
    elif period == "year":
        a, b = day.replace(month=1, day=1), now
    else:
        a, b = day, now
    # przejscia czasu (marzec/pazdziernik): zakresy w strefie, wiec timestamp() jest poprawny
    return int(a.timestamp()), int(b.timestamp())


def plural(n: float, one: str, few: str, many: str, frac: str) -> str:
    if abs(n - round(n)) > 1e-9:
        return frac
    n = int(round(n))
    if n == 1:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def num(x: float, d: int = 1) -> str:
    v = round(x, d)
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return f"{v:.{d}f}".rstrip("0").replace(".", ",")


def say_kwh(kwh: float) -> str:
    d = 2 if kwh < 1 else 1
    v = round(kwh, d)
    return f"{num(v, d)} {plural(v, 'kilowatogodzina', 'kilowatogodziny', 'kilowatogodzin', 'kilowatogodziny')}"


def say_watts(w: float) -> str:
    v = round(w) if w >= 10 else round(w, 1)
    return f"{num(v, 1)} {plural(v, 'wat', 'waty', 'watów', 'wata')}"


def say_money(zl: float) -> str:
    gr_total = int(round(zl * 100))
    z, g = divmod(gr_total, 100)
    parts = []
    if z or not g:
        parts.append(f"{z} {plural(z, 'złoty', 'złote', 'złotych', 'złotych')}")
    if g:
        parts.append(f"{g} {plural(g, 'grosz', 'grosze', 'groszy', 'groszy')}")
    return " i ".join(parts)


class Energy:
    """Odpowiedzi o pradzie. collector = energy.EnergyCollector (moze byc None)."""

    def __init__(self, collector, tz, uid_map: dict[str, str] | None = None):
        self.c = collector
        self.tz = tz
        self.uid_map = uid_map or {}       # encja panelu -> id w bazie pradu (Shelly, szacunki zarowek)

    def _uids(self, entity_ids: list[str]) -> list[str]:
        return [self.uid_map.get(e) or f"tuya:{e.split(':', 1)[0]}" for e in entity_ids]

    async def power(self, entity_ids: list[str]) -> dict:
        live = {k: v for k, v in self.c.live.items() if v["ok"]}
        uids = self._uids(entity_ids)
        rows = [v for k, v in live.items() if not uids or k in uids]
        return {"power_w": round(sum(v["power_w"] or 0 for v in rows), 1),
                "devices": [{"name": v["name"], "power_w": v["power_w"]} for v in rows]}

    async def kwh(self, entity_ids: list[str], period: str) -> dict:
        frm, to = period_range(period, datetime.now(self.tz))
        per = await self.c.energy_between(frm, to)
        uids = self._uids(entity_ids)
        rows = [d for d in per if not uids or d["id"] in uids]
        return {"kwh": round(sum(d["kwh"] for d in rows), 3), "from": frm, "to": to,
                "devices": sorted(rows, key=lambda d: -d["kwh"])}

    async def cost(self, entity_ids: list[str], period: str) -> dict:
        frm, to = period_range(period, datetime.now(self.tz))
        return await self.c.sheet_cost(frm, to, self._uids(entity_ids))

    async def answer(self, intent: dict, names: dict[str, str]) -> str:
        """Odpowiedz na glos na intencje 'energy' z intents.parse."""
        if not self.c:
            return "Pomiar prądu jest wyłączony."
        targets, period = intent.get("targets") or [], intent.get("period", "today")
        who = ", ".join(names.get(t, t) for t in targets)
        when = PERIOD_NAMES.get(period, "")
        if intent["metric"] == "power":
            r = await self.power(targets)
            if targets and not r["devices"]:
                return f"Nie mam teraz odczytu z urządzenia {who}."
            return f"{who or 'Wszystkie urządzenia'} {'pobiera' if len(targets) == 1 else 'pobierają'} teraz {say_watts(r['power_w'])}."
        if intent["metric"] == "kwh":
            r = await self.kwh(targets, period)
            if targets:
                return f"{who} {when} zużył{'a' if who.lower().endswith('a') else ''} {say_kwh(r['kwh'])}."
            top = r["devices"][0] if r["devices"] else None
            extra = f" Najwięcej {top['name']}: {say_kwh(top['kwh'])}." if top and r["kwh"] > 0 else ""
            return f"{when.capitalize()} zużycie wynosi {say_kwh(r['kwh'])}.{extra}"
        r = await self.cost(targets, period)
        if not r.get("ok"):
            k = await self.kwh(targets, period)
            return (f"Nie mogę sprawdzić kosztu w arkuszu: {r.get('error', 'brak połączenia')}. "
                    f"Zużycie {when}: {say_kwh(k['kwh'])}.")
        if r.get("bez_stawki"):
            note = " Część godzin nie ma stawki w cenniku, więc koszt jest zaniżony."
        else:
            note = ""
        subject = f"{who} kosztował{'a' if who.lower().endswith('a') else ''}" if targets else "Prąd kosztował"
        return f"{subject} {when} {say_money(r['zl'])}, zużycie {say_kwh(r['kwh'])}.{note}"


# --- model jezykowy z narzedziami -------------------------------------------------------
TOOLS = [
    {"name": "lista_urzadzen", "description": "Lista urządzeń: id, nazwa, pokój, rodzaj, stan, moc w W.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "ustaw_urzadzenie",
     "description": "Włącza/wyłącza urządzenie albo ustawia światło. Zablokowanych urządzeń nie da się zmienić. "
                    "Gdy wynik ma wymaga_potwierdzenia, NIE ponawiaj sam: zapytaj użytkownika jednym zdaniem "
                    "zakończonym znakiem zapytania (np. Czy na pewno włączyć piekarnik?) - DomHub wykona to "
                    "dopiero po jego „tak”.",
     "input_schema": {"type": "object", "properties": {
         "id": {"type": "string"}, "on": {"type": "boolean"},
         "brightness": {"type": "integer", "minimum": 1, "maximum": 100},
         "temp": {"type": "integer", "minimum": 0, "maximum": 100, "description": "barwa: 0 ciepła, 100 zimna"},
         "color": {"type": "string", "description": "kolor #rrggbb"},
         "za_minut": {"type": "integer", "minimum": 1, "maximum": 1440, "description": "wykonaj dopiero za tyle minut"},
         "o_godzinie": {"type": "string", "description": "wykonaj o tej godzinie, HH:MM"}}, "required": ["id"]}},
    {"name": "uruchom_scene", "description": "Uruchamia scenę domu (zestaw akcji), np. Dobranoc, Film. Nazwy scen są w kontekście.",
     "input_schema": {"type": "object", "properties": {"nazwa": {"type": "string"}}, "required": ["nazwa"]}},
    {"name": "lista", "description": "Lista zakupów albo zadań: dodaj, pokaż, skreśl, wyczyść.",
     "input_schema": {"type": "object", "properties": {
         "operacja": {"type": "string", "enum": ["dodaj", "pokaz", "skresl", "wyczysc"]},
         "lista": {"type": "string", "enum": ["zakupy", "zadania"]},
         "pozycje": {"type": "array", "items": {"type": "string"}}}, "required": ["operacja"]}},
    {"name": "zuzycie_pradu", "description": "Zużycie energii w kWh za okres; bez ids = wszystkie urządzenia.",
     "input_schema": {"type": "object", "properties": {
         "ids": {"type": "array", "items": {"type": "string"}},
         "okres": {"type": "string", "enum": list(PERIOD_NAMES)}}, "required": ["okres"]}},
    {"name": "koszt_pradu",
     "description": "Koszt w złotówkach z arkusza Google (cennik) za okres; wolniejsze (kilka sekund).",
     "input_schema": {"type": "object", "properties": {
         "ids": {"type": "array", "items": {"type": "string"}},
         "okres": {"type": "string", "enum": list(PERIOD_NAMES)}}, "required": ["okres"]}},
    {"name": "minutnik", "description": "Uruchamia minutnik na panelu.",
     "input_schema": {"type": "object", "properties": {
         "sekundy": {"type": "integer", "minimum": 1}, "nazwa": {"type": "string"}}, "required": ["sekundy"]}},
]

SYSTEM = ("Jesteś Mochi, asystentką głosową domowego panelu DomHub w Poznaniu. Odpowiadasz po polsku, krótko "
          "(1-2 zdania, najwyżej 3), naturalnie i ciepło, bez formatowania, list i emoji, bo odpowiedź zostanie "
          "przeczytana na głos. Liczby mów przyjaźnie (np. 3,2 kilowatogodziny, 12 złotych i 40 groszy). "
          "Do sterowania urządzeniami i do danych o prądzie zawsze używaj narzędzi; nie zgaduj liczb ani stanów. "
          "Id urządzeń są w kontekście poniżej, więc nie musisz wołać lista_urzadzen, żeby coś przełączyć. "
          "'Wszystkie światła' to tylko żarówki, nigdy gniazdka. Koszty w złotówkach bierz tylko z narzędzia "
          "koszt_pradu. Nie przełączaj urządzeń, o które nikt nie prosił. Na pytania ogólne (np. co zjeść na obiad, "
          "przepis, porada) odpowiadaj sam, konkretnie: zaproponuj 1-2 pomysły i ewentualnie dopytaj jednym zdaniem. "
          "Pytanie zostało rozpoznane z mowy, więc może mieć przekręcone słowa: dopasuj je do nazw urządzeń "
          "z listy (np. „lodówka” = LODÓWKA). Gdy polecenie jest niejasne albo nie pasuje do żadnego urządzenia, "
          "zapytaj krótko, o co chodzi, zamiast zgadywać.")

# Silnik "Jedno zapytanie": model dostaje nagranie zamiast tekstu
AUDIO_INSTR = ("[Nagranie głosu z mikrofonu]\nW nagraniu ktoś mówi do Ciebie po polsku — zwykle po słowie wywołującym "
               "„Hej Mochi” (w dalszej rozmowie bez niego). To, co słychać PRZED słowem wywołującym, rozmowy w tle "
               "i telewizor ignoruj. Odpowiedź ZAWSZE (także po użyciu narzędzi) zacznij od osobnej pierwszej linii "
               "„Usłyszałam: <dokładnie to, co powiedziała osoba, bez słowa wywołującego>”, a od następnej linii "
               "odpowiadaj. Jeśli nikt nic do Ciebie nie mówi albo nie da się tego zrozumieć, nie używaj narzędzi "
               "i odpowiedz tylko: Usłyszałam: (nic)")
HEARD_RX = re.compile(r"^\s*[\"„*]*\s*usłyszał[ae]m\s*[:：-]\s*(.*)$", re.I)


def split_heard(text: str) -> tuple[str, str]:
    """'Usłyszałam: zgaś światło\nGotowe.' -> ('zgaś światło', 'Gotowe.'). Bez tej linii: ('', caly tekst)."""
    lines = str(text or "").strip().splitlines()
    if not lines:
        return "", ""
    m = HEARD_RX.match(lines[0])
    if not m:
        return "", str(text).strip()
    heard = m.group(1).strip().strip('"„”“*').strip()
    rest = "\n".join(lines[1:]).strip()
    if re.fullmatch(r"[\[(]?\s*(nic|cisza|brak|-)?\s*[\])]?\.?", heard, re.I):
        heard = ""
    if not rest and heard and len(lines) == 1:
        # model wszystko w jednej linii: "Usłyszałam: zgaś światło. Gotowe." - nie rozdzielamy na sile
        return heard, ""
    return heard, rest


def gemini_schema(schema: dict) -> dict:
    """JSON Schema narzedzia -> podzbior OpenAPI akceptowany przez Gemini (functionDeclarations)."""
    out = {k: v for k, v in schema.items() if k in GEMINI_KEEP}
    if "properties" in out:
        out["properties"] = {k: gemini_schema(v) for k, v in out["properties"].items()}
    if "items" in out:
        out["items"] = gemini_schema(out["items"])
    return out


def gemini_tools(blocking: bool = False) -> list[dict]:
    """blocking=True (Live API): rozmowa czeka na wynik narzedzia, zamiast mowic dalej (NON_BLOCKING to domyslne
    zachowanie gemini-live-1 - model zaczalby odpowiadac, zanim przyjdzie zuzycie pradu)."""
    decls = []
    for t in TOOLS:
        d = {"name": t["name"], "description": t["description"]}
        if t["input_schema"].get("properties"):   # pusty obiekt parametrow Gemini odrzuca
            d["parameters"] = gemini_schema(t["input_schema"])
        if blocking:
            d["behavior"] = "BLOCKING"
        decls.append(d)
    return [{"functionDeclarations": decls}]


def clean_args(name: str, args: dict) -> dict:
    """Modele potrafia podac 40.0 zamiast 40 albo liczbe jako tekst - ujednolicenie przed wykonaniem."""
    args = dict(args or {})
    for k in ("brightness", "temp", "sekundy", "za_minut"):
        if k in args and args[k] is not None:
            try:
                args[k] = int(round(float(args[k])))
            except (TypeError, ValueError):
                args.pop(k)
    if "on" in args and isinstance(args["on"], str):
        args["on"] = args["on"].strip().lower() in ("true", "1", "tak", "on")
    if "ids" in args and isinstance(args["ids"], str):
        args["ids"] = [args["ids"]]
    return args


class LLM:
    """Claude (tool use) albo Gemini. tools_impl: async fn(name, args) -> dict."""

    def __init__(self, cfg: dict, gemini_cfg: dict, session_getter, tools_impl, interim=None):
        self.cfg, self.gemini = cfg, gemini_cfg
        self.session = session_getter
        self.tools = tools_impl
        self.interim = interim       # async fn(text) - powiedz "chwileczke" przed wolnym narzedziem
        self.history: list = []
        self.last_failed = False     # model nie odpowiedzial (internet, limit, klucz) - Hub uzywa wtedy polecen lokalnych

    def provider(self) -> str:
        p = self.cfg.get("provider", "auto")
        if p == "auto":
            if self.cfg.get("claude_api_key"):
                return "claude"
            return "gemini" if self.gemini.get("api_key") else "local"
        return p

    async def ask(self, text: str, context: str) -> str:
        """Odpowiedz modelu. last_failed = True, gdy model nie odpowiedzial (internet, limit, klucz, blad)."""
        self.last_failed = False
        prov = self.provider()
        try:
            if prov == "claude" and self.cfg.get("claude_api_key"):
                return await self._claude(text, context)
            if prov == "gemini" and self.gemini.get("api_key"):
                return await self._gemini(text, context)
        except Exception as exc:  # noqa: BLE001  (brak internetu, zla odpowiedz)
            log.error("Model %s: %s", prov, exc)
            self.last_failed = True
            return "Nie udało się połączyć z asystentem. Sprawdź internet."
        self.last_failed = True
        return ""

    def audio_ok(self) -> bool:
        """Czy da sie wyslac nagranie prosto do modelu (tylko Gemini - API Claude nie przyjmuje dzwieku)."""
        return self.provider() == "gemini" and bool(self.gemini.get("api_key"))

    async def ask_audio(self, wav_b64: str, context: str) -> tuple[str, str]:
        """Silnik "Jedno zapytanie": nagranie + narzedzia w jednym zapytaniu. Zwraca (uslyszane, odpowiedz).
        last_failed jak w ask(). Puste uslyszane i pusta odpowiedz = nikt nic nie powiedzial."""
        self.last_failed = False
        if not self.audio_ok():
            self.last_failed = True
            return "", ""
        parts = [{"inlineData": {"mimeType": "audio/wav", "data": wav_b64}}, {"text": AUDIO_INSTR}]
        try:
            raw = await self._gemini("", context, user_parts=parts, remember=False)
        except Exception as exc:  # noqa: BLE001
            log.error("Gemini (nagranie): %s", exc)
            self.last_failed = True
            return "", "Nie udało się połączyć z asystentem. Sprawdź internet."
        if self.last_failed:
            return "", raw
        heard, reply = split_heard(raw)
        if heard or reply:
            self._remember(heard or "(nagranie)", reply)
        return heard, reply

    async def _tool(self, name: str, args: dict) -> dict:
        if name == "koszt_pradu" and self.interim:
            await self.interim("Chwileczkę, sprawdzam koszty w arkuszu.")
        return await self.tools(name, clean_args(name, args))

    def _remember(self, text: str, final: str):
        self.history = (self.history + [{"role": "user", "content": text},
                                        {"role": "assistant", "content": final or "…"}])[-6:]

    async def _gemini(self, text: str, context: str, user_parts=None, remember: bool = True) -> str:
        g = self.gemini
        url = self.cfg["gemini_url"].format(model=g.get("model") or "gemini-3.1-flash-lite")
        contents = [{"role": "model" if h["role"] == "assistant" else "user", "parts": [{"text": h["content"]}]}
                    for h in self.history[-6:]]
        contents.append({"role": "user", "parts": user_parts or [{"text": text}]})
        final = ""
        for _ in range(int(self.cfg["max_tool_rounds"]) + 1):
            body = {"systemInstruction": {"parts": [{"text": SYSTEM + "\n" + context}]},
                    "contents": contents, "tools": gemini_tools(),
                    "toolConfig": {"functionCallingConfig": {"mode": "AUTO"}},
                    "generationConfig": {"maxOutputTokens": 600}}
            try:
                async with self.session().post(url, json=body, headers={"x-goog-api-key": g["api_key"]},
                                               timeout=ClientTimeout(total=30)) as r:
                    raw = await r.text()
                    status = r.status
            except Exception as exc:  # noqa: BLE001
                log.error("Gemini: %s", exc)
                self.last_failed = True
                return "Nie udało się połączyć z Gemini. Sprawdź internet."
            if status == 429:
                log.warning("Gemini 429: %s", raw[:300])
                self.last_failed = True
                return "Skończył się dzisiejszy darmowy limit Gemini. Proste polecenia dalej działają bez internetu."
            if status in (401, 403):
                log.error("Gemini HTTP %s: %s", status, raw[:300])
                self.last_failed = True
                return "Gemini odrzuca klucz. Sprawdź go poleceniem hubctl gemini-key."
            if status != 200:
                log.error("Gemini HTTP %s: %s", status, raw[:600])
                self.last_failed = True
                return "Gemini zwróciło błąd. Szczegóły są w logach."
            data = json.loads(raw)
            cand = (data.get("candidates") or [{}])[0]
            content = cand.get("content") or {}
            parts = content.get("parts") or []
            final = " ".join(p.get("text", "") for p in parts
                             if p.get("text") and not p.get("thought")).strip()
            calls = [p["functionCall"] for p in parts if isinstance(p.get("functionCall"), dict)]
            if not calls:
                if not final and cand.get("finishReason") not in (None, "STOP", "MAX_TOKENS"):
                    final = "Na to nie mogę odpowiedzieć."
                break
            # tresc modelu wraca bez zmian (thoughtSignature!), potem jedna odpowiedz na kazde wywolanie
            contents.append({"role": "model", "parts": parts})
            responses = []
            for c in calls:
                try:
                    out = await self._tool(c.get("name", ""), c.get("args") or {})
                except Exception as exc:  # noqa: BLE001
                    out = {"blad": str(exc)}
                fr = {"name": c.get("name", ""), "response": out if isinstance(out, dict) else {"wynik": out}}
                if c.get("id"):
                    fr["id"] = c["id"]
                responses.append({"functionResponse": fr})
            contents.append({"role": "user", "parts": responses})
        if remember:
            self._remember(text, final)
        return final

    async def _claude(self, text: str, context: str) -> str:
        messages = self.history[-6:] + [{"role": "user", "content": text}]
        headers = {"x-api-key": self.cfg["claude_api_key"], "anthropic-version": "2023-06-01",
                   "content-type": "application/json"}
        final = ""
        for _ in range(int(self.cfg["max_tool_rounds"]) + 1):
            body = {"model": self.cfg["claude_model"], "max_tokens": 400,
                    "system": SYSTEM + "\n" + context, "tools": TOOLS, "messages": messages}
            async with self.session().post(self.cfg["claude_url"], json=body, headers=headers,
                                           timeout=ClientTimeout(total=30)) as r:
                raw = await r.text()
                if r.status != 200:
                    log.error("Claude HTTP %s: %s", r.status, raw[:400])
                    self.last_failed = True
                    return "Claude zwrócił błąd. Szczegóły są w logach."
            data = json.loads(raw)
            content = data.get("content", [])
            final = " ".join(b.get("text", "") for b in content if b.get("type") == "text").strip()
            calls = [b for b in content if b.get("type") == "tool_use"]
            if data.get("stop_reason") != "tool_use" or not calls:
                break
            messages.append({"role": "assistant", "content": content})
            results = []
            for c in calls:
                try:
                    out = await self._tool(c["name"], c.get("input") or {})
                    results.append({"type": "tool_result", "tool_use_id": c["id"],
                                    "content": json.dumps(out, ensure_ascii=False)})
                except Exception as exc:  # noqa: BLE001
                    results.append({"type": "tool_result", "tool_use_id": c["id"], "is_error": True,
                                    "content": str(exc)})
            messages.append({"role": "user", "content": results})
        self._remember(text, final)
        return final
