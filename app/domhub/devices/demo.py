"""Udawane urzadzenia: panel dziala takze bez zadnego prawdziwego (tryb demo)."""
from __future__ import annotations


class DemoDevice:
    """Udawane urzadzenie - panel dziala, zanim podlaczysz prawdziwe swiatla."""

    def __init__(self, dev_id, name, room, kind):
        self.id, self.name, self.room, self.kind = dev_id, name, room, kind
        self.on, self.bri, self.online, self.hidden = False, 70, True, False
        self.temp, self.color, self.mode = 30, "#ff9a3c", "white"

    def poll(self):
        pass

    def entities(self):
        e = {"device": self.id, "id": self.id, "name": self.name, "room": self.room,
             "kind": self.kind, "online": True, "on": self.on,
             "brightness": self.bri if self.kind == "bulb" else None}
        if self.kind == "bulb":
            e.update(mode=self.mode, caps=["brightness", "temp", "color"], temp=self.temp,
                     color=self.color)
        return [e]

    def command(self, entity_id, on=None, brightness=None, temp=None, color=None):
        if self.kind == "bulb":
            if color is not None:
                self.color, self.mode = color, "colour"
                on = True if on is None else on
            if temp is not None:
                self.temp, self.mode = max(0, min(100, int(temp))), "white"
                on = True if on is None else on
            if brightness is not None:
                self.bri = max(1, min(100, int(brightness)))
                on = True if on is None else on
        if on is not None:
            self.on = bool(on)
        return {}

    def write(self, values):
        pass
