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
import math
import random
import shutil
import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from aiohttp import ClientSession, ClientTimeout

log = logging.getLogger("domhub.energy")

ENERGY_DEFAULTS = {
    "enabled": True,
    "poll_seconds": 20,                 # odczyt urzadzen
    "sheet_resolution_minutes": 5,      # rozdzielczosc zakladki "5 minut"; musi dzielic 60
    "send_minutes": 5,                  # co ile minut wysylac aktualizacje do arkusza
    "samples_keep_days": 0,             # 0 = probki bez limitu czasu
    "min_free_mb": 500,                 # ostrzezenie, gdy na dysku zostaje mniej
    "db_file": "/var/lib/domhub/energy.db",
    "sheet_url": "",                    # adres Web App z Apps Script (.../exec)
    "sheet_secret": "",                 # tajny klucz uzgodniony z Apps Script
    "timezone": "Europe/Warsaw",
    "on_threshold_w": 2.0,              # od ilu W liczymy "czas pracy"
    "max_gap_seconds": 0,               # 0 = 3 x poll_seconds; dluzsza luka = brak pomiaru
    "batch_rows": 2000,                 # wierszy w jednej paczce do arkusza
    "ignore": [],                       # lista uid urzadzen, ktorych nie zliczamy
    "simulate": False,                  # udawane urzadzenia (osobna baza *-sim.db)
    "shelly": {"enabled": True, "discover": True, "hosts": []},
}
VALID_RES = (1, 2, 3, 4, 5, 6, 10, 12, 15, 20, 30, 60)
HOUR = 3600

HOUR_COLUMNS = ["ts", "czas", "id", "nazwa", "kwh", "moc_sr_w", "moc_max_w",
                "praca_min", "napiecie_sr_v", "pomiar_proc"]
MIN_COLUMNS = ["ts", "czas", "id", "moc_sr_w", "moc_max_w", "praca_min"]


def merged_config(user: dict | None) -> dict:
    cfg = json.loads(json.dumps(ENERGY_DEFAULTS))
    for k, v in (user or {}).items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    return cfg


def check_config(e: dict) -> list[str]:
    errors = []
    if int(e["sheet_resolution_minutes"]) not in VALID_RES:
        errors.append(f"sheet_resolution_minutes = {e['sheet_resolution_minutes']} nie dzieli 60. "
                      f"Dozwolone: {', '.join(map(str, VALID_RES))}")
    if not 5 <= int(e["poll_seconds"]) <= 300:
        errors.append("poll_seconds musi byc w zakresie 5-300")
    if not 1 <= int(e["send_minutes"]) <= 1440:
        errors.append("send_minutes musi byc w zakresie 1-1440")
    if int(e["samples_keep_days"]) < 0:
        errors.append("samples_keep_days nie moze byc ujemne (0 = bez limitu)")
    return errors


def num(x) -> float | None:
    if isinstance(x, bool) or x is None:
        return None
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


@dataclass
class Reading:
    uid: str                    # staly identyfikator: "zrodlo:id_natywne[:kanal]"
    name: str
    source: str
    ok: bool
    power_w: float | None = None
    voltage_v: float | None = None
    current_a: float | None = None
    on: bool | None = None


