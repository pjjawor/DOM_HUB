"""Co jest w domu: jedna lista urzadzen z sieci (mDNS, SSDP, ARP, sprawdzenie portu 80, WiZ, rozgloszenia Tuya) i Bluetooth.

- W tle caly czas slucha mDNS (zeroconf): nowe Shelly/WLED pojawia sie w kilka sekund po podlaczeniu do Wi-Fi.
- "Szukaj w domu" (panel) dodatkowo: SSDP (telewizory, router), rozgloszenie WiZ, tablica ARP po szturchnieciu podsieci
  i rozpoznanie (lan_devices.identify) kazdego adresu z otwartym portem 80.
- Rozpoznane i obslugiwane (Shelly, WLED, Tasmota/OpenBeken, WiZ) maja przycisk "Dodaj". Shelly dodaje sie samo
  ([lan] auto_add) - tak jak Tuya po sparowaniu. Znane urzadzenie pod nowym adresem: adres poprawia sie sam.
Tylko siec domowa (podsiec Chromebooka /24, adresy prywatne).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import socket
import time

from domhub.devices import lan as lan_devices
from domhub.home import presence

log = logging.getLogger("domhub.scanner")

LAN_DEFAULTS = {"enabled": True, "auto_add": ["shelly"], "hosts": []}
MDNS = {
    "_shelly._tcp.local.": ("shelly", "💡", "Shelly"), "_wled._tcp.local.": ("wled", "🌈", "WLED"),
    "_http._tcp.local.": ("", "🌐", "urządzenie ze stroną WWW"), "_esphomelib._tcp.local.": ("", "🔧", "ESPHome"),
    "_hap._tcp.local.": ("", "🍎", "HomeKit"), "_matter._tcp.local.": ("", "🔷", "Matter (dodane do innego domu)"),
    "_matterc._udp.local.": ("", "🔷", "Matter — czeka na sparowanie"), "_googlecast._tcp.local.": ("", "📺", "Chromecast / Google TV"),
    "_androidtvremote2._tcp.local.": ("", "📺", "Android TV"), "_airplay._tcp.local.": ("", "📺", "AirPlay"),
    "_spotify-connect._tcp.local.": ("", "🎵", "Spotify Connect"), "_sonos._tcp.local.": ("", "🔊", "Sonos"),
    "_hue._tcp.local.": ("", "💡", "mostek Philips Hue"), "_ipp._tcp.local.": ("", "🖨️", "drukarka"),
    "_printer._tcp.local.": ("", "🖨️", "drukarka"), "_miio._udp.local.": ("", "🟠", "Xiaomi Home"),
    "_workstation._tcp.local.": ("", "💻", "komputer"), "_smb._tcp.local.": ("", "🗄️", "dysk sieciowy / komputer"),
}
GENERIC = {"_http._tcp.local.", "_workstation._tcp.local.", "_smb._tcp.local.", "_airplay._tcp.local.", "_spotify-connect._tcp.local."}


def service_label(name: str, type_: str) -> str:
    return name[: -len(type_) - 1] if name.endswith("." + type_) else name


class Scanner:
    def __init__(self, cfg: dict, neighbors, local_ip, on_found=None, on_moved=None):
        self.cfg = dict(LAN_DEFAULTS, **(cfg or {}))
        self.nb = neighbors                       # () -> presence.Neighbors (w testach atrapa)
        self.local_ip = local_ip
        self.on_found = on_found                  # (host, info) rozpoznane urzadzenie LAN (w petli zdarzen)
        self.on_moved = on_moved
        self.mdns: dict[str, dict] = {}           # ip -> {"names": {typ: nazwa}, "t"}
        self.known: dict[str, dict] = {}          # ip -> wynik identify
        self.result: dict = {"at": 0, "rows": [], "busy": False, "problem": ""}
        self.scan_wait = 4.0
        self.ssdp_wait = 3.0
        self.loop: asyncio.AbstractEventLoop | None = None
        self._zc = None
        self._tasks: set = set()
        self.problem = ""

    # --- mDNS w tle ------------------------------------------------------------------------
    def start(self):
        """Blokujace (Zeroconf zaklada gniazda) - uruchamiane w puli watkow."""
        if not self.cfg.get("enabled", True):
            return
        try:
            from zeroconf import ServiceBrowser, ServiceListener, Zeroconf
        except ImportError:
            self.problem = "brak biblioteki zeroconf"
            log.info("mDNS: brak biblioteki zeroconf - tylko skan na zadanie")
            return
        me = self

        class Listener(ServiceListener):
            def add_service(self, zc, type_, name):
                try:
                    info = zc.get_service_info(type_, name, 3000)
                except Exception:  # noqa: BLE001
                    return
                for addr in (info.parsed_addresses() if info else []):
                    if "." in addr:
                        me._from_thread(addr, type_, name)
                        break

            update_service = add_service

            def remove_service(self, zc, type_, name):
                pass
        try:
            self._zc = Zeroconf()
            ServiceBrowser(self._zc, list(MDNS), Listener())
        except Exception as exc:  # noqa: BLE001
            self.problem = f"mDNS nie wystartował: {exc}"
            log.warning("mDNS nie wystartowal: %s", exc)

    def stop(self):
        for t in list(self._tasks):
            t.cancel()
        if self._zc:
            try:
                self._zc.close()
            except Exception:  # noqa: BLE001
                pass

    def _from_thread(self, ip, type_, name):
        if self.loop and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self.heard, ip, type_, name)

    def heard(self, ip: str, type_: str, name: str):
        e = self.mdns.setdefault(ip, {"names": {}, "t": 0})
        e["names"][type_], e["t"] = service_label(name, type_), time.time()
        drv = MDNS.get(type_, ("",))[0] or ("shelly" if name.lower().startswith("shelly") else "")
        if drv and time.time() - (self.known.get(ip) or {}).get("tried", 0) > 60:
            self._task(self.check(ip))

    def _task(self, coro):
        t = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    # --- rozpoznanie -----------------------------------------------------------------------
    async def check(self, host: str, password: str = "", **kw) -> dict | None:
        loop = asyncio.get_running_loop()
        self.known.setdefault(host, {})["tried"] = time.time()
        info = await loop.run_in_executor(None, lambda: lan_devices.identify(host, password, **kw))
        if info:
            for ip in [i for i, v in self.known.items() if i != host and v.get("id") == info["id"]]:
                self.known.pop(ip)               # to samo urzadzenie pod starym adresem
            self.known[host] = dict(info, tried=time.time())
            if self.on_found:
                await self.on_found(host, info)
        return info

    # --- SSDP (telewizory, routery) ----------------------------------------------------------
    async def ssdp(self) -> dict[str, dict]:
        found: dict[str, dict] = {}

        class P(asyncio.DatagramProtocol):
            def datagram_received(self, data, addr):
                h = {k.strip().lower(): v.strip() for k, _, v in (ln.partition(":") for ln in data.decode("latin-1").splitlines()[1:])}
                e = found.setdefault(addr[0], {"server": "", "st": set(), "location": ""})
                e["server"] = e["server"] or h.get("server", "")
                e["location"] = e["location"] or h.get("location", "")
                e["st"].add(h.get("st", ""))
        try:
            tr, _ = await asyncio.get_running_loop().create_datagram_endpoint(P, local_addr=("0.0.0.0", 0))
        except OSError:
            return found
        try:
            for st in ("ssdp:all", "urn:dial-multiscreen-org:service:dial:1"):
                msg = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 2\r\n"
                       f"ST: {st}\r\n\r\n").encode()
                for _i in range(2):
                    try:
                        tr.sendto(msg, ("239.255.255.250", 1900))
                    except OSError:
                        pass
            await asyncio.sleep(self.ssdp_wait)
        finally:
            tr.close()
        return found

    async def wiz(self) -> list[str]:
        """Rozgloszenie WiZ: adresy, ktore odpowiedzialy."""
        ips: set[str] = set()

        class P(asyncio.DatagramProtocol):
            def datagram_received(self, data, addr):
                try:
                    j = json.loads(data)
                    if (j.get("result") or {}).get("mac"):
                        ips.add(addr[0])
                except (ValueError, AttributeError):
                    pass
        try:
            tr, _ = await asyncio.get_running_loop().create_datagram_endpoint(P, local_addr=("0.0.0.0", 0), allow_broadcast=True)
        except OSError:
            return []
        try:
            for _i in range(2):
                try:
                    tr.sendto(b'{"method":"getSystemConfig","params":{}}', ("255.255.255.255", lan_devices.WIZ_PORT))
                except OSError:
                    pass
                await asyncio.sleep(0.7)
        finally:
            tr.close()
        return sorted(ips)

    async def port80(self, ips) -> list[str]:
        sem, out = asyncio.Semaphore(40), []

        async def one(ip):
            async with sem:
                try:
                    _r, w = await asyncio.wait_for(asyncio.open_connection(ip, 80), 1.2)
                    w.close()
                    out.append(ip)
                except (OSError, asyncio.TimeoutError):
                    pass
        await asyncio.gather(*(one(i) for i in ips))
        return out

    # --- pelny skan ------------------------------------------------------------------------
    async def scan(self, added: dict[str, str], tuya_known: dict[str, str], tuya_unknown: dict[str, dict]) -> dict:
        """added: {adres IP: nazwa} dodanych urzadzen LAN, tuya_known: {ip: nazwa}, tuya_unknown: {id: {"ip","version"}}."""
        if self.result["busy"]:
            return self.result
        self.result["busy"] = True
        try:
            me, nb = self.local_ip(), self.nb()
            hosts = presence.subnet_hosts(me)
            nb.poke(hosts)
            ssdp, wiz, _ = await asyncio.gather(self.ssdp(), self.wiz(), asyncio.sleep(self.scan_wait))
            arp = {r["ip"]: r for r in await nb.table() if r["mac"] and r["state"] not in ("FAILED", "INCOMPLETE")}
            alive = set(arp) | set(self.mdns) | set(ssdp) | set(wiz) | set(tuya_known)
            alive = {i for i in alive if i in hosts}
            web = await self.port80(alive - set(tuya_known))
            await asyncio.gather(*(self.check(i, udp=i in wiz) for i in web), *(self.check(i, http=False) for i in wiz if i not in web))
            loop = asyncio.get_running_loop()

            async def host_name(ip):
                try:
                    return (await asyncio.wait_for(loop.run_in_executor(None, socket.gethostbyaddr, ip), 2))[0]
                except (OSError, asyncio.TimeoutError):
                    return ""
            ips = sorted(alive, key=lambda i: [int(p) for p in i.split(".")])
            names = dict(zip(ips, await asyncio.gather(*(host_name(i) for i in ips))))
            unknown_ip = {v["ip"]: k for k, v in tuya_unknown.items()}
            rows = [self.row(i, arp.get(i, {}).get("mac", ""), names[i], ssdp.get(i), added, tuya_known, unknown_ip.get(i)) for i in ips]
            for dev_id, v in tuya_unknown.items():
                if v["ip"] not in alive:
                    rows.append(self.row(v["ip"], "", "", None, added, tuya_known, dev_id))
            rank = {"new": 0, "tuya_new": 1, "added": 2, "info": 3}
            rows.sort(key=lambda r: (rank[r["state"]], not r["name"], [int(p) for p in r["ip"].split(".")]))
            self.result = {"at": int(time.time()), "rows": rows, "busy": False, "problem": "" if hosts else
                           "DomHub nie zna swojego adresu w sieci domowej"}
        except Exception as exc:  # noqa: BLE001
            log.exception("Skan sieci")
            self.result.update(busy=False, problem=f"Skan nie wyszedł: {exc}")
        return self.result

    def row(self, ip, mac, host, ssdp, added, tuya_known, tuya_id) -> dict:
        info = {k: v for k, v in (self.known.get(ip) or {}).items() if k != "tried"}
        md = (self.mdns.get(ip) or {}).get("names") or {}
        r = {"ip": ip, "mac": mac, "random": presence.is_random_mac(mac) if mac else False, "name": "", "icon": "•", "desc": "", "driver": "",
             "state": "info", "auth": False, "model": ""}
        best = next((t for t in md if t not in GENERIC), None) or next(iter(md), None)
        if ip in tuya_known:
            r.update(name=tuya_known[ip], icon="🔌", desc="Tuya — już w DomHubie", state="added")
        elif ip in added:
            r.update(name=added[ip], icon="💡", desc="już w DomHubie", state="added", driver=info.get("driver", ""))
        elif info.get("driver"):
            r.update(name=info["name"], icon="💡", desc=f"{lan_devices.DRIVERS[info['driver']]} — można dodać" + (", wymaga hasła" if info.get("auth") else ""),
                     state="new", driver=info["driver"], auth=bool(info.get("auth")), model=info.get("model", ""))
        elif tuya_id:
            r.update(name="Urządzenie Tuya", icon="🔗", desc=f"nieznany klucz — dodaj je w aplikacji Smart Life (id …{tuya_id[-6:]})", state="tuya_new")
        elif best:
            r.update(name=md[best], icon=MDNS[best][1], desc=MDNS[best][2])
        elif ssdp:
            st = " ".join(ssdp["st"]).lower()
            tv, gw = "dial" in st or "mediarenderer" in st, "internetgateway" in st
            r.update(icon="📺" if tv else "📡" if gw else "🌐", desc="telewizor / odtwarzacz" if tv else "router" if gw else (ssdp["server"][:60] or "UPnP"))
        elif ip.endswith(".1") and not r["random"]:
            r.update(icon="📡", desc="prawdopodobnie router")
        elif r["random"]:
            r.update(icon="📱", desc="telefon lub komputer (adres prywatny)")
        else:
            r["desc"] = "nierozpoznane"
        r["name"] = r["name"] or re.sub(r"\.(local|lan|home)$", "", host or "")
        return r
