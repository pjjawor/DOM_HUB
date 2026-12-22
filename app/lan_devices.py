"""Urzadzenia Wi-Fi sterowane lokalnie bez Tuya: Shelly (Gen1-Gen4), WLED, Tasmota/OpenBeken, WiZ.

Kazdy sterownik wyglada dla reszty DomHuba jak TuyaDevice (entities / command / write / poll), wiec panel, glos,
ochrona, tryby swiatla, automatyzacje i kolektor pradu dzialaja z nimi od razu.
- Shelly: HTTP, Gen1 /status + /relay /light /color /white, Gen2+ RPC (Switch/Light/CCT/RGB/RGBW/RGBCCT.Set),
  haslo: Gen1 Basic, Gen2+ Digest SHA-256 (uzytkownik admin). Dokumentacja: shelly-api-docs.shelly.cloud.
- WLED: JSON API /json/si, /json/state. Tasmota (i OpenBeken): /cm?cmnd=... WiZ: JSON po UDP 38899.
Lista urzadzen: /var/lib/domhub/lan_devices.json (600, moze zawierac haslo Shelly). Adres IP to tylko podpowiedz:
po zmianie adresu skaner (scanner.py) znajduje urzadzenie po stalym id i poprawia adres.
NIEPRZETESTOWANE na prawdziwych urzadzeniach (2026-12) - sprawdzone na udawanych serwerach w tests/test_lan.py.
"""
from __future__ import annotations

import base64
import colorsys
import hashlib
import json
import logging
import os
import re
import secrets
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from energy import Reading, num

log = logging.getLogger("domhub.lan")

TIMEOUT = 3.0
DRIVERS = {"shelly": "Shelly", "wled": "WLED", "tasmota": "Tasmota", "wiz": "WiZ"}
CT_MIN, CT_MAX = 2700, 6500            # Shelly/WiZ: barwa w kelwinach <-> suwak 0 (ciepla) - 100 (zimna)
WIZ_PORT = 38899


class LanError(Exception):
    pass


class NeedPassword(LanError):
    pass


def safe_id(text: str) -> str:
    return re.sub(r"[^a-z0-9_-]+", "-", str(text).lower()).strip("-")[:40]


def valid_host(host: str) -> str:
    """Adres IPv4 w sieci prywatnej albo nazwa lokalna - nic z internetu."""
    import ipaddress
    h = str(host or "").strip().lower()
    port = ""
    m = re.fullmatch(r"([a-z0-9.\-]+)(:\d{1,5})?", h)
    if not m:
        raise ValueError("Zły adres. Wpisz np. 192.168.1.50")
    h, port = m.group(1), m.group(2) or ""
    try:
        a = ipaddress.ip_address(h)
    except ValueError:
        if re.fullmatch(r"[a-z0-9\-]{1,63}(\.local)?", h):
            return h + port
        raise ValueError("Zły adres. Wpisz adres IP z sieci domowej, np. 192.168.1.50") from None
    if not a.is_private:
        raise ValueError("To nie jest adres z sieci domowej")
    return h + port


# --- HTTP (blokujace, w puli watkow) ---------------------------------------------------------------
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))     # siec domowa: nigdy przez proxy


def _digest(header: str, user: str, password: str, method: str, uri: str) -> str:
    """Odpowiedz Digest SHA-256 (Shelly Gen2+) z naglowka WWW-Authenticate."""
    p = {k.lower(): v.strip('"') for k, v in re.findall(r'(\w+)=("[^"]*"|[^,\s]+)', header)}
    sha = lambda s: hashlib.sha256(s.encode()).hexdigest()  # noqa: E731
    cnonce, nc = secrets.token_hex(8), "00000001"
    ha1 = sha(f"{user}:{p.get('realm', '')}:{password}")
    ha2 = sha(f"{method}:{uri}")
    resp = sha(f"{ha1}:{p.get('nonce', '')}:{nc}:{cnonce}:auth:{ha2}")
    return (f'Digest username="{user}", realm="{p.get("realm", "")}", nonce="{p.get("nonce", "")}", uri="{uri}", '
            f'algorithm=SHA-256, qop=auth, nc={nc}, cnonce="{cnonce}", response="{resp}"')


