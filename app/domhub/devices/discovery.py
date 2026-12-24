"""Odnajdywanie urzadzen Tuya po ID, niezaleznie od adresu IP.

Urzadzenia Tuya same rozglaszaja w sieci domowej, kim sa: {"gwId": ID, "ip": ..., "version": ...}
  - UDP 6666: wersja 3.1 (jawnie)
  - UDP 6667: wersje 3.3/3.4 (AES-ECB) i 3.5 (prefiks 6699, AES-GCM)
  - UDP 7000: odpowiedzi 3.5 na zapytanie "from: app" (wysylamy je co jakis czas, czesciej gdy
    ktores urzadzenie nie odpowiada - czesc urzadzen 3.5 bez tego sie nie odzywa)

Dzieki temu zmiana adresu (restart routera, noc bez pradu, polaczenie przez extender) nie gubi
urzadzenia: adres z devices.json jest tylko podpowiedzia na start, a prawdziwy przychodzi z rozgloszen.

Gniazda maja SO_REUSEPORT tak jak tinytuya scanner, wiec "hubctl tuya-scan" i "Szukaj nowych"
dzialaja rownolegle z nasluchem (rozgloszenia dostaje kazde gniazdo).
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import socket
import time
from typing import Callable

log = logging.getLogger("domhub.discovery")

PORTS = (6666, 6667, 7000)
VERSIONS = ("3.1", "3.2", "3.3", "3.4", "3.5")


def parse_packet(data: bytes, src_ip: str) -> dict | None:
    """Rozgloszenie urzadzenia -> {"id", "ip", "version"}; None dla smieci i zapytan aplikacji."""
    try:
        import tinytuya
        info = json.loads(tinytuya.decrypt_udp(data))
    except Exception:  # noqa: BLE001 - obce pakiety w sieci to norma
        return None
    if not isinstance(info, dict) or info.get("from") == "app":
        return None
    dev_id = info.get("gwId") or info.get("id")
    if not isinstance(dev_id, str) or not dev_id or len(dev_id) > 64:
        return None
    ip = _ipv4(src_ip) or _ipv4(info.get("ip"))   # adres nadawcy jest pewniejszy niz wpis w tresci
    if not ip:
        return None
    ver = str(info.get("version") or "")
    return {"id": dev_id, "ip": ip, "version": ver if ver in VERSIONS else ""}


def _ipv4(value) -> str:
    try:
        a = ipaddress.IPv4Address(str(value))
    except (ipaddress.AddressValueError, ValueError):
        return ""
    if a.is_loopback or a.is_unspecified or a.is_multicast or str(a) == "255.255.255.255":
        return ""
    return str(a)


def make_socket(port: int) -> socket.socket:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    if hasattr(socket, "SO_REUSEPORT"):
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    s.setblocking(False)
    s.bind(("", port))
    return s


class _Proto(asyncio.DatagramProtocol):
    def __init__(self, owner: "Discovery"):
        self.owner = owner

    def datagram_received(self, data, addr):
        self.owner.feed(data, addr[0])


class Discovery:
    def __init__(self, on_seen: Callable[[str, str, str], None], need_fast: Callable[[], bool] = lambda: False,
                 ports=PORTS, probe_seconds: float = 60, fast_seconds: float = 10):
        self.on_seen = on_seen
        self.need_fast = need_fast
        self.ports = tuple(ports)
        self.probe_seconds, self.fast_seconds = probe_seconds, fast_seconds
        self.seen: dict[str, dict] = {}       # id -> {"ip", "version", "t"}
        self.transports: list = []
        self.listening: list[int] = []
        self.problem = ""
        self.probe = probe_lan               # podmieniane w testach

    async def start(self):
        loop = asyncio.get_running_loop()
        for port in self.ports:
            try:
                tr, _ = await loop.create_datagram_endpoint(lambda: _Proto(self), sock=make_socket(port))
            except OSError as exc:
                log.warning("Nasluch urzadzen Tuya: port UDP %d niedostepny (%s)", port, exc)
                continue
            self.transports.append(tr)
            self.listening.append(port)
        self.problem = "" if self.listening else "zaden port UDP nie jest dostepny"
        log.info("Nasluch urzadzen Tuya na UDP %s", ", ".join(map(str, self.listening)) or "-")

    def stop(self):
        for tr in self.transports:
            tr.close()
        self.transports, self.listening = [], []

    def feed(self, data: bytes, src_ip: str):
        info = parse_packet(data, src_ip)
        if not info:
            return
        self.seen[info["id"]] = {"ip": info["ip"], "version": info["version"], "t": time.time()}
        try:
            self.on_seen(info["id"], info["ip"], info["version"])
        except Exception:  # noqa: BLE001
            log.exception("Obsluga rozgloszenia %s", info["id"])

    def recent(self, max_age: float = 600) -> dict[str, dict]:
        """Urzadzenia slyszane w ostatnich max_age s: id -> {"ip", "version"} (dla "Szukaj nowych")."""
        now = time.time()
        return {i: {"ip": v["ip"], "version": v["version"]} for i, v in self.seen.items() if now - v["t"] <= max_age}

    async def loop(self):
        """Co jakis czas zapytanie "from: app" na UDP 7000 (budzi urzadzenia 3.5); czesciej, gdy ktos nie odpowiada."""
        if not self.listening:
            return
        loop = asyncio.get_running_loop()
        while True:
            try:
                await loop.run_in_executor(None, self.probe)
            except Exception:  # noqa: BLE001
                log.debug("Zapytanie o urzadzenia Tuya nieudane", exc_info=True)
            try:
                fast = bool(self.need_fast())
            except Exception:  # noqa: BLE001
                fast = False
            await asyncio.sleep(self.fast_seconds if fast else self.probe_seconds)


def probe_lan():
    """Zapytanie o urzadzenia (jak tinytuya scanner). Blokujace, ale krotkie."""
    import tinytuya.scanner as scanner
    tl = logging.getLogger("tinytuya")
    old = tl.level
    tl.setLevel(logging.CRITICAL)          # bez sieci tinytuya krzyczy ERROR co minute
    try:
        scanner.send_discovery_request()
    finally:
        tl.setLevel(old)
