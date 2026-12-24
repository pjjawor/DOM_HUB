"""Koszty w zl: liczy arkusz Google (cennik z datami), Chromebook tylko pyta."""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta

from domhub.assistant import llm as assistant

log = logging.getLogger("domhub.costs")


class CostService:
    def __init__(self, hub):
        self.hub = hub
        self.data: dict = {"ok": False, "set": False}

    async def loop(self):
        await asyncio.sleep(25)
        while True:
            try:
                await self.refresh()
            except Exception:  # noqa: BLE001
                log.exception("Koszty z arkusza")
            await asyncio.sleep(1800 if self.data.get("ok") else 600)

    async def refresh(self) -> dict:
        if not self.hub.energy or not self.hub.energy.sheet["configured"]:
            self.data = {"ok": False, "set": False, "error": "arkusz Google nie jest połączony (hubctl sheet-setup)"}
            return self.data
        now = datetime.now().astimezone()
        out: dict = {"ok": True, "set": True, "at": int(time.time())}
        for key, period in (("today", "today"), ("month", "month"), ("prev", "last_month")):
            frm, to = assistant.period_range(period, now)
            r = await self.hub.energy.sheet_cost(frm, to, [])
            if not r.get("ok"):
                old = {k: v for k, v in self.data.items() if k in ("today", "month", "prev", "forecast", "devices")}
                self.data = dict(old, ok=False, set=True, error=r.get("error") or "błąd arkusza", at=int(time.time()))
                await self.hub.broadcast()
                return self.data
            out[key] = {"zl": round(float(r.get("zl") or 0), 2), "kwh": round(float(r.get("kwh") or 0), 2),
                        "no_rate": int(r.get("bez_stawki") or 0)}
            if key == "month":
                devs = [{"id": k, "name": v.get("nazwa") or k, "zl": round(float(v.get("zl") or 0), 2),
                         "kwh": round(float(v.get("kwh") or 0), 2)} for k, v in (r.get("urzadzenia") or {}).items()]
                out["devices"] = sorted(devs, key=lambda d: -d["zl"])[:15]
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        nxt = (start + timedelta(days=32)).replace(day=1)
        frac = (now - start).total_seconds() / (nxt - start).total_seconds()
        out["forecast"] = round(out["month"]["zl"] / frac, 2) if frac > 0.05 and out["month"]["zl"] > 0 else None
        out["no_rate"] = out["month"]["no_rate"] + out["today"]["no_rate"]
        self.data = out
        await self.hub.broadcast()
        return out
