"""Polaczenie z panelem na ekranie DomHuba i z telefonami: polecenia, kod QR, tekst do powiedzenia."""
from __future__ import annotations

import time


class Kiosk:
    def __init__(self, hub):
        self.hub = hub
        self.clients: set = set()                      # polaczenia panelu z tego komputera; pilnuje ich kiosk-session.sh
        self.since = time.time()
        self.cmd: dict | None = None                   # polecenie dla ekranu (strona, wygaszacz, wlacz)
        self.qr: dict | None = None                    # kod QR logowania Tuya uruchomiony z telefonu
        self.spoken: dict | None = None                # tekst, ktory maja powiedziec telefony

    async def do(self, op: str, **kw):
        self.cmd = dict(kw, op=op, ts=time.time())
        await self.hub.broadcast()

    def attach(self, ws):
        self.clients.add(ws)

    def detach(self, ws):
        if ws in self.clients:
            self.clients.discard(ws)
            if not self.clients:
                self.since = time.time()

    def alive(self) -> dict:
        """Panel na ekranie zyje, gdy ma otwarte polaczenie WebSocket z tego komputera."""
        n = len(self.clients)
        return {"clients": n, "idle": 0 if n else int(time.time() - self.since)}

    def brief(self) -> dict:
        now = time.time()
        return {"kiosk_qr": self.qr if self.qr and self.qr["until"] > now else None,
                "spoken": self.spoken if self.spoken and now - self.spoken["ts"] < 60 else None,
                "kiosk_cmd": self.cmd if self.cmd and now - self.cmd["ts"] < 30 else None}