def http_json(host: str, path: str, body: dict | None = None, password: str = "", timeout: float = TIMEOUT):
    url = f"http://{host}{path}"
    data = json.dumps(body).encode() if body is not None else None
    method = "POST" if data is not None else "GET"
    headers = {"Content-Type": "application/json"} if data else {}
    auth = {}
    for attempt in range(2):
        req = urllib.request.Request(url, data=data, method=method, headers={**headers, **auth})
        try:
            with _opener.open(req, timeout=timeout) as r:
                raw = r.read(500_000)
            return json.loads(raw.decode("utf-8", "replace"))
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                if not password or attempt:
                    raise NeedPassword("Urządzenie wymaga hasła" if not password else "Złe hasło urządzenia") from None
                h = exc.headers.get("WWW-Authenticate", "")
                if h.lower().startswith("digest"):
                    auth = {"Authorization": _digest(h, "admin", password, method, path)}
                else:
                    auth = {"Authorization": "Basic " + base64.b64encode(f"admin:{password}".encode()).decode()}
                continue
            raise LanError(f"HTTP {exc.code}") from None
        except (OSError, ValueError) as exc:
            raise LanError(str(getattr(exc, "reason", None) or exc) or type(exc).__name__) from None
    raise LanError("brak odpowiedzi")


# --- przeliczenia ----------------------------------------------------------------------------------
def pct_to_k(p: float) -> int:
    return round(CT_MIN + max(0, min(100, float(p))) * (CT_MAX - CT_MIN) / 100)


def k_to_pct(k) -> int | None:
    k = num(k)
    return None if not k else max(0, min(100, round((k - CT_MIN) * 100 / (CT_MAX - CT_MIN))))


def hex_rgb(c: str) -> list[int]:
    c = c.lstrip("#")
    return [int(c[i:i + 2], 16) for i in (0, 2, 4)]


def rgb_hex(rgb) -> str:
    """Kolor w pelnej jasnosci (jasnosc to osobny suwak)."""
    r, g, b = (max(0, min(255, int(x))) for x in list(rgb)[:3])
    m = max(r, g, b)
    if not m:
        return "#ffffff"
    return "#%02x%02x%02x" % tuple(round(x * 255 / m) for x in (r, g, b))


