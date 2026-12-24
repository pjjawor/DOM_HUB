#!/usr/bin/env python3
"""DomHub - kolektor zuzycia pradu.

Probki co `poll_seconds` ze wszystkich urzadzen z pomiarem -> SQLite (zrodlo prawdy)
-> przedzialy (domyslnie 5 min) i godzinowe -> wysylka do Arkusza Google (Apps Script).
Zasada projektu: Chromebook mierzy, arkusz interpretuje. Tu nie ma zlotowek.

Zrodla danych sa wymienne (adaptery): Tuya (tinytuya, lokalnie), Shelly (HTTP, lokalnie),
symulacja (testy). Kazdy adapter zwraca te same obiekty Reading, wiec reszta kodu nie wie,
jakiej firmy jest urzadzenie. Nowe urzadzenie rejestruje sie samo przy pierwszym odczycie.
"""
from __future__ import annotations

import asyncio
import json
import logging
import shutil
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from aiohttp import ClientSession, ClientTimeout

from domhub.energy.sources import Reading, ShellySource, SimSource, TuyaSource
from domhub.energy.store import HOUR, HOUR_COLUMNS, MIN_COLUMNS, Store

log = logging.getLogger("domhub.energy")


# --------------------------------------------------------------------------
# Zrodla danych (adaptery)
# --------------------------------------------------------------------------


# --------------------------------------------------------------------------
# Baza SQLite (wszystkie operacje w jednym watku)
# --------------------------------------------------------------------------


