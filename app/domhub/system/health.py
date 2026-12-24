"""Stan sieci i internetu do paska stanu panelu (lekko: co 30 s, bez dodatkowych pakietow).

Co sprawdzamy:
- siec: interfejs trasy domyslnej (/proc/net/route), rodzaj (Wi-Fi: katalog wireless/phy80211 w /sys/class/net/X,
  inaczej kabel), sila sygnalu z /proc/net/wireless (jakosc /70 -> %, poziom w dBm), nazwa sieci z `iw dev X link`
  (pakiet iw instaluje install.sh; bez niego po prostu bez nazwy);
- internet: polaczenie TCP z serwerem Gemini (generativelanguage.googleapis.com:443 - to tez sprawdza DNS), a gdy
  sie nie uda - z 1.1.1.1:443 (bez DNS). Wynik: ok | dns (jest internet, ale nie dziala DNS) | down.
  Do tego czas polaczenia (ms) i od kiedy obecny stan trwa.

Testy podmieniaja sciezki (sys_net, proc_net), polecenie iw (run) i sprawdzanie polaczen (connect), zeby test na
Chromebooku (aktualizacja z panelu) nie zalezal od prawdziwej sieci.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from pathlib import Path

log = logging.getLogger("domhub.health")

PROBES = [("generativelanguage.googleapis.com", 443), ("1.1.1.1", 443)]
VIRTUAL = re.compile(r"^(lo|docker|veth|br-|virbr|tailscale|wg|tun|tap)")


async def tcp_connect(host: str, port: int, timeout: float = 4.0) -> float:
    """Czas polaczenia TCP w ms (wyjatek, gdy sie nie da)."""
    t0 = time.monotonic()
    _, w = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
    w.close()
    try:
        await w.wait_closed()
    except Exception:  # noqa: BLE001
        pass
    return (time.monotonic() - t0) * 1000


async def run_cmd(*args: str, timeout: float = 3.0) -> str:
    try:
        p = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.PIPE,
                                                 stderr=asyncio.subprocess.DEVNULL)
        out, _ = await asyncio.wait_for(p.communicate(), timeout)
        return out.decode("utf-8", "replace")
    except (OSError, asyncio.TimeoutError):
        return ""


class Health:
    INTERVAL = 30          # s miedzy sprawdzeniami
    RETRY = 3              # s: jeden zgubiony pakiet (DNS czeka 5 s) to jeszcze nie awaria - druga proba przed zmiana stanu
    IW_EVERY = 120         # nazwe sieci (iw) czytamy rzadziej

    def __init__(self, sys_net: str = "/sys/class/net", proc_net: str = "/proc/net",
                 probes=None, connect=tcp_connect, run=run_cmd):
        self.sys_net, self.proc_net = Path(sys_net), Path(proc_net)
        self.probes = list(probes or PROBES)
        self.connect, self.run = connect, run
        self._iw_at = 0.0
        self._ssid = ""
        self.state: dict = {"internet": "unknown", "ms": None, "checked": 0, "since": int(time.time()),
                            "net": {"type": "unknown", "iface": "", "ssid": "", "signal": None, "dbm": None}}

    # --- siec lokalna --------------------------------------------------------------------------------
    def default_iface(self) -> str:
        try:
            for line in (self.proc_net / "route").read_text().splitlines()[1:]:
                f = line.split()
                if len(f) > 3 and f[1] == "00000000" and int(f[3], 16) & 1:   # cel 0.0.0.0, flaga UP
                    return f[0]
        except (OSError, ValueError):
            pass
        return ""

    def up_ifaces(self) -> list[str]:
        out = []
        try:
            for d in sorted(self.sys_net.iterdir()):
                if VIRTUAL.match(d.name):
                    continue
                try:
                    if (d / "operstate").read_text().strip() == "up":
                        out.append(d.name)
                except OSError:
                    continue
        except OSError:
            pass
        return out

    def is_wifi(self, iface: str) -> bool:
        d = self.sys_net / iface
        return (d / "wireless").exists() or (d / "phy80211").exists()

    def signal(self, iface: str) -> tuple[int | None, int | None]:
        """(procent, dBm) z /proc/net/wireless."""
        try:
            for line in (self.proc_net / "wireless").read_text().splitlines()[2:]:
                name, _, rest = line.partition(":")
                if name.strip() != iface:
                    continue
                f = rest.split()
                q = float(f[1].rstrip("."))
                lvl = float(f[2].rstrip("."))
                if lvl > 0:          # stare sterowniki: poziom jako 0..255
                    lvl -= 256
                return max(0, min(100, round(q * 100 / 70))), round(lvl)
        except (OSError, ValueError, IndexError):
            pass
        return None, None

    async def ssid(self, iface: str) -> str:
        now = time.time()
        if now - self._iw_at < self.IW_EVERY and self._ssid:
            return self._ssid
        self._iw_at = now
        out = await self.run("iw", "dev", iface, "link")
        m = re.search(r"^\s*SSID:\s*(.+)$", out, re.M)
        self._ssid = m.group(1).strip() if m else ""
        return self._ssid

    async def network(self) -> dict:
        iface = self.default_iface()
        ups = self.up_ifaces()
        if not iface and ups:
            iface = ups[0]
        if not iface:
            return {"type": "none", "iface": "", "ssid": "", "signal": None, "dbm": None}
        if self.is_wifi(iface):
            pct, dbm = self.signal(iface)
            return {"type": "wifi", "iface": iface, "ssid": await self.ssid(iface), "signal": pct, "dbm": dbm}
        return {"type": "ethernet", "iface": iface, "ssid": "", "signal": None, "dbm": None}

    # --- internet ------------------------------------------------------------------------------------
    async def internet(self) -> tuple[str, float | None]:
        first_err = None
        for i, (host, port) in enumerate(self.probes):
            try:
                ms = await self.connect(host, port)
                return ("ok" if i == 0 else "dns"), round(ms)
            except Exception as exc:  # noqa: BLE001
                first_err = first_err or exc
        log.debug("Internet: brak (%s)", first_err)
        return "down", None

    async def check(self) -> dict:
        net = await self.network()
        if net["type"] == "none":
            inet, ms = "down", None
        else:
            inet, ms = await self.internet()
            if inet != "ok" and self.state.get("internet") == "ok":
                await asyncio.sleep(self.RETRY)
                inet, ms = await self.internet()
        old = self.state.get("internet")
        since = self.state["since"] if old == inet else int(time.time())
        if old != inet and old != "unknown":
            log.info("Internet: %s -> %s", old, inet)
        self.state = {"internet": inet, "ms": ms, "checked": int(time.time()), "since": since, "net": net}
        return self.state

    async def loop(self, on_change=None):
        while True:
            before = (self.state.get("internet"), self.state["net"].get("type"), self.state["net"].get("ssid"))
            try:
                await self.check()
            except Exception as exc:  # noqa: BLE001
                log.warning("Stan sieci: %s", exc)
            after = (self.state.get("internet"), self.state["net"].get("type"), self.state["net"].get("ssid"))
            if on_change and before != after:
                await on_change()
            await asyncio.sleep(self.INTERVAL)
