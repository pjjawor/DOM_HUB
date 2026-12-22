"""Raport tygodniowy pradu: pelny tydzien (poniedzialek-niedziela) porownany z poprzednim.

kWh z bazy na Chromebooku (przedzialy godzinowe), zlotowki tylko z arkusza (akcja "koszt"). Urzadzenie jest porownywane tylko,
gdy w OBU tygodniach ma pomiar przez co najmniej 80% czasu - inaczej "wzrost" bylby skutkiem brakow w danych.
Zapis: reports.json (ostatnie KEEP). Test: tests/test_care.py.
"""
from __future__ import annotations

import json
import logging
import time
from datetime import date, datetime, timedelta
from pathlib import Path

log = logging.getLogger("domhub.report")

KEEP = 12
COVER = 0.8                 # tyle czasu musi byc zmierzone, zeby porownywac
CHANGE_PCT, CHANGE_KWH = 20, 0.4
DAYS = ("poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela")
DAYS_IN = ("w poniedziałek", "we wtorek", "w środę", "w czwartek", "w piątek", "w sobotę", "w niedzielę")
MONTHS = ("stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia", "września", "października", "listopada", "grudnia")


def pl(x: float, d: int = 1) -> str:
    return f"{x:.{d}f}".replace(".", ",")


def zl(x: float) -> str:
    return pl(x, 2) + " zł"


def monday(now: float, tz, back: int = 0) -> date:
    d = datetime.fromtimestamp(now, tz).date()
    return d - timedelta(days=d.weekday() + 7 * back)


def bounds(mon: date, tz) -> list[int]:
    """8 granic dob (polnoc czasu lokalnego): takze w tygodniu zmiany czasu doby maja 23 albo 25 h."""
    return [int(datetime(d.year, d.month, d.day, tzinfo=tz).timestamp()) for d in (mon + timedelta(days=i) for i in range(8))]


def span_text(mon: date) -> str:
    sun = mon + timedelta(days=6)
    return (f"{mon.day}" if mon.month == sun.month else f"{mon.day} {MONTHS[mon.month - 1]}") + f"–{sun.day} {MONTHS[sun.month - 1]}"


def total(rows, frm: int, to: int) -> dict[str, dict]:
    """rows: (uid, start, wh, cover_s) -> {uid: {kwh, cover (0-1)}}."""
    out: dict[str, dict] = {}
    for uid, start, wh, cover in rows:
        if frm <= start < to:
            x = out.setdefault(uid, {"kwh": 0.0, "cover": 0.0})
            x["kwh"] += (wh or 0) / 1000
            x["cover"] += (cover or 0) / (to - frm)
    return out


def build(rows, names: dict, mon: date, tz, now: float) -> dict | None:
    rows = list(rows)
    b, p = bounds(mon, tz), bounds(mon - timedelta(days=7), tz)
    cur, prev = total(rows, b[0], b[7]), total(rows, p[0], p[7])
    if not cur or max(x["cover"] for x in cur.values()) < 0.5:
        return None                                    # mniej niz pol tygodnia pomiaru - raport bylby zmyslony
    devs, c_sum, p_sum = [], 0.0, 0.0
    for uid, x in cur.items():
        q = prev.get(uid)
        same = bool(q) and x["cover"] >= COVER and q["cover"] >= COVER
        if same:
            c_sum, p_sum = c_sum + x["kwh"], p_sum + q["kwh"]
        devs.append({"id": uid, "name": names.get(uid, uid), "kwh": round(x["kwh"], 2), "prev": round(q["kwh"], 2) if same else None})
    devs.sort(key=lambda d: -d["kwh"])
    days = [round(sum((wh or 0) for _u, s, wh, _c in rows if b[i] <= s < b[i + 1]) / 1000, 2) for i in range(7)]
    pct = round(100 * (c_sum - p_sum) / p_sum) if p_sum >= 0.5 else None
    rep = {"id": mon.isoformat(), "title": span_text(mon), "from": b[0], "to": b[7], "kwh": round(sum(x["kwh"] for x in cur.values()), 2), "pct": pct,
           "prev_kwh": round(p_sum, 2) if pct is not None else None, "cover": round(100 * max(x["cover"] for x in cur.values())), "days": days,
           "devices": devs, "zl": None, "created": round(now)}
    rep["notes"] = notes(rep)
    return rep