# --- wspolna baza ----------------------------------------------------------------------------------
class LanDevice:
    driver = ""
    MISS_LIMIT = 2

    def __init__(self, raw: dict, override: dict | None = None):
        ov = override or {}
        self.raw = raw
        self.id = raw["id"]
        self.native = raw.get("native") or self.id        # id nadane przez producenta (staly identyfikator w bazie pradu)
        self.host = raw["host"]
        self.name = ov.get("name") or raw.get("name") or self.id
        self.room = ov.get("room") or raw.get("room") or ""
        self.hidden = bool(ov.get("hidden", False))
        self.password = raw.get("password") or ""
        self.model = raw.get("model") or ""
        self.product = self.model
        self.online = self.fresh = False
        self.misses = 0
        self.error = ""
        self.chans: dict[str, dict] = {}       # kanal -> {"kind", "on", "bri", "temp", "color", "mode", "caps", "name"}
        self.meters: dict[str, Reading] = {}
        self.sensor_data: dict[str, dict] = {}

    @property
    def ip(self) -> str:
        return self.host.split(":")[0]

    # --- odczyt -------------------------------------------------------------------------
    def fetch(self):
        raise NotImplementedError

    def poll(self):
        for attempt in range(2 if self.online else 1):
            try:
                self.fetch()
                self.online = self.fresh = True
                self.misses, self.error = 0, ""
                return
            except LanError as exc:
                self.error = str(exc)
            except Exception as exc:  # noqa: BLE001  (dziwna odpowiedz nie moze zatrzymac odczytu innych)
                self.error = f"{type(exc).__name__}: {exc}"
                log.debug("%s %s", self.name, self.error, exc_info=True)
        self.fresh = False
        self.misses += 1
        if self.misses >= self.MISS_LIMIT:
            self.online = False

    def entities(self) -> list[dict]:
        if self.hidden:
            return []
        out, many = [], len(self.chans) > 1
        for ch, c in self.chans.items():
            uid = c.get("uid")
            out.append({"device": self.id, "id": f"{self.id}:{ch}" if many else self.id, "room": self.room,
                        "name": c.get("name") or (f"{self.name} {int(ch) + 1 if ch.isdigit() else ch}" if many else self.name),
                        "kind": c["kind"], "on": bool(c.get("on")), "online": self.online, "brand": DRIVERS[self.driver],
                        "brightness": c.get("bri") if c["kind"] == "bulb" else None, "uid": uid if uid in self.meters else None,
                        **({"mode": c.get("mode") or "white", "caps": c.get("caps") or [], "temp": c.get("temp"),
                            "color": c.get("color")} if c["kind"] == "bulb" else {})})
        return out

    def readings(self) -> list[Reading]:
        if self.fresh:
            return list(self.meters.values())
        return [Reading(r.uid, r.name, r.source, ok=False) for r in self.meters.values()]

    # --- polecenie ------------------------------------------------------------------------
    def command(self, entity_id, on=None, brightness=None, temp=None, color=None) -> dict:
        ch = entity_id.split(":", 1)[1] if ":" in entity_id else next(iter(self.chans), "0")
        c = self.chans.get(ch)
        if c is None:
            raise LanError(f"{self.name}: jeszcze nie odpowiedziało")
        v = {"ch": ch}
        if c["kind"] == "bulb":
            caps = c.get("caps") or []
            if color is not None and "color" in caps:
                v["rgb"] = hex_rgb(color)
            elif temp is not None and "temp" in caps:
                v["temp"] = max(0, min(100, int(temp)))
            if brightness is not None and "brightness" in caps:
                v["bri"] = max(1, min(100, int(brightness)))
            if on is None and len(v) > 1:
                on = True
        if on is not None:
            v["on"] = bool(on)
        return v if len(v) > 1 else {}

    def write(self, v: dict):
        err = None
        for attempt in range(2):
            try:
                self.send(v)
                break
            except NeedPassword as exc:
                raise RuntimeError(f"{self.name}: {exc}") from exc
            except LanError as exc:
                err = exc
                time.sleep(0.3 if attempt == 0 else 0)
        else:
            self.online = self.fresh = False
            self.misses = self.MISS_LIMIT
            raise RuntimeError(f"{self.name}: {err}") from err
        c = self.chans[v["ch"]]                # od razu nowy stan w panelu, potwierdzi go nastepny odczyt
        self.online, self.misses = True, 0
        if "on" in v:
            c["on"] = v["on"]
        if "bri" in v:
            c["bri"] = v["bri"]
        if "temp" in v:
            c.update(temp=v["temp"], mode="white")
        if "rgb" in v:
            c.update(color=rgb_hex(v["rgb"]), mode="colour")

    def send(self, v: dict):
        raise NotImplementedError


