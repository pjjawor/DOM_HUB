"""Bluetooth DomHuba (BlueZ przez D-Bus, bez roota): wykrywanie urzadzen, czujniki BLE, glosniki i obecnosc telefonu.

- Skan (na zadanie, z panelu): telefony, zegarki, sluchawki, glosniki, czujniki - nazwa, rodzaj, sila sygnalu.
- Czujniki BLE nadajace otwarcie, bez parowania i bez chmury:
  BTHome v2 (UUID FCD2; m.in. Shelly BLU Door/Window, Motion, Button, H&T) i ATC/pvvx (UUID 181A; termometry Xiaomi
  z wgranym oprogramowaniem ATC). Format: bthome.io/format. Pakiety szyfrowane sa pomijane (z informacja w panelu).
  Nasluch ciagly wlacza sie dopiero, gdy dodano jakis czujnik - Bluetooth i Wi-Fi 2,4 GHz dziela w tej karcie antene.
- Telefon jako znak obecnosci bez parowania i bez Wi-Fi: probka polaczenia L2CAP z usluga SDP (PSM 1) na staly adres
  Bluetooth telefonu. Telefon w zasiegu odpowiada (polaczenie albo odmowa), nieobecny - blad po ok. 5 s. To zwykle
  gniazdo uzytkownika, wiec nie trzeba uprawnien do surowego HCI (jak l2ping / hcitool name).
- Glosnik Bluetooth: parowanie, zaufanie i laczenie z panelu (reszte robi PipeWire).

NIEPRZETESTOWANE na prawdziwym Chromebooku i telefonie (2026-12); testy: tests/test_bluetooth.py na udawanym BlueZ.
"""
from __future__ import annotations

import asyncio
import errno
import logging
import re
import socket
import time

log = logging.getLogger("domhub.bluetooth")

