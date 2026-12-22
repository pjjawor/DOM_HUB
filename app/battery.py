"""Bateria Chromebooka: ladowanie tylko do wybranego poziomu (dluzsze zycie baterii) i wykrywanie braku pradu.

Bateria stale trzymana na 100% szybciej traci pojemnosc. Jadro (sterownik cros_charge-control) daje przelacznik
/sys/class/power_supply/BAT*/charge_behaviour: auto (laduj) | inhibit-charge (nie laduj, pracuj z ladowarki) |
force-discharge (pracuj z baterii mimo ladowarki). DomHub pilnuje poziomu sam (co TICK sekund):
  ponad limit      -> force-discharge, az zejdzie do limitu (raz, ok. godziny; opcja drain)
  limit-5 .. limit -> inhibit-charge (bateria odpoczywa)
  ponizej limit-5  -> auto
Bezpieczniki: przy zamykaniu uslugi rozladowywanie jest przerywane (release), a gdy usluga padnie, robi to systemd
(ExecStopPost w install.sh: "auto"). Prawo zapisu nadaje root: domhub-battery.service (kiosk/battery-perms.sh).
Zapis tylko, gdy armed = True (ustawia go hub.main) - testy uruchamiane na Chromebooku nie ruszaja prawdziwej baterii.

Brak pradu: ladowarka "offline" w dwoch odczytach z rzedu. Gdy jakies gniazdko nadal odpowiada, to nie awaria,
tylko odlaczona ladowarka DomHuba. Historia w power.json. Test: tests/test_care.py.
"""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path

log = logging.getLogger("domhub.battery")

BATTERY_DEFAULTS = {"enabled": True, "limit": 80, "drain": True, "sysfs": "/sys/class/power_supply"}
LIMITS = (50, 100)
BAND = 5                 # o tyle % moze spasc, zanim zacznie sie doladowywanie
KIND_AFTER = 90          # s: tyle czekamy, zanim powiemy "brak pradu" albo "odlaczona ladowarka" (gniazdka: 2 odczyty)
KEEP = 30                # ile przerw w historii


def _hm(ts) -> str:
    t = time.localtime(ts)
    return f"{t.tm_hour}:{t.tm_min:02d}"


def minutes(sec: float) -> str:
    m = max(1, round(sec / 60))
    return f"{m} min" if m < 60 else f"{m // 60} h" + (f" {m % 60} min" if m % 60 else "")


