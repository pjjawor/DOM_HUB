"""Pasek stanu panelu: jedno miejsce, ktore mowi, co dziala, a co nie (state.status).

Kazda pozycja: {"id", "level", "label", "value", "detail", "fix", "go"}
- level: ok (zielony, dziala) | warn (zolty, dziala gorzej albo zapasowo) | bad (czerwony, nie dziala) |
  off (szary, wylaczone albo nieustawione - to nie blad) | busy (niebieski, wlasnie cos robi)
- value: krotko na pasek; detail: pelne zdanie do okna "Stan systemu"; fix: co zrobic (gdy nie ok);
  go: ktory ekran ustawien otworzyc (nazwa z panelu: assistant, voice, tuya, devices, cmds, update, screen).
Teksty sa dla ludzi (z ogonkami), logika bez zaleznosci od panelu - test: tests/test_status.py.
"""
from __future__ import annotations

import time

ENGINE_SHORT = {"transcribe": "Gemini · przepisanie", "audio": "Gemini · jedno zapytanie",
                "live": "Gemini Live", "local": "Vosk · lokalnie"}
ENGINE_TINY = {"transcribe": "Gemini", "audio": "Gemini (1 zapytanie)", "live": "Gemini Live", "local": "Vosk lokalnie"}
ENGINE_LONG = {"transcribe": "Przepisanie + asystent: nagranie przepisuje Gemini Transcribe, tekst dostaje asystent",
               "audio": "Jedno zapytanie: nagranie idzie od razu do Gemini razem z narzędziami",
               "live": "Rozmowa na żywo: Gemini Live słucha na bieżąco i odpowiada własnym głosem",
               "local": "Tylko lokalnie: Vosk na DomHubie zamienia mowę na tekst, parser wykonuje polecenia"}
ORDER = {"bad": 0, "warn": 1, "busy": 2, "ok": 3, "off": 4}


def ago(ts, now=None) -> str:
    if not ts:
        return ""
    s = max(0, int((now or time.time()) - ts))
    if s < 90:
        return "przed chwilą"
    m = s // 60
    if m < 60:
        return f"{m} min temu"
    h = m // 60
    return f"{h} godz. temu" if h < 48 else f"{h // 24} dni temu"


def item(id_, level, label, value, detail="", fix="", go="", short=""):
    """short: krotki tekst na pasek (1366 px musi pomiescic 6 pozycji); value: pelniej, do okna szczegolow."""
    return {"id": id_, "level": level, "label": label, "value": value, "short": short or value, "detail": detail,
            "fix": fix, "go": go}


def network(h: dict) -> dict:
    net = h.get("net") or {}
    inet = h.get("internet", "unknown")
    kind = net.get("type")
    name = ("Wi-Fi „" + net["ssid"] + "”") if kind == "wifi" and net.get("ssid") else \
        "Wi-Fi" if kind == "wifi" else "kabel" if kind == "ethernet" else ""
    kind_s = "Wi-Fi" if kind == "wifi" else "kabel"
    sig = net.get("signal")
    sig_t = f" · sygnał {sig}%" if sig is not None else ""
    if inet == "unknown":
        return item("net", "off", "Internet", "sprawdzam…", "Pierwsze sprawdzenie połączenia trwa kilka sekund.")
    if kind == "none":
        return item("net", "bad", "Internet", "brak sieci",
                    "DomHub nie jest połączony ani z Wi-Fi, ani kablem.",
                    "Sprawdź router i zasięg. Światła i gniazdka też wymagają sieci domowej. "
                    "Przez SSH: hubctl diag.", "cmds")
    since = ago(h.get("since"))
    if inet == "down":
        return item("net", "bad", "Internet", f"{name}: brak internetu",
                    f"Sieć domowa działa ({name}{sig_t}), ale nie ma połączenia z internetem (od {since or 'teraz'}). "
                    "Światła, gniazdka i pomiar prądu działają dalej lokalnie; dane do arkusza poczekają.",
                    "Mochi rozumie teraz tylko proste polecenia (Vosk). Sprawdź router albo dostawcę internetu.",
                    short=f"{kind_s}, bez internetu")
    if inet == "dns":
        return item("net", "warn", "Internet", f"{name}: błąd DNS",
                    "Internet jest, ale nazwy serwerów (DNS) się nie rozwiązują — Gemini, pogoda i arkusz nie zadziałają.",
                    "Zrestartuj router. Gdy nie pomoże: Komendy → Diagnostyka.", "cmds", short="błąd DNS")
    ms = h.get("ms")
    ms_t = f" · {ms} ms" if ms is not None else ""
    pct = f" {sig}%" if sig is not None else ""
    if kind == "wifi" and sig is not None and sig < 35:
        return item("net", "warn", "Internet", f"{name} · słaby sygnał {sig}%",
                    f"Internet działa{ms_t}, ale sygnał Wi-Fi jest słaby ({net.get('dbm')} dBm) — "
                    "gniazdka i Gemini mogą odpowiadać z opóźnieniem.",
                    "Przestaw router albo DomHub bliżej, ewentualnie wzmacniacz Wi-Fi.", short=f"słabe Wi-Fi{pct}")
    return item("net", "ok", "Internet", f"{name}{sig_t}",
                f"Połączenie działa ({name}{sig_t}{ms_t}, interfejs {net.get('iface') or '?'}).",
                short=f"{kind_s}{pct}")


