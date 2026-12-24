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
Zapis: /var/lib/domhub/automations.json. Edytor: web/js/automations/. Test: tests/test_automations.py.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path

from domhub.devices import sensors as sensors_mod
from domhub.home.rules import (
    clean_rule, clean_scene, DAYS, default_data, MAX_RULES, MAX_SCENES, migrate_welcome, minutes_text,
    norm_text, OFF_VERBS, PLACEHOLDERS, TEMPLATES, WEATHER_KEYS, WELCOME_ID,
)
from domhub.storage import write_json

log = logging.getLogger("domhub.auto")

LOOP_RUNS = 12


# --- sprawdzanie i poprawianie danych z edytora -----------------------------------------------------


# --- gotowe przyklady -------------------------------------------------------------------------------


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
        ids = {r["id"] for r in self.rules}
        write_json(self.path, {"mig": 1, "rules": self.rules, "scenes": self.scenes, "runs": {k: round(v) for k, v in self.last.items() if k in ids}})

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
