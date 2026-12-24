"""Konfiguracja uslugi: wartosci domyslne, wczytanie config.toml i zapis pojedynczych ustawien."""
from __future__ import annotations

import json
import logging
import os
import tomllib
from pathlib import Path

from domhub.assistant import llm as assistant
from domhub.care import battery
from domhub.energy import collector as energy
from domhub.home import presence
from domhub.info import imgw, news
from domhub.screen import inputs
from domhub.storage import update_toml
from domhub.system import remote, updater
from domhub.voice import transcribe, wake

log = logging.getLogger("domhub.config")


DEFAULTS = {
    "general": {"port": 8080, "bind": "127.0.0.1", "city": "Poznań",
                "latitude": 52.4064, "longitude": 16.9252},
    "screen": {"idle_seconds": 180, "brightness_day": 80, "brightness_night": 15,
               "night_start": "22:30", "night_end": "06:30",
               "saver": "news", "saver_brightness": 30, "saver_night_off": True,
               "saver_seconds": 12, "saver_news": True, "saver_weather_every": 4, "saver_energy_every": 6,
               # zegar na wygaszaczu i Mochi miedzy slajdami
               "saver_clock_style": "bold", "saver_clock_size": 150, "saver_clock_color": "#e8edf5",
               "saver_clock_seconds": False, "saver_date": True, "saver_weather": True,
               "saver_mochi_every": 5, "saver_mochi_topics": ["pogoda", "godzina", "ciekawostka", "prad"],
               # po ilu minutach wygaszacza ekran gasnie calkowicie (0 = wygaszacz do dotkniecia)
               "saver_minutes": 10,
               # backlight = podswietlenie 0 (sprawdzone) | display_off = wylaczony wyswietlacz (xset dpms, eksperymentalnie:
               # na Yoga 11e 2026-12-15 obraz nie wrocil po dotyku). Stara wartosc "dpms" = backlight.
               "off_method": "backlight",
               "away_off": True,           # nikogo nie ma w domu (presence) -> ekran wylaczony
               "arrive": "saver"},         # powrot do domu: saver | panel | dark
    "sound": {"volume": 60, "timer": True, "notify": False, "voice": True,
              "quiet_start": "22:00", "quiet_end": "07:00"},
    "voice": {"enabled": True, "wake_words": list(wake.DEFAULT_WAKE), "wake_sensitivity": "high",
              "listen_seconds": 7, "input_device": "auto", "output_device": "auto",
              "model_dir": "/var/lib/domhub/vosk/vosk-model-small-pl-0.22",
              "tts": "piper", "piper_voice": "/var/lib/domhub/piper/pl_PL-gosia-medium.onnx",
              **transcribe.STT_DEFAULTS},   # rozpoznawanie pytania: Gemini (gdy jest klucz) z zapasem Vosk
    "gemini": {"api_key": "", "model": "gemini-3.1-flash-lite"},
    "tuya": {"devices_file": "/etc/domhub/devices.json", "poll_seconds": 20, "updatedps": True,
             "discovery": True},   # nasluch rozgloszen: urzadzenie znajduje sie samo po zmianie adresu IP
    "energy": {},
    "devices": {},
    "lan": {},                # Shelly, WLED, Tasmota, WiZ (scanner.LAN_DEFAULTS)
    "bluetooth": {},          # bluetooth.BLUETOOTH_DEFAULTS
    "battery": dict(battery.BATTERY_DEFAULTS),      # ladowanie do 80%, brak pradu
    "alerts": {"imgw": True, "teryt": "auto", "long_watts": 300, "long_minutes": 60},            # ostrzezenia IMGW, progi "Na teraz"
    "backup": {"drive": True},           # kopia ustawien
}


def config_path() -> Path:
    return Path(os.environ.get("DOMHUB_CONFIG", "/etc/domhub/config.toml"))


def load_config(path: Path) -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    if path.exists():
        with open(path, "rb") as fh:
            user = tomllib.load(fh)
        for section, values in user.items():
            if isinstance(values, dict) and isinstance(cfg.get(section), dict):
                cfg[section].update(values)
            else:
                cfg[section] = values
    else:
        log.warning("Brak pliku konfiguracji %s - uzywam wartosci domyslnych", path)
    cfg["energy"] = energy.merged_config(cfg.get("energy"))
    cfg["update"] = dict(updater.UPDATE_DEFAULTS, **(cfg.get("update") or {}))
    cfg["assistant"] = dict(assistant.ASSISTANT_DEFAULTS, **(cfg.get("assistant") or {}))
    cfg["input"] = dict(inputs.INPUT_DEFAULTS, **(cfg.get("input") or {}))
    cfg["news"] = news.merged_config(cfg.get("news"))
    cfg["remote"] = dict(remote.REMOTE_DEFAULTS, **(cfg.get("remote") or {}))
    cfg["presence"] = dict(presence.PRESENCE_DEFAULTS, **(cfg.get("presence") or {}))
    if str(cfg["alerts"].get("teryt")) == "auto":
        cfg["alerts"]["teryt"] = imgw.CITY_TERYT.get(cfg["general"].get("city"), "")
    return cfg


class ConfigFile:
    """Zapis z panelu: do pliku (komentarze zostaja) i od razu do pamieci."""

    def __init__(self, cfg: dict, path: Path):
        self.cfg, self.path = cfg, path

    def write(self, section: str, values: dict):
        if values and self.path.exists():
            update_toml(self.path, section, values)
        self.cfg.setdefault(section, {}).update(values)