# --------------------------------------------------------------------------
# Zrodla danych (adaptery)
# --------------------------------------------------------------------------
class TuyaSource:
    """Czyta stan juz odpytanych urzadzen Tuya (odpytuje je hub.py, jedno polaczenie).

    Ktory DPS to moc i w jakiej skali: najpierw [devices."id"] w config.toml
    (power_dps, power_scale, ...), potem "mapping" z devices.json (tworzy go tuya-wizard),
    na koncu typowe wartosci gniazdek: 19 = W x 10, 20 = V x 10, 18 = mA.
    """
    name = "tuya"
    CODES = {"power": ("cur_power", "19", 10.0), "voltage": ("cur_voltage", "20", 10.0),
             "current": ("cur_current", "18", 1000.0)}

    def __init__(self, get_devices, overrides: dict):
        self.get_devices = get_devices
        self.overrides = overrides or {}
        self.meters: set[str] = set()

    @classmethod
    def dps_map(cls, mapping: dict, override: dict) -> dict:
        """-> {"power": (dps, dzielnik), "voltage": ..., "current": ...}"""
        out = {}
        by_code = {}
        for dps, m in (mapping or {}).items():
            if isinstance(m, dict) and m.get("code"):
                by_code[m["code"]] = (str(dps), m.get("values") or {})
        for what, (code, dflt_dps, dflt_div) in cls.CODES.items():
            dps, div = dflt_dps, dflt_div
            if code in by_code:
                dps, vals = by_code[code]
                scale = vals.get("scale") if isinstance(vals, dict) else None
                if isinstance(scale, int):
                    div = 10.0 ** scale
                    if what == "current" and str(vals.get("unit", "mA")).lower() == "ma":
                        div *= 1000.0
            dps = str(override.get(f"{what}_dps", dps))
            if f"{what}_scale" in override:
                div = float(override[f"{what}_scale"])
            out[what] = (dps, div)
        return out

    def is_meter(self, dev) -> bool:
        m = self.dps_map(getattr(dev, "mapping", {}), self.overrides.get(dev.id, {}))
        return num(dev.dps.get(m["power"][0])) is not None

    async def read(self, session=None) -> list[Reading]:
        out = []
        for dev in list(self.get_devices()):
            if not hasattr(dev, "key") or not hasattr(dev, "dps"):   # DemoDevice
                continue
            m = self.dps_map(getattr(dev, "mapping", {}), self.overrides.get(dev.id, {}))
            p_raw = num(dev.dps.get(m["power"][0]))
            if p_raw is not None:
                self.meters.add(dev.id)
            if dev.id not in self.meters:
                continue
            uid = f"tuya:{dev.id}"
            if not dev.online or p_raw is None or not getattr(dev, "fresh", True):   # stara wartosc to nie pomiar
                out.append(Reading(uid, dev.name, "tuya", ok=False))
                continue
            v_raw, i_raw = num(dev.dps.get(m["voltage"][0])), num(dev.dps.get(m["current"][0]))
            sw = dev.dps.get("1")
            out.append(Reading(uid, dev.name, "tuya", ok=True,
                               power_w=p_raw / m["power"][1],
                               voltage_v=None if v_raw is None else v_raw / m["voltage"][1],
                               current_a=None if i_raw is None else i_raw / m["current"][1],
                               on=sw if isinstance(sw, bool) else None))
        return out


