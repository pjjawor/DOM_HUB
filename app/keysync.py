#!/usr/bin/env python3
"""DomHub - kopia kluczy Tuya (devices.json) jako pliki w folderze KLUCZE na Dysku (skrypt arkusza "DomHub – klucze").

Kazda kopia to plik devices-RRRR-MM-DD_GGMMSS.json (format tinytuya wizard), trzymane 10 najnowszych.
Kopia robi sie sama po: hubctl import-devices, hubctl tuya-wizard, "Szukaj nowych" w panelu (tuya_cloud.py).

    python3 keysync.py backup    wyslij /etc/domhub/devices.json do folderu KLUCZE
    python3 keysync.py restore   pobierz najnowsza kopie i zapisz devices.json (stary -> .bak)
    python3 keysync.py status    czy kopia jest skonfigurowana i jaka jest najnowsza

Konfiguracja w /etc/domhub/config.toml:
    [keys]
    url = "https://script.google.com/macros/s/.../exec"   # Web App z sheets/klucze.gs
    secret = "..."                                          # DOMHUB_KEYS_SECRET, inny niz sheet_secret
"""
from __future__ import annotations

import json
import os
import sys
import tomllib
import urllib.request
from pathlib import Path

CFG = Path(os.environ.get("DOMHUB_CONFIG", "/etc/domhub/config.toml"))


def load_cfg(path: Path = CFG) -> tuple[dict, Path]:
    cfg = {}
    if path.exists():
        with open(path, "rb") as fh:
            cfg = tomllib.load(fh)
    keys = cfg.get("keys") or {}
    devices = Path((cfg.get("tuya") or {}).get("devices_file") or "/etc/domhub/devices.json")
    return keys, devices


def call(keys: dict, payload: dict, timeout: int = 60) -> dict:
    if not keys.get("url") or not keys.get("secret"):
        raise SystemExit("Kopia kluczy nie jest skonfigurowana: uzupelnij [keys] url i secret (hubctl edit)")
    body = json.dumps(dict(payload, secret=keys["secret"])).encode()
    req = urllib.request.Request(keys["url"], data=body, headers={"Content-Type": "application/json"})
    # urllib po 302 z Google przechodzi na GET, tak jak wymaga Apps Script
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        text = resp.read().decode("utf-8", "replace")
    try:
        data = json.loads(text)
    except ValueError:
        raise SystemExit(f"Skrypt kluczy nie zwrocil JSON (zle wdrozenie Web App?): {text[:200]}") from None
    if not data.get("ok"):
        raise SystemExit(f"Skrypt kluczy odrzucil zadanie: {data.get('error')}")
    return data


def backup(keys: dict, devices_file: Path) -> dict:
    devices = json.loads(devices_file.read_text(encoding="utf-8"))
    if not isinstance(devices, list) or not devices:
        raise SystemExit(f"{devices_file}: brak urzadzen")
    return call(keys, {"action": "save", "devices": devices})


def restore(keys: dict, devices_file: Path) -> dict:
    data = call(keys, {"action": "load"})
    devices = data.get("devices") or []
    if not devices or not all(isinstance(d, dict) and d.get("id") and d.get("key") for d in devices):
        raise SystemExit("Najnowsza kopia w folderze KLUCZE jest pusta albo uszkodzona - nic nie zmieniam")
    if devices_file.exists():
        bak = devices_file.with_suffix(".json.bak")
        bak.write_bytes(devices_file.read_bytes())
        os.chmod(bak, 0o600)
    tmp = devices_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(devices, ensure_ascii=False, indent=4), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(devices_file)
    return data


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "status"
    keys, devices_file = load_cfg()
    if cmd == "backup":
        r = backup(keys, devices_file)
        print(f"Kopia kluczy zapisana w folderze KLUCZE: {r.get('backup')} ({r.get('devices')} urzadzen)")
    elif cmd == "restore":
        r = restore(keys, devices_file)
        print(f"Przywrocono {len(r['devices'])} urzadzen z kopii {r.get('backup')} ({r.get('saved_at')}) do {devices_file}")
    elif cmd == "status":
        if not keys.get("url"):
            print("Kopia kluczy: nie skonfigurowana ([keys] url i secret w config.toml)")
            return 0
        r = call(keys, {"action": "load"})
        names = ", ".join(d.get("name", d.get("id", "?")) for d in r.get("devices", []))
        print(f"Kopia kluczy: {r.get('backup')} ({r.get('saved_at')}), urzadzenia: {names}")
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
