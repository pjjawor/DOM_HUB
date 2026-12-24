"""Zrodla pomiarow (adaptery): Tuya, Shelly, symulacja. Kazde zwraca te same obiekty Reading, wiec reszta nie wie, jakiej firmy jest urzadzenie."""
from __future__ import annotations

import asyncio
import logging
import math
import random
import time
from dataclasses import dataclass
from datetime import datetime

from aiohttp import ClientSession, ClientTimeout

log = logging.getLogger("domhub.energy")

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
