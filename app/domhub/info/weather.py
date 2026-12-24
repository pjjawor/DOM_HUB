"""Pogoda i jakosc powietrza (Open-Meteo, bez klucza)."""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime

from aiohttp import ClientSession

log = logging.getLogger("domhub.weather")


WMO = {0: ("Bezchmurnie", "☀️"), 1: ("Prawie bezchmurnie", "🌤️"), 2: ("Częściowe zachmurzenie", "⛅"),
       3: ("Pochmurno", "☁️"), 45: ("Mgła", "🌫️"), 48: ("Mgła osadzająca szadź", "🌫️"),
       51: ("Lekka mżawka", "🌦️"), 53: ("Mżawka", "🌦️"), 55: ("Gęsta mżawka", "🌧️"),
       56: ("Marznąca mżawka", "🌧️"), 57: ("Marznąca mżawka", "🌧️"),
       61: ("Lekki deszcz", "🌦️"), 63: ("Deszcz", "🌧️"), 65: ("Ulewny deszcz", "🌧️"),
       66: ("Marznący deszcz", "🌧️"), 67: ("Marznący deszcz", "🌧️"),
       71: ("Lekki śnieg", "🌨️"), 73: ("Śnieg", "🌨️"), 75: ("Intensywny śnieg", "❄️"),
       77: ("Ziarnisty śnieg", "🌨️"), 80: ("Przelotny deszcz", "🌦️"), 81: ("Przelotny deszcz", "🌧️"),
       82: ("Gwałtowne ulewy", "⛈️"), 85: ("Przelotny śnieg", "🌨️"), 86: ("Śnieżyca", "❄️"),
       95: ("Burza", "⛈️"), 96: ("Burza z gradem", "⛈️"), 99: ("Burza z gradem", "⛈️")}
DAYS = ["pon.", "wt.", "śr.", "czw.", "pt.", "sob.", "niedz."]


def _hm(iso) -> str:
    """'2026-12-13T07:52' -> '07:52'."""
    return str(iso)[11:16] if iso and len(str(iso)) >= 16 else ""


def _r1(v):
    return None if v is None else round(float(v), 1)


AQI_LEVELS = ((20, "bardzo dobre", "#2fd16b"), (40, "dobre", "#9be15d"), (60, "umiarkowane", "#ffcc00"),
              (80, "złe", "#ff8a00"), (100, "bardzo złe", "#ff3b30"))


def aqi_label(aqi: float) -> tuple[str, str]:
    for top, label, color in AQI_LEVELS:
        if aqi <= top:
            return label, color
    return "skrajnie złe", "#bf5af2"


def hours_from(hourly: dict, now_iso: str | None, n: int = 12) -> list[dict]:
    """Prognoza godzinowa od biezacej godziny: [{h, temp, rain, icon}]."""
    times = hourly.get("time") or []
    if not times:
        return []
    start = 0
    if now_iso:
        cur = str(now_iso)[:13]
        for i, tm in enumerate(times):
            if str(tm)[:13] >= cur:
                start = i
                break
    out = []
    for i in range(start, min(len(times), start + n)):
        try:
            code = hourly["weather_code"][i]
            icon = WMO.get(code, ("", "🌡️"))[1]
            if icon == "☀️" and not hourly.get("is_day", [1] * len(times))[i]:
                icon = "🌙"
            out.append({"h": str(times[i])[11:13], "temp": round(hourly["temperature_2m"][i]),
                        "rain": hourly.get("precipitation_probability", [None] * len(times))[i], "icon": icon})
        except (KeyError, IndexError, TypeError):
            break
    return out


class Weather:
    def __init__(self, cfg):
        self.cfg = cfg["general"]
        self.data: dict | None = None
        self.fetched = 0.0

    async def refresh(self, session: ClientSession):
        params = {
            "latitude": self.cfg["latitude"], "longitude": self.cfg["longitude"],
            "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,relative_humidity_2m,is_day",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset",
            "hourly": "temperature_2m,precipitation_probability,weather_code,is_day",
            "timezone": "auto", "forecast_days": 5}
        try:
            async with session.get("https://api.open-meteo.com/v1/forecast", params=params) as resp:
                resp.raise_for_status()
                raw = await resp.json()
            cur, daily = raw["current"], raw["daily"]
            desc, icon = WMO.get(cur["weather_code"], ("", "🌡️"))
            if not cur.get("is_day", 1) and icon in ("☀️", "🌤️"):
                icon = "🌙"
            days = []
            for i, date in enumerate(daily["time"]):
                d_desc, d_icon = WMO.get(daily["weather_code"][i], ("", "🌡️"))
                wd = datetime.strptime(date, "%Y-%m-%d").weekday()
                days.append({"day": "dziś" if i == 0 else DAYS[wd], "icon": d_icon, "desc": d_desc,
                             "code": daily["weather_code"][i],
                             "max": round(daily["temperature_2m_max"][i]),
                             "min": round(daily["temperature_2m_min"][i]),
                             "rain": daily["precipitation_probability_max"][i],
                             "sunrise": _hm(daily.get("sunrise", [None] * 9)[i]),
                             "sunset": _hm(daily.get("sunset", [None] * 9)[i])})
            self.data = {"city": self.cfg["city"], "temp": round(cur["temperature_2m"]),
                         "feels": round(cur["apparent_temperature"]), "desc": desc, "icon": icon,
                         "wind": round(cur["wind_speed_10m"]), "humidity": cur["relative_humidity_2m"],
                         "days": days, "code": cur["weather_code"], "is_day": bool(cur.get("is_day", 1)),
                         "hours": hours_from(raw.get("hourly") or {}, cur.get("time")),
                         "air": self.data.get("air") if self.data else None}
            self.fetched = time.time()
        except Exception as exc:  # noqa: BLE001
            log.warning("Pogoda: %s", exc)
        await self.refresh_air(session)

    async def refresh_air(self, session: ClientSession):
        """Jakosc powietrza (Open-Meteo, darmowe, bez klucza): europejski indeks AQI i pyly."""
        params = {"latitude": self.cfg["latitude"], "longitude": self.cfg["longitude"],
                  "current": "european_aqi,pm2_5,pm10", "timezone": "auto"}
        try:
            async with session.get("https://air-quality-api.open-meteo.com/v1/air-quality", params=params) as resp:
                resp.raise_for_status()
                cur = (await resp.json())["current"]
            aqi = cur.get("european_aqi")
            if self.data is not None and aqi is not None:
                label, color = aqi_label(aqi)
                self.data["air"] = {"aqi": round(aqi), "pm25": _r1(cur.get("pm2_5")), "pm10": _r1(cur.get("pm10")),
                                    "label": label, "color": color}
        except Exception as exc:  # noqa: BLE001
            log.info("Jakosc powietrza: %s", exc)

    def spoken(self) -> str:
        w = self.data
        if not w:
            return "Nie mam teraz danych o pogodzie."
        text = f"{w['city']}: {w['temp']} stopni, odczuwalna {w['feels']}. {w['desc']}."
        if len(w["days"]) > 1:
            t = w["days"][1]
            text += f" Jutro od {t['min']} do {t['max']} stopni, {t['desc'].lower()}."
        return text

    async def loop(self, session: ClientSession, on_change):
        while True:
            await self.refresh(session)
            await on_change()
            await asyncio.sleep(900 if self.data else 60)
