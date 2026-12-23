"""Zachowania domu dla Hub (hub.py): automatyzacje i sceny, powitanie na wygaszaczu, urzadzenia LAN (Shelly, WiZ, WLED,
Tasmota), Bluetooth, czujniki, polecenia na pozniej ("za 10 minut zgas"), listy zakupow i zadan. Adresy API na koncu.

HomeMixin nie ma wlasnego __init__: Hub wola home_init(cfg) na koncu swojego i home_start(app) przy starcie uslugi.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from aiohttp import web

import automations
import bluetooth
import lan_devices
import presence as presence_mod
import scanner
import sensors as sensors_mod

log = logging.getLogger("domhub.home")

DAYS_FULL = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]
LIST_TITLES = {"zakupy": "Lista zakupów", "zadania": "Zadania"}
LIST_MAX = 100
BANNER_HOURS = 6


class Lists:
    """Lista zakupow i zadan (lists.json): panel, telefon i glos ("dodaj mleko do listy zakupow")."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.data: dict[str, list[dict]] = {k: [] for k in LIST_TITLES}
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            for k in LIST_TITLES:
                self.data[k] = [{"id": str(x["id"]), "text": str(x["text"])[:120], "done": bool(x.get("done"))} for x in d.get(k) or [] if isinstance(x, dict) and x.get("text")]
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            pass

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def _get(self, name: str) -> list[dict]:
        if name not in self.data:
            raise ValueError("Nie ma takiej listy.")
        return self.data[name]

    def add(self, name: str, texts) -> list[str]:
        items, out = self._get(name), []
        for t in texts:
            t = " ".join(str(t).split())[:120]
            if not t:
                continue
            t = t[0].upper() + t[1:]
            old = next((x for x in items if x["text"].lower() == t.lower()), None)
            if old:
                old["done"] = False                    # juz byla (np. skreslona): wraca na liste, bez dubla
            elif len(items) < LIST_MAX:
                items.append({"id": uuid.uuid4().hex[:8], "text": t, "done": False})
            else:
                raise ValueError(f"Lista jest pełna ({LIST_MAX} pozycji).")
            out.append(t)
        if not out:
            raise ValueError("Wpisz, co dodać.")
        self.save()
        return out

    def op(self, name: str, op: str, item_id: str = "") -> None:
        items = self._get(name)
        if op == "clear":
            self.data[name] = []
        elif op == "clear_done":
            self.data[name] = [x for x in items if not x["done"]]
        else:
            it = next((x for x in items if x["id"] == item_id), None)
            if not it:
                raise ValueError("Nie ma takiej pozycji.")
            if op == "toggle":
                it["done"] = not it["done"]
            elif op == "delete":
                items.remove(it)
            else:
                raise ValueError("Nieznana operacja.")
        self.save()

    def match(self, name: str, text: str) -> dict | None:
        from intents import norm, stem
        want = {stem(w) for w in norm(text).split()}
        best = [(len(want & {stem(w) for w in norm(x["text"]).split()}), x) for x in self._get(name) if not x["done"]]
        best = [b for b in best if b[0]]
        return max(best, key=lambda b: b[0])[1] if best else None


