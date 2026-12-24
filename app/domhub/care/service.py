"""Opieka nad domem i samym DomHubem: petle baterii, ostrzezen, "Na teraz", kopii ustawien i raportu."""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime

from domhub.care import attention, battery
from domhub.energy import report
from domhub.screen.panel import validate_panel

log = logging.getLogger("domhub.care")


class CareService:
    def __init__(self, hub):
        self.hub = hub
        self.delays = {"backup": 180, "report": 90, "imgw": 5}      # s po starcie (testy: 0)
        self._usage_at = 0.0

    def loops(self):
        return self.battery_loop(), self.imgw_loop(), self.attention_loop(), self.backup_loop(), self.report_loop()

    def drive(self, payload: dict):
        return self.hub.tuya.keys_call(payload) if self.hub.tuya.keys_ready() else None

    async def battery_loop(self):
        while True:
            try:
                await self.battery_tick()
            except Exception:  # noqa: BLE001
                log.exception("Bateria")
            await asyncio.sleep(self.hub.battery.TICK)

    async def battery_tick(self):
        old = self.hub.battery.line()
        events = await asyncio.get_running_loop().run_in_executor(None, self.hub.battery.tick)
        for e in events:
            log.info("Zasilanie: %s", self.hub.battery.event_text(e))
            await self.hub.notify(("🔋 " if e["type"] == "lost" else "⚡ ") + self.hub.battery.event_text(e), "err" if e["type"] == "lost" else "info")
        if events or old != self.hub.battery.line():
            await self.attention_tick()

    async def imgw_loop(self):
        await asyncio.sleep(self.delays["imgw"])
        while True:
            good = True
            try:
                good = await self.hub.imgw.refresh(self.hub.session)
                await self.attention_tick()
            except Exception:  # noqa: BLE001
                log.exception("Ostrzezenia IMGW")
            await asyncio.sleep(self.hub.imgw.EVERY if good else self.hub.imgw.RETRY)

    async def attention_loop(self):
        await asyncio.sleep(30)
        while True:
            try:
                if self.hub.energy and time.time() - self._usage_at > 1800:
                    self._usage_at = time.time()
                    end = int(time.time())
                    rows, names = await self.hub.energy.hours(end - 9 * 86400, end)
                    self.hub.attention.usage_items = attention.usage(rows, names, end)
                await self.attention_tick()
            except Exception:  # noqa: BLE001
                log.exception("Na teraz")
            await asyncio.sleep(20)

    async def backup_loop(self):
        await asyncio.sleep(self.delays["backup"])
        while True:
            try:
                await self.backup_run()
            except Exception:  # noqa: BLE001
                log.exception("Kopia ustawien")
            await asyncio.sleep(86400 if self.hub.backup.meta.get("drive") != "error" else 3 * 3600)

    async def backup_run(self, force: bool = False) -> dict:
        return await asyncio.get_running_loop().run_in_executor(None, self.hub.backup.run, force)

    async def report_loop(self):
        await asyncio.sleep(self.delays["report"])
        while True:
            try:
                await self.report_run()
            except Exception:  # noqa: BLE001
                log.exception("Raport tygodniowy")
            await asyncio.sleep(1800)

    async def report_run(self) -> bool:
        if not self.hub.energy:
            return False
        cost = (lambda a, b: self.hub.energy.sheet_cost(a, b, [])) if self.hub.energy.sheet["configured"] else None
        changed = await self.hub.reports.update(self.hub.energy.hours, cost)
        if changed:
            await self.attention_tick()
        return changed

    def now_sources(self) -> list[dict]:
        it, out = attention.item, []
        bat, b = self.hub.battery, self.hub.battery.state
        outage = bool(bat.open)
        for s in self.hub.sensors.list():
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
        for w in self.hub.imgw.current():
            out.append(it(f"imgw:{w['id']}", "bad" if w["level"] >= 3 else "warn", w["icon"], f"{w['name']} (stopień {w['level']})", w["when"][0].upper() + w["when"][1:] + ".", "warnings", True))
        out += self.hub.attention.offline(self.hub.catalog.entities(), outage) if not self.hub.devices.demo else []
        if self.hub.energy:
            out += self.hub.attention.long_runs(self.hub.energy.live) + self.hub.attention.usage_items
            e = self.hub.energy.brief()
            if e["disk_low"]:
                out.append(it("disk", "bad", "💾", "Mało miejsca na dysku", "Pomiary mogą przestać się zapisywać.", "status"))
            if e["sheet_set"] and not e["sheet_ok"] and time.time() - (e["sheet_last_ok"] or 0) > 2 * 3600:      # "arkusz zajety" mija samo
                out.append(it("sheet", "warn", "📄", "Arkusz nie przyjmuje danych", "Nic nie ginie, dane czekają na Chromebooku.", "status"))
        net = self.hub.health.state
        if net.get("internet") in ("down", "dns") and time.time() - net.get("since", 0) > 120 and not outage:
            out.append(it("net", "bad", "🌐", "Brak internetu", "Światła i pomiar prądu działają dalej.", "status"))
        for n in self.hub.presence.state.get("stale") or []:
            out.append(it(f"phone:{n}", "info", "📱", f"{n}: niewidoczny od ponad doby", "Włącz Wi-Fi w telefonie, inaczej DomHub nie zauważy powrotu.", "presence"))
        u = self.hub.updater.brief()
        if u.get("runner") == "error":
            out.append(it("update:err", "bad", "⬆️", "Aktualizacja się nie udała", "Działa poprzednia wersja.", "update"))
        elif u.get("available"):
            out.append(it(f"update:{u.get('latest')}", "info", "⬆️", "Jest nowa wersja DomHuba", "⚙ → Aktualizacje.", "update"))
        m = self.hub.backup.meta
        if m.get("drive") == "old_script":
            out.append(it("backup:script", "info", "🗄️", "Kopia ustawień nie trafia na Dysk", "Trzeba wkleić nowy skrypt. Dotknij, pokażę jak.", "backup"))
        elif m.get("error") or (m.get("drive") == "error" and time.time() - (m.get("drive_at") or 0) > 3 * 86400):
            out.append(it("backup:err", "warn", "🗄️", "Kopia ustawień się nie udaje", str(m.get("error") or m.get("drive_error") or "")[:80], "backup"))
        r = self.hub.reports.unseen()
        if r:
            out.append(it(f"report:{r['id']}", "info", "📊", "Raport tygodniowy jest gotowy", f"{r['title']}: {report.pl(r['kwh'])} kWh" + (f", {report.zl(r['zl'])}" if r.get("zl") else ""), "report"))
        hour, lit = datetime.now().hour, [e["name"] for e in self.hub.catalog.entities() if e["kind"] == "bulb" and e["on"] and e.get("online")]
        if 1 <= hour < 6 and lit:
            out.append(it("night", "info", "💡", "Światło w nocy", ", ".join(lit), ""))
        return out

    async def attention_tick(self):
        before = self.hub.attention.brief()
        tell = self.hub.attention.update(self.now_sources())
        for i in tell[:3]:
            await self.hub.notify(f"{i['icon']} {i['title']}. {i['text']}".strip(), "err" if i["level"] == "bad" else "info")
        if not tell and before != self.hub.attention.brief():
            await self.hub.broadcast()

    def state(self) -> dict:
        r = self.hub.reports.latest()
        return {"now": self.hub.attention.brief(), "battery": self.hub.battery.brief(), "warnings": self.hub.imgw.brief(),
                "backup": {"at": self.hub.backup.meta.get("at", 0), "drive": self.hub.backup.meta.get("drive", "off")},
                "report": {k: r[k] for k in ("id", "title", "kwh", "zl", "pct", "days")} if r else None}

    def restart_later(self):
        """Restart uslugi po przywroceniu ustawien (najpierw odpowiedz, potem restart). Testy podmieniaja."""
        asyncio.create_task(self.hub.commands.run("restart"))

    async def restore(self, data: dict) -> dict:
        res = await asyncio.get_running_loop().run_in_executor(
            None, lambda: self.hub.backup.restore(data, self.hub.config.write, validate_panel))
        # to, co w pamieci, tez od razu nowe - zaden zapis przed restartem nie moze przywrocic starego
        self.hub.prefs.load()
        for x in (self.hub.auto, self.hub.estimates, self.hub.sensors, self.hub.rotation):
            x.load()
        self.hub.lists.__init__(self.hub.lists.path)
        self.restart_later()
        return dict(res, ok=True)