BLUETOOTH_DEFAULTS = {"enabled": True, "adapter": "hci0"}
BUS, ADAPTER_IF, DEVICE_IF = "org.bluez", "org.bluez.Adapter1", "org.bluez.Device1"
PROPS_IF, OM_IF = "org.freedesktop.DBus.Properties", "org.freedesktop.DBus.ObjectManager"
UUID_BTHOME, UUID_ENV = "0000fcd2-0000-1000-8000-00805f9b34fb", "0000181a-0000-1000-8000-00805f9b34fb"
UUID_TUYA = ("0000fd50-0000-1000-8000-00805f9b34fb", "0000a201-0000-1000-8000-00805f9b34fb")
UUID_MIBEACON = "0000fe95-0000-1000-8000-00805f9b34fb"
AGENT_PATH = "/pl/domhub/agent"
KEEP_DEVICES = 200         # przy stalym nasluchu telefony z okolicy co kwadrans maja nowy adres losowy: lista nie moze rosnac bez konca
MAC_RE = re.compile(r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$")

# BTHome v2: id -> (dlugosc, ze znakiem, mnoznik, miara DomHuba albo None = pomin)
BTHOME = {
    0x00: (1, False, 1, "_pid"), 0x01: (1, False, 1, "battery"), 0x02: (2, True, .01, "temperature"), 0x03: (2, False, .01, "humidity"),
    0x04: (3, False, .01, "pressure"), 0x05: (3, False, .01, "illuminance"), 0x06: (2, False, .01, None), 0x07: (2, False, .01, None),
    0x08: (2, True, .01, None), 0x09: (1, False, 1, None), 0x0A: (3, False, .001, None), 0x0B: (3, False, .01, "power"),
    0x0C: (2, False, .001, "voltage"), 0x0D: (2, False, 1, "pm25"), 0x0E: (2, False, 1, None), 0x12: (2, False, 1, "co2"),
    0x13: (2, False, 1, None), 0x14: (2, False, .01, "moisture"), 0x2E: (1, False, 1, "humidity"), 0x2F: (1, False, 1, "moisture"),
    0x3D: (2, False, 1, None), 0x3E: (4, False, 1, None), 0x3F: (2, True, .1, "rotation"), 0x40: (2, False, 1, None), 0x41: (2, False, .1, None),
    0x42: (3, False, .001, None), 0x43: (2, False, .001, None), 0x44: (2, False, .01, None), 0x45: (2, True, .1, "temperature"),
    0x46: (1, False, .1, None), 0x47: (2, False, .1, None), 0x48: (2, False, 1, None), 0x49: (2, False, .001, None), 0x4A: (2, False, .1, "voltage"),
    0x4B: (3, False, .001, None), 0x4C: (4, False, .001, None), 0x4D: (4, False, .001, None), 0x4E: (4, False, .001, None),
    0x4F: (4, False, .001, None), 0x50: (4, False, 1, None), 0x51: (2, False, .001, None), 0x52: (2, False, .001, None),
    0x55: (4, False, .001, None), 0x56: (2, False, 1, None), 0x57: (1, True, 1, "temperature"), 0x58: (1, True, .35, "temperature"),
    0x59: (1, True, 1, None), 0x5A: (2, True, 1, None), 0x5B: (4, True, 1, None), 0x5C: (4, True, .01, "power"), 0x5D: (2, True, .001, None),
    0x5E: (2, False, .01, None), 0x5F: (2, False, .1, None), 0x60: (1, False, 1, None), 0x61: (2, False, 1, None), 0x62: (4, True, 1e-6, None),
    0x63: (4, True, 1e-6, None), 0x64: (1, False, 1, None), 0x65: (1, False, 1, None), 0x66: (2, False, .01, None), 0x67: (1, False, 1, None),
}
BTHOME_BIN = {0x11: "contact", 0x1A: "contact", 0x1B: "contact", 0x2D: "contact", 0x15: "battery_low", 0x17: "co", 0x1C: "gas", 0x20: "water",
              0x21: "motion", 0x22: "motion", 0x23: "occupancy", 0x25: "occupancy", 0x29: "smoke", 0x2C: "vibration"}
BUTTONS = {1: "press", 2: "double", 3: "triple", 4: "long", 5: "double", 6: "triple", 0x80: "long"}


def norm_mac(mac: str) -> str:
    m = re.sub(r"[^0-9A-Fa-f]", "", str(mac or "")).upper()
    return ":".join(m[i:i + 2] for i in range(0, 12, 2)) if len(m) == 12 else ""


def parse_bthome(data: bytes) -> dict | None:
    """Dane uslugi FCD2 -> {miara: wartosc, "_pid": nr pakietu} | {"_encrypted": True} | None (nie BTHome v2)."""
    if not data or data[0] >> 5 != 2:
        return None
    if data[0] & 1:
        return {"_encrypted": True}
    out, i = {}, 1
    while i < len(data):
        oid = data[i]
        i += 1
        if oid == 0x3A:                                   # przycisk; kilka przyciskow = kilka obiektow po kolei
            if i >= len(data):
                break
            ev = BUTTONS.get(data[i])
            if ev:
                out["button"] = ev
            i += 1
            continue
        if oid == 0x3C:
            i += 1 if i < len(data) and data[i] == 0 else 2
            continue
        if oid == 0x3B:
            i += 2 + (data[i] & 0x1F if i < len(data) else 0)
            continue
        if oid in (0x53, 0x54):                           # tekst / dane: dlugosc w nastepnym bajcie
            i += 1 + (data[i] if i < len(data) else 0)
            continue
        if 0x0F <= oid <= 0x2D and oid not in BTHOME:     # czujniki tak/nie: 1 bajt
            if i < len(data) and oid in BTHOME_BIN:
                m = BTHOME_BIN[oid]
                out[m] = bool(data[i]) or bool(out.get(m))
            i += 1
            continue
        spec = BTHOME.get(oid)
        if spec is None or i + spec[0] > len(data):       # nieznany obiekt: dlugosc nieznana, reszty nie da sie czytac
            break
        n, signed, f, measure = spec
        raw = int.from_bytes(data[i:i + n], "little", signed=signed)
        i += n
        if measure == "_pid":
            out["_pid"] = raw
        elif measure:
            out[measure] = round(raw * f, 3)
    return out


def parse_atc(data: bytes) -> dict | None:
    """UUID 181A: ATC1441 (13 B, big endian) i pvvx (15 B, little endian)."""
    if len(data) == 13:
        return {"temperature": int.from_bytes(data[6:8], "big", signed=True) / 10, "humidity": data[8], "battery": data[9]}
    if len(data) == 15:
        return {"temperature": round(int.from_bytes(data[6:8], "little", signed=True) / 100, 2),
                "humidity": round(int.from_bytes(data[8:10], "little") / 100, 1), "battery": data[12]}
    return None


def kind_of(d: dict) -> tuple[str, str, str]:
    """(rodzaj, ikona, opis) z danych BlueZ: Icon, Class, uslugi."""
    icon, uuids = d.get("icon") or "", set(d.get("uuids") or []) | set(d.get("service") or {})
    major = (int(d.get("class") or 0) >> 8) & 0x1F
    name = (d.get("name") or "").lower()
    if uuids & {UUID_BTHOME, UUID_ENV}:
        return "sensor", "🌡️", "czujnik BLE"
    if uuids & set(UUID_TUYA):
        return "tuya", "🔗", "urządzenie Tuya (BLE) — dodaj w aplikacji Smart Life"
    if UUID_MIBEACON in uuids:
        return "xiaomi", "🌡️", "czujnik Xiaomi (szyfrowany)"
    if "watch" in name or major == 7:
        return "watch", "⌚", "zegarek"
    if icon == "phone" or major == 2:
        return "phone", "📱", "telefon"
    if icon.startswith("audio") or major == 4 or "0000110b-0000-1000-8000-00805f9b34fb" in uuids:
        return "audio", "🔊", "głośnik / słuchawki"
    if icon == "computer" or major == 1:
        return "computer", "💻", "komputer"
    if icon.startswith("input") or major == 5:
        return "input", "⌨️", "klawiatura / mysz / pilot"
    return "other", "•", "urządzenie Bluetooth"


# --- obecnosc: czy telefon o tym adresie jest w zasiegu --------------------------------------------
HERE = {errno.ECONNREFUSED, errno.EACCES, errno.EPERM, errno.ECONNRESET, errno.ECONNABORTED}
GONE = {errno.EHOSTDOWN, errno.ETIMEDOUT}


def probe_result(exc: BaseException | None) -> str:
    """here = odpowiedzial (takze odmowa), gone = nie ma go w zasiegu, error = nie wiadomo (Bluetooth nie dziala)."""
    if exc is None:
        return "here"
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "gone"
    no = getattr(exc, "errno", None)
    return "here" if no in HERE else "gone" if no in GONE else "error"


def bt_present(mac: str, timeout: float = 8.0) -> str:
    """Blokujace (do ~8 s). Bez parowania i bez roota."""
    if not hasattr(socket, "AF_BLUETOOTH"):
        return "error"
    try:
        with socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP) as s:
            s.settimeout(timeout)
            s.connect((mac, 1))
        return "here"
    except OSError as exc:
        res = probe_result(exc)
        if res == "error":
            log.debug("Bluetooth %s: %s", mac, exc)
        return res