class ShellySource:
    """Gniazdka/przekazniki Shelly przez lokalne HTTP (Gen1 /status, Gen2+ RPC).

    Adresy: lista [energy.shelly] hosts oraz automatyczne wykrywanie przez mDNS
    (wymaga biblioteki zeroconf; bez niej dziala tylko lista hosts).
    NIEPRZETESTOWANE na prawdziwym Shelly - logika sprawdzona na udawanym serwerze.
    """
    name = "shelly"

    def __init__(self, cfg: dict):
        self.hosts: set[str] = set(cfg.get("hosts") or [])
        self.found: set[str] = set()
        self.info: dict[str, dict] = {}
        self.uids: dict[str, set[str]] = {}
        self.discover = bool(cfg.get("discover", True))
        self._zc = None

    def start(self):
        if not self.discover:
            return
        try:
            from zeroconf import ServiceBrowser, ServiceListener, Zeroconf
        except ImportError:
            log.info("Shelly: brak biblioteki zeroconf - wykrywanie wylaczone (uzyj [energy.shelly] hosts)")
            return
        src = self

        class Listener(ServiceListener):
            def add_service(self, zc, type_, name):
                if type_.startswith("_http.") and not name.lower().startswith("shelly"):
                    return
                try:
                    info = zc.get_service_info(type_, name, 3000)
                except Exception:  # noqa: BLE001
                    info = None
                if info:
                    for addr in info.parsed_addresses():
                        if "." in addr and addr not in src.found:
                            src.found.add(addr)
                            log.info("Shelly: wykryto %s (%s)", addr, name)
                            break

            update_service = add_service

            def remove_service(self, zc, type_, name):
                pass

        try:
            self._zc = Zeroconf()
            ServiceBrowser(self._zc, ["_shelly._tcp.local.", "_http._tcp.local."], Listener())
        except Exception as exc:  # noqa: BLE001
            log.warning("Shelly: mDNS nie wystartowal: %s", exc)
            self._zc = None

    def stop(self):
        if self._zc:
            try:
                self._zc.close()
            except Exception:  # noqa: BLE001
                pass

    async def _get(self, session: ClientSession, url: str):
        async with session.get(url, timeout=ClientTimeout(total=4)) as resp:
            resp.raise_for_status()
            return await resp.json(content_type=None)

    async def _read_host(self, session: ClientSession, host: str) -> list[Reading]:
        try:
            info = self.info.get(host)
            if info is None:
                j = await self._get(session, f"http://{host}/shelly")
                gen = int(j.get("gen") or 1)
                dev_id = j.get("id") or (j.get("mac") or "").lower() or host
                info = {"gen": gen, "id": dev_id, "name": j.get("name") or dev_id}
                self.info[host] = info
            out = []
            if info["gen"] >= 2:
                st = await self._get(session, f"http://{host}/rpc/Shelly.GetStatus")
                chans = [(k, v) for k, v in st.items() if isinstance(v, dict) and "apower" in v]
                for key, ch in chans:
                    name = info["name"] if len(chans) == 1 else f"{info['name']} {key}"
                    p = num(ch.get("apower"))
                    out.append(Reading(f"shelly:{info['id']}:{key}", name, "shelly", ok=p is not None,
                                       power_w=p, voltage_v=num(ch.get("voltage")),
                                       current_a=num(ch.get("current")),
                                       on=ch.get("output") if isinstance(ch.get("output"), bool) else None))
            else:
                st = await self._get(session, f"http://{host}/status")
                meters = st.get("meters") or st.get("emeters") or []
                relays = st.get("relays") or []
                for n, mtr in enumerate(meters):
                    name = info["name"] if len(meters) == 1 else f"{info['name']} {n}"
                    p = num(mtr.get("power"))
                    sw = relays[n].get("ison") if n < len(relays) and isinstance(relays[n], dict) else None
                    out.append(Reading(f"shelly:{info['id']}:meter{n}", name, "shelly", ok=p is not None,
                                       power_w=p, voltage_v=num(mtr.get("voltage")),
                                       on=sw if isinstance(sw, bool) else None))
            self.uids[host] = {r.uid for r in out}
            return out
        except Exception as exc:  # noqa: BLE001
            log.debug("Shelly %s: %s", host, exc)
            self.info.pop(host, None)   # przy nastepnej probie odczytaj info od nowa (np. nowe IP)
            return [Reading(uid, uid, "shelly", ok=False) for uid in self.uids.get(host, ())]

    async def read(self, session: ClientSession | None = None) -> list[Reading]:
        hosts = sorted(self.hosts | self.found)
        if not hosts or session is None:
            return []
        res = await asyncio.gather(*(self._read_host(session, h) for h in hosts))
        return merge_readings(r for part in res for r in part)


def merge_readings(readings) -> list[Reading]:
    """To samo urzadzenie pod dwoma adresami (nowe IP po restarcie routera): udany odczyt wygrywa ze starym adresem."""
    out: dict[str, Reading] = {}
    for r in readings:
        if r.uid not in out or (r.ok and not out[r.uid].ok):
            out[r.uid] = r
    return list(out.values())


class SimSource:
    """Udawane urzadzenia: lodowka (cykle sprezarki), komputer, mikrofala. Do testow."""
    name = "sim"

    def __init__(self, fail_rate: float = 0.02):
        self.fail_rate = fail_rate

    async def read(self, session=None) -> list[Reading]:
        t = time.time()
        hour = datetime.now().hour
        out = []
        ph = t % 2400                                # lodowka: 15 min pracy / 25 min przerwy
        fridge = 82.0 + 6 * math.sin(ph / 90) if ph < 900 else 0.8
        pc = (65 + 50 * abs(math.sin(t / 700))) if 8 <= hour < 24 else 1.8
        mw = 1150.0 if (t % 10800) < 150 else 1.2   # mikrofala: 2,5 min co 3 h
        for uid, name, p in (("sim:lodowka", "LODÓWKA (sim)", fridge),
                             ("sim:komputer", "KOMPUTER (sim)", pc),
                             ("sim:mikrofala", "MIKROFALA (sim)", mw)):
            if random.random() < self.fail_rate:
                out.append(Reading(uid, name, "sim", ok=False))
            else:
                out.append(Reading(uid, name, "sim", ok=True, power_w=round(p, 1),
                                   voltage_v=round(229 + random.random() * 4, 1), on=p > 2))
        return out