# --------------------------------------------------------------------------
# Kolektor
# --------------------------------------------------------------------------
class EnergyCollector:
    def __init__(self, cfg: dict, get_tuya_devices=None, tuya_overrides: dict | None = None):
        self.cfg = cfg
        self.poll = int(cfg["poll_seconds"])
        self.res = int(cfg["sheet_resolution_minutes"])
        self.max_gap = int(cfg["max_gap_seconds"]) or 3 * self.poll
        self.thr = float(cfg["on_threshold_w"])
        self.tz = ZoneInfo(cfg.get("timezone") or "Europe/Warsaw")
        self.ignore = set(cfg.get("ignore") or [])
        db = Path(cfg["db_file"])
        if cfg.get("simulate"):
            db = db.with_name(db.stem + "-sim" + db.suffix)
        self.db_path = db
        self.sources = []
        if cfg.get("simulate"):
            self.sources.append(SimSource())
        if get_tuya_devices is not None:
            self.sources.append(TuyaSource(get_tuya_devices, tuya_overrides or {}))
        sh = cfg.get("shelly") or {}
        self.shelly = ShellySource(sh) if sh.get("enabled", True) else None
        if self.shelly:
            self.sources.append(self.shelly)
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="energy-db")
        self.store: Store | None = None
        self.session: ClientSession | None = None
        self.live: dict[str, dict] = {}
        self.sheet = {"configured": bool(cfg.get("sheet_url")), "last_ok": None,
                      "last_error": "", "pending": 0}
        self.disk = {"free_mb": None, "db_mb": None, "low": False}
        self.send_lock = asyncio.Lock()
        self.wake = asyncio.Event()
        self.task: asyncio.Task | None = None
        self.last_retention = 0.0

    async def db(self, fn, *args):
        return await asyncio.get_running_loop().run_in_executor(self.pool, fn, *args)

    # --- start / stop --------------------------------------------------------------
    async def start(self, session: ClientSession):
        self.session = session
        self.store = await self.db(Store, self.db_path)
        await self.db(self.store.change_resolution, self.res, self.poll, self.max_gap, self.thr, time.time())
        if self.shelly:
            await asyncio.get_running_loop().run_in_executor(None, self.shelly.start)
        self.task = asyncio.create_task(self.sender_loop())
        log.info("Kolektor: baza %s, odczyt co %d s, przedzialy %d min, wysylka co %s min, arkusz: %s",
                 self.db_path, self.poll, self.res, self.cfg["send_minutes"],
                 "tak" if self.sheet["configured"] else "nie skonfigurowany")

    async def stop(self):
        if self.task:
            self.task.cancel()
        if self.shelly:
            self.shelly.stop()
        if self.store:
            await self.db(self.store.close)
        self.pool.shutdown(wait=True)

    # --- odczyt -------------------------------------------------------------------
    async def tick(self, ts: float):
        """Wywolywane po kazdym odpytaniu urzadzen (co poll_seconds)."""
        if not self.store:
            return
        results = await asyncio.gather(*(s.read(self.session) for s in self.sources),
                                       return_exceptions=True)
        readings: list[Reading] = []
        for src, res in zip(self.sources, results):
            if isinstance(res, Exception):
                log.warning("Zrodlo %s: %s", src.name, res)
                continue
            readings.extend(r for r in res if r.uid not in self.ignore)
        if not readings:
            return
        try:
            new = await self.db(self.store.add_samples, int(ts), readings)
        except Exception as exc:  # noqa: BLE001
            log.error("Zapis probek: %s", exc)
            return
        for uid in new:
            log.info("Nowe urzadzenie z pomiarem: %s", uid)
        for r in readings:
            self.live[r.uid] = {"uid": r.uid, "name": r.name, "source": r.source, "ok": r.ok,
                                "power_w": r.power_w, "voltage_v": r.voltage_v, "on": r.on, "ts": int(ts)}

    # --- wysylka do arkusza -----------------------------------------------------------
    def local(self, ts: int) -> str:
        return datetime.fromtimestamp(ts, self.tz).strftime("%Y-%m-%d %H:%M")

    def _payload(self, rows, reset, devices) -> dict:
        hour, mins = [], []
        size_m = self.res * 60
        for kind, uid, name, start, wh, avg_w, max_w, on_s, cover_s, v_avg, rev in rows:
            if kind == "h":
                hour.append([start, self.local(start), uid, name, round(wh / 1000, 5), avg_w, max_w,
                             round(on_s / 60, 1), v_avg, round(min(100.0, 100.0 * cover_s / HOUR), 1)])
            else:
                mins.append([start, self.local(start), uid, avg_w, max_w, round(on_s / 60, 1)])
        return {
            "secret": self.cfg.get("sheet_secret", ""),
            "batch": uuid.uuid4().hex,
            "sent_at": int(time.time()),
            "timezone": str(self.tz),
            "resolution_min": self.res,
            "reset": reset or None,
            "devices": [{"id": u, "nazwa": n, "zrodlo": s, "od": self.local(f) if f else "",
                         "ostatni_odczyt": self.local(last) if last else ""}
                        for u, n, s, f, last in devices],
            "hour_columns": HOUR_COLUMNS, "hour": hour,
            "min_columns": MIN_COLUMNS, "min": mins,
            "min_size_s": size_m,
        }

    async def _post(self, payload: dict) -> dict:
        async with self.session.post(self.cfg["sheet_url"], json=payload,
                                     timeout=ClientTimeout(total=90)) as resp:
            text = await resp.text()
            if resp.status != 200:
                raise RuntimeError(f"HTTP {resp.status}: {text[:200]}")
        try:
            data = json.loads(text)
        except ValueError:
            raise RuntimeError(f"Arkusz nie zwrocil JSON: {text[:200]}") from None
        if not data.get("ok"):
            raise RuntimeError(f"Arkusz odrzucil dane: {data.get('error') or data}")
        return data

    async def sync(self) -> dict:
        """Przelicza przedzialy i wysyla zalegle wiersze paczkami. Zwraca podsumowanie."""
        async with self.send_lock:
            now = time.time()
            await self.db(self.store.aggregate, now, self.res, self.poll, self.max_gap, self.thr)
            sent_rows = 0
            if self.sheet["configured"]:
                while True:
                    rows = await self.db(self.store.batch, int(self.cfg["batch_rows"]))
                    if not rows:
                        break
                    reset = await self.db(self.store.get, "reset", None)
                    devices = await self.db(self.store.device_list)
                    payload = self._payload(rows, reset, devices)
                    try:
                        ans = await self._post(payload)
                        want = (len(payload["hour"]), len(payload["min"]))
                        got = (ans.get("hour"), ans.get("min"))
                        if ans.get("batch") != payload["batch"] or got != want:
                            raise RuntimeError(f"Potwierdzenie sie nie zgadza: wyslano {want}, "
                                               f"arkusz potwierdzil {got}")
                    except Exception as exc:  # noqa: BLE001
                        if self.sheet["last_error"] != str(exc):
                            log.warning("Wysylka do arkusza: %s", exc)
                        self.sheet["last_error"] = str(exc)
                        break
                    await self.db(self.store.confirm, max(r[-1] for r in rows), reset)
                    sent_rows += len(rows)
                    if self.sheet["last_error"]:
                        log.info("Wysylka do arkusza znowu dziala")
                    self.sheet.update(last_ok=int(time.time()), last_error="")
            self.sheet["pending"] = await self.db(self.store.pending)
            if now - self.last_retention > HOUR:
                self.last_retention = now
                deleted = await self.db(self.store.retention, int(self.cfg["samples_keep_days"]), now,
                                        self.sheet["configured"])
                if deleted:
                    log.info("Retencja: usunieto %d starych probek (przedzialy zostaja)", deleted)
            self._check_disk()
            return {"sent_rows": sent_rows, "pending": self.sheet["pending"],
                    "error": self.sheet["last_error"]}

    def _check_disk(self):
        try:
            free = shutil.disk_usage(self.db_path.parent).free / 2**20
            size = sum(p.stat().st_size for p in self.db_path.parent.glob(self.db_path.name + "*")) / 2**20
        except OSError:
            return
        low = free < float(self.cfg["min_free_mb"])
        if low and not self.disk["low"]:
            log.warning("Malo miejsca na dysku: %.0f MB wolne (baza %.0f MB)", free, size)
        self.disk = {"free_mb": round(free), "db_mb": round(size, 1), "low": low}

    async def sender_loop(self):
        period = int(self.cfg["send_minutes"]) * 60
        await asyncio.sleep(min(30, period))
        while True:
            try:
                await self.sync()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("sync")
            self.wake.clear()
            try:
                await asyncio.wait_for(self.wake.wait(), timeout=period)
            except asyncio.TimeoutError:
                pass

    async def rebuild(self) -> dict:
        async with self.send_lock:
            n = await self.db(self.store.rebuild, self.res, self.poll, self.max_gap, self.thr, time.time())
        log.warning("Odbudowa arkusza: %d przedzialow oznaczonych do wysylki", n)
        res = await self.sync()
        res["marked"] = n
        return res

    # --- stan dla panelu i hubctl -----------------------------------------------------
    def brief(self) -> dict:
        live = sorted(self.live.values(), key=lambda x: x["name"])
        return {"devices": len(live), "power_w": round(sum(x["power_w"] or 0 for x in live if x["ok"]), 1),
                "sheet_set": bool(self.cfg.get("sheet_url")),
                "sheet_ok": not self.sheet["last_error"], "pending": self.sheet["pending"],
                "sheet_last_ok": self.sheet["last_ok"], "sheet_error": self.sheet["last_error"][:160],
                "disk_low": self.disk["low"]}

    async def status(self) -> dict:
        devices = await self.db(self.store.device_list) if self.store else []
        return {
            "db": str(self.db_path), "simulate": bool(self.cfg.get("simulate")),
            "poll_seconds": self.poll, "resolution_min": self.res,
            "send_minutes": int(self.cfg["send_minutes"]),
            "samples_keep_days": int(self.cfg["samples_keep_days"]),
            "sources": [s.name for s in self.sources],
            "shelly_hosts": sorted((self.shelly.hosts | self.shelly.found)) if self.shelly else [],
            "devices": [{"id": u, "name": n, "source": s,
                         "first_seen": self.local(f) if f else "",
                         "last_sample": self.local(last) if last else "",
                         "live": self.live.get(u)} for u, n, s, f, last in devices],
            "sheet": self.sheet, "disk": self.disk,
        }

    async def summary(self) -> dict:
        now = time.time()
        lt = datetime.fromtimestamp(now, self.tz)
        day = lt.replace(hour=0, minute=0, second=0, microsecond=0)
        month = day.replace(day=1)
        async with self.send_lock:
            await self.db(self.store.aggregate, now, self.res, self.poll, self.max_gap, self.thr)
        rows = await self.db(self.store.summary, int(day.timestamp()), int(month.timestamp()),
                             int(now) - 86400, self.res)
        for r in rows:
            lv = self.live.get(r["id"]) or {}
            r["power_w"] = lv.get("power_w") if lv.get("ok") else None
            r["online"] = bool(lv.get("ok"))
        rows.sort(key=lambda r: -(r.get("today_kwh") or 0))
        live = [x for x in self.live.values() if x["ok"]]
        return {"ts": int(now), "power_w": round(sum(x["power_w"] or 0 for x in live), 1),
                "today_kwh": round(sum(r["today_kwh"] for r in rows), 3),
                "month_kwh": round(sum(r["month_kwh"] for r in rows), 3),
                "baseline_w": round(sum(r.get("baseline_w") or 0 for r in rows), 1),
                "devices": rows}

    async def energy_between(self, frm: int, to: int):
        now = time.time()
        async with self.send_lock:
            await self.db(self.store.aggregate, now, self.res, self.poll, self.max_gap, self.thr)
        return await self.db(self.store.energy_between, frm, to)

    async def hours(self, frm: int, to: int):
        async with self.send_lock:
            await self.db(self.store.aggregate, time.time(), self.res, self.poll, self.max_gap, self.thr)
        return await self.db(self.store.hours, frm, to)

    async def sheet_cost(self, frm: int, to: int, uids: list[str]) -> dict:
        """Koszt w zl liczy arkusz (cennik z datami) - Chromebook tylko pyta. Najpierw dosyla zalegle dane."""
        if not self.sheet["configured"]:
            return {"ok": False, "error": "arkusz Google nie jest połączony (hubctl sheet-setup)"}
        try:
            await asyncio.wait_for(self.sync(), timeout=40)
        except Exception as exc:  # noqa: BLE001
            log.warning("Wysylka przed pytaniem o koszt: %s", exc)
        try:
            return await self._post({"secret": self.cfg.get("sheet_secret", ""), "action": "koszt",
                                     "from": int(frm), "to": int(to), "ids": list(uids)})
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)}

    async def series_total(self, kind: str, frm: int, to: int):
        return await self.db(self.store.series_total, kind, frm, to)

    async def samples(self, uid: str, frm: int, to: int):
        return await self.db(self.store.samples_range, uid, frm, to)

    async def buckets(self, kind: str, uid: str, frm: int, to: int):
        return await self.db(self.store.buckets_range, kind, uid, frm, to)