class HomeMixin:
    # --- start ------------------------------------------------------------------------------
    def home_init(self, cfg: dict):
        d = self.state_dir
        self.sensors = sensors_mod.Sensors(d / "sensors.json")
        self.sensors.on_event = self._sensor_event
        self.lists = Lists(d / "lists.json")
        self.auto = automations.Automations(self, d / "automations.json")
        self.bt = bluetooth.Bluetooth(cfg.get("bluetooth"), self.sensors)
        self.bt.on_found = self._ble_found
        self.scanner = scanner.Scanner(cfg.get("lan"), neighbors=lambda: self.presence.nb, local_ip=lambda: self.ip, on_found=self.lan_found)
        self.banner: dict | None = None           # napis na wygaszaczu do pierwszej interakcji
        self.spoken: dict | None = None           # tekst, ktory maja powiedziec telefony
        self.kiosk_cmd: dict | None = None        # polecenie dla ekranu DomHuba (strona, wygaszacz, wlacz)
        self.sleep = asyncio.sleep                # testy: bez czekania
        self._lan_told: set[str] = set()
        self._lan_seek = 0.0

    async def home_start(self, app):
        self.scanner.loop = asyncio.get_running_loop()
        app["tasks"].append(asyncio.create_task(self.auto.loop()))
        app["tasks"].append(asyncio.create_task(self.bt.loop()))
        if self.scanner.cfg.get("enabled", True):
            self.scanner.loop.run_in_executor(None, self.scanner.start)
            app["tasks"].append(asyncio.create_task(self.lan_loop()))

    def home_stop(self):
        self.scanner.stop()
        self.bt.close()
        for t in self.auto.running.values():
            t.cancel()

    # --- dane dla automatyzacji (automations.Automations.h) ----------------------------------
    def sun(self) -> tuple[str, str]:
        d = ((self.weather.data or {}).get("days") or [{}])[0]
        return d.get("sunrise") or "", d.get("sunset") or ""

    def _power_uid(self, id_: str) -> str:
        if not self.energy or id_ in self.energy.live:
            return id_
        return next((e.get("uid") or "" for e in self.entities() if e["id"] == id_), "") or f"tuya:{id_}"

    def power(self, id_: str):
        if not self.energy:
            return None
        if id_ == "total":
            return self.energy.brief()["power_w"]
        lv = self.energy.live.get(self._power_uid(id_))
        return lv["power_w"] if lv and lv.get("ok") else None

    def power_name(self, id_: str) -> str:
        if id_ == "total":
            return "cały dom"
        lv = self.energy.live.get(self._power_uid(id_)) if self.energy else None
        return (lv or {}).get("name") or next((e["name"] for e in self.entities() if e["id"] == id_), "urządzenie")

    def sensor(self, sid: str, measure: str):
        return self.sensors.get(sid, measure)

    def sensor_name(self, sid: str) -> str:
        return self.sensors.name(sid) if sid in self.sensors.live or sid in self.sensors.cfg else ""

    def weather_value(self, key: str):
        w = self.weather.data or {}
        if key == "rain":
            return ((w.get("days") or [{}])[0]).get("rain")
        return (w.get("air") or {}).get("aqi") if key == "aqi" else w.get(key)

    def is_home(self) -> bool:
        return bool(self.presence.state.get("home", True))

    def presence_text(self) -> str:
        """Odpowiedz na "czy ktos jest w domu" (Mochi, kontekst modelu): to, co wie presence.py, bez zgadywania."""
        st = self.presence.state
        if not st.get("configured"):
            return "Nie wiem, czy ktoś jest w domu, bo wykrywanie obecności nie jest ustawione."
        if st.get("home", True):
            why = st.get("reasons") or []
            return f"Ktoś jest w domu: {why[0]}." if why else "Zakładam, że ktoś jest w domu, ale nie mam świeżego sygnału."
        t = datetime.fromtimestamp(self.presence.left_at or st.get("since") or time.time())
        days = (datetime.now().date() - t.date()).days
        when = "" if days == 0 else "wczoraj, od " if days == 1 else f"{t.day}.{t.month:02d}, od "
        return f"Nikogo nie ma w domu od {when}{t.hour}:{t.minute:02d}."

    def away_minutes(self) -> int:
        p = self.presence
        if not self.is_home():
            return max(0, round((time.time() - (p.left_at or time.time())) / 60))
        return int(p.last_away.get("minutes") or 0)

    async def set_many(self, ids, **kw) -> list[str]:
        err = await self.devices.set_many(ids, **kw)
        await self.broadcast()
        return err

    def fill(self, text: str) -> str:
        """{godzina}, {pogoda}, {nieobecnosc}... w tekstach automatyzacji."""
        if "{" not in str(text):
            return text
        w, now = self.weather.data or {}, datetime.now()
        days = w.get("days") or []
        rain = (days[0].get("rain") if days else None)
        tm = days[1] if len(days) > 1 else None
        n = len([x for x in self.lists.data["zakupy"] if not x["done"]])
        h = now.hour
        vals = {"godzina": f"{h}:{now.minute:02d}", "dzien": DAYS_FULL[now.weekday()], "data": f"{now.day}.{now.month:02d}",
                "powitanie": "Dzień dobry!" if 4 <= h < 18 else "Dobry wieczór!",
                "nieobecnosc": automations.minutes_text(self.away_minutes()), "temp": str(w.get("temp", "?")), "pogoda": str(w.get("desc") or "brak danych o pogodzie").lower(),
                "deszcz": "" if rain is None else f"Szansa opadów {rain}%." if rain >= 50 else "Raczej bez deszczu.",
                "pogoda_jutro": f"od {tm['min']} do {tm['max']} stopni, {(tm.get('desc') or '').lower()}".rstrip(", ") if tm else "bez prognozy",
                "moc": str(round(self.energy.brief()["power_w"])) if self.energy else "?", "zakupy": f"{n} rzeczy" if n else "nic"}
        for k, v in vals.items():
            text = text.replace("{" + k + "}", v)
        return " ".join(text.split())

    async def auto_notify(self, text: str):
        await self.notify(text, "info")

    async def auto_action(self, a: dict):
        t = a["type"]
        if t == "say":
            if a["where"] in ("phone", "both"):
                self.spoken = {"text": a["text"], "ts": time.time()}
                await self.broadcast()
            if a["where"] in ("home", "both"):
                if self.quiet_now() and not a.get("loud"):
                    log.info("Automatyzacja: cicha godzina, nie mowie %r", a["text"])
                elif self.cfg["sound"].get("voice", True):
                    await self.say(a["text"])
        elif t == "banner":
            mins = int(a.get("minutes", automations.BANNER_MINUTES))
            self.banner = {"title": a["title"], "text": a["text"], "ts": time.time(), "until": time.time() + mins * 60 if mins else self._banner_until()}
            if self.backlight.mode == "dim":
                self.screen_dim()                    # noc: zgaszony wygaszacz pokazuje powitanie
            asyncio.get_running_loop().call_later(max(0.0, self.banner["until"] - time.time()) + 0.3, self._banner_end, self.banner)
            await self.broadcast()
        elif t == "notify":
            await self.notify(a["text"], "info")
        elif t == "screen":
            if a["op"] == "wake":
                self.screen_wake()
            await self.kiosk_do(a["op"])
        elif t == "page":
            await self.kiosk_do("page", page=a["page"])
        elif t == "timer":
            self.timers.add(a["minutes"] * 60, a.get("label") or "Minutnik")
            await self.broadcast()
        elif t == "command":
            await self.handle_text(a["text"], speak=False)

    async def kiosk_do(self, op: str, **kw):
        self.kiosk_cmd = dict(kw, op=op, ts=time.time())
        await self.broadcast()

    # --- powitanie i dotyk --------------------------------------------------------------------
    @staticmethod
    def _banner_until() -> float:
        now = datetime.now()
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        return min(time.time() + BANNER_HOURS * 3600, max(midnight.timestamp(), time.time() + 1800))

    def _banner_end(self, b: dict):
        """Minal czas powitania: napis znika, w nocy ekran znowu gasnie."""
        if self.banner is not b:                     # dotyk albo nowszy napis
            return
        self.banner = None
        if self.backlight.mode == "dim":
            self.screen_dim()
        asyncio.get_running_loop().create_task(self.broadcast())

    def greet_info(self) -> dict | None:
        """Powitanie po powrocie do okna "Obecnosc w domu" (to automatyzacja "Witaj w domu"); None = usunieta."""
        r = self.auto.rule(automations.WELCOME_ID)
        b = next((a for a in r["do"] if a["type"] == "banner"), None) if r else None
        return {"enabled": r["enabled"], "minutes": b["minutes"] if b else None} if r else None

    def greet_save(self, d: dict):
        r = self.auto.rule(automations.WELCOME_ID)
        if not r or self.greet_info() == {"enabled": bool(d.get("enabled", r["enabled"])), "minutes": d.get("minutes")}:
            return
        do = [dict(a, minutes=d["minutes"]) if a["type"] == "banner" and d.get("minutes") is not None else a for a in r["do"]]
        self.auto.put_rule(dict(r, enabled=bool(d.get("enabled", r["enabled"])), do=do))

    def banner_now(self) -> dict | None:
        return self.banner if self.banner and self.banner["until"] > time.time() else None

    def interaction(self, kind: str = "touch"):
        """Ktos dotknal ekranu, otworzyl panel z telefonu albo mowi do Mochi: napis znika, "pierwszy dotyk po ..." rusza."""
        p = self.presence
        idle = (time.time() - (p.last_touch or p.started or time.time())) / 60
        if kind != "remote":                         # panel otwarty zdalnie nie znaczy, ze ktos jest w domu
            p.touch()
        shown = self.banner is not None and time.time() - self.banner["ts"] > 3
        if shown:
            self.banner = None
        loop = asyncio.get_running_loop()
        if kind == "touch":
            loop.create_task(self.auto.event("touch", idle_minutes=idle))
        if shown:
            loop.create_task(self.broadcast())

    async def presence_event(self, st: dict):
        """Po zmianie "ktos jest / nikogo": wyzwalacze "wraca do domu" i "wszyscy wyszli"."""
        if st["home"]:
            la = self.presence.last_away
            await self.auto.event("arrive", minutes=la.get("minutes", 0), window=la.get("window", ""), gap=la.get("gap", 0), gap_ok=la.get("gap_ok", True))
        else:
            await self.auto.event("leave")

    # --- czujniki -----------------------------------------------------------------------------
    def _sensor_event(self, sid, measure, value, old):
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        if measure == "button":
            loop.create_task(self.auto.event("button", id=sid, event=value))
        elif isinstance(value, bool):
            loop.create_task(self.auto.event("sensor", id=sid))
            if value and measure in sensors_mod.ALARMS:
                loop.create_task(self.notify(f"🚨 {self.sensors.name(sid)}: {sensors_mod.value_text(measure, value)}", "err"))
            loop.create_task(self.broadcast())

    def _ble_found(self, mac, d):
        loop = asyncio.get_running_loop()
        loop.create_task(self.notify(f"🌡️ Czujnik Bluetooth w pobliżu: {d.get('name') or mac}. Dodasz go w ⚙ → „Szukaj w domu”.", "info"))

    def sensors_from_devices(self):
        """Czujniki Tuya (temperatura, otwarcie, mmWave) i wbudowane w Shelly/Tasmota - po kazdym odczycie urzadzen."""
        for dev in self.devices.devices.values():
            if not getattr(dev, "fresh", False):
                continue
            if isinstance(dev, lan_devices.LanDevice):
                for sub, vals in dev.sensor_data.items():
                    self.sensors.update(dev.id + (f":{sub}" if sub else ""), dev.name, "shelly", vals, room=dev.room)
            elif hasattr(dev, "sensor_values"):
                self.sensors.update("tuya:" + dev.id, dev.name, "tuya", dev.sensor_values(), room=dev.room)

    def motion_now(self) -> list[str]:
        """Czujniki, ktore teraz widza czlowieka (obecnosc mmWave albo ruch w ostatnich 5 min)."""
        out, now = [], time.time()
        for s in self.sensors.list():
            v, tm = s["values"], (self.sensors.live.get(s["id"]) or {}).get("times", {})
            if s["online"] and (v.get("occupancy") is True or (v.get("motion") is True and now - tm.get("motion", 0) < 300)):
                out.append(s["name"])
        return out

    # --- urzadzenia LAN -------------------------------------------------------------------------
    def lan_list(self) -> list:
        return [d for d in self.devices.devices.values() if isinstance(d, lan_devices.LanDevice)]

    async def lan_found(self, host: str, info: dict):
        """Skaner rozpoznal urzadzenie: znane -> nowy adres, nowe Shelly -> dodaj samo, reszta -> powiadomienie."""
        store = self.devices.lan
        if store.find(info["id"]):
            if store.moved(info["id"], host):
                dev = self.devices.devices.get(info["id"])
                if dev is not None:
                    log.info("%s: nowy adres %s", dev.name, host)
                    dev.host = host
                    await self._lan_poll(dev)
            return
        if info["id"] in store.ignored or info["id"] in self._lan_told:
            return
        self._lan_told.add(info["id"])
        if info["driver"] in (self.scanner.cfg.get("auto_add") or []) and not info.get("auth"):
            await self.lan_add(host, info)
            await self.notify(f"➕ Dodano: {info['name']}. Nazwę i pokój zmienisz, przytrzymując kafel.", "info")
        else:
            await self.notify(f"💡 Znaleziono {info['name']} ({lan_devices.DRIVERS[info['driver']]}). Dodasz w ⚙ → „Szukaj w domu”.", "info")

    async def _lan_poll(self, dev):
        async with self.devices.locks[dev.id]:
            await self.devices._run(dev.poll)
        await self.broadcast()

    async def lan_add(self, host: str, info: dict, name: str = "", room: str = "", password: str = "") -> dict:
        self.devices.lan.add(info, host, name, room, password)
        if self.devices.demo:                       # pierwsze prawdziwe urzadzenie konczy tryb demo
            self.devices.load()
            self.apply_prefs()
        else:
            dev = self.devices.lan.build(self.cfg.get("devices"))[info["id"]]
            self.devices.devices[dev.id] = dev
            self.devices.locks.setdefault(dev.id, asyncio.Lock())
        dev = self.devices.devices[info["id"]]
        await self._lan_poll(dev)
        return {"ok": dev.online, "id": dev.id, "name": dev.name, "error": dev.error}

    async def lan_loop(self):
        """Urzadzenie LAN nie odpowiada -> poszukaj go po adresie MAC (router mogl dac mu nowy adres IP)."""
        await asyncio.sleep(20)
        for h in self.scanner.cfg.get("hosts") or []:
            await self.scanner.check(str(h))
        while True:
            try:
                lost = [d for d in self.lan_list() if not d.online and d.raw.get("mac")]
                if lost and time.time() - self._lan_seek > 110:
                    self._lan_seek = time.time()
                    await self.lan_seek(lost)
            except Exception:  # noqa: BLE001
                log.exception("Szukanie urzadzen LAN")
            await asyncio.sleep(30)

    async def lan_seek(self, lost):
        nb = self.presence.nb
        nb.poke(presence_mod.subnet_hosts(self.ip))
        await asyncio.sleep(self.presence.scan_wait)
        by_mac = {r["mac"].replace(":", ""): r["ip"] for r in await nb.table() if r["mac"] and r["state"] not in ("FAILED", "INCOMPLETE")}
        for d in lost:
            ip = by_mac.get(str(d.raw["mac"]).lower())
            if ip and ip != d.ip:
                await self.scanner.check(ip)

    # --- polecenia na pozniej: "za 10 minut zgas", "o 22:30 wylacz", "wlacz na 15 minut" ---------
    @staticmethod
    def when_seconds(when: dict, now: datetime | None = None) -> tuple[int, str]:
        """-> (za ile sekund, tekst po polsku)."""
        if "after" in when:
            m = round(when["after"] / 60)
            return int(when["after"]), "za " + (automations.minutes_text(m) if when["after"] >= 60 else f"{when['after']} sekund")
        now = now or datetime.now()
        h, mi = when["at"]
        at = now.replace(hour=h, minute=mi, second=0, microsecond=0)
        if at <= now:
            at += timedelta(days=1)
        return max(1, round((at - now).total_seconds())), f"o {h}:{mi:02d}"

    def schedule(self, ids: list[str], names: str, args: dict, when: dict) -> str:
        sec, txt = self.when_seconds(when)
        kw = {k: args[k] for k in ("on", "brightness", "temp", "color") if args.get(k) is not None}
        verb = "wyłączę" if kw.get("on") is False else "włączę" if kw.get("on") else "ustawię"
        self.timers.add(sec, f"{'Wyłącz' if kw.get('on') is False else 'Włącz'}: {names}"[:60], {"type": "set", "ids": list(ids), **kw})
        return f"Dobrze, {txt} {verb} {names}."

    def after_on(self, ids: list[str], names: str, seconds: int) -> str:
        self.timers.add(seconds, f"Wyłącz: {names}"[:60], {"type": "set", "ids": list(ids), "on": False})
        return f"Dobrze, włączone na {automations.minutes_text(round(seconds / 60))}."

    # --- listy glosem ---------------------------------------------------------------------------
    async def list_intent(self, i: dict) -> str:
        name, title = i["list"], LIST_TITLES[i["list"]]
        if i["op"] == "add":
            added = self.lists.add(name, i["items"])
            await self.broadcast()
            return f"Dopisane: {', '.join(added)}."
        if i["op"] == "clear":
            self.lists.op(name, "clear")
            await self.broadcast()
            return f"{title} jest teraz pusta."
        if i["op"] == "done":
            it = self.lists.match(name, i["items"][0])
            if not it:
                return "Nie mam tego na liście."
            self.lists.op(name, "toggle", it["id"])
            await self.broadcast()
            return f"Skreślone: {it['text']}."
        left = [x["text"] for x in self.lists.data[name] if not x["done"]]
        return f"{title}: {', '.join(left)}." if left else f"{title} jest pusta."

    # --- stan dla panelu ------------------------------------------------------------------------
    def home_state(self) -> dict:
        now = time.time()
        recent = lambda x, s=60: x if x and now - x["ts"] < s else None  # noqa: E731
        return {"sensors": self.sensors.list(), "auto": self.auto.brief(), "lists": self.lists.data, "banner": self.banner_now(),
                "spoken": recent(self.spoken), "kiosk_cmd": recent(self.kiosk_cmd, 30)}