def notes(rep: dict) -> list[str]:
    out = []
    ch = [(d["kwh"] - d["prev"], d) for d in rep["devices"] if d["prev"] is not None]
    ch = [(x, d) for x, d in ch if abs(x) >= CHANGE_KWH and abs(x) * 100 >= CHANGE_PCT * max(d["prev"], 0.01)]
    for x, d in sorted(ch, key=lambda c: -abs(c[0]))[:3]:
        out.append(f"{'📈' if x > 0 else '📉'} {d['name']}: {pl(d['kwh'])} kWh, o {pl(abs(x))} kWh {'więcej' if x > 0 else 'mniej'} niż tydzień wcześniej.")
    if any(rep["days"]):
        i = max(range(7), key=lambda k: rep["days"][k])
        out.append(f"📅 Najwięcej prądu poszło {DAYS_IN[i]}: {pl(rep['days'][i])} kWh.")
    if rep["pct"] is None:
        out.append("ℹ️ Nie porównuję z poprzednim tygodniem, bo brakuje z niego pomiarów.")
    if rep["cover"] < 95:
        out.append(f"⚠️ Pomiar działał przez {rep['cover']}% tygodnia, więc zużycie mogło być większe.")
    return out


def spoken(rep: dict | None) -> str:
    if not rep:
        return "Nie mam jeszcze raportu tygodniowego. Powstaje w poniedziałek rano, po pełnym tygodniu pomiarów."
    t = f"Tydzień {rep['title'].replace('–', ' do ')}: zmierzone urządzenia zużyły {pl(rep['kwh'])} kilowatogodzin"
    t += f", czyli {zl(rep['zl'])}." if rep.get("zl") else "."
    if rep["pct"] is not None:
        t += " To tyle samo co tydzień wcześniej." if rep["pct"] == 0 else f" To o {abs(rep['pct'])} procent {'więcej' if rep['pct'] > 0 else 'mniej'} niż tydzień wcześniej."
    if rep["devices"]:
        t += f" Najwięcej: {rep['devices'][0]['name']}, {pl(rep['devices'][0]['kwh'])}."
    return t


class Reports:
    HOUR = 6                # poniedzialek od tej godziny

    def __init__(self, path: Path, tz, clock=time.time):
        self.path, self.tz, self.clock = Path(path), tz, clock
        self.items: list[dict] = []
        self.seen = ""
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            self.items = [x for x in d.get("items") or [] if isinstance(x, dict) and x.get("id") and "devices" in x][:KEEP]
            self.seen = str(d.get("seen") or "")
        except (OSError, ValueError, AttributeError):
            pass

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"items": self.items[:KEEP], "seen": self.seen}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def latest(self) -> dict | None:
        return self.items[0] if self.items else None

    def missing(self) -> list[date]:
        """Tygodnie bez raportu (od najnowszego), najwyzej 4 wstecz; swiezy dopiero w poniedzialek o HOUR."""
        now = self.clock()
        first = 1 if datetime.fromtimestamp(now - self.HOUR * 3600, self.tz).date() >= monday(now, self.tz) else 2
        have = {r["id"] for r in self.items}
        return [m for m in (monday(now, self.tz, k) for k in range(first, first + 4)) if m.isoformat() not in have]

    async def update(self, hours, cost=None) -> bool:
        """hours(frm, to) -> (wiersze, nazwy); cost(frm, to) -> odpowiedz arkusza. True, gdy cos sie zmienilo."""
        changed = False
        todo = self.missing()
        if todo:
            rows, names = await hours(bounds(todo[-1] - timedelta(days=7), self.tz)[0], bounds(todo[0], self.tz)[7])
            for mon in todo:
                rep = build(rows, names, mon, self.tz, self.clock())
                if rep:
                    self.items.append(rep)
                    changed = True
            self.items.sort(key=lambda r: r["id"], reverse=True)
            self.items = self.items[:KEEP]
        if cost:
            for rep in self.items[:4]:
                if rep.get("zl") is not None:
                    continue
                r = await cost(rep["from"], rep["to"])
                if not r or not r.get("ok"):
                    break                                # arkusz zajety - nastepna proba za pol godziny
                rep["zl"] = round(float(r.get("zl") or 0), 2)
                per = r.get("urzadzenia") or {}
                for d in rep["devices"]:
                    if d["id"] in per:
                        d["zl"] = round(float(per[d["id"]].get("zl") or 0), 2)
                changed = True
        if changed:
            self.save()
        return changed

    def unseen(self) -> dict | None:
        """Swiezy raport, ktorego nikt nie otworzyl (przypominamy przez 4 dni od konca tygodnia)."""
        r = self.latest()
        return r if r and r["id"] != self.seen and self.clock() - r["to"] < 4 * 86400 else None

    def mark(self):
        if self.items and self.seen != self.items[0]["id"]:
            self.seen = self.items[0]["id"]
            self.save()