def devices(ents: list[dict], demo: bool) -> dict:
    if demo:
        return item("dev", "warn", "Urządzenia", "tryb demo",
                    "DomHub nie ma pliku z kluczami Tuya (devices.json), pokazuje udawane urządzenia.",
                    "Ustawienia → Dodaj urządzenia.", "tuya")
    if not ents:
        return item("dev", "off", "Urządzenia", "brak urządzeń", "Nie dodano jeszcze żadnych urządzeń.",
                    "Ustawienia → Dodaj urządzenia.", "tuya", short="brak")
    bad_key = [e["name"] for e in ents if e.get("key_error")]
    off = [e["name"] for e in ents if not e.get("online") and not e.get("key_error")]
    n, on = len(ents), sum(1 for e in ents if e.get("online"))
    brand = "Razem" if any(e.get("brand") for e in ents) else "Tuya"      # sa tez Shelly/WiZ/WLED/Tasmota
    val = f"{brand} {on}/{n} odpowiada"
    if bad_key:
        return item("dev", "bad", "Urządzenia", f"zły klucz: {', '.join(bad_key)}",
                    f"{', '.join(bad_key)} nie przyjmuje klucza — zwykle po ponownym sparowaniu w aplikacji.",
                    "Ustawienia → Dodaj urządzenia → Napraw.", "tuya", short=f"zły klucz ({len(bad_key)})")
    if on == 0:
        return item("dev", "bad", "Urządzenia", f"{brand} 0/{n} odpowiada",
                    "Żadne urządzenie nie odpowiada w sieci domowej.",
                    "Sprawdź Wi-Fi 2,4 GHz na routerze; czy DomHub jest w tej samej sieci.", "cmds", short=f"{brand} 0/{n}")
    if off:
        return item("dev", "warn", "Urządzenia", val,
                    f"Nie odpowiada: {', '.join(off)}. Pozostałe sterowane lokalnie, bez chmury.",
                    "Zwykle to wyłączona listwa albo brak prądu w gniazdku. DomHub sam je znajdzie po włączeniu.",
                    "devices", short=f"{brand} {on}/{n}")
    return item("dev", "ok", "Urządzenia", val,
                f"Wszystkie {n} odpowiadają. Sterowanie lokalne (sieć domowa), bez chmury Tuya.", short=f"{brand} {on}/{n}")