# --- API --------------------------------------------------------------------------------------------
def add_routes(r: web.RouteTableDef, hub, body_of):
    rep = web.json_response

    def bad(exc, status=400):
        return rep({"ok": False, "error": str(exc)}, status=status)

    @r.get("/api/automations")
    async def auto_get(_):
        return rep(dict(hub.auto.full(), presence=bool(hub.presence.state.get("configured")), quiet=hub.quiet_now(), voice=bool(hub.cfg["sound"].get("voice", True))))

    @r.post("/api/automations/save")
    async def auto_save(request):
        b = await body_of(request)
        try:
            item = hub.auto.put_scene(b) if b.get("kind") == "scene" else hub.auto.put_rule(b)
        except ValueError as exc:
            return bad(exc)
        await hub.broadcast()
        return rep({"ok": True, "item": item})

    @r.post("/api/automations/{id}/{op}")
    async def auto_op(request):
        iid, op = request.match_info["id"], request.match_info["op"]
        b = await body_of(request)
        res = {"ok": True}
        if op == "delete":
            res["ok"] = hub.auto.delete(iid)
        elif op == "enable":
            res["ok"] = hub.auto.enable(iid, bool(b.get("on", True)))
        elif op == "run":
            rule = hub.auto.rule(iid)
            try:
                res = {"ok": hub.auto.fire(rule, "próba z panelu", force=True), "name": rule["name"]} if rule else await hub.auto.run_scene(iid)
            except ValueError as exc:
                return bad(exc, 404)
        else:
            return bad("Nieznana operacja.")
        await hub.broadcast()
        return rep(res, status=200 if res["ok"] else 404 if op != "run" else 409)

    @r.post("/api/automations/try")
    async def auto_try(request):
        """Wyprobowanie akcji z edytora przed zapisaniem."""
        b = await body_of(request)
        try:
            do = automations._list(b.get("do"), automations.clean_action, "Akcja", automations.MAX_ACTIONS)
        except ValueError as exc:
            return bad(exc)
        do = [dict(a, seconds=min(a["seconds"], 2)) if a["type"] == "wait" else a for a in do]
        err = await hub.auto.run_actions(do)
        return rep({"ok": not err, "error": "; ".join(err)})

    @r.post("/api/banner/clear")
    async def banner_clear(_):
        hub.banner = None
        await hub.broadcast()
        return rep({"ok": True})

    @r.post("/api/lists/{name}")
    async def list_post(request):
        b, name = await body_of(request), request.match_info["name"]
        try:
            if b.get("op", "add") == "add":
                hub.lists.add(name, [x for x in str(b.get("text") or "").split(",")])
            else:
                hub.lists.op(name, str(b["op"]), str(b.get("id") or ""))
        except ValueError as exc:
            return bad(exc)
        await hub.broadcast()
        return rep({"ok": True, "items": hub.lists.data[name]})

    # --- szukaj w domu: siec i Bluetooth ---------------------------------------------------------
    def known_ips():
        lan = {d.ip: d.name for d in hub.lan_list()}
        tuya = {d.ip: d.name for d in hub.devices.devices.values() if hasattr(d, "dps") and d.ip}
        heard = hub.discovery.recent() if hub.discovery else {}
        return lan, tuya, {k: v for k, v in heard.items() if k not in hub.devices.devices}

    def scan_view():
        res = dict(hub.scanner.result)
        lan, _t, _u = known_ips()
        rows = []
        for x in res["rows"]:
            rows.append(dict(x, state="added", name=lan[x["ip"]], desc="już w DomHubie") if x["state"] == "new" and x["ip"] in lan else x)
        return {"ok": True, "net": dict(res, rows=rows, mdns=hub.scanner.problem), "bt": dict(hub.bt.status(), rows=hub.bt.found(time.time() - 600)),
                "lan": [{"id": d.id, "name": d.name, "host": d.host, "driver": lan_devices.DRIVERS[d.driver], "model": d.model, "online": d.online, "error": d.error}
                        for d in hub.lan_list()], "phones": {p["mac"].upper(): p["name"] for p in hub.presence.bt_phones() + hub.presence.bt_watches()}}

    @r.get("/api/scan")
    async def scan_get(_):
        return rep(scan_view())

    @r.post("/api/scan")
    async def scan_post(request):
        what = (await body_of(request)).get("what", "all")
        jobs = []
        if what in ("all", "net"):
            jobs.append(hub.scanner.scan(*known_ips()))
        if what in ("all", "bt"):
            jobs.append(hub.bt.scan())
        out = await asyncio.gather(*jobs, return_exceptions=True)
        for x in out:
            if isinstance(x, Exception) and not isinstance(x, bluetooth.BluetoothError):
                log.error("Szukaj w domu: %r", x)
        return rep(scan_view())

    @r.post("/api/lan/add")
    async def lan_add(request):
        b = await body_of(request)
        try:
            host = lan_devices.valid_host(b.get("host"))
        except ValueError as exc:
            return bad(exc)
        pw = str(b.get("password") or "")
        info = await asyncio.get_running_loop().run_in_executor(None, lan_devices.identify, host, pw)
        if not info:
            return bad("Pod tym adresem nie widzę Shelly, WLED, Tasmoty ani WiZ. Sprawdź adres i czy urządzenie jest w tej samej sieci "
                       "(WiZ: w aplikacji włącz „Allow local communication”).", 404)
        if info["auth"] and not pw:
            return rep({"ok": False, "need_password": True, "error": f"{info['name']} ma ustawione hasło — wpisz je."}, status=401)
        res = await hub.lan_add(host, info, str(b.get("name") or ""), str(b.get("room") or ""), pw)
        if not res["ok"]:
            hub.devices.lan.remove(info["id"])
            hub.devices.lan.ignored = [x for x in hub.devices.lan.ignored if x != info["id"]]
            hub.devices.devices.pop(info["id"], None)
            if not hub.devices.devices:                 # nic innego nie ma: wraca tryb demo
                hub.devices.load()
            await hub.broadcast()
        return rep(res, status=200 if res["ok"] else 502)

    @r.post("/api/lan/remove")
    async def lan_remove(request):
        dev_id = str((await body_of(request)).get("id") or "")
        ok = hub.devices.lan.remove(dev_id)
        if ok:
            hub.devices.devices.pop(dev_id, None)
            if not hub.devices.devices:
                hub.devices.load()
            await hub.broadcast()
        return rep({"ok": ok, "error": "" if ok else "Nie ma takiego urządzenia."}, status=200 if ok else 404)

    # --- Bluetooth ---------------------------------------------------------------------------------
    @r.post("/api/bluetooth/audio")
    async def bt_audio(request):
        b = await body_of(request)
        try:
            res = await hub.bt.audio(str(b.get("mac") or ""), str(b.get("op") or "connect"))
        except (bluetooth.BluetoothError, asyncio.TimeoutError) as exc:
            return bad(str(exc) or "Urządzenie nie odpowiedziało na czas.", 502)
        if b.get("op", "connect") == "connect":
            asyncio.create_task(hub.apply_volume())
        return rep(res)

    @r.post("/api/bluetooth/test")
    async def bt_test(request):
        """Czy telefon/zegarek o tym adresie odpowiada (przed dodaniem do obecnosci)."""
        mac = bluetooth.norm_mac((await body_of(request)).get("mac"))
        if not mac:
            return bad("Zły adres Bluetooth (6 par znaków, np. A4:5E:60:12:34:56).")
        t0 = time.time()
        res = await asyncio.get_running_loop().run_in_executor(None, hub.presence.bt, mac)
        txt = {"here": "✅ Odpowiada — można używać do wykrywania obecności.", "gone": "Nie odpowiada. Sprawdź adres i czy Bluetooth w telefonie jest włączony.",
               "error": "Bluetooth DomHuba nie działa albo jest zajęty. Spróbuj jeszcze raz; potem hubctl diag."}[res]
        return rep({"ok": res == "here", "result": res, "mac": mac, "text": txt, "seconds": round(time.time() - t0, 1)})

    # --- czujniki ----------------------------------------------------------------------------------
    @r.post("/api/sensors")
    async def sensor_post(request):
        b = await body_of(request)
        sid = str(b.get("id") or "")[:80]
        if not sid:
            return bad("Brak czujnika.")
        if b.get("remove"):
            hub.sensors.remove(sid)
        else:
            hub.sensors.set(sid, {k: b[k] for k in ("name", "room", "hidden", "added") if k in b})
            if b.get("added") and sid.startswith("ble:"):
                d = hub.bt.devices.get(sid[4:])
                if d and d.get("values"):                # od razu z wartosciami ze skanu
                    hub.sensors.update(sid, d.get("name") or sid[4:], "ble", {k: v for k, v in d["values"].items() if k != "button"}, rssi=d.get("rssi"))
        await hub.bt.apply()
        await hub.broadcast()
        return rep({"ok": True, "sensors": hub.sensors.list()})

    @r.post("/api/qr")
    async def qr(request):
        """Kod QR z tekstu (modul "Kod QR", np. Wi-Fi dla gosci). POST: haslo Wi-Fi nie trafia do adresu ani logow."""
        import tuya_cloud
        t = str((await body_of(request)).get("text") or "")[:300]
        if not t:
            return bad("Brak tekstu.")
        return rep({"ok": True, "svg": tuya_cloud.qr_svg(t, 2)})
