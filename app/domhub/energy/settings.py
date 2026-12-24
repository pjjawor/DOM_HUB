"""Ustawienia kolektora pradu ([energy] w config.toml) i ich sprawdzenie."""
from __future__ import annotations

import json

ENERGY_DEFAULTS = {
    "enabled": True,
    "poll_seconds": 20,                 # odczyt urzadzen
    "sheet_resolution_minutes": 5,      # rozdzielczosc zakladki "5 minut"; musi dzielic 60
    "send_minutes": 5,                  # co ile minut wysylac aktualizacje do arkusza
    "samples_keep_days": 0,             # 0 = probki bez limitu czasu
    "min_free_mb": 500,                 # ostrzezenie, gdy na dysku zostaje mniej
    "db_file": "/var/lib/domhub/energy.db",
    "sheet_url": "",                    # adres Web App z Apps Script (.../exec)
    "sheet_secret": "",                 # tajny klucz uzgodniony z Apps Script
    "timezone": "Europe/Warsaw",
    "on_threshold_w": 2.0,              # od ilu W liczymy "czas pracy"
    "max_gap_seconds": 0,               # 0 = 3 x poll_seconds; dluzsza luka = brak pomiaru
    "batch_rows": 2000,                 # wierszy w jednej paczce do arkusza
    "ignore": [],                       # lista uid urzadzen, ktorych nie zliczamy
    "simulate": False,                  # udawane urzadzenia (osobna baza *-sim.db)
    "shelly": {"enabled": True, "discover": True, "hosts": []},
}
VALID_RES = (1, 2, 3, 4, 5, 6, 10, 12, 15, 20, 30, 60)


def merged_config(user: dict | None) -> dict:
    cfg = json.loads(json.dumps(ENERGY_DEFAULTS))
    for k, v in (user or {}).items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    return cfg


def check_config(e: dict) -> list[str]:
    errors = []
    if int(e["sheet_resolution_minutes"]) not in VALID_RES:
        errors.append(f"sheet_resolution_minutes = {e['sheet_resolution_minutes']} nie dzieli 60. "
                      f"Dozwolone: {', '.join(map(str, VALID_RES))}")
    if not 5 <= int(e["poll_seconds"]) <= 300:
        errors.append("poll_seconds musi byc w zakresie 5-300")
    if not 1 <= int(e["send_minutes"]) <= 1440:
        errors.append("send_minutes musi byc w zakresie 1-1440")
    if int(e["samples_keep_days"]) < 0:
        errors.append("samples_keep_days nie moze byc ujemne (0 = bez limitu)")
    return errors