# --- Shelly ----------------------------------------------------------------------------------------
class ShellyDevice(LanDevice):
    driver = "shelly"
    LIGHTS = {"light": ["brightness"], "cct": ["brightness", "temp"], "rgb": ["brightness", "color"],
              "rgbw": ["brightness", "color"], "rgbcct": ["brightness", "temp", "color"]}

    def __init__(self, raw, override=None):
        super().__init__(raw, override)
        self.gen = int(raw.get("gen") or 2)
        self.names: dict[str, str] | None = None

    def get(self, path, body=None):
        return http_json(self.host, path, body, self.password)

    def fetch(self):
        (self._fetch2 if self.gen >= 2 else self._fetch1)()

    def _fetch2(self):
        if self.names is None:
            self.names = {}
            try:
                conf = self.get("/rpc/Shelly.GetConfig")
                self.names = {k: v.get("name") or "" for k, v in conf.items() if isinstance(v, dict)}
            except NeedPassword:
                self.names = None
                raise
            except LanError:
                pass
        st = self.get("/rpc/Shelly.GetStatus")
        chans, meters, sens = {}, {}, {}
        outs = [k for k in st if k.split(":")[0] in ("switch",) + tuple(self.LIGHTS) and isinstance(st[k], dict)]
        metered = [k for k, v in st.items() if isinstance(v, dict) and num(v.get("apower")) is not None]
        for k in outs:
            typ, n = k.split(":")[0], k.split(":")[-1]
            v, ch = st[k], (n if sum(1 for x in outs if x.split(":")[-1] == n) == 1 else k.replace(":", ""))
            own = "" if self.raw.get("named") and len(outs) == 1 else (self.names or {}).get(k) or ""   # nazwa wpisana w panelu wygrywa
            c = {"kind": "switch" if typ == "switch" else "bulb", "on": bool(v.get("output")), "comp": k,
                 "name": own, "uid": f"shelly:{self.native}:{k}"}
            if typ != "switch":
                caps = self.LIGHTS[typ]
                rgb_mode = "color" in caps and (v.get("mode") == "rgb" or "temp" not in caps)
                c.update(caps=caps, bri=max(1, round(num(v.get("brightness")) or 1)), temp=k_to_pct(v.get("ct")),
                         color=rgb_hex(v["rgb"]) if isinstance(v.get("rgb"), list) and len(v["rgb"]) >= 3 else None,
                         mode="colour" if rgb_mode else "white")
            chans[ch] = c
        for k in metered:
            v, uid = st[k], f"shelly:{self.native}:{k}"
            nm = ("" if self.raw.get("named") and len(metered) == 1 else (self.names or {}).get(k)) or \
                (self.name if len(metered) == 1 else f"{self.name} {k}")
            meters[uid] = Reading(uid, nm, "shelly", ok=True, power_w=abs(num(v["apower"])), voltage_v=num(v.get("voltage")),
                                  current_a=num(v.get("current")), on=v.get("output") if isinstance(v.get("output"), bool) else None)
        t = next((v for k, v in st.items() if k.startswith("temperature:") and isinstance(v, dict)), None)
        h = next((v for k, v in st.items() if k.startswith("humidity:") and isinstance(v, dict)), None)
        if t and num(t.get("tC")) is not None:
            sens["temperature"] = round(num(t["tC"]), 1)
        if h and num(h.get("rh")) is not None:
            sens["humidity"] = round(num(h["rh"]), 1)
        self.chans, self.meters = chans, meters
        self.sensor_data = {"": sens} if sens else {}

    def _fetch1(self):
        st = self.get("/status")
        chans, meters = {}, {}
        lights, relays = st.get("lights") or [], st.get("relays") or []
        for n, v in enumerate(lights):
            color_mode = v.get("mode") == "color"
            caps = ["brightness"] + (["temp"] if "temp" in v else []) + (["color"] if "red" in v else [])
            bri = num(v.get("gain")) if color_mode else num(v.get("brightness"))
            chans[str(n)] = {"kind": "bulb", "on": bool(v.get("ison")), "comp": f"light:{n}", "caps": caps,
                             "bri": max(1, round(bri or 1)), "temp": k_to_pct(v.get("temp")) if v.get("temp") else None,
                             "color": rgb_hex([v.get("red", 0), v.get("green", 0), v.get("blue", 0)]) if "red" in v else None,
                             "mode": "colour" if color_mode else "white", "uid": f"shelly:{self.native}:meter{n}", "m1": v.get("mode")}
        if not lights:
            for n, v in enumerate(relays):
                chans[str(n)] = {"kind": "switch", "on": bool(v.get("ison")), "comp": f"relay:{n}",
                                 "uid": f"shelly:{self.native}:meter{n}"}
        ms = st.get("emeters") or st.get("meters") or []
        for n, m in enumerate(ms):
            p = num(m.get("power"))
            if p is None:
                continue
            uid = f"shelly:{self.native}:meter{n}"
            meters[uid] = Reading(uid, self.name if len(ms) == 1 else f"{self.name} {n + 1}", "shelly", ok=True, power_w=abs(p),
                                  voltage_v=num(m.get("voltage")), on=chans.get(str(n), {}).get("on"))
        self.chans, self.meters = chans, meters

    def send(self, v):
        c = self.chans[v["ch"]]
        typ, n = c["comp"].split(":")
        if self.gen >= 2:
            p = {"id": int(n)}
            if "on" in v:
                p["on"] = v["on"]
            if "bri" in v:
                p["brightness"] = v["bri"]
            if "temp" in v:
                p["ct"] = pct_to_k(v["temp"])
                if typ == "rgbcct":
                    p["mode"] = "cct"
            if "rgb" in v:
                p["rgb"] = v["rgb"]
                if typ == "rgbcct":
                    p["mode"] = "rgb"
            method = {"switch": "Switch", "light": "Light", "cct": "CCT", "rgb": "RGB", "rgbw": "RGBW", "rgbcct": "RGBCCT"}[typ]
            self.get(f"/rpc/{method}.Set", p)
            return
        q = {}
        if "on" in v:
            q["turn"] = "on" if v["on"] else "off"
        if typ == "relay":
            self.get(f"/relay/{n}?" + urllib.parse.urlencode(q))
            return
        colour = "rgb" in v or ("temp" not in v and c.get("mode") == "colour")
        if "rgb" in v:
            q.update(mode="color", red=v["rgb"][0], green=v["rgb"][1], blue=v["rgb"][2], white=0)
        if "temp" in v:
            q.update(mode="white", temp=pct_to_k(v["temp"]))
        if "bri" in v:
            q["gain" if colour else "brightness"] = v["bri"]
        self.get(f"/light/{n}?" + urllib.parse.urlencode(q))


