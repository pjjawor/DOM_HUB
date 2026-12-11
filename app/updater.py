"""Aktualizacje DomHub z GitHuba: sprawdzanie, powiadomienie w panelu, aktualizacja na klik albo automatycznie.

Podzial rol (usluga dziala jako zwykly uzytkownik, instalacja wymaga roota):
- ta klasa pyta GitHub API (repo publiczne, bez klucza) o najnowszy commit, liste zmian i wynik testow
  w GitHub Actions; porownuje z /opt/domhub/REVISION;
- zeby zaktualizowac, zapisuje plik zadania /var/lib/domhub/update.request;
- systemowa jednostka domhub-update.path (root) widzi plik i uruchamia /opt/domhub/update-runner.sh:
  testy nowej wersji na Chromebooku -> instalacja -> sprawdzenie, czy usluga wstala -> w razie bledu powrot
  do poprzedniej wersji. Stan zapisuje w /var/lib/domhub/update.status (JSON), log w update.log.
Automatycznie instaluje sie tylko wersja, ktorej testy w GitHub Actions przeszly.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime
from pathlib import Path

from aiohttp import ClientSession, ClientTimeout

log = logging.getLogger("domhub.update")

UPDATE_DEFAULTS = {
    "auto": False,            # samodzielna instalacja nowej wersji (tylko z zielonymi testami)
    "auto_time": "03:30",     # o tej porze (okno 2 h), zeby nie przeszkadzac w dzien
    "check_hours": 6,         # jak czesto pytac GitHub (limit API bez klucza: 60 zapytan/h)
    "repo": "pjjawor/DOM_HUB",
    "branch": "main",
    "revision_file": "/opt/domhub/REVISION",
    "version_file": "/opt/domhub/VERSION",
    "state_dir": "/var/lib/domhub",
}
API = "https://api.github.com"


class Updater:
    def __init__(self, cfg: dict, notify=None):
        self.cfg = cfg
        self.notify = notify          # async fn(text, kind) - powiadomienie w panelu
        self.dir = Path(cfg["state_dir"])
        self.session: ClientSession | None = None
        self.latest: dict | None = None
        self.checked_at = 0.0
        self.error = ""
        self.notified_sha = ""
        self.auto_tried: set[str] = set()
        self.current = self._read(cfg["revision_file"])
        self.current_text = self._read(cfg["version_file"])

    @staticmethod
    def _read(path) -> str:
        try:
            return Path(path).read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    # --- stan dla panelu -------------------------------------------------------------
    def runner(self) -> dict:
        try:
            st = json.loads((self.dir / "update.status").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            st = {"state": "idle"}
        req = self.dir / "update.request"
        if req.exists():
            age = time.time() - req.stat().st_mtime
            if st.get("state") != "running":
                st = {"state": "queued" if age < 120 else "stuck", "ts": int(req.stat().st_mtime)}
        return st

    @property
    def available(self) -> bool:
        return bool(self.latest and self.current and self.latest["sha"] != self.current)

    def status(self) -> dict:
        return {"current": self.current[:7], "current_full": self.current, "current_text": self.current_text,
                "available": self.available, "latest": self.latest, "checked_at": int(self.checked_at),
                "error": self.error, "auto": bool(self.cfg["auto"]), "auto_time": self.cfg["auto_time"],
                "runner": self.runner()}

    def brief(self) -> dict:
        r = self.runner()
        return {"current": self.current[:7], "available": self.available,
                "latest": (self.latest or {}).get("sha", "")[:7], "ci": (self.latest or {}).get("ci", ""),
                "runner": r.get("state", "idle"), "auto": bool(self.cfg["auto"])}

    # --- GitHub ------------------------------------------------------------------------
    async def _get(self, path: str):
        hdr = {"Accept": "application/vnd.github+json", "User-Agent": "DomHub-updater"}
        async with self.session.get(API + path, headers=hdr, timeout=ClientTimeout(total=20)) as r:
            if r.status != 200:
                raise RuntimeError(f"GitHub {r.status}: {(await r.text())[:120]}")
            return await r.json()

    async def check(self) -> dict:
        repo, br = self.cfg["repo"], self.cfg["branch"]
        try:
            head = await self._get(f"/repos/{repo}/commits/{br}")
            sha = head["sha"]
            info = {"sha": sha, "short": sha[:7], "date": head["commit"]["committer"]["date"],
                    "title": head["commit"]["message"].split("\n", 1)[0][:120], "commits": [], "ahead": 0,
                    "ci": await self._ci(sha)}
            if self.current and sha != self.current:
                try:
                    cmp = await self._get(f"/repos/{repo}/compare/{self.current}...{sha}")
                    info["ahead"] = cmp.get("ahead_by", 0)
                    info["commits"] = [{"short": c["sha"][:7], "date": c["commit"]["committer"]["date"],
                                        "title": c["commit"]["message"].split("\n", 1)[0][:120]}
                                       for c in reversed(cmp.get("commits", []))][:20]
                except Exception as exc:  # noqa: BLE001  stara wersja spoza historii (np. po force push)
                    log.info("Porownanie wersji nieudane: %s", exc)
            self.latest, self.error = info, ""
        except Exception as exc:  # noqa: BLE001
            self.error = f"Nie udało się sprawdzić aktualizacji: {exc}"
            log.warning(self.error)
        self.checked_at = time.time()
        if self.available and self.notify and self.notified_sha != self.latest["sha"]:
            self.notified_sha = self.latest["sha"]
            await self.notify(f"Dostępna aktualizacja DomHub: {self.latest['title']}", "update")
        return self.status()

    async def _ci(self, sha: str) -> str:
        """success / failure / pending / none - wynik testow GitHub Actions dla tej wersji."""
        try:
            data = await self._get(f"/repos/{self.cfg['repo']}/commits/{sha}/check-runs")
        except Exception:  # noqa: BLE001
            return "none"
        runs = data.get("check_runs", [])
        if not runs:
            return "none"
        if any(r.get("status") != "completed" for r in runs):
            return "pending"
        bad = [r for r in runs if r.get("conclusion") not in ("success", "skipped", "neutral")]
        return "failure" if bad else "success"

    # --- instalacja ----------------------------------------------------------------------
    def request(self, sha: str = "") -> dict:
        """Zlecenie aktualizacji dla systemowej uslugi domhub-update (root)."""
        st = self.runner()
        if st.get("state") in ("running", "queued"):
            return {"ok": False, "error": "Aktualizacja już trwa."}
        req = self.dir / "update.request"
        tmp = req.with_suffix(".tmp")
        tmp.write_text((sha or (self.latest or {}).get("sha", "")) + "\n", encoding="utf-8")
        tmp.replace(req)
        log.info("Zlecono aktualizacje %s", sha[:7] if sha else "do najnowszej")
        return {"ok": True}

    def in_auto_window(self, now: datetime | None = None) -> bool:
        now = now or datetime.now()
        h, m = (int(x) for x in str(self.cfg["auto_time"]).split(":"))
        start = h * 60 + m
        cur = now.hour * 60 + now.minute
        return 0 <= (cur - start) % 1440 < 120

    async def loop(self, session: ClientSession):
        self.session = session
        await asyncio.sleep(60)            # najpierw niech wstanie reszta (siec po starcie)
        while True:
            try:
                due = time.time() - self.checked_at > float(self.cfg["check_hours"]) * 3600
                window = self.cfg["auto"] and self.in_auto_window()
                if due or (window and time.time() - self.checked_at > 1800):
                    await self.check()
                if (window and self.available and self.latest.get("ci") == "success"
                        and self.latest["sha"] not in self.auto_tried):
                    self.auto_tried.add(self.latest["sha"])
                    log.info("Automatyczna aktualizacja do %s", self.latest["short"])
                    self.request(self.latest["sha"])
            except Exception as exc:  # noqa: BLE001
                log.error("Petla aktualizacji: %s", exc)
            await asyncio.sleep(600)