class Battery:
    TICK = 10

    def __init__(self, cfg: dict, path: Path, plugs_online=None, clock=time.time):
        self.cfg, self.path, self.clock = cfg, Path(path), clock
        self.plugs_online = plugs_online or (lambda: None)     # ile gniazdek odpowiada (None = nie wiadomo)
        self.base = Path(cfg.get("sysfs") or BATTERY_DEFAULTS["sysfs"])
        self.armed = False
        self.state: dict = {"present": False}
        self.off_since: float | None = None                    # pierwszy odczyt bez ladowarki
        self.off_n = 0
        self.open: dict | None = None                          # trwajaca przerwa {"from", "kind"}
        self.history: list[dict] = []
        self.hold: bool | None = None
        self.drain_bad = False                                 # rozladowywanie udaje odlaczenie ladowarki -> nie uzywaj
        self._drain_cut = 0.0
        self.write_error = ""
        self.load()

    # --- pamiec przerw ------------------------------------------------------------------------
    def load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            self.history = [x for x in d.get("history") or [] if isinstance(x, dict) and x.get("from") and x.get("to")][-KEEP:]
            self.open = d.get("open") if isinstance(d.get("open"), dict) and d["open"].get("from") else None
            self.drain_bad = bool(d.get("drain_bad"))
        except (OSError, ValueError, AttributeError):
            pass

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"history": self.history[-KEEP:], "open": self.open, "drain_bad": self.drain_bad}), encoding="utf-8")
            tmp.replace(self.path)
        except OSError as exc:
            log.warning("Bateria: nie zapisano %s: %s", self.path, exc)

    # --- /sys ---------------------------------------------------------------------------------
    @staticmethod
    def _read(p: Path) -> str:
        try:
            return p.read_text().strip()
        except (OSError, UnicodeDecodeError):
            return ""

    def _num(self, p: Path):
        try:
            return float(self._read(p))
        except ValueError:
            return None

    def read(self) -> dict:
        bat = ac = None
        try:
            for d in sorted(self.base.iterdir()):
                kind = self._read(d / "type")
                if kind == "Battery" and bat is None and self._read(d / "scope") != "Device":     # nie bateria myszki
                    bat = d
                elif kind in ("Mains", "USB"):
                    on = self._read(d / "online")
                    if on:
                        ac = (ac or False) or on != "0"
        except OSError:
            pass
        if bat is None or self._num(bat / "capacity") is None:
            return {"present": False, "ac": ac}
        beh = self._read(bat / "charge_behaviour")
        m = re.search(r"\[([\w-]+)\]", beh)
        unit = "charge" if (bat / "charge_full").exists() else "energy"
        full, design = self._num(bat / f"{unit}_full"), self._num(bat / f"{unit}_full_design")
        cyc = self._num(bat / "cycle_count")
        return {"present": True, "dir": str(bat), "ac": ac, "pct": round(self._num(bat / "capacity")), "status": self._read(bat / "status"),
                "modes": [x.strip("[]") for x in beh.split()], "mode": m.group(1) if m else "",
                "health": round(100 * full / design) if full and design else None, "cycles": int(cyc) if cyc else None}

    def set_mode(self, mode: str) -> bool:
        st = self.state
        if not self.armed or mode not in (st.get("modes") or []) or st.get("mode") == mode:
            return False
        try:
            (Path(st["dir"]) / "charge_behaviour").write_text(mode)
        except OSError as exc:
            if not self.write_error:
                log.warning("Bateria: nie moge ustawic %s: %s (dziala po ponownej instalacji: hubctl update)", mode, exc)
            self.write_error = "brak uprawnień do sterowania ładowaniem"
            return False
        self.write_error = ""
        log.info("Bateria %s%%: %s -> %s", st.get("pct"), st.get("mode"), mode)
        st["mode"] = mode
        return True

    # --- decyzje ------------------------------------------------------------------------------
    def limit(self) -> int:
        try:
            return max(LIMITS[0], min(LIMITS[1], int(self.cfg.get("limit", 80))))
        except (TypeError, ValueError):
            return 80

    def want(self, st: dict) -> str:
        """Jaki tryb ladowania powinien byc teraz."""
        lim, pct = self.limit(), st["pct"]
        if not self.cfg.get("enabled", True) or lim >= 100 or st.get("ac") is False:
            self.hold = None
            return "auto"
        if self.hold is None:
            self.hold = st.get("mode") == "inhibit-charge" or pct >= lim
        if pct >= lim:
            self.hold = True
        elif pct <= lim - BAND:
            self.hold = False
        draining = st.get("mode") == "force-discharge"
        if pct > lim + (0 if draining else 1) and self.cfg.get("drain", True) and not self.drain_bad and "force-discharge" in st["modes"]:
            return "force-discharge"
        return "inhibit-charge" if self.hold else "auto"

    def tick(self) -> list[dict]:
        """Jeden krok. Zwraca zdarzenia: {"type": "lost"|"back", "kind": "outage"|"charger", "from", "to"}."""
        now, was = self.clock(), self.state
        st = self.state = self.read()
        if not st["present"] or st.get("ac") is None:
            return []
        out: list[dict] = []
        if was.get("mode") == "force-discharge" and st["ac"] is False:
            # ladowarka "zniknela" w trakcie rozladowywania: albo prawdziwy brak pradu, albo skutek uboczny trybu
            self._drain_cut = now
            self.set_mode("auto")
            return out
        if st["ac"] is False:
            self.off_since = self.off_since or now
            self.off_n += 1
            if self.off_n >= 2:
                if not self.open:
                    self.open = {"from": round(self.off_since), "kind": ""}
                    self.save()
                self.open["seen"] = round(now)
                if not self.open["kind"] and now - self.open["from"] >= KIND_AFTER:
                    n = self.plugs_online()
                    self.open["kind"] = "charger" if n else "outage"
                    self.save()
                    out.append(dict(self.open, type="lost"))
        else:
            if self._drain_cut and now - self._drain_cut < 120 and not self.open:
                self.drain_bad = True
                log.warning("Bateria: podczas rozladowywania znika ladowarka - tylko wstrzymywanie ladowania")
                self.save()
            self._drain_cut, self.off_since, self.off_n = 0.0, None, 0
            if self.open:
                gap = dict(self.open, to=round(now))
                gap["kind"] = gap["kind"] or ("charger" if self.plugs_online() else "outage")
                self.open = None
                self.history = (self.history + [{k: gap[k] for k in ("from", "to", "kind")}])[-KEEP:]
                self.save()
                out.append(dict(gap, type="back"))
        self.set_mode(self.want(st))
        return out

    def release(self):
        """Zamykanie uslugi: nigdy nie zostawiaj wlaczonego rozladowywania."""
        if self.state.get("present") and self.state.get("mode") == "force-discharge":
            self.set_mode("inhibit-charge" if self.state["pct"] >= self.limit() else "auto")

    # --- dla ludzi ----------------------------------------------------------------------------
    @staticmethod
    def event_text(e: dict) -> str:
        if e["type"] == "lost":
            return (f"Brak prądu w domu od {_hm(e['from'])}. DomHub działa na baterii." if e["kind"] == "outage"
                    else f"Ładowarka DomHuba jest odłączona od {_hm(e['from'])}.")
        return (f"Prąd wrócił. Nie było go {minutes(e['to'] - e['from'])} ({_hm(e['from'])}–{_hm(e['to'])})." if e["kind"] == "outage"
                else "Ładowarka DomHuba znów podłączona.")

    def line(self) -> str:
        st = self.state
        if not st.get("present"):
            return "ten komputer nie ma baterii"
        lim = self.limit()
        if st.get("ac") is False:
            return f"{st['pct']}% · działa na baterii"
        if not self.cfg.get("enabled", True) or lim >= 100:
            return f"{st['pct']}% · ładowanie do pełna"
        if not self.can_control():
            return f"{st['pct']}% · nie da się ograniczyć ładowania"
        return f"{st['pct']}% · " + {"force-discharge": f"schodzi do {lim}%", "inhibit-charge": f"trzymana przy {lim}%"}.get(st["mode"], f"ładuje się do {lim}%")

    def can_control(self) -> bool:
        return "inhibit-charge" in (self.state.get("modes") or []) and not self.write_error

    def brief(self) -> dict:
        st = self.state
        return {"present": bool(st.get("present")), "pct": st.get("pct"), "ac": st.get("ac"), "mode": st.get("mode", ""),
                "health": st.get("health"), "cycles": st.get("cycles"), "enabled": bool(self.cfg.get("enabled", True)), "limit": self.limit(),
                "drain": bool(self.cfg.get("drain", True)), "can": self.can_control(), "drain_bad": self.drain_bad, "error": self.write_error,
                "line": self.line(), "outage": self.open, "history": self.history[-10:]}