# --- WLED ------------------------------------------------------------------------------------------
class WledDevice(LanDevice):
    driver = "wled"

    def fetch(self):
        j = http_json(self.host, "/json/si")
        st = j.get("state") or {}
        seg = next((s for s in st.get("seg") or [] if isinstance(s, dict)), {})
        col = (seg.get("col") or [[255, 255, 255]])[0]
        self.chans = {"0": {"kind": "bulb", "on": bool(st.get("on")), "bri": max(1, round((num(st.get("bri")) or 1) * 100 / 255)),
                            "caps": ["brightness", "color"], "mode": "colour", "temp": None,
                            "color": rgb_hex(col) if isinstance(col, list) and len(col) >= 3 else None}}

    def send(self, v):
        body = {}
        if "on" in v:
            body["on"] = v["on"]
        if "bri" in v:
            body["bri"] = max(1, round(v["bri"] * 255 / 100))
        if "rgb" in v:
            body["seg"] = [{"id": 0, "fx": 0, "col": [v["rgb"]]}]
        http_json(self.host, "/json/state", body)


# --- Tasmota / OpenBeken ---------------------------------------------------------------------------
class TasmotaDevice(LanDevice):
    driver = "tasmota"

    def cmnd(self, text):
        q = {"cmnd": text}
        if self.password:
            q = {"user": "admin", "password": self.password, "cmnd": text}
        j = http_json(self.host, "/cm?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote))
        if isinstance(j, dict) and str(j.get("WARNING", "")).lower().startswith("need user"):
            raise NeedPassword("Urządzenie wymaga hasła")
        return j

    def fetch(self):
        j = self.cmnd("Status 0")
        sts, sns = j.get("StatusSTS") or {}, j.get("StatusSNS") or {}
        chans = {}
        on = lambda k: str(sts.get(k, "")).upper() in ("ON", "1")  # noqa: E731
        powers = sorted((k for k in sts if re.fullmatch(r"POWER\d*", k)), key=lambda k: int(k[5:] or 1))
        light = "Dimmer" in sts
        for i, k in enumerate(powers):
            c = {"kind": "switch", "on": on(k), "cmd": k, "uid": f"tasmota:{self.native}:energy" if len(powers) == 1 else None}
            if light and i == len(powers) - 1:
                caps = ["brightness"] + (["temp"] if "CT" in sts else []) + (["color"] if "HSBColor" in sts else [])
                hsb = [num(x) or 0 for x in str(sts.get("HSBColor", "0,0,100")).split(",")]
                white = num(sts.get("White")) or 0
                rgb = [round(x * 255) for x in colorsys.hsv_to_rgb(hsb[0] / 360, hsb[1] / 100, 1)] if len(hsb) == 3 else None
                ct = num(sts.get("CT"))                         # 153 (zimna) - 500 (ciepla)
                c.update(kind="bulb", caps=caps, bri=max(1, round(num(sts.get("Dimmer")) or 1)),
                         temp=round((500 - ct) * 100 / 347) if ct else None, color=rgb_hex(rgb) if rgb else None,
                         mode="colour" if "color" in caps and not white and len(hsb) == 3 and hsb[1] > 0 else "white")
            chans[str(i)] = c
        meters = {}
        en = sns.get("ENERGY")
        if isinstance(en, dict):
            pw = en.get("Power")
            pw = sum(num(x) or 0 for x in pw) if isinstance(pw, list) else num(pw)
            if pw is not None:
                uid = f"tasmota:{self.native}:energy"
                meters[uid] = Reading(uid, self.name, "tasmota", ok=True, power_w=pw,
                                      voltage_v=num(en.get("Voltage")) if not isinstance(en.get("Voltage"), list) else None,
                                      on=chans["0"]["on"] if chans else None)
        sens = {}
        for v in sns.values():
            if isinstance(v, dict):
                if num(v.get("Temperature")) is not None:
                    sens["temperature"] = num(v["Temperature"])
                if num(v.get("Humidity")) is not None:
                    sens["humidity"] = num(v["Humidity"])
        self.chans, self.meters, self.sensor_data = chans, meters, ({"": sens} if sens else {})

    def send(self, v):
        c, parts = self.chans[v["ch"]], []
        if "rgb" in v:
            h, s, _ = colorsys.rgb_to_hsv(*(x / 255 for x in v["rgb"]))
            parts.append(f"HSBColor {round(h * 360)},{round(s * 100)},{v.get('bri') or c.get('bri') or 100}")
        else:
            if "temp" in v:
                parts.append(f"CT {round(500 - v['temp'] * 3.47)}")
            if "bri" in v:
                parts.append(f"Dimmer {v['bri']}")
        if "on" in v:
            parts.append(f"{c['cmd'].title()} {'ON' if v['on'] else 'OFF'}")
        self.cmnd(parts[0] if len(parts) == 1 else "Backlog " + "; ".join(parts))


# --- WiZ (UDP) -------------------------------------------------------------------------------------
def wiz_call(host: str, method: str, params: dict | None = None, timeout: float = 1.2) -> dict:
    ip, _, port = host.partition(":")
    msg = json.dumps({"method": method, "params": params or {}}).encode()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(timeout)
        for _try in range(2):                   # UDP: zgubiona odpowiedz to norma
            try:
                s.sendto(msg, (ip, int(port or WIZ_PORT)))
                j = json.loads(s.recvfrom(4096)[0])
            except (OSError, ValueError):
                continue
            if isinstance(j, dict) and j.get("error"):
                raise LanError(str((j["error"] or {}).get("message") or j["error"]))
            return (j.get("result") or {}) if isinstance(j, dict) else {}
    raise LanError("brak odpowiedzi")


class WizDevice(LanDevice):
    driver = "wiz"

    def fetch(self):
        r = wiz_call(self.host, "getPilot")
        plug = "SOCKET" in self.model.upper() or ("dimming" not in r and "temp" not in r and "r" not in r and "sceneId" not in r)
        if plug:
            self.chans = {"0": {"kind": "switch", "on": bool(r.get("state")), "uid": f"wiz:{self.native}"}}
            return
        caps = ["brightness"] + (["temp"] if "SHDW" not in self.model.upper() else []) + (["color"] if "RGB" in self.model.upper() or "r" in r else [])
        old = self.chans.get("0") or {}
        rgb = [r.get(k) or 0 for k in "rgb"] if "r" in r else None
        self.chans = {"0": {"kind": "bulb", "on": bool(r.get("state")), "caps": caps, "bri": max(1, round(num(r.get("dimming")) or old.get("bri") or 100)),
                            "temp": k_to_pct(r.get("temp")) if r.get("temp") else old.get("temp"),
                            "color": rgb_hex(rgb) if rgb and any(rgb) else old.get("color"),
                            "mode": "colour" if rgb and any(rgb) else "white"}}

    def send(self, v):
        p = {}
        if v.get("on") is False:
            p["state"] = False
        else:
            if "on" in v:
                p["state"] = True
            if "rgb" in v:
                p.update(r=v["rgb"][0], g=v["rgb"][1], b=v["rgb"][2])
            if "temp" in v:
                p["temp"] = pct_to_k(v["temp"])
            if "bri" in v:
                p["dimming"] = max(10, v["bri"])           # WiZ nie przyjmuje mniej niz 10%
        wiz_call(self.host, "setPilot", p)


CLASSES = {"shelly": ShellyDevice, "wled": WledDevice, "tasmota": TasmotaDevice, "wiz": WizDevice}


# --- rozpoznanie urzadzenia pod adresem ------------------------------------------------------------
def identify(host: str, password: str = "", timeout: float = 2.0, http: bool = True, udp: bool = True) -> dict | None:
    """Co jest pod tym adresem? -> {"driver", "id", "native", "name", "model", "gen", "mac", "auth"} albo None."""
    if http:
        try:
            j = http_json(host, "/shelly", timeout=timeout)
        except NeedPassword:
            j = None
        except LanError as exc:
            j = None
            if "refused" in str(exc).lower() or "timed out" in str(exc).lower():
                http = False                        # nic nie slucha na porcie 80 - nie pytaj dalej
        if isinstance(j, dict) and ("gen" in j or ("type" in j and "mac" in j)):
            gen = int(j.get("gen") or 1)
            mac = str(j.get("mac") or "").lower()
            native = j.get("id") or (mac or safe_id(host))
            model = j.get("app") or j.get("model") or j.get("type") or ""
            return {"driver": "shelly", "id": "shelly_" + safe_id(mac or native), "native": native, "name": j.get("name") or f"Shelly {model}".strip(),
                    "model": str(model), "gen": gen, "mac": mac, "auth": bool(j.get("auth_en") or j.get("auth"))}
    if http:
        try:
            j = http_json(host, "/json/info", timeout=timeout)
            if isinstance(j, dict) and j.get("mac") and ("leds" in j or j.get("brand") == "WLED"):
                return {"driver": "wled", "id": "wled_" + safe_id(j["mac"]), "native": j["mac"], "name": j.get("name") or "WLED", "model": f"WLED {j.get('ver', '')}".strip(),
                        "gen": 0, "mac": j["mac"], "auth": False}
        except LanError:
            pass
        try:
            q = {"cmnd": "Status 0"} if not password else {"user": "admin", "password": password, "cmnd": "Status 0"}
            j = http_json(host, "/cm?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote), timeout=timeout)
            if isinstance(j, dict) and str(j.get("WARNING", "")).lower().startswith("need user"):
                return {"driver": "tasmota", "id": "tasmota_" + safe_id(host), "native": safe_id(host), "name": "Tasmota", "model": "Tasmota",
                        "gen": 0, "mac": "", "auth": True}
            if isinstance(j, dict) and isinstance(j.get("Status"), dict):
                s, net = j["Status"], j.get("StatusNET") or {}
                mac = str(net.get("Mac") or "").replace(":", "").lower()
                fn = s.get("FriendlyName")
                name = s.get("DeviceName") or (fn[0] if isinstance(fn, list) and fn else "") or "Tasmota"
                native = mac or safe_id(str(s.get("Topic") or host))
                return {"driver": "tasmota", "id": "tasmota_" + safe_id(native), "native": native, "name": name, "model": "Tasmota", "gen": 0,
                        "mac": mac, "auth": False}
        except LanError:
            pass
    if udp:
        try:
            r = wiz_call(host, "getSystemConfig", timeout=min(timeout, 0.6))
            mac = str(r.get("mac") or "")
            if mac:
                model = str(r.get("moduleName") or "")
                return {"driver": "wiz", "id": "wiz_" + safe_id(mac), "native": mac, "name": ("Gniazdko WiZ" if "SOCKET" in model.upper() else "Żarówka WiZ"),
                        "model": model, "gen": 0, "mac": mac, "auth": False}
        except LanError:
            pass
    return None


# --- lista dodanych urzadzen -----------------------------------------------------------------------
class LanStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.items: list[dict] = []
        self.ignored: list[str] = []          # usuniete przez uzytkownika: nie dodawaj ich same z powrotem
        self.load()

    def load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(d, dict):
            self.items = [x for x in d.get("devices") or [] if isinstance(x, dict) and x.get("id") and x.get("host") and x.get("driver") in CLASSES]
            self.ignored = [str(x) for x in d.get("ignored") or []]

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"devices": self.items, "ignored": self.ignored}, f, ensure_ascii=False, indent=1)
        tmp.replace(self.path)

    def find(self, dev_id: str) -> dict | None:
        return next((x for x in self.items if x["id"] == dev_id), None)

    def add(self, info: dict, host: str, name: str = "", room: str = "", password: str = "") -> dict:
        with self.lock:
            old = self.find(info["id"])
            item = dict(old or {}, id=info["id"], native=info["native"], driver=info["driver"], host=host, model=info.get("model", ""),
                        gen=info.get("gen", 0), mac=info.get("mac", ""))
            item["name"] = (name or (old or {}).get("name") or info.get("name") or info["id"]).strip()[:40]
            item["named"] = bool(name.strip()) or bool((old or {}).get("named"))
            if room:
                item["room"] = room.strip()[:30]
            if password:
                item["password"] = password
            item.setdefault("added", int(time.time()))
            self.items = [x for x in self.items if x["id"] != info["id"]] + [item]
            self.ignored = [x for x in self.ignored if x != info["id"]]
            self.save()
            return item

    def remove(self, dev_id: str) -> bool:
        with self.lock:
            n = len(self.items)
            self.items = [x for x in self.items if x["id"] != dev_id]
            if len(self.items) != n:
                self.ignored = (self.ignored + [dev_id])[-50:]
                self.save()
            return len(self.items) != n

    def moved(self, dev_id: str, host: str) -> bool:
        with self.lock:
            x = self.find(dev_id)
            if not x or x["host"] == host:
                return False
            x["host"] = host
            self.save()
            return True

    def build(self, overrides: dict | None = None) -> dict[str, LanDevice]:
        out = {}
        for x in self.items:
            out[x["id"]] = CLASSES[x["driver"]](x, (overrides or {}).get(x["id"], {}))
        return out


class LanSource:
    """Kolektor pradu: odczyty urzadzen LAN (odpytanych przez hub.py razem z Tuya, bez drugiego polaczenia)."""
    name = "lan"

    def __init__(self, get_devices):
        self.get_devices = get_devices

    async def read(self, session=None) -> list[Reading]:
        return [r for d in list(self.get_devices()) if isinstance(d, LanDevice) for r in d.readings()]