def engine_reason(hub, chosen: str, now: str, inet: str) -> tuple[str, str]:
    """(krotko na pasek, pelne zdanie) - dlaczego dziala inny silnik niz wybrany (puste, gdy ten sam)."""
    if chosen == now:
        return "", ""
    t = time.time()
    if not hub.cfg["gemini"].get("api_key"):
        return "brak klucza", "brak klucza Gemini (przez SSH: hubctl gemini-key)"
    if inet in ("down", "dns"):
        return "brak internetu", "brak internetu"
    if hub.confirm.waiting:
        return "czeka na „tak”", "czeka na „tak” albo „nie” (potwierdzenie przełączenia)"
    if chosen == "live" and t < hub.voice.live_block_until:
        return "Live nie działa", "Gemini Live chwilowo nie działa" + (f" ({hub.voice.live_error})" if hub.voice.live_error else "")
    if t < hub.stt.block_until:
        err = hub.stt.stats.get("last_error") or "błąd albo limit"
        return "przerwa po błędzie", f"przerwa po błędzie Gemini, jeszcze {int(hub.stt.block_until - t)} s ({err})"
    if chosen == "audio" and not hub.llm.audio_ok():
        return "asystent bez dźwięku", "asystent (Claude) nie przyjmuje nagrań"
    if chosen in ("audio", "live") and t < hub.voice.audio_block_until:
        return "przerwa po błędzie", "chwilowa przerwa po błędzie"
    return "zapas", "zapasowy silnik"


def voice(hub, inet: str) -> dict:
    chosen = hub.voice.engine()
    now = hub.voice.engine_now("phone")
    st = hub.voice.state.get("state", "off")
    route = hub.cfg["assistant"].get("route", "local_first")
    prov = hub.llm.provider()
    who = {"gemini": "Gemini", "claude": "Claude"}.get(prov, "")
    answers = ("odpowiada parser lokalny (bez modelu)" if not who or now == "local" else
               f"wszystko odpowiada {who}" if route == "llm_only" or now in ("audio", "live") else
               f"proste polecenia lokalnie, pytania: {who}")
    busy = {"listening": "słucha…", "thinking": "myśli…", "speaking": "mówi…"}.get(st)
    detail = f"{ENGINE_LONG[now]}. {answers[0].upper() + answers[1:]}."
    if busy:
        return item("voice", "busy", "Mochi", f"{busy} ({ENGINE_SHORT[now]})", detail, go="assistant",
                    short=f"{busy} {ENGINE_TINY[now]}")
    if chosen == now:
        level = "ok"
        val = ENGINE_SHORT[now] + (" (wybrane)" if now == "local" else "")
        return item("voice", level, "Mochi", val, detail, go="assistant", short=ENGINE_TINY[now])
    short, why = engine_reason(hub, chosen, now, inet)
    if short.startswith("czeka"):
        return item("voice", "busy", "Mochi", f"{ENGINE_SHORT[now]} · {short}", detail, go="assistant",
                    short="czeka na „tak”")
    return item("voice", "warn", "Mochi", f"{ENGINE_SHORT[now]} ({short})",
                f"Wybrany sposób: {ENGINE_LONG[chosen]}. Teraz działa zapasowy: {ENGINE_LONG[now]} — powód: {why}.",
                "Gdy powód zniknie (internet, klucz, przerwa po błędzie), DomHub sam wróci do wybranego.",
                "assistant", short=f"{ENGINE_TINY[now].split()[0]} ({short})")


def listening(hub) -> dict:
    phones = len(hub.phones.listening)
    v = hub.cfg["voice"]
    home = bool(hub.voice.listener)
    silent = hub.voice.mic_silent()
    words = ", ".join("„" + w.title() + "”" for w in (hub.voice.wake_words() or [])[:2]) or "„Hej Mochi”"
    parts = []
    if phones:
        parts.append("telefon" + (f" ×{phones}" if phones > 1 else ""))
    if home and not silent:
        parts.append("mikrofon DomHuba")
    if parts:
        extra = " Mikrofon DomHuba od kilku minut nic nie słyszy." if home and silent else ""
        return item("listen", "ok", "Nasłuch", " + ".join(parts),
                    f"Na {words} czeka: {' i '.join(parts)}.{extra}", go="voice",
                    short=" + ".join(p.replace("mikrofon DomHuba", "DomHub") for p in parts))
    if home and silent:
        return item("listen", "warn", "Nasłuch", "mikrofon DomHuba nic nie słyszy",
                    "Mikrofon DomHuba jest włączony, ale od kilku minut nie słyszy żadnego dźwięku (zepsuty albo wyciszony).",
                    "Mów przez telefon (DomHub → Mochi → Nasłuch) albo podłącz mikrofon USB; nieużywany mikrofon wyłącz "
                    "w Ustawienia → Słowa budzące i mikrofon.", "voice", short="mikrofon głuchy")
    why = hub.voice.state.get("error") if v.get("enabled") else ""
    return item("listen", "off", "Nasłuch", "nikt nie czeka na „Hej Mochi”",
                "Żaden telefon nie ma włączonego nasłuchu" + (f", a mikrofon DomHuba: {why}" if why else
                                                            ", mikrofon DomHuba jest wyłączony") + ".",
                "Na telefonie otwórz DomHub → karta Mochi → włącz „Nasłuch „Hej Mochi””. Możesz też pisać polecenia.",
                "voice", short="wyłączony")


