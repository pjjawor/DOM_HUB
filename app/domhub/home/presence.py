"""Obecnosc w domu: czy ktos jest, zeby ekran nie swiecil (i nie przewijal wiadomosci) do pustego mieszkania.

Bez dodatkowego sprzetu i bez uprawnien roota. Sygnaly:
- telefon w Wi-Fi: adres MAC telefonu w tablicy sasiadow jadra (ARP). Co `probe_seconds` wysylamy do telefonu
  pusty pakiet UDP (port 9, discard); jadro samo pyta telefon przez ARP, a wynik widac w `ip neigh`
  (REACHABLE = odpowiedzial). Telefon niewidoczny przez `away_minutes` = poza domem (telefony usypiaja Wi-Fi,
  dlatego margines, jak consider_home w Home Assistant). Nieznany adres IP telefonu: przeszukanie podsieci /24
  pakietami UDP najwyzej co 5 min.
- dotyk panelu albo glos: ktos jest przez `touch_minutes`,
- urzadzenia z pomiarem: wybrane urzadzenie pobiera wiecej niz prog W (np. komputer wlaczony),
- zapalone swiatlo (opcja),
- harmonogram "zwykle mnie nie ma", np. pn-pt 8:00-16:00 (z nazwa okna, np. "Praca"),
- telefon przez Bluetooth (bt_phones, bluetooth.bt_present): dziala tez przy wylaczonym Wi-Fi, bez parowania,
- zegarek przez Bluetooth (bt_watches): TYLKO znak powrotu po co najmniej `watch_hours` nieobecnosci - zegarek
  zostawiony w domu nigdy nie znaczy, ze ktos jest.
Kto i kiedy wrocil (jak dlugo go nie bylo, z ktorego okna) trafia do automatyzacji: presence.last_away.

Telefon, ktorego nie widac od ponad doby, choc ktos w tym czasie dotykal panelu albo mowil do Mochi, nie jest juz dowodem
nieobecnosci (wylaczone Wi-Fi w telefonie albo zmieniony adres prywatny) - panel prosi o sprawdzenie telefonu. Urzadzenie ponad progiem W
liczy sie jeszcze DEVICE_HOLD s po spadku mocy (komputer skacze wokol progu).

Zasada: "poza domem" wymaga dowodu nieobecnosci (telefon zniknal z sieci albo trwa harmonogram) i braku
jakiegokolwiek sygnalu obecnosci. Bez skonfigurowanego telefonu ani harmonogramu wykrywanie jest wylaczone
i ekran zachowuje sie jak dotad.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import re
import shutil
import socket
import time
from datetime import datetime
from pathlib import Path

log = logging.getLogger("domhub.presence")

PRESENCE_DEFAULTS = {
    "enabled": True,
    "phones": [],            # ["Pixel Piotra|aa:bb:cc:dd:ee:ff"]
    "away_minutes": 15,      # telefon niewidoczny tyle minut = poza domem
    "touch_minutes": 30,     # dotyk panelu / glos = ktos jest przez tyle minut
    "devices": [],           # ["tuya:bf...|30"] urzadzenie pobiera > 30 W = ktos jest
    "lights": False,         # zapalone swiatlo = ktos jest
    "motion": True,          # czujnik obecnosci/ruchu (Tuya mmWave, Shelly BLU Motion) widzi kogos = ktos jest
    "schedule": [],          # ["1-5 08:00-16:00|Praca"] dni 1=pon ... 7=niedz; zwykle nikogo nie ma
    "bt_phones": [],         # ["Telefon Piotra|AA:BB:CC:DD:EE:FF"] staly adres Bluetooth telefonu
    "bt_watches": [],        # ["Zegarek|AA:..."] tylko znak powrotu
    "watch_hours": 3,
    "greet_gap": [],         # ["aa:bb:cc:dd:ee:ff|30"] po ilu minutach nieobecnosci powitac (bez wpisu: GREET_GAP)
    "probe_seconds": 30,
}
STALE_PHONE = 24 * 3600     # s: tyle bez telefonu, a ktos dotykal panelu = wylaczone Wi-Fi albo zly adres, a nie nieobecnosc
GREET_GAP = {"phone": 30, "watch": 180}   # min: krotsze wyjscie = bez powitania i bez wlaczania ekranu
DEVICE_HOLD = 10 * 60       # s: urzadzenie, ktore przed chwila pobieralo ponad prog, dalej znaczy "ktos jest"
MAC_RE = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")
SCHED_RE = re.compile(r"^\s*([1-7](?:\s*[-,]\s*[1-7])*)\s+([01]\d|2[0-3]):([0-5]\d)\s*-\s*([01]\d|2[0-3]):([0-5]\d)\s*$")
DAY_NAMES = ["pn", "wt", "śr", "cz", "pt", "sb", "nd"]


def norm_mac(mac: str) -> str:
    m = re.sub(r"[^0-9a-fA-F]", "", str(mac or "")).lower()
    return ":".join(m[i:i + 2] for i in range(0, 12, 2)) if len(m) == 12 else ""


def is_random_mac(mac: str) -> bool:
    """Adres lokalnie administrowany (bit 0x02 pierwszego bajtu) - prywatny/losowy adres telefonu."""
    try:
        return bool(int(mac[:2], 16) & 0x02)
    except ValueError:
        return False


def parse_phones(lines) -> list[dict]:
    out, seen = [], set()
    for raw in lines or []:
        name, _, mac = str(raw).rpartition("|")
        mac = norm_mac(mac)
        if mac and mac not in seen:
            seen.add(mac)
            out.append({"name": (name.strip() or "Telefon")[:30], "mac": mac})
    return out[:5]


def parse_gaps(lines) -> dict[str, int]:
    """Przerwa miedzy powitaniami osobno dla kazdego telefonu i zegarka: mac -> minuty."""
    out = {}
    for raw in lines or []:
        mac, _, m = str(raw).rpartition("|")
        try:
            if norm_mac(mac):
                out[norm_mac(mac)] = max(0, min(1440, int(float(m))))
        except (ValueError, OverflowError):
            continue
    return out


def parse_devices(lines) -> list[dict]:
    out = []
    for raw in lines or []:
        uid, _, w = str(raw).rpartition("|")
        if not uid:
            uid, w = w, "20"
        try:
            watts = max(1.0, min(5000.0, float(w)))
        except ValueError:
            watts = 20.0
        if uid.strip():
            out.append({"id": uid.strip(), "watts": watts})
    return out[:10]


def parse_days(spec: str) -> set[int]:
    days: set[int] = set()
    for part in spec.replace(" ", "").split(","):
        if "-" in part:
            a, b = (int(x) for x in part.split("-", 1))
            if a <= b:
                days.update(range(a, b + 1))
            else:                                   # 6-2 = sb, nd, pn, wt
                days.update(list(range(a, 8)) + list(range(1, b + 1)))
        elif part:
            days.add(int(part))
    return days


def parse_schedule(lines) -> list[dict]:
    """["1-5 08:00-16:00"] -> [{days: [1..5], start: "08:00", end: "16:00"}]; zle wpisy pomijane."""
    out = []
    for raw in lines or []:
        spec, _, name = str(raw).partition("|")
        m = SCHED_RE.match(spec)
        if not m:
            continue
        days = sorted(d for d in parse_days(m.group(1)) if 1 <= d <= 7)
        start, end = f"{m.group(2)}:{m.group(3)}", f"{m.group(4)}:{m.group(5)}"
        if days and start != end:
            out.append({"days": days, "start": start, "end": end, **({"name": name.strip()[:24]} if name.strip() else {})})
    return out[:8]


def schedule_text(rule: dict) -> str:
    d = rule["days"]
    if d == list(range(d[0], d[-1] + 1)) and len(d) > 2:
        days = f"{d[0]}-{d[-1]}"
    else:
        days = ",".join(str(x) for x in d)
    return f"{days} {rule['start']}-{rule['end']}" + (f"|{rule['name']}" if rule.get("name") else "")


def in_schedule(now: datetime, rules: list[dict]) -> dict | None:
    cur = now.hour * 60 + now.minute
    wd = now.isoweekday()
    for r in rules:
        s = int(r["start"][:2]) * 60 + int(r["start"][3:])
        e = int(r["end"][:2]) * 60 + int(r["end"][3:])
        if s < e:
            if wd in r["days"] and s <= cur < e:
                return r
        else:                                       # przez polnoc: 22:00-06:00, dzien = dzien poczatku
            prev = 7 if wd == 1 else wd - 1
            if (wd in r["days"] and cur >= s) or (prev in r["days"] and cur < e):
                return r
    return None


def parse_neigh_json(text: str) -> list[dict]:
    """`ip -j neigh` -> [{ip, mac, state}] (tylko IPv4)."""
    try:
        rows = json.loads(text or "[]")
    except ValueError:
        return []
    out = []
    for r in rows if isinstance(rows, list) else []:
        ip, mac = r.get("dst", ""), norm_mac(r.get("lladdr", ""))
        if ":" in ip or not ip:
            continue
        st = r.get("state") or []
        out.append({"ip": ip, "mac": mac, "state": (st[0] if isinstance(st, list) and st else str(st or "")).upper()})
    return out


def parse_proc_arp(text: str) -> list[dict]:
    """/proc/net/arp (zapas, gdy brak programu ip): flaga 0x2 = wpis kompletny, stan nieznany."""
    out = []
    for ln in (text or "").splitlines()[1:]:
        p = ln.split()
        if len(p) >= 4:
            mac = norm_mac(p[3])
            ok = int(p[2], 16) & 0x2 if p[2].startswith("0x") else 0
            out.append({"ip": p[0], "mac": mac if mac != "00:00:00:00:00:00" else "",
                        "state": "STALE" if ok and mac else "FAILED"})
    return out


class Neighbors:
    """Dostep do tablicy ARP i wysylanie pakietow. W testach podmieniany atrapa."""

    async def table(self) -> list[dict]:
        if shutil.which("ip"):
            proc = await asyncio.create_subprocess_exec("ip", "-4", "-j", "neigh", "show",
                                                        stdout=asyncio.subprocess.PIPE,
                                                        stderr=asyncio.subprocess.DEVNULL)
            try:
                out, _ = await asyncio.wait_for(proc.communicate(), timeout=5)
            except asyncio.TimeoutError:
                proc.kill()
                return []
            return parse_neigh_json(out.decode("utf-8", "replace"))
        try:
            return parse_proc_arp(Path("/proc/net/arp").read_text())
        except OSError:
            return []

    def poke(self, ips) -> int:
        """Pusty pakiet UDP na port 9 (discard): jadro musi znac MAC odbiorcy, wiec pyta go przez ARP."""
        n = 0
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setblocking(False)
            for ip in ips:
                try:
                    s.sendto(b"", (ip, 9))
                    n += 1
                except OSError:
                    pass
        return n


def subnet_hosts(ip: str, prefix: int = 24) -> list[str]:
    try:
        net = ipaddress.ip_network(f"{ip}/{prefix}", strict=False)
    except ValueError:
        return []
    if not net.is_private or net.num_addresses > 1024:
        return []
    return [str(h) for h in net.hosts() if str(h) != ip]


class Presence:
    def __init__(self, cfg: dict, local_ip=lambda: "", neighbors: Neighbors | None = None,
                 power_of=lambda uid: None, lights_on=lambda: [], names=lambda uid: uid, bt=None, motion=lambda: [],
                 state_file: Path | None = None):
        self.cfg = cfg
        self.local_ip = local_ip
        self.nb = neighbors or Neighbors()
        self.power_of = power_of          # uid -> W albo None
        self.lights_on = lights_on        # -> [nazwy zapalonych swiatel]
        self.names = names
        self.motion = motion              # -> [nazwy czujnikow, ktore teraz widza czlowieka]
        self.started = time.time()
        self.boot = self.started          # started bywa 0 po odtworzeniu nieobecnosci, boot zawsze = start uslugi
        self.last_touch = 0.0
        self.seen: dict[str, dict] = {}   # mac -> {ts, ip}
        self.known: dict[str, float] = {}    # mac -> kiedy ostatnio widziany (przezywa restart; tylko do oceny "zly adres")
        self.power_seen: dict[str, float] = {}   # id urzadzenia -> kiedy ostatnio pobieralo ponad prog
        self._stored = 0.0
        self.last_sweep = 0.0
        self.state: dict = {"configured": False, "home": True, "since": int(self.started), "reasons": []}
        self.changed_at = self.started
        self.probe_wait = 9.0             # DELAY 5 s + 3 proby ARP po 1 s (jadro Linux)
        self.scan_wait = 4.0              # lista urzadzen w sieci: czas na odpowiedzi ARP
        self.bt = bt                      # mac -> "here" | "gone" | "error" (blokujace, bluetooth.bt_present)
        self.bt_seen: dict[str, dict] = {}   # mac -> {"ts": ostatnio odpowiedzial, "res": wynik, "at": kiedy pytano}
        self.watch_back = 0.0             # kiedy zegarek wrocil po dluzszej nieobecnosci
        self.last_sign = self.started     # ostatni znak, ze ktos jest
        self.left_at = 0.0                # od kiedy nikogo nie ma (ostatni znak przed wyjsciem)
        self.last_away: dict = {}         # {"minutes", "window", "at", "gap", "gap_ok"} ostatni powrot
        self.quiet = False                # wrocil przed uplywem przerwy: bez powitania i bez wlaczania ekranu
        self.window = ""                  # okno harmonogramu, w ktorym zaczela sie albo trwa nieobecnosc
        self.state_file = state_file
        self._restore()

    def _restore(self):
        """Restart uslugi (aktualizacja) w czasie nieobecnosci: dalej "nikogo nie ma", bez falszywego powitania."""
        try:
            d = json.loads(self.state_file.read_text(encoding="utf-8")) if self.state_file else {}
        except (OSError, ValueError):
            return
        if isinstance(d, dict) and isinstance(d.get("seen"), dict):
            self.known = {str(k): float(v) for k, v in d["seen"].items() if isinstance(v, (int, float))}
        if isinstance(d, dict) and d.get("home") is False and time.time() - float(d.get("saved") or 0) < 14 * 86400:
            self.started = 0.0
            self.left_at, self.window = float(d.get("left_at") or 0), str(d.get("window") or "")
            self.changed_at = float(d.get("since") or time.time())
            self.state = {"configured": True, "home": False, "since": int(self.changed_at), "reasons": [], "away_reasons": ["od przed restartu"]}

    def _store(self):
        if not self.state_file:
            return
        self._stored = time.time()
        macs = {p["mac"] for p in self.phones() + self.bt_phones()}
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            self.state_file.write_text(json.dumps({"home": self.state.get("home"), "left_at": self.left_at, "window": self.window,
                                                   "since": self.changed_at, "saved": time.time(),
                                                   "seen": {m: round(t) for m, t in self.known.items() if m in macs}}), encoding="utf-8")
        except OSError as exc:
            log.warning("Obecnosc: nie zapisano stanu (%s)", exc)

    # --- konfiguracja ------------------------------------------------------------------------
    def phones(self) -> list[dict]:
        return parse_phones(self.cfg.get("phones"))

    def schedule(self) -> list[dict]:
        return parse_schedule(self.cfg.get("schedule"))

    def configured(self) -> bool:
        return bool(self.cfg.get("enabled", True)) and bool(self.phones() or self.bt_phones() or self.schedule())

    def bt_phones(self) -> list[dict]:
        return parse_phones(self.cfg.get("bt_phones"))

    def bt_watches(self) -> list[dict]:
        return parse_phones(self.cfg.get("bt_watches"))

    def gap(self, mac: str, role: str = "phone") -> int:
        return parse_gaps(self.cfg.get("greet_gap")).get(mac, GREET_GAP[role])

    def arrive_gap(self) -> int:
        """Przerwa dla tego, co wlasnie wrocilo: telefon (ten sam w Wi-Fi i Bluetooth: dluzsza z dwoch), potem zegarek.
        Powrot zauwazony inaczej (dotyk, czujnik): najkrotsza z przerw telefonow."""
        since = self.changed_at
        back = [self.gap(p["mac"]) for p in self.phones() if (self.seen.get(p["mac"]) or {}).get("ts", 0) > since]
        back += [self.gap(p["mac"]) for p in self.bt_phones() if (self.bt_seen.get(p["mac"]) or {}).get("ts", 0) > since]
        if back:
            return max(back)
        if self.watch_back > since:
            w = [self.gap(p["mac"], "watch") for p in self.bt_watches() if (self.bt_seen.get(p["mac"]) or {}).get("ts", 0) >= self.watch_back]
            if w:
                return min(w)
        return min([self.gap(p["mac"]) for p in self.phones() + self.bt_phones()] or [GREET_GAP["phone"]])

    def touch(self, ts: float | None = None):
        self.last_touch = ts or time.time()

    def _saw(self, mac: str, ts: float):
        """Telefon odpowiedzial; na dysk najwyzej raz na godzine."""
        self.known[mac] = ts
        if ts - self._stored > 3600:
            self._store()

    def stale(self, mac: str) -> bool:
        """Telefonu nie widac od ponad doby, a ktos byl przy panelu: wylaczone Wi-Fi albo zly adres, nie dowod nieobecnosci."""
        last = max((self.seen.get(mac) or {}).get("ts") or 0.0, (self.bt_seen.get(mac) or {}).get("ts") or 0.0,
                   self.known.get(mac) or self.boot)
        return self.last_touch - last > STALE_PHONE

    # --- telefony ----------------------------------------------------------------------------
    async def probe(self, wait: float | None = None) -> dict:
        """Jedna runda: szturchniecie znanych adresow, odczekanie na ARP, odczyt tablicy."""
        phones = {p["mac"]: p for p in self.phones()}
        if not phones:
            return {}
        table = await self.nb.table()
        by_mac = {r["mac"]: r for r in table if r["mac"]}
        targets = [by_mac[m]["ip"] for m in phones if m in by_mac]
        missing = [m for m in phones if m not in by_mac or by_mac[m]["state"] in ("FAILED", "INCOMPLETE")]
        now = time.time()
        sweep = bool(missing) and now - self.last_sweep > 300
        if sweep:
            self.last_sweep = now
            targets = sorted(set(targets) | set(subnet_hosts(self.local_ip())))
        if targets:
            self.nb.poke(targets)
            await asyncio.sleep(self.probe_wait if wait is None else wait)
            table = await self.nb.table()
        for r in table:
            if r["mac"] in phones and r["state"] in ("REACHABLE", "PERMANENT", "NOARP"):
                self.seen[r["mac"]] = {"ts": time.time(), "ip": r["ip"]}
                self._saw(r["mac"], time.time())
        return {m: self.seen.get(m) for m in phones}

    async def probe_bt(self, force: bool = False):
        """Pytanie telefonow i zegarkow o obecnosc. Czesciej, gdy nikogo nie ma (szybkie powitanie), rzadziej, gdy ktos
        jest - Bluetooth i Wi-Fi 2,4 GHz dziela antene."""
        if self.bt is None:
            return
        now, loop = time.time(), asyncio.get_running_loop()
        away = not self.state.get("home", True)
        for role, items in (("phone", self.bt_phones()), ("watch", self.bt_watches())):
            for p in items:
                s = self.bt_seen.setdefault(p["mac"], {"ts": 0.0, "res": "", "at": 0.0})
                gap = 25 if away or s["res"] != "here" else 110
                if role == "watch":
                    gap = 55 if away else 300
                if not force and now - s["at"] < gap:
                    continue
                res = await loop.run_in_executor(None, self.bt, p["mac"].upper())
                t = time.time()
                if res == "here":
                    hours = max(0.5, float(self.cfg.get("watch_hours", 3)))
                    if role == "watch" and s["ts"] and t - s["ts"] >= hours * 3600:
                        self.watch_back = t
                    s["ts"] = t
                    if role == "phone":
                        self._saw(p["mac"], t)
                s.update(res=res, at=t)

    def bt_status(self) -> list[dict]:
        away = max(1, int(self.cfg.get("away_minutes", 15))) * 60
        out = []
        for role, items in (("phone", self.bt_phones()), ("watch", self.bt_watches())):
            for p in items:
                s = self.bt_seen.get(p["mac"]) or {}
                out.append(dict(p, role=role, gap=self.gap(p["mac"], role), last=int(s.get("ts") or 0), result=s.get("res") or "", checked=int(s.get("at") or 0),
                                stale=role == "phone" and self.stale(p["mac"]),
                                here=bool(s.get("ts")) and time.time() - s["ts"] < away))
        return out

    def phone_status(self) -> list[dict]:
        away = max(1, int(self.cfg.get("away_minutes", 15))) * 60
        out = []
        for p in self.phones():
            s = self.seen.get(p["mac"])
            last = s["ts"] if s else self.known.get(p["mac"], 0)
            out.append(dict(p, gap=self.gap(p["mac"]), ip=s["ip"] if s else "", last=int(last), random=is_random_mac(p["mac"]), stale=self.stale(p["mac"]),
                            here=bool(s) and time.time() - last < away))
        return out

    # --- ocena -------------------------------------------------------------------------------
    def evaluate(self, now: float | None = None) -> dict:
        now = now or time.time()
        if not self.configured():
            st = {"configured": False, "home": True, "reasons": [], "away_reasons": [], "stale": []}
        else:
            home, away, sign = [], [], 0.0
            touch_s = max(1, int(self.cfg.get("touch_minutes", 30))) * 60
            if now - self.last_touch < touch_s:
                home.append("dotyk panelu lub głos " + _ago(now - self.last_touch))
            sign = max(sign, self.last_touch)
            away_s = max(1, int(self.cfg.get("away_minutes", 15))) * 60
            phones = self.phones()
            gone, unknown, stale = [], 0, []
            for p in self.bt_phones():
                s = self.bt_seen.get(p["mac"]) or {}
                last = s.get("ts") or self.started
                sign = max(sign, s.get("ts") or 0.0)
                if s.get("res") == "error" and now - last >= away_s:
                    unknown += 1                        # Bluetooth nie dziala: to nie jest dowod nieobecnosci
                elif now - last >= away_s and self.stale(p["mac"]):
                    stale.append(p["name"] + " (Bluetooth)")
                elif now - last < away_s:
                    home.append(f"{p['name']} w zasięgu Bluetooth" + (" " + _ago(now - s["ts"]) if s.get("ts") else " (sprawdzam)"))
                else:
                    gone.append(p["name"] + " (Bluetooth)")
            for p in phones:
                s = self.seen.get(p["mac"])
                last = s["ts"] if s else self.started       # po starcie zakladamy, ze telefon jest
                sign = max(sign, s["ts"] if s else 0.0)
                if now - last < away_s:
                    home.append(f"telefon {p['name']} w sieci" + (" " + _ago(now - s["ts"]) if s else " (sprawdzam)"))
                elif self.stale(p["mac"]):
                    stale.append(p["name"])
                else:
                    gone.append(p["name"])
            if gone and not unknown and len(gone) + len(stale) == len(phones) + len(self.bt_phones()):
                away.append(("telefon " if len(gone) == 1 else "telefony ") + ", ".join(gone) + (" poza siecią" if phones else " poza zasięgiem"))
            if self.watch_back and now - self.watch_back < 20 * 60:
                home.append("zegarek wrócił do domu " + _ago(now - self.watch_back))
                sign = max(sign, self.watch_back)
            for d in parse_devices(self.cfg.get("devices")):
                w = self.power_of(d["id"])
                if w is not None and w > d["watts"]:
                    sign = self.power_seen[d["id"]] = now
                    home.append(f"{self.names(d['id'])} pobiera {round(w)} W")
                elif now - self.power_seen.get(d["id"], 0.0) < DEVICE_HOLD:
                    sign = max(sign, self.power_seen[d["id"]])
                    home.append(f"{self.names(d['id'])} — praca {_ago(now - self.power_seen[d['id']])}")
            seen = self.motion() if self.cfg.get("motion", True) else []
            if seen:
                sign = now
                home.append("czujnik: " + ", ".join(seen[:3]))
            if self.cfg.get("lights"):
                lit = self.lights_on()
                if lit:
                    sign = now
                    home.append("zapalone: " + ", ".join(lit[:3]))
            rule = in_schedule(datetime.fromtimestamp(now), self.schedule())
            if rule:
                away.append("harmonogram " + (rule.get("name") or schedule_text(rule)))
            if sign:
                self.last_sign = max(self.last_sign, min(sign, now))
            st = {"configured": True, "home": bool(home) or not away, "reasons": home, "away_reasons": away, "stale": stale}
        flipped = st["home"] != self.state.get("home")
        if st["configured"]:
            rule = in_schedule(datetime.fromtimestamp(now), self.schedule())
            if not st["home"] and rule and rule.get("name"):
                self.window = rule["name"]
        if flipped:
            if st["home"]:
                minutes, gap = max(0, round((now - (self.left_at or now)) / 60)), self.arrive_gap()
                self.last_away = {"minutes": minutes, "window": self.window, "at": now, "gap": gap, "gap_ok": minutes >= gap}
                self.quiet = minutes < gap
                self.left_at, self.window = 0.0, ""
            else:
                self.left_at, self.quiet = min(self.last_sign or now, now), False
            self.changed_at = now
        st["since"] = int(self.changed_at)
        if st["home"] and self.quiet:
            st["quiet"] = True
        if not st["home"]:
            st["left_at"] = int(self.left_at)
        self.state = st
        if flipped:
            self._store()
        return st


def _ago(sec: float) -> str:
    sec = max(0, int(sec))
    return "przed chwilą" if sec < 90 else f"{sec // 60} min temu"