class BluetoothError(Exception):
    pass


class Bluetooth:
    def __init__(self, cfg: dict, sensors=None, bus_address: str | None = None):
        self.cfg = dict(BLUETOOTH_DEFAULTS, **(cfg or {}))
        self.sensors = sensors
        self.bus_address = bus_address            # testy: wlasna szyna
        self.bus = None
        self.adapter = ""                         # /org/bluez/hci0
        self.powered = False
        self.problem = ""
        self.devices: dict[str, dict] = {}        # MAC -> dane
        self.discovering = ""                     # "" | "le" (czujniki) | "auto" (skan z panelu)
        self.scan_until = 0.0
        self.on_found = None                      # nowy czujnik BLE, ktorego nie dodano: (mac, dane)
        self._pids: dict[str, bytes] = {}
        self._agent = False
        self._lock = asyncio.Lock()

    # --- D-Bus ------------------------------------------------------------------------------
    async def call(self, path, iface, member, sig="", body=None, timeout=20):
        from dbus_fast import Message, MessageType
        if not self.bus or not self.bus.connected:
            raise BluetoothError("brak połączenia z usługą Bluetooth")
        r = await asyncio.wait_for(self.bus.call(Message(destination=BUS, path=path, interface=iface, member=member,
                                                         signature=sig, body=body or [])), timeout)
        if r is None:
            raise BluetoothError("brak odpowiedzi")
        if r.message_type == MessageType.ERROR:
            raise BluetoothError(f"{(r.error_name or '').split('.')[-1]}: {(r.body or [''])[0]}")
        return r.body

    async def connect(self) -> bool:
        """Laczy sie z BlueZ i wlacza adapter. False = Bluetooth niedostepny (powod w problem)."""
        if self.bus and self.bus.connected and self.adapter:
            return True
        self.adapter = ""
        try:
            from dbus_fast import BusType, Message
            from dbus_fast.aio import MessageBus
        except ImportError:
            self.problem = "brak biblioteki dbus-fast (instalacja jej nie pobrała — sprawdź internet i uruchom przez SSH: hubctl update)"
            return False
        try:
            bus = MessageBus(bus_address=self.bus_address) if self.bus_address else MessageBus(bus_type=BusType.SYSTEM)
            self.bus = await asyncio.wait_for(bus.connect(), 5)
            self.bus.add_message_handler(self._on_message)
            for rule in (f"type='signal',sender='{BUS}',interface='{PROPS_IF}',member='PropertiesChanged'",
                         f"type='signal',sender='{BUS}',interface='{OM_IF}'"):
                await self.bus.call(Message(destination="org.freedesktop.DBus", path="/org/freedesktop/DBus",
                                            interface="org.freedesktop.DBus", member="AddMatch", signature="s", body=[rule]))
            objs = (await self.call("/", OM_IF, "GetManagedObjects"))[0]
        except Exception as exc:  # noqa: BLE001
            self.problem = f"usługa Bluetooth nie odpowiada ({exc or type(exc).__name__})"
            self.close()
            return False
        # wbudowana karta albo adapter USB: najpierw ta z ustawien, a gdy nie daje sie wlaczyc - nastepna
        want = "/org/bluez/" + str(self.cfg.get("adapter") or "hci0")
        cands = sorted((p for p, i in objs.items() if ADAPTER_IF in i), key=lambda p: (p != want, p))
        self.powered, self.problem = False, "nie znaleziono karty Bluetooth"
        for p in cands:
            self.adapter = p
            try:
                if not objs[p][ADAPTER_IF]["Powered"].value:
                    await self.set_prop(p, ADAPTER_IF, "Powered", "b", True)
                self.powered, self.problem = True, ""
                break
            except (BluetoothError, KeyError, asyncio.TimeoutError) as exc:
                self.problem = f"nie można włączyć Bluetooth {p.rsplit('/', 1)[-1]} ({exc or 'brak odpowiedzi'})"
                log.warning("Bluetooth: %s", self.problem)
        for p, i in objs.items():
            if DEVICE_IF in i:
                self._merge(p, i[DEVICE_IF])
        self.discovering = ""
        return self.powered

    def close(self):
        if self.bus:
            try:
                self.bus.disconnect()
            except Exception:  # noqa: BLE001
                pass
        self.bus, self.adapter, self.discovering, self._agent = None, "", "", False

    async def set_prop(self, path, iface, name, sig, value):
        from dbus_fast import Variant
        await self.call(path, PROPS_IF, "Set", "ssv", [iface, name, Variant(sig, value)])

    def _on_message(self, msg):
        from dbus_fast import MessageType
        if msg.message_type != MessageType.SIGNAL:
            return
        try:
            if msg.member == "InterfacesAdded" and DEVICE_IF in msg.body[1]:
                self._merge(msg.body[0], msg.body[1][DEVICE_IF])
            elif msg.member == "PropertiesChanged" and msg.body[0] == DEVICE_IF:
                self._merge(msg.path, msg.body[1])
        except Exception:  # noqa: BLE001  (dziwny pakiet z sasiedztwa nie moze zatrzymac nasluchu)
            log.debug("Pakiet Bluetooth", exc_info=True)

    def _merge(self, path: str, props: dict):
        m = re.search(r"/dev_([0-9A-F_]{17})$", path or "")
        if not m or not path.startswith(self.adapter or "/org/bluez"):
            return
        mac = m.group(1).replace("_", ":")
        d = self.devices.setdefault(mac, {"mac": mac, "path": path, "name": "", "service": {}, "uuids": [], "seen": 0.0})
        v = {k: getattr(x, "value", x) for k, x in props.items()}
        for key, prop in (("name", "Alias"), ("name", "Name"), ("icon", "Icon"), ("class", "Class"), ("uuids", "UUIDs"),
                          ("paired", "Paired"), ("connected", "Connected"), ("trusted", "Trusted"), ("atype", "AddressType")):
            if v.get(prop) not in (None, ""):
                if prop == "Alias" and re.fullmatch(r"([0-9A-F]{2}-){5}[0-9A-F]{2}", str(v[prop])):
                    continue                              # BlueZ podaje adres zamiast nieznanej nazwy
                d[key] = v[prop]
        heard = "RSSI" in v or "ServiceData" in v or "ManufacturerData" in v
        if v.get("RSSI") is not None:
            d["rssi"] = int(v["RSSI"])
        if heard:
            d["seen"] = time.time()
        if len(self.devices) > KEEP_DEVICES:
            self._prune(mac)
        for uuid, val in (v.get("ServiceData") or {}).items():
            raw = bytes(getattr(val, "value", val))
            d["service"][uuid.lower()] = raw
            self._sensor(mac, d, uuid.lower(), raw)

    def _prune(self, keep: str = ""):
        """Zostaje polowa listy: ostatnio slyszane oraz sparowane, polaczone i dodane czujniki."""
        def fixed(m, d):
            return m == keep or d.get("paired") or d.get("connected") or bool(self.sensors and (self.sensors.cfg.get("ble:" + m) or {}).get("added"))
        loose = sorted((m for m, d in self.devices.items() if not fixed(m, d)), key=lambda m: self.devices[m]["seen"])
        for m in loose[:max(0, len(self.devices) - KEEP_DEVICES // 2)]:
            self.devices.pop(m, None)
            self._pids.pop(m, None)

    def _sensor(self, mac: str, d: dict, uuid: str, raw: bytes):
        vals = parse_bthome(raw) if uuid == UUID_BTHOME else parse_atc(raw) if uuid == UUID_ENV else None
        if not vals:
            return
        if vals.get("_encrypted"):
            d["encrypted"] = True
            return
        vals.pop("_pid", None)
        if "button" in vals and self._pids.get(mac) == raw:   # ten sam pakiet powtorzony w eterze = jedno nacisniecie
            vals.pop("button")
        self._pids[mac] = raw
        d["values"] = dict(d.get("values") or {}, **vals)
        sid = "ble:" + mac
        if self.sensors is None or not vals:
            return
        if (self.sensors.cfg.get(sid) or {}).get("added"):
            self.sensors.update(sid, d.get("name") or f"Czujnik {mac[-5:]}", "ble", vals, rssi=d.get("rssi"))
        elif self.on_found and not d.get("told"):
            d["told"] = True
            self.on_found(mac, d)

    # --- skanowanie -----------------------------------------------------------------------
    def want(self) -> str:
        """Jaki skan powinien teraz trwac: pelny (z panelu), tylko BLE (dodane czujniki) albo zaden."""
        if time.time() < self.scan_until:
            return "auto"
        return "le" if self.sensors is not None and self.sensors.added("ble:") else ""

    async def apply(self):
        """Dopasowuje skanowanie do potrzeb; wolane co kilka sekund i po zmianach."""
        async with self._lock:
            w = self.want()
            if w == self.discovering and (not w or (self.bus and self.bus.connected)):
                return
            if not await self.connect():
                return
            if self.discovering:
                try:
                    await self.call(self.adapter, ADAPTER_IF, "StopDiscovery")
                except BluetoothError:
                    pass
                self.discovering = ""
            if w:
                from dbus_fast import Variant        # dopiero po connect(): bez biblioteki ma byc czytelny powod, nie wyjatek
                filt = {"Transport": Variant("s", w), "DuplicateData": Variant("b", True)}
                try:
                    await self.call(self.adapter, ADAPTER_IF, "SetDiscoveryFilter", "a{sv}", [filt])
                    await self.call(self.adapter, ADAPTER_IF, "StartDiscovery")
                    self.discovering, self.problem = w, ""
                except BluetoothError as exc:
                    if "InProgress" in str(exc):
                        self.discovering = w
                    else:
                        self.problem = f"skanowanie nie działa ({exc})"

    async def loop(self):
        if not self.cfg.get("enabled", True):
            return
        while True:
            try:
                await self.apply()
            except Exception as exc:  # noqa: BLE001
                self.problem = str(exc) or type(exc).__name__
                log.debug("Bluetooth", exc_info=True)
            await asyncio.sleep(5 if self.want() or self.discovering else 15)

    async def scan(self, seconds: float = 12) -> list[dict]:
        """Skan z panelu: wszystko, co slychac przez `seconds` sekund."""
        if not self.cfg.get("enabled", True):
            raise BluetoothError("Bluetooth jest wyłączony w konfiguracji ([bluetooth] enabled)")
        t0 = time.time()
        self.scan_until = t0 + seconds
        await self.apply()
        if not self.powered or not self.discovering:
            self.scan_until = 0
            raise BluetoothError(self.problem or "Bluetooth nie działa")
        await asyncio.sleep(seconds)
        self.scan_until = 0
        await self.apply()
        return self.found(t0 - 60)

    def found(self, since: float = 0.0) -> list[dict]:
        out = []
        for mac, d in self.devices.items():
            if d["seen"] < since and not d.get("paired") and not d.get("connected"):
                continue
            kind, icon, desc = kind_of(d)
            sid = "ble:" + mac
            out.append({"mac": mac, "name": d.get("name") or "", "kind": kind, "icon": icon, "desc": desc, "rssi": d.get("rssi"),
                        "paired": bool(d.get("paired")), "connected": bool(d.get("connected")), "values": d.get("values") or {},
                        "random": d.get("atype") == "random", "encrypted": bool(d.get("encrypted")),
                        "added": bool(self.sensors and (self.sensors.cfg.get(sid) or {}).get("added"))})
        order = {"sensor": 0, "phone": 1, "watch": 1, "audio": 2, "tuya": 3, "xiaomi": 4, "computer": 5, "input": 5, "other": 9}
        return sorted(out, key=lambda x: (order.get(x["kind"], 8), not x["name"], -(x["rssi"] or -200)))

    # --- glosnik / sluchawki ----------------------------------------------------------------
    async def _agent_on(self):
        """Agent parowania bez pytan (glosniki i sluchawki nie maja klawiatury). Rejestrowany tylko na czas parowania."""
        if self._agent:
            return
        from dbus_fast.service import ServiceInterface, method

        class Agent(ServiceInterface):
            def __init__(self):
                super().__init__("org.bluez.Agent1")

            @method()
            def Release(self):  # noqa: N802
                pass

            @method()
            def RequestConfirmation(self, device: "o", passkey: "u"):  # noqa: N802, F821
                pass

            @method()
            def RequestAuthorization(self, device: "o"):  # noqa: N802, F821
                pass

            @method()
            def AuthorizeService(self, device: "o", uuid: "s"):  # noqa: N802, F821
                pass

            @method()
            def Cancel(self):  # noqa: N802
                pass
        self.bus.export(AGENT_PATH, Agent())
        await self.call("/org/bluez", "org.bluez.AgentManager1", "RegisterAgent", "os", [AGENT_PATH, "NoInputNoOutput"])
        self._agent = True

    async def _agent_off(self):
        if self._agent:
            self._agent = False
            try:
                await self.call("/org/bluez", "org.bluez.AgentManager1", "UnregisterAgent", "o", [AGENT_PATH])
            except BluetoothError:
                pass
            self.bus.unexport(AGENT_PATH)

    async def audio(self, mac: str, op: str) -> dict:
        """op: connect (paruje, jesli trzeba) | disconnect | forget."""
        mac = norm_mac(mac)
        if not await self.connect():
            raise BluetoothError(self.problem)
        d = self.devices.get(mac)
        if not d:
            raise BluetoothError("Nie widzę tego urządzenia. Włącz w nim parowanie i wyszukaj jeszcze raz.")
        path = d["path"]
        if op == "disconnect":
            await self.call(path, DEVICE_IF, "Disconnect")
            d["connected"] = False
        elif op == "forget":
            await self.call(self.adapter, ADAPTER_IF, "RemoveDevice", "o", [path])
            self.devices.pop(mac, None)
        else:
            if kind_of(d)[0] in ("phone", "computer", "watch"):
                raise BluetoothError("Telefonu nie trzeba parować — dodaj go w „Obecność w domu”.")
            if not d.get("paired"):
                await self._agent_on()
                try:
                    await self.call(path, DEVICE_IF, "Pair", timeout=40)
                    d["paired"] = True
                except BluetoothError as exc:
                    if "AlreadyExists" not in str(exc):
                        raise BluetoothError(f"Parowanie nie wyszło ({exc}). Sprawdź, czy głośnik miga (tryb parowania).") from None
                finally:
                    await self._agent_off()
            await self.set_prop(path, DEVICE_IF, "Trusted", "b", True)
            await self.call(path, DEVICE_IF, "Connect", timeout=30)
            d["connected"] = True
        return {"ok": True, "mac": mac, "connected": bool(d.get("connected"))}

    def status(self) -> dict:
        return {"enabled": bool(self.cfg.get("enabled", True)), "powered": self.powered, "problem": self.problem, "adapter": self.adapter.rsplit("/", 1)[-1],
                "scanning": self.discovering, "sensors": len(self.sensors.added("ble:")) if self.sensors else 0}
