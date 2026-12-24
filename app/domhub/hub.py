"""DomHub - domowe centrum dowodzenia.

Hub sklada usluge z czesci i nic wiecej: tworzy je, laczy ze soba, uruchamia petle, oddaje wspolny stan panelom.
Zachowania sa w uslugach (hub.screen, hub.voice, hub.dialog, ...), adresy HTTP w domhub/api, a czesci bez dostepu do
Hub (urzadzenia, pogoda, obecnosc, kolektor pradu, ...) dostaja w konstruktorze tylko to, czego potrzebuja.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import ssl
import sys
import time
import weakref
from pathlib import Path

from aiohttp import ClientSession, ClientTimeout, web

from domhub.api import make_app
from domhub.assistant import llm as assistant
from domhub.assistant.answers import Answers
from domhub.assistant.confirm import Confirmations
from domhub.assistant.dialog import Dialog
from domhub.assistant.tools import Tools
from domhub.care import attention, backup, battery
from domhub.care.service import CareService
from domhub.clock import local_ip
from domhub.config import config_path, ConfigFile, load_config
from domhub.devices import bluetooth, discovery, lan as lan_devices, sensors, tuya_cloud
from domhub.devices.catalog import Catalog
from domhub.devices.feed import SensorFeed
from domhub.devices.finder import DeviceFinder
from domhub.devices.lan_service import LanService
from domhub.devices.manager import DeviceManager
from domhub.devices.prefs import DevicePrefs
from domhub.energy import collector as energy, estimates, report
from domhub.energy.costs import CostService
from domhub.energy.settings import check_config
from domhub.home import automations, presence
from domhub.home.greeting import Greeting
from domhub.home.house import House
from domhub.home.lists import Lists
from domhub.home.occupancy import Occupancy
from domhub.home.timers import Timers
from domhub.info import imgw, news
from domhub.info.weather import Weather
from domhub.screen import inputs, rotation
from domhub.screen.kiosk import Kiosk
from domhub.screen.panel import PanelStore
from domhub.screen.service import ScreenService
from domhub.settings import Settings
from domhub.system import health, remote, status, updater
from domhub.system.commands import QuickCommands
from domhub.voice import transcribe
from domhub.voice.phones import PhoneEars
from domhub.voice.service import VoiceService
from domhub.voice.sound import SoundService

log = logging.getLogger("domhub")

class Hub:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.config = ConfigFile(cfg, config_path())
        self.state_dir = d = Path(cfg["update"]["state_dir"])
        self.ip = local_ip()
        self.session: ClientSession | None = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self.ws: set[web.WebSocketResponse] = set()
        self.ws_open: weakref.WeakSet = weakref.WeakSet()      # wszystkie polaczenia (panel i nasluch telefonu) - do zamkniecia
        self.flash: dict | None = None                         # ostatnie powiadomienie na ekranie
        self.settings = Settings(self)
        self.panel = PanelStore(self)
        self.commands = QuickCommands(self)
        self.kiosk = Kiosk(self)
        self.lists = Lists(d / "lists.json")
        self.timers = Timers(self, d / "timers.json")

        # urzadzenia i czujniki
        self.devices = DeviceManager(cfg)
        self.catalog = Catalog(self)
        self.prefs = DevicePrefs(self)
        self.prefs.load()
        self.sensors = sensors.Sensors(d / "sensors.json")
        self.feed = SensorFeed(self)
        self.sensors.on_event = self.feed.on_event
        self.bt = bluetooth.Bluetooth(cfg.get("bluetooth"), self.sensors)
        self.bt.on_found = self.feed.ble_found
        self.tuya = tuya_cloud.TuyaCloud(cfg)
        self.finder = DeviceFinder(self)
        # urzadzenia Tuya rozpoznawane po ID z rozgloszen w sieci - zmiana adresu IP ich nie gubi
        self.discovery = (discovery.Discovery(self.finder.seen, need_fast=self.finder.missing)
                          if cfg["tuya"].get("discovery", True) else None)
        if self.discovery:
            self.tuya.scan = self.finder.scan_with_heard(self.tuya.scan)

        # ekran
        self.screen = ScreenService(self)
        self.inputs = inputs.InputControl(cfg["input"])
        self.rotation = rotation.Rotation(d / "rotation.json", display=cfg["input"].get("display", ":0"))
        self.rotation.on_change = self.broadcast

        # informacje z internetu i sam DomHub
        self.weather = Weather(cfg)
        self.news = news.News(cfg["news"])
        self._keep_news_changes()
        self.imgw = imgw.Imgw(cfg["alerts"])
        self.health = health.Health()
        self.updater = updater.Updater(cfg["update"], notify=self.notify)
        self.remote = remote.Remote(cfg["remote"])

        # prad
        self.energy = self._make_collector()
        self.estimates = estimates.Estimates(d / "estimates.json")
        self.est_source = estimates.EstimateSource(self.estimates, self.catalog.entities, self.catalog.product_of, self.catalog.has_meter)
        if self.energy:
            self.energy.sources += [lan_devices.LanSource(lambda: self.devices.devices.values()), self.est_source]
        self.costs = CostService(self)

        # glos i rozmowa
        self.sound = SoundService(self)
        self.voice = VoiceService(self)
        self.phones = PhoneEars(self)
        self.confirm = Confirmations(self)
        self.answers = Answers(self)
        self.tools = Tools(self)
        self.dialog = Dialog(self)
        self.stt = transcribe.Transcriber(cfg["voice"], cfg["gemini"], lambda: self.session, hints=self.voice.hints)
        self.llm = assistant.LLM(cfg["assistant"], cfg["gemini"], lambda: self.session, self.tools.call,
                                 interim=self.voice.interim)

        # dom: obecnosc, automatyzacje, powitanie
        self.presence = presence.Presence(cfg["presence"], local_ip=lambda: self.ip, power_of=self.catalog.power_of,
                                          lights_on=self.catalog.lights_on, names=self.catalog.name_of, bt=bluetooth.bt_present,
                                          motion=lambda: self.occupancy.motion_now(), state_file=d / "presence.json")
        self.occupancy = Occupancy(self)
        self.lan = LanService(self)
        self.house = House(self)
        self.auto = automations.Automations(self.house, d / "automations.json")
        self.greeting = Greeting(self)

        # opieka: bateria, "Na teraz", kopia ustawien, raport
        self.battery = battery.Battery(cfg["battery"], d / "power.json", plugs_online=self.catalog.plugs_online)
        self.attention = attention.Attention(d / "attention.json", cfg["alerts"])
        self.reports = report.Reports(d / "reports.json", self.energy.tz if self.energy else self.imgw.tz)
        self.care = CareService(self)
        self.backup = backup.Backup(cfg["backup"], d, lambda: self.panel.path, lambda: self.config.path,
                                    lambda: self.updater.current[:7], drive=self.care.drive)

    def _keep_news_changes(self):
        """Jednorazowo: nowinki technologiczne dopisane do zapisanych zrodel wiadomosci."""
        mig = self.cfg["news"].pop("_save", None)
        if not mig:
            return
        try:
            self.config.write("news", mig)
            log.info("Wiadomosci: dopisano zrodla %s", ", ".join(mig.get("sources") or []))
        except Exception as exc:  # noqa: BLE001
            log.warning("Wiadomosci: nie zapisano zmian w config.toml: %s", exc)

    def _make_collector(self) -> energy.EnergyCollector | None:
        ecfg, lan = self.cfg["energy"], self.cfg["lan"]
        if not ecfg.get("enabled", True):
            return None
        errors = check_config(ecfg)
        if errors:
            for e in errors:
                log.error("Konfiguracja [energy]: %s", e)
            log.error("Kolektor pradu WYLACZONY do czasu poprawy config.toml (hubctl edit)")
            return None
        # Shelly odpytuje devices/lan.py (sterowanie i pomiar jednym polaczeniem), nie stary adapter kolektora
        sh = ecfg.get("shelly") or {}
        if sh.get("hosts"):
            lan["hosts"] = list(dict.fromkeys(list(lan.get("hosts") or []) + list(sh["hosts"])))
        if not sh.get("enabled", True):
            lan["auto_add"] = [x for x in lan.get("auto_add", ["shelly"]) if x != "shelly"]
        return energy.EnergyCollector(dict(ecfg, shelly={"enabled": False}), get_tuya_devices=lambda: self.devices.devices.values(),
                                      tuya_overrides=self.cfg.get("devices", {}))

    # --- stan i powiadomienia ----------------------------------------------
    def state(self) -> dict:
        st = self._state()
        try:
            st["status"] = status.build(self, st)
        except Exception as exc:  # noqa: BLE001  (pasek stanu nie moze zepsuc panelu)
            log.warning("Pasek stanu: %s", exc)
            st["status"] = None
        return st

    def _state(self) -> dict:
        listener = self.voice.listener
        return {"devices": self.catalog.entities(), "demo": self.devices.demo,
                "timers": self.timers.list(), "flash": self.flash,
                "version": self.updater.current[:7], "update": self.updater.brief(),
                "weather": self.weather.data, "voice": self.voice.brief(), "screen": self.screen.brief(),
                "presence": self.presence.state, "assistant": self.llm.provider(),
                "wake_words": [w.title() for w in listener.report["active"]] if listener else [],
                "gemini": bool(self.cfg["gemini"]["api_key"]), "ip": self.ip,
                "energy": self.energy.brief() if self.energy else None,
                "key_errors": sorted({e["name"] for e in self.devices.entities() if e.get("key_error")}),
                "discovery": bool(self.discovery and self.discovery.listening),
                "tuya_auto": self.tuya.auto_ready(), "estimates": self.estimates.brief(),
                "costs": self.costs.data, "health": self.health.state, "rotation": self.rotation.brief(),
                "sensors": self.sensors.list(), "auto": self.auto.brief(), "lists": self.lists.data,
                "banner": self.greeting.now(), **self.kiosk.brief(), **self.care.state(), "ts": int(time.time())}

    async def broadcast(self):
        if not self.ws:
            return
        msg = json.dumps(self.state(), ensure_ascii=False)
        for ws in list(self.ws):
            try:
                await ws.send_str(msg)
            except Exception:  # noqa: BLE001
                self.ws.discard(ws)

    async def notify(self, text: str, kind: str = "info"):
        self.flash = {"text": text, "kind": kind, "ts": time.time()}
        await self.broadcast()
        if kind not in ("timer",):
            asyncio.create_task(self.sound.beep("notify"))

    # --- odczyt urzadzen ----------------------------------------------------
    def poll_seconds(self) -> int:
        if self.energy:
            return self.energy.poll
        return int(self.cfg["tuya"]["poll_seconds"])

    async def poll_loop(self):
        """Jeden odczyt wszystkich urzadzen co poll_seconds: panel i kolektor pradu
        korzystaja z tego samego odczytu (bez drugiego polaczenia z gniazdkiem)."""
        period = self.poll_seconds()
        nxt = time.monotonic()
        while True:
            ts = time.time()
            try:
                self.ip = local_ip() or self.ip      # adres Chromebooka tez potrafi sie zmienic (Stan systemu)
                await self.devices.poll_all()
                self.finder.after_poll()
                self.feed.from_devices()
                if self.energy:
                    await self.energy.tick(ts)
                await self.broadcast()
            except Exception:  # noqa: BLE001
                log.exception("poll_loop")
            nxt += period
            delay = nxt - time.monotonic()
            if delay < 0:   # odczyt trwal dluzej niz okres - nie nadrabiaj seriami
                nxt = time.monotonic()
                delay = 0
            await asyncio.sleep(delay)

    # --- start i zatrzymanie ------------------------------------------------
    async def on_startup(self, app):
        self.loop = asyncio.get_running_loop()
        self.session = self.news.session = self.updater.session = ClientSession(timeout=ClientTimeout(total=15))
        self.screen.wake()
        if self.energy:
            try:
                await self.energy.start(self.session)
            except Exception:  # noqa: BLE001
                log.exception("Kolektor pradu nie wystartowal")
                self.energy = None
        loops = [self.timers.loop(), self.poll_loop(), self.inputs.loop(), self.news.loop(self.session), self.updater.loop(self.session),
                 self.weather.loop(self.session, self.broadcast), self.sound.loop(), self.screen.loop(), self.costs.loop(),
                 self.occupancy.loop(), self.health.loop(on_change=self.broadcast), self.rotation.loop()]
        if self.discovery:
            await self.discovery.start()
            loops.append(self.discovery.loop())
        loops += [self.auto.loop(), self.bt.loop(), *self.lan.start(), *self.care.loops()]
        app["tasks"] = [asyncio.create_task(x) for x in loops]
        self.voice.start_listener()

    async def on_shutdown(self, app):
        """Zamyka polaczenia paneli i telefonow. Bez tego aiohttp czekal na nie dluzej niz TimeoutStopSec (20 s) i systemd zabijal
        usluge, zanim on_cleanup cokolwiek zapisal (tak bylo przy prawie kazdym restarcie do 2026-12-23)."""
        async def bye(ws):
            try:
                await asyncio.wait_for(ws.close(code=1001, message=b"restart"), 2)
            except Exception:  # noqa: BLE001  (martwe polaczenie telefonu)
                pass
        await asyncio.gather(*(bye(ws) for ws in list(self.ws_open)))

    async def on_cleanup(self, app):
        for t in app["tasks"]:
            t.cancel()
        if self.voice.listener:
            self.voice.listener.stop()
        if self.discovery:
            self.discovery.stop()
        self.lan.scanner.stop()
        self.bt.close()
        for t in self.auto.running.values():
            t.cancel()
        self.battery.release()          # nigdy nie zostawiaj rozladowywania baterii bez nadzoru
        self.finder.flush()
        if self.energy:
            await self.energy.stop()
        await self.session.close()


def main():
    logging.basicConfig(level=os.environ.get("DOMHUB_LOG", "INFO"),
                        format="%(levelname)s %(name)s: %(message)s", stream=sys.stdout)
    hub = Hub(load_config(config_path()))
    hub.battery.armed = True          # tylko prawdziwa usluga steruje ladowaniem (testy na Chromebooku nie)
    asyncio.run(serve(hub))


async def serve(hub: Hub):
    """Port lokalny (kiosk, bez hasla) i - gdy [remote] enabled - osobny port zdalny z logowaniem."""
    cfg = hub.cfg
    runner = web.AppRunner(make_app(hub), access_log=None, shutdown_timeout=5)
    await runner.setup()
    await web.TCPSite(runner, cfg["general"]["bind"], cfg["general"]["port"]).start()
    log.info("Panel: http://%s:%s", cfg["general"]["bind"], cfg["general"]["port"])
    rc = cfg["remote"]
    if rc.get("enabled"):
        try:
            ctx = hub.remote.ssl_context()
            if not rc.get("password_hash"):
                log.warning("Dostep zdalny wlaczony, ale bez hasla - logowanie niemozliwe (hubctl remote-password)")
            await web.TCPSite(runner, rc["listen"], int(rc["port"]), ssl_context=ctx).start()
            log.info("Dostep zdalny: %s://%s:%s", "https" if ctx else "http", hub.ip or rc["listen"], rc["port"])
        except (OSError, ssl.SSLError) as exc:
            hub.remote.remote_port = None
            log.error("Dostep zdalny nie wystartowal: %s (hubctl remote-cert)", exc)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):
            pass
    try:
        await stop.wait()
    finally:
        log.info("Zatrzymuje usluge")
        await runner.cleanup()
