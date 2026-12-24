"""Baza pomiarow (SQLite, wszystkie operacje w jednym watku): probki, przedzialy, godziny i kolejka do arkusza."""
from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path

from domhub.energy.sources import Reading

log = logging.getLogger("domhub.energy")

HOUR = 3600
HOUR_COLUMNS = ["ts", "czas", "id", "nazwa", "kwh", "moc_sr_w", "moc_max_w",
                "praca_min", "napiecie_sr_v", "pomiar_proc"]
MIN_COLUMNS = ["ts", "czas", "id", "moc_sr_w", "moc_max_w", "praca_min"]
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
