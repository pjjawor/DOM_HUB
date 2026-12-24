"""Szybkie komendy z panelu i telefonu: tylko z tej listy, bez dowolnej powloki."""
from __future__ import annotations

import asyncio
import os
import re
import shutil
import time
from pathlib import Path

QUICK_COMMANDS = [
    # (id, grupa, ikona, nazwa, opis, polecenie, potwierdz)
    ("status", "Stan", "📋", "Stan usługi", "hubctl status", ["hubctl", "status"], False),
    ("logs", "Stan", "📜", "Ostatnie logi", "hubctl logs (120 linii)", ["hubctl", "logs"], False),
    ("diag", "Stan", "🩺", "Diagnostyka", "hubctl diag — do wklejenia Claude", ["hubctl", "diag"], False),
    ("energy", "Stan", "⚡", "Prąd: urządzenia", "hubctl energy", ["hubctl", "energy"], False),
    ("tuya", "Stan", "🔗", "Tuya: połączenie", "hubctl tuya-status", ["hubctl", "tuya-status"], False),
    ("version", "Stan", "🏷️", "Wersja", "hubctl version", ["hubctl", "version"], False),
    ("update_log", "Stan", "🧾", "Log aktualizacji", "hubctl update-log", ["hubctl", "update-log"], False),
    ("screen_on", "Naprawa", "💡", "Włącz ekran", "hubctl screen-on — gdy ekran jest czarny", ["hubctl", "screen-on"], False),
    ("kiosk_restart", "Naprawa", "🖥️", "Restart ekranu", "hubctl kiosk-restart (X + Chromium)", ["hubctl", "kiosk-restart"], True),
    ("restart", "Naprawa", "🔄", "Restart usługi", "hubctl restart — panel wróci po ok. 20 s",
     ["systemctl", "--user", "restart", "domhub.service"], True),
    ("energy_send", "Naprawa", "📤", "Wyślij do arkusza", "hubctl energy-send", ["hubctl", "energy-send"], False),
    ("uptime", "System", "⏱️", "Czas pracy i obciążenie", "uptime", ["uptime"], False),
    ("disk", "System", "💾", "Miejsce na dysku", "df -h", ["df", "-h", "/", "/var/lib/domhub"], False),
    ("memory", "System", "🧠", "Pamięć", "free -h", ["free", "-h"], False),
    ("temp", "System", "🌡️", "Temperatura i Wi-Fi", "czujniki i sygnał Wi-Fi", None, False),
    ("net", "System", "🌐", "Adresy sieciowe", "ip -br addr", ["ip", "-br", "addr"], False),
]
QUICK_IDS = {c[0]: c for c in QUICK_COMMANDS}
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def quick_list() -> list[dict]:
    return [{"id": c[0], "group": c[1], "icon": c[2], "name": c[3], "desc": c[4], "confirm": c[6]} for c in QUICK_COMMANDS]


def system_temps(thermal: str = "/sys/class/thermal", wireless: str = "/proc/net/wireless") -> str:
    """Temperatury z /sys/class/thermal i sila sygnalu Wi-Fi z /proc/net/wireless (bez dodatkowych programow)."""
    lines = []
    for z in sorted(Path(thermal).glob("thermal_zone*")):
        try:
            t = int((z / "temp").read_text().strip()) / 1000
            kind = (z / "type").read_text().strip()
            lines.append(f"{kind:<20} {t:5.1f} °C")
        except (OSError, ValueError):
            pass
    try:
        for ln in Path(wireless).read_text().splitlines()[2:]:
            p = ln.split()
            if len(p) >= 4:
                lines.append(f"Wi-Fi {p[0].rstrip(':'):<14} jakość {p[2].rstrip('.')}/70, sygnał {p[3].rstrip('.')} dBm")
    except OSError:
        pass
    return "\n".join(lines) or "Brak czujników temperatury i Wi-Fi w /sys i /proc."


class QuickCommands:
    def __init__(self, hub):
        self.hub = hub
        self.busy = False
        self.timeout = 120

    async def run(self, cid: str) -> dict:
        c = QUICK_IDS.get(cid)
        if not c:
            return {"ok": False, "error": "Nieznana komenda."}
        if self.busy:
            return {"ok": False, "id": cid, "error": "Poprzednia komenda jeszcze działa — chwila."}
        cmd = c[5]
        t0 = time.time()
        if cmd is None:
            return {"ok": True, "id": cid, "code": 0, "output": system_temps(), "seconds": 0}
        if cid == "restart":       # usluga restartuje sama siebie: najpierw odpowiedz, potem restart
            async def later():
                await asyncio.sleep(0.8)
                await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.DEVNULL,
                                                     stderr=asyncio.subprocess.DEVNULL, start_new_session=True)
            self.restart_task = asyncio.create_task(later())
            return {"ok": True, "id": cid, "code": 0, "output": "Usługa uruchamia się ponownie. Panel wróci za ok. 20 s.",
                    "seconds": 0}
        exe = shutil.which(cmd[0]) or next((f"{d}/{cmd[0]}" for d in ("/usr/local/bin", "/usr/bin")
                                            if Path(f"{d}/{cmd[0]}").exists()), None)
        if not exe:
            return {"ok": False, "id": cid, "error": f"Brak programu {cmd[0]} na tym komputerze."}
        self.busy = True
        try:
            env = dict(os.environ, TERM="dumb", NO_COLOR="1", SYSTEMD_COLORS="0", SYSTEMD_PAGER="cat", PAGER="cat")
            env.setdefault("DISPLAY", self.hub.cfg["input"].get("display", ":0"))
            proc = await asyncio.create_subprocess_exec(exe, *cmd[1:], stdout=asyncio.subprocess.PIPE,
                                                        stderr=asyncio.subprocess.STDOUT, stdin=asyncio.subprocess.DEVNULL,
                                                        env=env, start_new_session=True)
            try:
                out, _ = await asyncio.wait_for(proc.communicate(), timeout=self.timeout)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                return {"ok": False, "id": cid, "error": "Komenda trwała za długo i została przerwana."}
            text = ANSI_RE.sub("", out[-200_000:].decode("utf-8", "replace")).strip()
            return {"ok": True, "id": cid, "code": proc.returncode, "output": text or "(brak wyniku)",
                    "seconds": round(time.time() - t0, 1)}
        finally:
            self.busy = False
