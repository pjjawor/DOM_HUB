"""Zdarzenia czujnikow (Tuya, Shelly, Bluetooth) -> automatyzacje, alarmy i panel."""
from __future__ import annotations

import asyncio

from domhub.devices import lan as lan_devices, sensors


class SensorFeed:
    def __init__(self, hub):
        self.hub = hub

    def on_event(self, sid, measure, value, old):
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        if measure == "button":
            loop.create_task(self.hub.auto.event("button", id=sid, event=value))
        elif isinstance(value, bool):
            loop.create_task(self.hub.auto.event("sensor", id=sid))
            if value and measure in sensors.ALARMS:
                loop.create_task(self.hub.notify(f"🚨 {self.hub.sensors.name(sid)}: {sensors.value_text(measure, value)}", "err"))
            loop.create_task(self.hub.broadcast())

    def ble_found(self, mac, d):
        loop = asyncio.get_running_loop()
        loop.create_task(self.hub.notify(f"🌡️ Czujnik Bluetooth w pobliżu: {d.get('name') or mac}. Dodasz go w ⚙ → „Szukaj w domu”.", "info"))

    def from_devices(self):
        """Czujniki Tuya (temperatura, otwarcie, mmWave) i wbudowane w Shelly/Tasmota - po kazdym odczycie urzadzen."""
        for dev in self.hub.devices.devices.values():
            if not getattr(dev, "fresh", False):
                continue
            if isinstance(dev, lan_devices.LanDevice):
                for sub, vals in dev.sensor_data.items():
                    self.hub.sensors.update(dev.id + (f":{sub}" if sub else ""), dev.name, "shelly", vals, room=dev.room)
            elif hasattr(dev, "sensor_values"):
                self.hub.sensors.update("tuya:" + dev.id, dev.name, "tuya", dev.sensor_values(), room=dev.room)
