"""Pory dnia (noc, cisza nocna) i adres tego komputera w sieci."""
from __future__ import annotations

import re
import socket
from datetime import datetime

HHMM = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


def check_hhmm(name: str, value) -> str:
    """Godzina "GG:MM" z formularza albo ValueError z nazwa pola."""
    if not HHMM.fullmatch(str(value)):
        raise ValueError(f"{name}: format GG:MM")
    return str(value)


def in_night(now: datetime, start: str, end: str) -> bool:
    cur = now.hour * 60 + now.minute
    s = int(start[:2]) * 60 + int(start[3:])
    e = int(end[:2]) * 60 + int(end[3:])
    return (s <= cur or cur < e) if s > e else (s <= cur < e)


def local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
    except OSError:
        return ""