# --------------------------------------------------------------------------
# Baza SQLite (wszystkie operacje w jednym watku)
# --------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS devices(
    n INTEGER PRIMARY KEY, uid TEXT UNIQUE NOT NULL, source TEXT, name TEXT,
    first_seen INTEGER, last_seen INTEGER);
CREATE TABLE IF NOT EXISTS samples(
    dev INTEGER NOT NULL, ts INTEGER NOT NULL, ok INTEGER NOT NULL,
    p REAL, v REAL, i REAL, sw INTEGER,
    PRIMARY KEY(dev, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS buckets(
    kind TEXT NOT NULL, dev INTEGER NOT NULL, start INTEGER NOT NULL,
    wh REAL, avg_w REAL, max_w REAL, on_s INTEGER, cover_s INTEGER, v_avg REAL,
    n_ok INTEGER, n_all INTEGER, rev INTEGER NOT NULL,
    PRIMARY KEY(kind, dev, start)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS buckets_rev ON buckets(rev);
"""


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        self.uid_n: dict[str, int] = {}
        self.names: dict[str, str] = {}
        for n, uid, name in self.db.execute("SELECT n, uid, name FROM devices"):
            self.uid_n[uid], self.names[uid] = n, name

    # --- meta ----------------------------------------------------------------
    def get(self, k, default=None):
        row = self.db.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return json.loads(row[0]) if row else default

    def put(self, k, v):
        self.db.execute("INSERT INTO meta(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                        (k, json.dumps(v)))

    def next_revs(self, count: int) -> int:
        """Rezerwuje `count` kolejnych numerow rewizji, zwraca pierwszy."""
        first = int(self.get("rev", 0)) + 1
        self.put("rev", first + count - 1)
        return first

    # --- zapis probek ----------------------------------------------------------
    def add_samples(self, ts: int, readings: list[Reading]) -> list[str]:
        """Zapis jednej serii odczytow (jedna transakcja). Zwraca uid nowych urzadzen."""
        new = []
        self.db.execute("BEGIN")
        try:
            rows = []
            for r in readings:
                n = self.uid_n.get(r.uid)
                if n is None:
                    cur = self.db.execute(
                        "INSERT INTO devices(uid, source, name, first_seen, last_seen) VALUES(?,?,?,?,?)",
                        (r.uid, r.source, r.name, ts, ts))
                    n = self.uid_n[r.uid] = cur.lastrowid
                    self.names[r.uid] = r.name
                    new.append(r.uid)
                elif r.name and r.name != self.names.get(r.uid) and r.name != r.uid:
                    self.db.execute("UPDATE devices SET name=? WHERE n=?", (r.name, n))
                    self.names[r.uid] = r.name
                rows.append((n, ts, 1 if r.ok else 0,
                             None if r.power_w is None else round(r.power_w, 2),
                             None if r.voltage_v is None else round(r.voltage_v, 1),
                             None if r.current_a is None else round(r.current_a, 3),
                             None if r.on is None else int(r.on)))
            self.db.executemany("INSERT OR REPLACE INTO samples VALUES(?,?,?,?,?,?,?)", rows)
            af = self.get("agg_from")
            if af is not None and ts < int(af):   # probka "z przeszlosci" (np. korekta zegara)
                self.put("agg_from", ts)
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise
        return new

    # --- przedzialy -------------------------------------------------------------
    def aggregate(self, now: float, res_min: int, poll: int, max_gap: int, thr: float,
                  start: int | None = None) -> int:
        """Przelicza przedzialy godzinowe ('h') i `res_min`-minutowe ('m') od godziny
        zawierajacej `start` (domyslnie: od ostatniego niezamknietego miejsca) do teraz.
        Zmienione wiersze dostaja nowe numery rewizji (= do wyslania). Zwraca ich liczbe."""
        now = int(now)
        if start is None:
            start = self.get("agg_from")
            if start is None:
                row = self.db.execute("SELECT MIN(ts) FROM samples").fetchone()
                start = row[0] if row and row[0] is not None else now
        start_h = int(start) - int(start) % HOUR
        size_m = res_min * 60
        sizes = {"h": HOUR, "m": size_m}
        changed = []
        for uid, n in list(self.uid_n.items()):
            smp = self.db.execute("SELECT ts, ok, p, v FROM samples WHERE dev=? AND ts>=? ORDER BY ts",
                                  (n, start_h - max_gap)).fetchall()
            if not smp:
                continue
            acc = {"h": {}, "m": {}}

            def bucket(kind, bs):
                b = acc[kind].get(bs)
                if b is None:   # [Ws, cover_s, on_s, max_w, n_all, n_ok, v_sum, v_n]
                    b = acc[kind][bs] = [0.0, 0, 0, None, 0, 0, 0.0, 0]
                return b

            good = [(ts, p) for ts, ok, p, v in smp if ok and p is not None]
            for k, (ts, p) in enumerate(good):
                end = (min(good[k + 1][0], ts + max_gap) if k + 1 < len(good)
                       else min(ts + poll, now))
                t = max(ts, start_h)
                if end <= t:
                    continue
                for kind, size in sizes.items():
                    tt = t
                    while tt < end:
                        bs = tt - tt % size
                        e = min(end, bs + size)
                        d = e - tt
                        b = bucket(kind, bs)
                        b[0] += p * d
                        b[1] += d
                        if p >= thr:
                            b[2] += d
                        b[3] = p if b[3] is None else max(b[3], p)
                        tt = e
            for ts, ok, p, v in smp:
                if ts < start_h:
                    continue
                for kind, size in sizes.items():
                    b = bucket(kind, ts - ts % size)
                    b[4] += 1
                    if ok:
                        b[5] += 1
                        if v is not None:
                            b[6] += v
                            b[7] += 1
            for kind, size in sizes.items():
                old = {row[0]: row[1:] for row in self.db.execute(
                    "SELECT start, wh, avg_w, max_w, on_s, cover_s, v_avg, n_ok, n_all FROM buckets "
                    "WHERE kind=? AND dev=? AND start>=?", (kind, n, start_h))}
                for bs, b in acc[kind].items():
                    vals = (round(b[0] / 3600, 3),
                            round(b[0] / b[1], 1) if b[1] else None,
                            None if b[3] is None else round(b[3], 1),
                            int(b[2]), int(b[1]),
                            round(b[6] / b[7], 1) if b[7] else None,
                            b[5], b[4])
                    if old.get(bs) != vals:
                        changed.append((kind, n, bs) + vals)
        if changed:
            first = self.next_revs(len(changed))
            self.db.execute("BEGIN")
            self.db.executemany(
                "INSERT INTO buckets(kind, dev, start, wh, avg_w, max_w, on_s, cover_s, v_avg, n_ok, n_all, rev) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(kind, dev, start) DO UPDATE SET "
                "wh=excluded.wh, avg_w=excluded.avg_w, max_w=excluded.max_w, on_s=excluded.on_s, "
                "cover_s=excluded.cover_s, v_avg=excluded.v_avg, n_ok=excluded.n_ok, "
                "n_all=excluded.n_all, rev=excluded.rev",
                [row + (first + k,) for k, row in enumerate(changed)])
            self.db.execute("COMMIT")
        # przedzialy starsze niz (teraz - luka - odczyt) sa juz zamkniete
        self.put("agg_from", max(now - max_gap - poll, start_h))
        return len(changed)

    def change_resolution(self, res_min: int, poll: int, max_gap: int, thr: float, now: float) -> int | None:
        """Po zmianie sheet_resolution_minutes: przelicza przedzialy 'm' tam, gdzie sa probki.
        Zwraca czas, od ktorego arkusz ma wymienic zakladke "5 minut" (albo None)."""
        prev = self.get("res")
        self.put("res", res_min)
        if prev is None or int(prev) == res_min:
            return None
        frm = self.full_start()
        if frm is None:
            return None
        self.db.execute("DELETE FROM buckets WHERE kind='m' AND start>=?", (frm,))
        self.put("agg_from", frm)
        self.aggregate(now, res_min, poll, max_gap, thr, start=frm)
        reset = self.get("reset", {}) or {}
        reset["min_from"] = min(frm, reset.get("min_from", frm))
        self.put("reset", reset)
        log.warning("Zmiana rozdzielczosci %s -> %s min: przeliczono od %s", prev, res_min, frm)
        return frm

    def full_start(self) -> int | None:
        """Od kiedy mamy komplet probek (po retencji pierwsza pelna godzina)."""
        cut = self.get("samples_from")
        row = self.db.execute("SELECT MIN(ts) FROM samples").fetchone()
        if not row or row[0] is None:
            return None
        frm = row[0] - row[0] % HOUR
        if cut is not None:
            frm = max(frm, int(cut) + HOUR)
        return frm

    def rebuild(self, res_min, poll, max_gap, thr, now) -> int:
        """Przelicza wszystko, co sie da, i oznacza wszystkie przedzialy do ponownej wysylki."""
        frm = self.full_start()
        if frm is not None:
            self.aggregate(now, res_min, poll, max_gap, thr, start=frm)
        keys = self.db.execute("SELECT kind, dev, start FROM buckets ORDER BY start, kind, dev").fetchall()
        if keys:
            first = self.next_revs(len(keys))
            self.db.execute("BEGIN")
            self.db.executemany("UPDATE buckets SET rev=? WHERE kind=? AND dev=? AND start=?",
                                [(first + k,) + key for k, key in enumerate(keys)])
            self.db.execute("COMMIT")
        self.put("reset", {"hour_from": 0, "min_from": 0})
        return len(keys)

    # --- wysylka ------------------------------------------------------------------
    def pending(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM buckets WHERE rev>?",
                               (int(self.get("sent_rev", 0)),)).fetchone()[0]

    def batch(self, limit: int):
        sent = int(self.get("sent_rev", 0))
        rows = self.db.execute(
            "SELECT b.kind, d.uid, d.name, b.start, b.wh, b.avg_w, b.max_w, b.on_s, b.cover_s, "
            "b.v_avg, b.rev FROM buckets b JOIN devices d ON d.n=b.dev "
            "WHERE b.rev>? ORDER BY b.rev LIMIT ?", (sent, limit)).fetchall()
        return rows

    def confirm(self, max_rev: int, reset_sent: dict | None):
        self.db.execute("BEGIN")
        self.put("sent_rev", max(int(self.get("sent_rev", 0)), max_rev))
        if reset_sent:
            cur = self.get("reset", {}) or {}
            if cur == reset_sent:
                self.db.execute("DELETE FROM meta WHERE k='reset'")
        self.db.execute("COMMIT")

    def device_list(self):
        return self.db.execute(
            "SELECT d.uid, d.name, d.source, d.first_seen, "
            "(SELECT MAX(ts) FROM samples s WHERE s.dev=d.n) FROM devices d ORDER BY d.n").fetchall()

    # --- retencja -------------------------------------------------------------------
    def retention(self, keep_days: int, now: float, need_sent: bool) -> int:
        if keep_days <= 0:
            return 0
        cut = int(now) - keep_days * 86400
        agg_from = self.get("agg_from")
        if agg_from is None:
            return 0
        cut = min(cut, int(agg_from) - HOUR)
        if need_sent:   # nie kasuj probek, z ktorych przedzialy nie zostaly potwierdzone przez arkusz
            row = self.db.execute("SELECT MIN(start) FROM buckets WHERE rev>?",
                                  (int(self.get("sent_rev", 0)),)).fetchone()
            if row and row[0] is not None:
                cut = min(cut, row[0])
        cut -= cut % HOUR
        deleted = 0
        for n in self.uid_n.values():
            cur = self.db.execute("DELETE FROM samples WHERE dev=? AND ts<?", (n, cut))
            deleted += cur.rowcount
        if cut > int(self.get("samples_from", 0) or 0):
            self.put("samples_from", cut)
        return deleted

    # --- odczyt dla panelu ----------------------------------------------------------
    def samples_range(self, uid: str, frm: int, to: int, limit: int = 20000):
        n = self.uid_n.get(uid)
        if n is None:
            return []
        return self.db.execute("SELECT ts, ok, p, v, sw FROM samples WHERE dev=? AND ts>=? AND ts<? "
                               "ORDER BY ts LIMIT ?", (n, frm, to, limit)).fetchall()

    def buckets_range(self, kind: str, uid: str, frm: int, to: int, limit: int = 20000):
        n = self.uid_n.get(uid)
        if n is None:
            return []
        return self.db.execute("SELECT start, wh, avg_w, max_w, on_s, cover_s FROM buckets "
                               "WHERE kind=? AND dev=? AND start>=? AND start<? ORDER BY start LIMIT ?",
                               (kind, n, frm, to, limit)).fetchall()

    def summary(self, day_start: int, month_start: int, since_24h: int, res_min: int):
        """kWh dzis i w tym miesiacu oraz stale zuzycie (min. sredniej 5-min z ostatniej doby)."""
        out = {}
        for n, today, month in self.db.execute(
                "SELECT dev, SUM(CASE WHEN start>=? THEN wh ELSE 0 END), SUM(wh) FROM buckets "
                "WHERE kind='h' AND start>=? GROUP BY dev", (day_start, month_start)):
            out[n] = {"today_kwh": round((today or 0) / 1000, 3), "month_kwh": round((month or 0) / 1000, 3)}
        min_cover = int(res_min * 60 * 0.8)
        for n, base in self.db.execute(
                "SELECT dev, MIN(avg_w) FROM buckets WHERE kind='m' AND start>=? AND cover_s>=? "
                "AND avg_w IS NOT NULL GROUP BY dev", (since_24h, min_cover)):
            out.setdefault(n, {"today_kwh": 0.0, "month_kwh": 0.0})["baseline_w"] = round(base, 1)
        names = {n: (uid, self.names.get(uid, uid)) for uid, n in self.uid_n.items()}
        return [dict(v, id=names[n][0], name=names[n][1]) for n, v in out.items() if n in names]

    def energy_between(self, frm: int, to: int):
        """kWh na urzadzenie w [frm, to): pelne godziny z przedzialow godzinowych, brzegi z 5-minutowych."""
        out = {}
        h0 = -(-frm // HOUR) * HOUR          # pierwsza pelna godzina
        h1 = (to // HOUR) * HOUR
        q = ("SELECT dev, SUM(wh) FROM buckets WHERE kind=? AND start>=? AND start<? GROUP BY dev")
        parts = [("h", h0, h1)] if h1 > h0 else []
        parts += [("m", frm, min(h0, to))] if h1 > h0 else [("m", frm, to)]
        if h1 > h0:
            parts.append(("m", h1, to))
        for kind, a, b in parts:
            if b <= a:
                continue
            for n, wh in self.db.execute(q, (kind, a, b)):
                out[n] = out.get(n, 0.0) + (wh or 0.0)
        names = {n: (uid, self.names.get(uid, uid)) for uid, n in self.uid_n.items()}
        return [{"id": names[n][0], "name": names[n][1], "kwh": round(wh / 1000, 4)} for n, wh in out.items() if n in names]

    def hours(self, frm: int, to: int):
        """Przedzialy godzinowe wszystkich urzadzen: [(uid, start, Wh, sekundy pomiaru)] i nazwy (raport, "Na teraz")."""
        uid = {n: u for u, n in self.uid_n.items()}
        rows = self.db.execute("SELECT dev, start, wh, cover_s FROM buckets WHERE kind='h' AND start>=? AND start<?", (frm, to)).fetchall()
        return [(uid[n], s, wh, c) for n, s, wh, c in rows if n in uid], dict(self.names)

    def series_total(self, kind: str, frm: int, to: int):
        """Suma po urzadzeniach: [start, moc srednia W (suma), Wh]."""
        return self.db.execute("SELECT start, ROUND(SUM(avg_w), 1), ROUND(SUM(wh), 3) FROM buckets "
                               "WHERE kind=? AND start>=? AND start<? GROUP BY start ORDER BY start",
                               (kind, frm, to)).fetchall()

    def close(self):
        try:
            self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            self.db.close()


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
