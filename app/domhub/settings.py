"""Ustawienia z panelu: sprawdzenie wartosci i zapis do config.toml."""
from __future__ import annotations

import re

from domhub.clock import check_hhmm
from domhub.info import news
from domhub.voice import engines as voice_engines, live, transcribe

SETTINGS_SCREEN = {"idle_seconds": (0, 3600), "brightness_day": (5, 100), "brightness_night": (0, 100),
                   "saver_brightness": (0, 100), "saver_seconds": (5, 120), "saver_weather_every": (0, 30),
                   "saver_energy_every": (0, 30), "saver_clock_size": (60, 320), "saver_mochi_every": (0, 30),
                   "saver_minutes": (0, 240)}
OFF_METHODS = ("backlight", "display_off")
ARRIVE = ("saver", "panel", "dark")
SAVERS = ("news", "clock", "mochi", "off")
CLOCK_STYLES = ("bold", "pixel", "thin", "digital", "analog")
MOCHI_TOPICS = ("pogoda", "godzina", "ciekawostka", "prad", "minutniki")
SCREEN_CHOICES = {"saver": SAVERS, "saver_clock_style": CLOCK_STYLES, "arrive": ARRIVE}
PROVIDERS = ("auto", "local", "claude", "gemini")
ROUTES = ("local_first", "llm_only")
SCREEN_BOOLS = ("saver_night_off", "saver_news", "saver_clock_seconds", "saver_date", "saver_weather", "away_off")
SCREEN_KEYS = ("idle_seconds", "brightness_day", "brightness_night", "night_start", "night_end", "saver",
               "saver_brightness", "saver_night_off", "saver_seconds", "saver_news", "saver_weather_every",
               "saver_energy_every", "saver_clock_style", "saver_clock_size", "saver_clock_color",
               "saver_clock_seconds", "saver_date", "saver_weather", "saver_mochi_every", "saver_mochi_topics",
               "saver_minutes", "off_method", "away_off", "arrive")


MODEL_NAME = re.compile(r"[a-z0-9][a-z0-9.\-]{2,60}")


def one_of(name: str, value, allowed):
    if value not in allowed:
        raise ValueError(f"{name}: " + " | ".join(allowed))
    return value


def model_name(name: str, value, hint: str = "") -> str:
    if not MODEL_NAME.fullmatch(str(value)):
        raise ValueError(f"{name}: nazwa modelu{hint}")
    return str(value)


def check_screen(body: dict) -> dict:
    """Wartosci [screen] z formularza; nieznane klucze sa pomijane."""
    new = {}
    for k, v in body.items():
        if k in SETTINGS_SCREEN:
            lo, hi = SETTINGS_SCREEN[k]
            new[k] = max(lo, min(hi, int(v)))
        elif k in ("night_start", "night_end"):
            new[k] = check_hhmm(k, v)
        elif k in SCREEN_BOOLS:
            new[k] = bool(v)
        elif k == "off_method":
            new[k] = one_of(k, "backlight" if v == "dpms" else v, OFF_METHODS)
        elif k in SCREEN_CHOICES:
            new[k] = one_of(k, v, SCREEN_CHOICES[k])
        elif k == "saver_clock_color":
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(v)):
                raise ValueError("saver_clock_color: #rrggbb")
            new[k] = str(v).lower()
        elif k == "saver_mochi_topics":
            new[k] = [x for x in MOCHI_TOPICS if x in (v or [])]
    return new


def check_sound(body: dict) -> dict:
    new = {}
    for k, v in body.items():
        if k == "volume":
            new[k] = max(0, min(100, int(v)))
        elif k in ("timer", "notify", "voice"):
            new[k] = bool(v)
        elif k in ("quiet_start", "quiet_end"):
            new[k] = check_hhmm(k, v)
    return new


def check_voice(body: dict, old_stt: str) -> dict:
    new = {}
    if "engine" in body:
        new["engine"] = one_of("engine", body["engine"], voice_engines.ENGINE_IDS)
        if old_stt == "vosk" and body["engine"] != "local":
            new["stt"] = "auto"               # stary wybor "tylko Vosk" nie moze blokowac nowego silnika
    for k in ("stt_model", "live_model"):
        if k in body:
            new[k] = model_name(k, body[k])
    if "live_voice" in body:
        if body["live_voice"] not in live.VOICES:
            raise ValueError("live_voice: " + ", ".join(live.VOICES))
        new["live_voice"] = body["live_voice"]
    return new


