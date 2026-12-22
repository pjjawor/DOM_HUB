"""Opieka nad domem i samym DomHubem (CareMixin dla Hub): bateria i brak pradu, kopia ustawien, ostrzezenia IMGW,
"Na teraz" i raport tygodniowy. Logika w battery.py, backup.py, imgw.py, attention.py, report.py; tu petle, polaczenie i API.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime

from aiohttp import web

import attention
import backup
import battery
import imgw
import report

log = logging.getLogger("domhub.care")

ALERT_DEFAULTS = {"imgw": True, "teryt": "auto", "long_watts": 300, "long_minutes": 60}
BACKUP_DEFAULTS = {"drive": True}
CITY_TERYT = {"Poznań": "3064", "Warszawa": "1465", "Kraków": "1261", "Łódź": "1061", "Wrocław": "0264", "Gdańsk": "2261", "Szczecin": "3262",
              "Bydgoszcz": "0461", "Lublin": "0663", "Katowice": "2469", "Białystok": "2061", "Gdynia": "2262"}


class CareMixin:
    def care_init(self, cfg: dict):
        d = self.state_dir
        if str(cfg["alerts"].get("teryt")) == "auto":
            cfg["alerts"]["teryt"] = CITY_TERYT.get(cfg["general"].get("city"), "")
        self.battery = battery.Battery(cfg["battery"], d / "power.json", plugs_online=self._plugs_online)
        self.imgw = imgw.Imgw(cfg["alerts"])
        self.attention = attention.Attention(d / "attention.json", cfg["alerts"])
        self.backup = backup.Backup(cfg["backup"], d, lambda: self.panel_file, lambda: self.cfg_path, lambda: self.updater.current[:7], drive=self._drive)
        self.reports = report.Reports(d / "reports.json", self.energy.tz if self.energy else self.imgw.tz)
        self._usage_at = 0.0
        self.care_delays = {"backup": 180, "report": 90, "imgw": 5}      # s po starcie (testy: 0)

    def care_start(self, app):
        for loop in (self.battery_loop, self.imgw_loop, self.attention_loop, self.backup_loop, self.report_loop):
            app["tasks"].append(asyncio.create_task(loop()))

    def _drive(self, payload: dict):
        return self.tuya.keys_call(payload) if self.tuya.keys_ready() else None

    def _plugs_online(self) -> int | None:
        plugs = [e for e in self.devices.entities() if e["kind"] != "bulb"]
        return sum(1 for e in plugs if e.get("online")) if plugs and not self.devices.demo else None

    # --- petle ------------------------------------------------------------------------------------
    async def battery_loop(self):
        while True:
            try:
                await self.battery_tick()
            except Exception:  # noqa: BLE001
                log.exception("Bateria")
            await asyncio.sleep(self.battery.TICK)

    async def battery_tick(self):
        old = self.battery.line()
        events = await asyncio.get_running_loop().run_in_executor(None, self.battery.tick)
        for e in events:
            log.info("Zasilanie: %s", self.battery.event_text(e))
            await self.notify(("🔋 " if e["type"] == "lost" else "⚡ ") + self.battery.event_text(e), "err" if e["type"] == "lost" else "info")
        if events or old != self.battery.line():
            await self.attention_tick()

    async def imgw_loop(self):
        await asyncio.sleep(self.care_delays["imgw"])
        while True:
            good = True
            try:
                good = await self.imgw.refresh(self.session)
                await self.attention_tick()
            except Exception:  # noqa: BLE001
                log.exception("Ostrzezenia IMGW")
            await asyncio.sleep(self.imgw.EVERY if good else self.imgw.RETRY)

    async def attention_loop(self):
        await asyncio.sleep(30)
        while True:
            try:
                if self.energy and time.time() - self._usage_at > 1800:
                    self._usage_at = time.time()
                    end = int(time.time())
                    rows, names = await self.energy.hours(end - 9 * 86400, end)
                    self.attention.usage_items = attention.usage(rows, names, end)
                await self.attention_tick()
            except Exception:  # noqa: BLE001
                log.exception("Na teraz")
            await asyncio.sleep(20)

    async def backup_loop(self):
        await asyncio.sleep(self.care_delays["backup"])
        while True:
            try:
                await self.backup_run()
            except Exception:  # noqa: BLE001
                log.exception("Kopia ustawien")
            await asyncio.sleep(86400 if self.backup.meta.get("drive") != "error" else 3 * 3600)

    async def backup_run(self, force: bool = False) -> dict:
        return await asyncio.get_running_loop().run_in_executor(None, self.backup.run, force)

    async def report_loop(self):
        await asyncio.sleep(self.care_delays["report"])
        while True:
            try:
                await self.report_run()
            except Exception:  # noqa: BLE001
                log.exception("Raport tygodniowy")
            await asyncio.sleep(1800)

    async def report_run(self) -> bool:
        if not self.energy:
            return False
        cost = (lambda a, b: self.energy.sheet_cost(a, b, [])) if self.energy.sheet["configured"] else None
        changed = await self.reports.update(self.energy.hours, cost)
        if changed:
            await self.attention_tick()
        return changed

    # --- "Na teraz" -------------------------------------------------------------------------------
    def now_sources(self) -> list[dict]:
        it, out = attention.item, []
        bat, b = self.battery, self.battery.state
        outage = bool(bat.open)
        for s in self.sensors.list():
            for k in ("smoke", "gas", "co", "water"):
                if s["online"] and s["values"].get(k) is True:
                    out.append(it(f"alarm:{s['id']}:{k}", "bad", "🚨", f"{s['name']}: {s['text'].get(k, 'alarm')}", "", "sensors"))
        if outage:
            kind = bat.open["kind"]
            since = time.strftime("%H:%M", time.localtime(bat.open["from"]))
            out.append(it("power:lost", "bad" if kind != "charger" else "warn", "🔋",
                          {"outage": "Brak prądu w domu", "charger": "Ładowarka DomHuba odłączona"}.get(kind, "DomHub działa na baterii"),
                          f"Od {since}. Bateria {b.get('pct', '?')}%.", "battery"))
        elif bat.history and bat.history[-1]["kind"] == "outage" and time.time() - bat.history[-1]["to"] < 12 * 3600:
            h = bat.history[-1]
            out.append(it(f"power:{h['from']}", "info", "⚡", f"Prądu nie było {battery.minutes(h['to'] - h['from'])}",
                          time.strftime("%H:%M", time.localtime(h["from"])) + "–" + time.strftime("%H:%M", time.localtime(h["to"])) + ". Sprawdź zegary i lodówkę.", "battery"))
        for w in self.imgw.current():
            out.append(it(f"imgw:{w['id']}", "bad" if w["level"] >= 3 else "warn", w["icon"], f"{w['name']} (stopień {w['level']})", w["when"][0].upper() + w["when"][1:] + ".", "warnings", True))
        out += self.attention.offline(self.entities(), outage) if not self.devices.demo else []
        if self.energy:
            out += self.attention.long_runs(self.energy.live) + self.attention.usage_items
            e = self.energy.brief()
            if e["disk_low"]:
                out.append(it("disk", "bad", "💾", "Mało miejsca na dysku", "Pomiary mogą przestać się zapisywać.", "status"))
            if e["sheet_set"] and not e["sheet_ok"] and time.time() - (e["sheet_last_ok"] or 0) > 2 * 3600:      # "arkusz zajety" mija samo
                out.append(it("sheet", "warn", "📄", "Arkusz nie przyjmuje danych", "Nic nie ginie, dane czekają na Chromebooku.", "status"))
        net = self.health.state
        if net.get("internet") in ("down", "dns") and time.time() - net.get("since", 0) > 120 and not outage:
            out.append(it("net", "bad", "🌐", "Brak internetu", "Światła i pomiar prądu działają dalej.", "status"))
        for n in self.presence.state.get("stale") or []:
            out.append(it(f"phone:{n}", "info", "📱", f"{n}: niewidoczny od ponad doby", "Włącz Wi-Fi w telefonie, inaczej DomHub nie zauważy powrotu.", "presence"))
        u = self.updater.brief()
        if u.get("runner") == "error":
            out.append(it("update:err", "bad", "⬆️", "Aktualizacja się nie udała", "Działa poprzednia wersja.", "update"))
        elif u.get("available"):
            out.append(it(f"update:{u.get('latest')}", "info", "⬆️", "Jest nowa wersja DomHuba", "⚙ → Aktualizacje.", "update"))
        m = self.backup.meta
        if m.get("drive") == "old_script":
            out.append(it("backup:script", "info", "🗄️", "Kopia ustawień nie trafia na Dysk", "Trzeba wkleić nowy skrypt. Dotknij, pokażę jak.", "backup"))
        elif m.get("error") or (m.get("drive") == "error" and time.time() - (m.get("drive_at") or 0) > 3 * 86400):
            out.append(it("backup:err", "warn", "🗄️", "Kopia ustawień się nie udaje", str(m.get("error") or m.get("drive_error") or "")[:80], "backup"))
        r = self.reports.unseen()
        if r:
            out.append(it(f"report:{r['id']}", "info", "📊", "Raport tygodniowy jest gotowy", f"{r['title']}: {report.pl(r['kwh'])} kWh" + (f", {report.zl(r['zl'])}" if r.get("zl") else ""), "report"))
        hour, lit = datetime.now().hour, [e["name"] for e in self.entities() if e["kind"] == "bulb" and e["on"] and e.get("online")]
        if 1 <= hour < 6 and lit:
            out.append(it("night", "info", "💡", "Światło w nocy", ", ".join(lit), ""))
        return out

    async def attention_tick(self):
        before = self.attention.brief()
        tell = self.attention.update(self.now_sources())
        for i in tell[:3]:
            await self.notify(f"{i['icon']} {i['title']}. {i['text']}".strip(), "err" if i["level"] == "bad" else "info")
        if not tell and before != self.attention.brief():
            await self.broadcast()

    def care_state(self) -> dict:
        r = self.reports.latest()
        return {"now": self.attention.brief(), "battery": self.battery.brief(), "warnings": self.imgw.brief(),
                "backup": {"at": self.backup.meta.get("at", 0), "drive": self.backup.meta.get("drive", "off")},
                "report": {k: r[k] for k in ("id", "title", "kwh", "zl", "pct", "days")} if r else None}

    def restart_later(self):
        """Restart uslugi po przywroceniu ustawien (najpierw odpowiedz, potem restart). Testy podmieniaja."""
        asyncio.create_task(self.run_quick("restart"))

    async def care_restore(self, data: dict) -> dict:
        res = await asyncio.get_running_loop().run_in_executor(
            None, lambda: self.backup.restore(data, self.write_config, self.check_panel))
        # to, co w pamieci, tez od razu nowe - zaden zapis przed restartem nie moze przywrocic starego
        self.load_prefs()
        for x in (self.auto, self.estimates, self.sensors, self.rotation):
            x.load()
        self.lists.__init__(self.lists.path)
        self.restart_later()
        return dict(res, ok=True)


# --- API --------------------------------------------------------------------------------------------
def _int(body, key, lo, hi) -> dict:
    return {key: max(lo, min(hi, int(float(body[key]))))} if body.get(key) not in (None, "") else {}


def add_routes(r: web.RouteTableDef, hub, body_of):
    rep = web.json_response

    def bad(exc, status=400):
        return rep({"ok": False, "error": str(exc)}, status=status)

    # "Na teraz"
    @r.post("/api/now/{op}")
    async def now_op(request):
        op = request.match_info["op"]
        if op == "dismiss":
            ok = hub.attention.dismiss(str((await body_of(request)).get("id") or ""))
        elif op == "restore":
            hub.attention.restore()
            ok = True
        else:
            return bad("Nieznana operacja.")
        await hub.broadcast()
        return rep({"ok": ok, "now": hub.attention.brief()}, status=200 if ok else 404)

    # bateria, ostrzezenia, progi "Na teraz"
    @r.put("/api/care")
    async def care_put(request):
        b = await body_of(request)
        new = {}
        x = b.get("battery") or {}
        new["battery"] = {**{k: bool(x[k]) for k in ("enabled", "drain") if k in x}, **_int(x, "limit", *battery.LIMITS)}
        a = b.get("alerts") or {}
        new["alerts"] = {**({"imgw": bool(a["imgw"])} if "imgw" in a else {}), **_int(a, "long_watts", 0, 5000), **_int(a, "long_minutes", 0, 1440)}
        if "teryt" in a:
            codes = imgw.codes(a["teryt"])
            if not codes and str(a["teryt"]).strip():
                return bad("Kod powiatu to 4 cyfry, np. 3064 (Poznań). Kilka kodów oddziel przecinkiem.")
            new["alerts"]["teryt"] = ", ".join(codes)
        for sec, vals in new.items():
            if vals:
                hub.write_config(sec, vals)
        if new["battery"]:
            await hub.battery_tick()
        if new["alerts"]:
            await hub.imgw.refresh(hub.session)
            await hub.attention_tick()
        await hub.broadcast()
        return rep({"ok": True, "battery": hub.battery.brief(), "warnings": hub.imgw.brief(), "alerts": care_cfg()})

    def care_cfg():
        return {k: hub.cfg["alerts"].get(k) for k in ALERT_DEFAULTS}

    @r.get("/api/care")
    async def care_get(_):
        return rep({"ok": True, "battery": hub.battery.brief(), "warnings": hub.imgw.brief(), "alerts": care_cfg(), "cities": CITY_TERYT})

    # raport tygodniowy
    @r.get("/api/report")
    async def report_get(_):
        return rep({"ok": True, "items": hub.reports.items, "energy": bool(hub.energy)})

    @r.post("/api/report/seen")
    async def report_seen(_):
        hub.reports.mark()
        await hub.attention_tick()
        return rep({"ok": True})

    # kopia ustawien
    @r.get("/api/backup")
    async def backup_get(_):
        return rep(dict(hub.backup.status(), ok=True, keys=hub.tuya.keys_ready()))

    @r.post("/api/backup")
    async def backup_post(_):
        res = await hub.backup_run(force=True)
        await hub.attention_tick()
        return rep(dict(res, ok=not res["error"], keys=hub.tuya.keys_ready()))

    @r.get("/api/backup/file")
    async def backup_file(_):
        data = hub.backup.collect()
        name = time.strftime("domhub-ustawienia-%Y-%m-%d.json")
        return rep(data, headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})

    @r.post("/api/backup/restore")
    async def backup_restore(request):
        b = await body_of(request)
        try:
            if b.get("source") == "drive":
                data = await asyncio.get_running_loop().run_in_executor(None, hub.backup.from_drive)
            elif b.get("source") == "file":
                data = b.get("data")
            else:
                data = hub.backup.read(b.get("name"))
            if b.get("check"):                         # podglad przed potwierdzeniem
                c = backup.check(data)
                return rep({"ok": True, "saved_at": c["saved_at"], "version": c["version"], "what": [backup.FILES[f] for f in c["files"]], "config": list(c["config"])})
            return rep(await hub.care_restore(data))
        except ValueError as exc:
            return bad(exc)
        except Exception as exc:  # noqa: BLE001  (Dysk nie odpowiada, stary skrypt)
            old = "nieznana akcja" in str(exc)
            return bad("Skrypt na Dysku jest stary i nie zna kopii ustawień. Wklej nowy (opis w oknie kopii)." if old else exc, 502)
