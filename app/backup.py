"""Kopia ustawien DomHuba: uklad panelu, automatyzacje, sceny, nazwy i pokoje, listy, szacunki oraz ustawienia z config.toml.

BEZ sekretow: kluczy Tuya, Gemini, arkusza, hasel (te maja wlasna kopie w folderze KLUCZE albo zostaja tylko na Chromebooku).
Wyjatek, o ktorym mowi panel: haslo Wi-Fi dla gosci wpisane w module "Kod QR" jest czescia ukladu panelu.
Gdzie: 1) /var/lib/domhub/backups (14 ostatnich), 2) folder KLUCZE na Dysku (sheets/klucze.gs, akcja ustawienia_zapisz;
stary skrypt nie zna tej akcji -> status "old_script"), 3) plik pobrany z panelu. Raz na dobe, tylko gdy cos sie zmienilo.
Test: tests/test_care.py.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import time
import tomllib
from pathlib import Path

log = logging.getLogger("domhub.backup")

FORMAT = "domhub-ustawienia-1"
KEEP = 14
MAX_BYTES = 900_000
# plik -> opis dla ludzi (kolejnosc = kolejnosc w oknie)
FILES = {"panel.json": "układ panelu", "automations.json": "automatyzacje i sceny", "device_prefs.json": "nazwy, pokoje i ochrona",
         "estimates.json": "szacowanie zużycia", "sensors.json": "czujniki", "lists.json": "listy zakupów i zadań", "rotation.json": "obracanie ekranu"}
SECTIONS = ("general", "screen", "sound", "voice", "input", "news", "assistant", "gemini", "presence", "battery", "alerts", "backup", "update")
SECRET = re.compile(r"key(?!board)|secret|passw|haslo|token|hash|url|cert|_file$|_dir$|^bind$|^port$|repo|branch|model_dir|piper_voice|sysfs|revision", re.I)
NAME = re.compile(r"ustawienia-\d{4}-\d\d-\d\d_\d{6}\.json")


def clean_config(cfg) -> dict:
    """Tylko dozwolone sekcje i proste wartosci, bez sekretow i sciezek."""
    out: dict = {}
    for sec in SECTIONS:
        vals = cfg.get(sec) if isinstance(cfg, dict) else None
        if not isinstance(vals, dict):
            continue
        keep = {}
        for k, v in vals.items():
            if not re.fullmatch(r"[a-z][a-z0-9_]{0,40}", str(k)) or SECRET.search(k):
                continue
            items = v if isinstance(v, list) else [v]
            if len(items) > 200 or any(not isinstance(x, (str, int, float, bool)) for x in items):
                continue
            if any(isinstance(x, str) and (len(x) > 400 or re.search(r'["\\\x00-\x1f]', x)) for x in items):   # nic, co rozbiloby TOML
                continue
            keep[k] = v
        if keep:
            out[sec] = keep
    return out


def check(data) -> dict:
    """Kopia z pliku albo z Dysku -> sprawdzona kopia (ValueError z opisem)."""
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError("To nie jest kopia ustawień DomHuba.")
    files = {k: v for k, v in (data.get("files") or {}).items() if k in FILES and isinstance(v, (dict, list))}
    cfg = clean_config(data.get("config") or {})
    if not files and not cfg:
        raise ValueError("Kopia jest pusta.")
    return {"format": FORMAT, "saved_at": str(data.get("saved_at") or "")[:19], "version": str(data.get("version") or "")[:12], "files": files, "config": cfg}


def digest(data: dict) -> str:
    return hashlib.sha256(json.dumps({k: data[k] for k in ("files", "config")}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


class Backup:
    def __init__(self, cfg: dict, state_dir: Path, panel_file, cfg_path, version=lambda: "", drive=None, clock=time.time):
        self.cfg, self.dir, self.clock = cfg, Path(state_dir), clock
        self.panel_file, self.cfg_path, self.version = panel_file, cfg_path, version      # funkcje: sciezki moga sie zmienic po starcie
        self.drive = drive or (lambda payload: None)       # wywolanie skryptu na Dysku; None = nieskonfigurowany
        self.out = self.dir / "backups"
        self.meta_file = self.dir / "backup.json"
        self.meta: dict = {}
        try:
            m = json.loads(self.meta_file.read_text(encoding="utf-8"))
            self.meta = m if isinstance(m, dict) else {}
        except (OSError, ValueError):
            pass

    def _save_meta(self, **kw):
        self.meta.update(kw)
        self._write(self.meta_file, self.meta)

    @staticmethod
    def _write(path: Path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)

    def path_of(self, name: str) -> Path:
        return Path(self.panel_file()) if name == "panel.json" else self.dir / name

    def collect(self) -> dict:
        files = {}
        for name in FILES:
            try:
                files[name] = json.loads(self.path_of(name).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
        if isinstance(files.get("automations.json"), dict):
            files["automations.json"].pop("runs", None)          # kiedy co ruszylo - to nie ustawienie, zmienia sie co dzien
        try:
            cfg = tomllib.loads(Path(self.cfg_path()).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cfg = {}
        return {"format": FORMAT, "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.clock())), "version": self.version(),
                "files": files, "config": clean_config(cfg)}

    # --- zapis ---------------------------------------------------------------------------------
    def local(self) -> list[dict]:
        rows = []
        for p in sorted(self.out.glob("ustawienia-*.json"), reverse=True):
            if NAME.fullmatch(p.name):
                s = p.name[11:28]
                rows.append({"name": p.name, "at": f"{s[:10]} {s[11:13]}:{s[13:15]}", "size": p.stat().st_size})
        return rows

    def read(self, name: str) -> dict:
        if not NAME.fullmatch(str(name)):
            raise ValueError("Nie ma takiej kopii.")
        try:
            return check(json.loads((self.out / name).read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            raise ValueError("Nie ma takiej kopii albo plik jest uszkodzony.") from None

    def save_local(self, data: dict | None = None) -> str:
        data = data or self.collect()
        t = self.clock()
        name = time.strftime("ustawienia-%Y-%m-%d_%H%M%S.json", time.localtime(t))
        while (self.out / name).exists():
            t += 1
            name = time.strftime("ustawienia-%Y-%m-%d_%H%M%S.json", time.localtime(t))
        self._write(self.out / name, data)
        for row in self.local()[KEEP:]:
            (self.out / row["name"]).unlink(missing_ok=True)
        return name

    def run(self, force: bool = False) -> dict:
        """Kopia (w watku: czeka na Dysk). Bez zmian od ostatniej - nic nie robi."""
        now = round(self.clock())
        data = self.collect()
        if len(json.dumps(data, ensure_ascii=False).encode()) > MAX_BYTES:
            self._save_meta(checked=now, error="kopia za duża")
            return self.status()
        d = digest(data)
        if force or d != self.meta.get("hash") or not self.local():
            name = self.save_local(data)
            self._save_meta(hash=d, at=now, name=name, error="")
        self._save_meta(checked=now)
        if self.cfg.get("drive", True) and (force or d != self.meta.get("drive_hash")):
            self.to_drive(data, d)
        return self.status()

    def to_drive(self, data: dict, d: str):
        try:
            res = self.drive({"action": "ustawienia_zapisz", "dane": data})
        except Exception as exc:  # noqa: BLE001
            old = "nieznana akcja" in str(exc)
            log.warning("Kopia ustawien na Dysku: %s", exc)
            self._save_meta(drive="old_script" if old else "error", drive_error="" if old else str(exc)[:200])
            return
        if res is None:
            self._save_meta(drive="off", drive_error="")
        else:
            self._save_meta(drive="ok", drive_error="", drive_at=round(self.clock()), drive_hash=d, drive_name=str(res.get("backup") or ""))

    def from_drive(self) -> dict:
        res = self.drive({"action": "ustawienia_wczytaj"})
        if res is None:
            raise ValueError("Kopia na Dysku nie jest skonfigurowana (hubctl sheet-setup).")
        return check(res.get("dane"))

    # --- przywracanie --------------------------------------------------------------------------
    def restore(self, data: dict, write_config, clean_panel) -> dict:
        """Najpierw kopia obecnych ustawien, potem pliki i config.toml. Zwraca, co przywrocono."""
        data = check(data)
        files = dict(data["files"])
        if "panel.json" in files:
            files["panel.json"] = clean_panel(files["panel.json"])          # ValueError, zanim cokolwiek zapiszemy
        before = self.save_local()
        for name, val in files.items():
            self._write(self.path_of(name), val)
        errors = []
        for sec, vals in data["config"].items():
            try:
                write_config(sec, vals)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"[{sec}]: {exc}")
        log.info("Przywrocono ustawienia z %s: %s; config: %s", data["saved_at"], ", ".join(files), ", ".join(data["config"]))
        return {"before": before, "files": [FILES[f] for f in files], "config": list(data["config"]), "errors": errors}

    def status(self) -> dict:
        return {"at": self.meta.get("at", 0), "checked": self.meta.get("checked", 0), "error": self.meta.get("error", ""),
                "drive": self.meta.get("drive", "off") if self.cfg.get("drive", True) else "disabled", "drive_at": self.meta.get("drive_at", 0),
                "drive_error": self.meta.get("drive_error", ""), "local": self.local(), "what": list(FILES.values())}