class Settings:
    def __init__(self, hub):
        self.hub = hub

    def view(self) -> dict:
        sc = self.hub.cfg["screen"]
        return {"screen": {k: sc.get(k) for k in SCREEN_KEYS},
                "sound": dict(self.hub.cfg["sound"]),
                "assistant": {"provider": self.hub.cfg["assistant"]["provider"], "active": self.hub.llm.provider(),
                              "route": self.hub.cfg["assistant"].get("route", "local_first"),
                              "claude_key": bool(self.hub.cfg["assistant"].get("claude_api_key")),
                              "gemini_key": bool(self.hub.cfg["gemini"].get("api_key")),
                              "model": self.hub.cfg["assistant"]["claude_model"],
                              "gemini_model": self.hub.cfg["gemini"].get("model", "")},
                "voice": {"engine": self.hub.voice.engine(), "engines": voice_engines.ENGINES,
                          "stt_model": str(self.hub.cfg["voice"].get("stt_model") or transcribe.TRANSCRIBE_MODEL),
                          "live_model": str(self.hub.cfg["voice"].get("live_model") or live.LIVE_MODELS[0]),
                          "live_voice": str(self.hub.cfg["voice"].get("live_voice") or "Kore"), "voices": live.VOICES,
                          "stt_models": voice_engines.STT_MODELS, "live_models": voice_engines.LIVE_MODEL_OPTS,
                          "assistant_models": voice_engines.ASSISTANT_MODELS, "routes": voice_engines.ROUTES,
                          "status": self.hub.voice.engine_status(), "stt": self.hub.stt.status(),
                          "audio_ok": self.hub.llm.audio_ok()},
                "energy": {k: self.hub.cfg["energy"][k] for k in ("poll_seconds", "sheet_resolution_minutes",
                                                              "send_minutes", "samples_keep_days")},
                "config_file": str(self.hub.config.path)}

    def save_news(self, body: dict) -> dict:
        ids = [i for i in (body.get("sources") or []) if i in news.CATALOG_IDS]
        custom = news.parse_custom([f"{c.get('name', '')}|{c.get('url', '')}" for c in (body.get("custom") or [])
                                    if isinstance(c, dict)])
        if not ids and not custom:
            raise ValueError("Wybierz co najmniej jedno źródło wiadomości.")
        vals = {"sources": ids, "custom": [f"{c['name']}|{c['url']}" for c in custom], "tech_added": True}
        if "hide_sad" in body:
            vals["hide_sad"] = bool(body["hide_sad"])
        if "sad_words" in body:
            words = body["sad_words"]
            if isinstance(words, str):
                words = words.split(",")
            vals["sad_words"] = [w for w in (re.sub(r'["\\\n]', "", str(x)).strip()[:30] for x in words or []) if w][:40]
        self.hub.config.write("news", vals)
        active = {f["url"] for f in news.resolve_feeds(self.hub.cfg["news"])}
        self.hub.news.errors = {u: e for u, e in self.hub.news.errors.items() if u in active}
        return self.hub.news.sources()

    def save_update(self, body: dict) -> dict:
        new = {}
        if "auto" in body:
            new["auto"] = bool(body["auto"])
        if "auto_time" in body:
            new["auto_time"] = check_hhmm("auto_time", body["auto_time"])
        self.hub.config.write("update", new)
        return self.hub.updater.status()

    def save(self, body: dict) -> dict:
        """Zapis z panelu: {screen, sound, assistant, voice}; sekcje zapisuja sie po kolei, blad przerywa na zlej."""
        write = self.hub.config.write
        write("screen", check_screen(body.get("screen") or {}))
        if not self.hub.screen.backlight.asleep:
            self.hub.screen.wake()
        write("sound", check_sound(body.get("sound") or {}))
        a = body.get("assistant") or {}
        for key, allowed in (("provider", PROVIDERS), ("route", ROUTES)):
            if a.get(key) is not None:
                write("assistant", {key: one_of(key, a[key], allowed)})
        if a.get("gemini_model") is not None:
            write("gemini", {"model": model_name("gemini_model", a["gemini_model"], ", np. gemini-3.5-flash-lite")})
        new = check_voice(body.get("voice") or {}, self.hub.cfg["voice"].get("stt"))
        write("voice", new)
        if "engine" in new:
            self.hub.voice.unblock()
        if "stt_model" in new:
            self.hub.stt.alt_until, self.hub.stt.vocab_ok = 0.0, True
        return self.view()