def sheet(e: dict | None) -> dict:
    if e is None:
        return item("sheet", "off", "Arkusz", "kolektor wyłączony", "Pomiar prądu jest wyłączony w konfiguracji.",
                    "Przez SSH: hubctl edit, sekcja [energy].", "cmds", short="wyłączony")
    if e.get("disk_low"):
        return item("sheet", "bad", "Arkusz", "mało miejsca na dysku",
                    "Na Chromebooku kończy się miejsce — pomiary mogą przestać się zapisywać.",
                    "Komendy → Diagnostyka; ewentualnie ustaw samples_keep_days.", "cmds", short="pełny dysk")
    if not e.get("sheet_set"):
        return item("sheet", "off", "Arkusz", "nieustawiony",
                    "Pomiary zapisują się na Chromebooku, ale nie trafiają do Arkusza Google.",
                    "Przez SSH: hubctl sheet-setup (opis w sheets/README.md).")
    last = ago(e.get("sheet_last_ok"))
    pend = int(e.get("pending") or 0)
    if not e.get("sheet_ok"):
        return item("sheet", "bad", "Arkusz", "błąd wysyłki" + (f" · czeka {pend}" if pend else ""),
                    f"Ostatnia udana wysyłka: {last or 'brak'}. Błąd: {e.get('sheet_error') or '?'}. "
                    "Nic nie ginie — dane czekają na Chromebooku i pójdą, gdy arkusz zacznie przyjmować.",
                    "Sprawdź internet i wdrożenie skryptu w arkuszu (Wdróż → Nowa wersja).", "cmds", short="błąd wysyłki")
    return item("sheet", "ok", "Arkusz", f"wysłano {last}" if last else "gotowy",
                "Godzinowe dane zużycia trafiają do Arkusza Google" + (f" (ostatnio {last})" if last else "") +
                (f"; czeka {pend} przedziałów do wysłania." if pend else "."), short=last or "gotowy")


def system(st: dict) -> dict:
    u = st.get("update") or {}
    ver = st.get("version") or "?"
    if u.get("runner") == "error":
        return item("sys", "bad", "System", "aktualizacja nieudana",
                    "Ostatnia aktualizacja się nie udała; działa poprzednia wersja.", "Ustawienia → Aktualizacje.",
                    "update", short="błąd aktualizacji")
    if u.get("available"):
        return item("sys", "warn", "System", f"jest nowa wersja (masz {ver})",
                    "Na GitHubie jest nowsza wersja DomHuba.", "Ustawienia → Aktualizacje → Aktualizuj teraz.", "update",
                    short="nowa wersja")
    return item("sys", "ok", "System", f"wersja {ver}", f"DomHub w wersji {ver}, adres {st.get('ip') or '?'}.")


def build(hub, st: dict) -> dict:
    h = hub.health.state
    inet = h.get("internet", "unknown")
    items = [network(h), devices(st.get("devices") or [], bool(st.get("demo"))), voice(hub, inet),
             listening(hub), sheet(st.get("energy")), system(st)]
    worst = min((i["level"] for i in items if i["level"] in ("bad", "warn")), key=ORDER.get, default="ok")
    problems = sum(1 for i in items if i["level"] in ("bad", "warn"))
    return {"level": worst, "problems": problems, "items": items, "checked": h.get("checked") or 0}
