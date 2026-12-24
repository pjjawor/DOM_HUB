"""Panel na udawanym sprzecie: 7 urzadzen z fixtures (zarowka v2 + 6 gniazdek SP6), historia zuzycia
z 7 dni i stala pogoda. Do podgladu panelu i testow w przegladarce (tests/test_panel_ui.py).

Uruchom:  python -I tests/panel_demo.py [port]   ->  http://127.0.0.1:18600
"""
import asyncio, json, math, random, sys, tempfile, time, types
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))
speech = types.ModuleType("speech")


class Speaker:
    def __init__(self, cfg): pass
    async def say(self, t): pass
    async def beep(self): pass

    async def synth(self, t):          # glos Mochi dla telefonu: 0,3 s ciszy w WAV
        import io, wave
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\0\0" * 4800)
        return buf.getvalue()


speech.Speaker, speech.VoiceListener = Speaker, object
sys.modules["domhub.voice.speech"] = speech

import tinytuya  # noqa: E402

FIX = json.loads((Path(__file__).parent / "fixtures" / "devices.sample.json").read_text(encoding="utf-8"))
BASE_W = {"bf_test_lodowka": 85, "bf_test_komputer": 140, "bf_test_mikrofala": 2.1, "bf_test_odkurzacz": 0.4,
          "bf_test_piekarnik": 0.0, "bf_test_kacik_kuchenny": 6.5}
STATE = {}
for d in FIX:
    if d.get("category") == "dj":
        STATE[d["id"]] = {"20": True, "21": "white", "22": 700, "23": 300, "24": "001e03e803e8"}
    else:
        STATE[d["id"]] = {"1": d["id"] not in ("bf_test_piekarnik", "bf_test_odkurzacz"), "7": False,
                          "17": 0, "18": 400, "19": int(BASE_W.get(d["id"], 1) * 10), "20": 2318}


# nowe urzadzenie, ktore "pojawi sie" w chmurze Tuya po sparowaniu w aplikacji
NEW_DEV = {"id": "bf_test_nowa_lampka", "name": "Lampka nocna", "key": "k_nowa_lampka_1", "category": "dj",
           "product_id": "qzk0iz73ft7em5mh",
           "mapping": {"20": {"code": "switch_led"}, "22": {"code": "bright_value_v2"}}}
STATE[NEW_DEV["id"]] = {"20": False, "21": "white", "22": 300, "23": 500, "24": "001e03e803e8"}
CLOUD = {"devices": [dict(d) for d in FIX] + [dict(NEW_DEV)], "txt": "Tuya IoT\nAccess ID: abcd1234efgh5678ijkl\n"
         "Access Secret: 0123456789abcdef0123456789abcdef\nData Center: Central Europe\nWi-Fi: nie-tutaj", "sejf": None}


def fake_cloud_fetch(creds, old):
    return [dict(d) for d in CLOUD["devices"]]


def fake_cloud_scan(devs, secs):
    return {NEW_DEV["id"]: {"ip": "192.168.1.77", "version": "3.5"}}


def fake_keys_call(payload):
    a = payload["action"]
    if a == "sekrety":
        return {"ok": True, "name": "secrets.txt", "text": CLOUD["txt"]}
    if a == "sejf_zapisz":
        CLOUD["sejf"] = payload["sejf"]
        return {"ok": True}
    if a == "sejf_wczytaj":
        return {"ok": True, "sejf": CLOUD["sejf"]}
    if a == "save":
        return {"ok": True, "backup": "demo", "devices": len(payload["devices"])}
    return {"ok": False, "error": a}


class FakeDevice:
    def __init__(self, dev_id, ip, key, version=3.5):
        self.id = dev_id
        STATE.setdefault(dev_id, {"1": False})      # urzadzenie dodane w trakcie (np. z udawanej chmury)
    def set_socketTimeout(self, *a): pass
    def set_socketRetryLimit(self, *a): pass
    def set_socketPersistent(self, *a): pass
    def updatedps(self, idx, nowait=False): pass
    def status(self):
        st = STATE[self.id]
        if "19" in st:
            base = BASE_W.get(self.id, 1)
            st["19"] = int((base * (1 + random.uniform(-.08, .08)) if st["1"] else 0) * 10)
        return {"dps": dict(st)}
    def set_value(self, k, v):
        STATE[self.id][str(k)] = v
        return {"dps": {str(k): v}}
    def set_multiple_values(self, values):
        STATE[self.id].update({str(k): v for k, v in values.items()})
        return {"dps": values}


tinytuya.Device = FakeDevice
from domhub.api import make_app  # noqa: E402
from domhub.config import load_config  # noqa: E402
from domhub.hub import Hub  # noqa: E402
from domhub.voice import audio  # noqa: E402
from domhub.screen import rotation  # noqa: E402
from domhub.energy.sources import Reading  # noqa: E402

# Dzwiek bez prawdziwego sprzetu (2026-12-19): test aktualizacji na Chromebooku zawiesil sie na liscie urzadzen
# PortAudio (sounddevice), a audio_loop co 30 s wolal prawdziwe pw-dump/wpctl (mogl zmienic glosnik w domu).
_real_list_inputs = audio.list_inputs
AUDIO_CALLS: list = []


def fake_list_inputs(query=None):
    sd = sys.modules.get("sounddevice")
    if query is None and sd is not None and getattr(sd, "__file__", None) is None:   # atrapa sounddevice z testu
        return _real_list_inputs()
    return _real_list_inputs(query or (lambda: [{"name": "Atrapa mikrofonu: USB Audio (hw:1,0)", "max_input_channels": 1},
                                                {"name": "sysdefault", "max_input_channels": 2}]))


async def fake_audio_run(*cmd, timeout=8):
    AUDIO_CALLS.append(cmd)
    return 127, ""


audio.list_inputs, audio._run = fake_list_inputs, fake_audio_run

WEATHER = {"city": "Poznań", "temp": 3, "feels": -1, "desc": "lekki deszcz", "icon": "🌦️", "wind": 14, "code": 61, "is_day": True,
           "humidity": 81, "air": {"aqi": 47, "pm25": 18.4, "pm10": 27.0, "label": "umiarkowane", "color": "#ffcc00"},
           "hours": [{"h": f"{(14 + i) % 24:02d}", "temp": 3 - (i // 3), "rain": [70, 60, 40, 20, 10, 0, 0, 5, 10, 30, 20, 0][i],
                      "icon": ["🌧️", "🌦️", "⛅", "⛅", "☁️", "🌙", "🌙", "☁️", "☁️", "🌧️", "🌦️", "☁️"][i]} for i in range(12)],
           "days": [{"day": "dziś", "icon": "⛅", "desc": "", "max": 4, "min": -1, "rain": 70, "sunrise": "07:52", "sunset": "15:44"},
                                    {"day": "pt", "icon": "🌧️", "desc": "", "max": 5, "min": 1},
                                    {"day": "sob", "icon": "🌥️", "desc": "", "max": 3, "min": -2},
                                    {"day": "nd", "icon": "❄️", "desc": "", "max": 0, "min": -4},
                                    {"day": "pon", "icon": "☀️", "desc": "", "max": 2, "min": -5}]}


OLD_SHA, NEW_SHA = "a1" * 20, "b2" * 20
GITHUB = {"ci": "success"}   # testy moga zmienic wynik testow GitHub Actions


def _commit(sha, msg, date):
    return {"sha": sha, "commit": {"message": msg, "committer": {"date": date}}}


async def fake_github(path):
    """Udawane GitHub API: jest nowsza wersja z dwiema zmianami."""
    repo = "/repos/pjjawor/DOM_HUB"
    if path == f"{repo}/commits/main":
        return _commit(NEW_SHA, "Panel: ochrona gniazdek i aktualizacje\n\nopis", "2026-12-11T12:30:00Z")
    if path == f"{repo}/compare/{OLD_SHA}...{NEW_SHA}":
        return {"ahead_by": 2, "commits": [_commit("c3" * 20, "Poprawka wykresu", "2026-12-11T11:00:00Z"),
                                            _commit(NEW_SHA, "Panel: ochrona gniazdek i aktualizacje", "2026-12-11T12:30:00Z")]}
    if path == f"{repo}/commits/{NEW_SHA}/check-runs":
        st = GITHUB["ci"]
        return {"check_runs": [{"status": "in_progress" if st == "pending" else "completed",
                                "conclusion": None if st == "pending" else st}]}
    raise RuntimeError(f"GitHub 404: {path}")


RSS = """<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Wiadomości epoznan.pl</title>
<item><title><![CDATA[Nowy tramwaj na Naramowicach. Zmiany w rozkładzie od poniedziałku]]></title>
<link><![CDATA[https://example.test/news-1?rss=1]]></link><description><![CDATA[Od poniedziałku tramwaje pojadą częściej.]]></description>
<pubDate>{d1}</pubDate><enclosure url="data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAzOTAgMjM0Ij48cmVjdCB3aWR0aD0iMzkwIiBoZWlnaHQ9IjIzNCIgZmlsbD0iIzNhNmVhNSIvPjxjaXJjbGUgY3g9IjMwMCIgY3k9IjYwIiByPSIzOCIgZmlsbD0iI2ZmZDI3YSIvPjxwYXRoIGQ9Ik0wIDE5MCBMMTIwIDExMCBMMjEwIDE3MCBMMjkwIDEyMCBMMzkwIDE4MCBWMjM0IEgwWiIgZmlsbD0iIzFkMmIzYSIvPjwvc3ZnPg==" type="image/jpeg" length="0"/></item>
<item><title><![CDATA[Jarmark na Starym Rynku otwarty do 23 grudnia]]></title>
<link><![CDATA[https://example.test/news-2?rss=1]]></link><description><![CDATA[]]></description>
<pubDate>{d2}</pubDate><enclosure url="data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAzOTAgMjM0Ij48cmVjdCB3aWR0aD0iMzkwIiBoZWlnaHQ9IjIzNCIgZmlsbD0iI2E1NTYzYSIvPjxjaXJjbGUgY3g9IjMwMCIgY3k9IjYwIiByPSIzOCIgZmlsbD0iI2ZmZDI3YSIvPjxwYXRoIGQ9Ik0wIDE5MCBMMTIwIDExMCBMMjEwIDE3MCBMMjkwIDEyMCBMMzkwIDE4MCBWMjM0IEgwWiIgZmlsbD0iIzFkMmIzYSIvPjwvc3ZnPg==" type="image/jpeg" length="0"/></item>
<item><title><![CDATA[Lech wygrywa 2:1 na stadionie w Poznaniu]]></title>
<link><![CDATA[https://example.test/news-3?rss=1]]></link><pubDate>{d3}</pubDate></item>
<item><title><![CDATA[Remont mostu Teatralnego: objazdy dla kierowców]]></title>
<link><![CDATA[https://example.test/news-4?rss=1]]></link><pubDate>{d4}</pubDate></item>
</channel></rss>"""
TECH_RSS = """<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>{site}</title>
<item><title><![CDATA[Nowy procesor od {site} zużywa o połowę mniej prądu]]></title><link>https://example.test/tech-{site}-1</link><pubDate>{d1}</pubDate></item>
<item><title><![CDATA[Teleskop pokazał nieznaną galaktykę ({site})]]></title><link>https://example.test/tech-{site}-2</link><pubDate>{d2}</pubDate></item>
<item><title><![CDATA[Wypadek autonomicznego auta w USA ({site})]]></title><link>https://example.test/tech-{site}-3</link><pubDate>{d3}</pubDate></item>
</channel></rss>"""
ARTICLE = """<html><head><title>Nowy tramwaj - epoznan.pl</title><meta property="og:title" content="Nowy tramwaj na Naramowicach">
<meta property="og:site_name" content="epoznan.pl"></head><body><nav><p>Menu menu menu menu menu menu menu menu</p></nav>
<article><h1>Nowy tramwaj</h1><p>Od poniedziałku tramwaje linii 10 i 12 pojadą na Naramowice co dziesięć minut przez cały dzień.</p>
<h2>Co się zmienia</h2><p>Miasto zapowiada też nowe przystanki przy ulicy Naramowickiej, które zostaną oddane do użytku w styczniu.</p>
<p>Pasażerowie mogą sprawdzić rozkład w aplikacji i na stronie przewoźnika, który przygotował również mapę zmian.</p></article>
<footer><p>Copyright stopka stopka stopka stopka stopka stopka</p></footer></body></html>"""
XINPUT = {"Elan Touchscreen": [10, True], "AT Translated Set 2 keyboard": [13, True], "Elan Touchpad": [11, True]}


async def fake_get(url, limit=3_000_000):
    from email.utils import format_datetime
    from datetime import datetime, timezone, timedelta
    now = datetime.now(timezone.utc)
    if url.endswith("/rss") or "rss/informacje" in url:
        if "radiopoznan" in url:
            raise RuntimeError("HTTP 503")
        return RSS.format(**{f"d{i}": format_datetime(now - timedelta(minutes=20 * i)) for i in range(1, 5)})
    if url.startswith("https://example.test/news-"):
        return ARTICLE
    if any(x in url for x in ("spidersweb.pl", "geekweek.interia.pl", "chip.pl")):
        name = url.split("/")[2]
        return TECH_RSS.format(site=name, **{f"d{i}": format_datetime(now - timedelta(minutes=15 * i + 5)) for i in range(1, 4)})
    raise RuntimeError(f"brak w atrapie: {url}")


class FakeNeighbors:
    """Atrapa tablicy ARP (presence.Neighbors): rows = [{ip, mac, state}], poked = szturchniete adresy."""

    def __init__(self):
        self.rows, self.poked = [], []

    async def table(self):
        return [dict(r) for r in self.rows]

    def poke(self, ips):
        ips = list(ips)
        self.poked += ips
        return len(ips)


async def fake_xinput(*args):
    if args[0] == "list":
        # jak prawdziwy xinput: wylaczone urzadzenie przechodzi na koniec jako "floating slave"
        on = lambda n: XINPUT[n][1]  # noqa: E731
        lines = ["⎡ Virtual core pointer                    \tid=2\t[master pointer  (3)]",
                 "⎜   ↳ Virtual core XTEST pointer              \tid=4\t[slave  pointer  (2)]",
                 "⎜   ↳ Elan Touchscreen                        \tid=10\t[slave  pointer  (2)]"]
        if on("Elan Touchpad"):
            lines.append("⎜   ↳ Elan Touchpad                           \tid=11\t[slave  pointer  (2)]")
        lines += ["⎣ Virtual core keyboard                   \tid=3\t[master keyboard (2)]",
                  "    ↳ Power Button                            \tid=6\t[slave  keyboard (3)]"]
        if on("AT Translated Set 2 keyboard"):
            lines.append("    ↳ AT Translated Set 2 keyboard            \tid=13\t[slave  keyboard (3)]")
        lines += [f"∼ {n:<40}\tid={XINPUT[n][0]}\t[floating slave]" for n in XINPUT if not on(n)]
        return 0, "\n".join(lines)
    by_id = {v[0]: k for k, v in XINPUT.items()}
    name = by_id.get(int(args[1]))
    if args[0] == "list-props":
        return 0, f"Device '{name}':\n\tDevice Enabled (185):\t{1 if XINPUT[name][1] else 0}\n"
    if args[0] in ("enable", "disable"):
        XINPUT[name][1] = args[0] == "enable"
        return 0, ""
    return 1, "?"


def profile(dev, ts):
    """Wiarygodny profil mocy: lodowka cyklicznie, komputer wieczorem, piekarnik czasem, mikrofala w poludnie."""
    h = time.localtime(ts).tm_hour + time.localtime(ts).tm_min / 60
    day = int(ts // 86400)
    rnd = random.Random(hash((dev, int(ts // 120))))
    if dev == "bf_test_lodowka":
        return 90 if (ts // 900) % 3 else 2.5
    if dev == "bf_test_komputer":
        return 150 + rnd.uniform(-30, 60) if 17 <= h < 23.5 or (day % 7 in (5, 6) and 10 <= h < 14) else 3.2
    if dev == "bf_test_piekarnik":
        return 2100 * (0.5 + 0.5 * math.sin(ts / 60)) if day % 3 == 0 and 18 <= h < 19 else 0.0
    if dev == "bf_test_mikrofala":
        return 1150 if 13 <= h < 13.08 or 19.5 <= h < 19.55 else 2.1
    if dev == "bf_test_kacik_kuchenny":
        return 40 + rnd.uniform(0, 10) if 7 <= h < 8 or 18 <= h < 21 else 6.5
    return 0.4


NET = {"internet": True, "dns": True, "signal": 52}     # testy moga "wylaczyc" internet albo oslabic sygnal


def fake_net(h, d):
    sysn, proc = d / "sys-net", d / "proc-net"
    (sysn / "wlan0" / "wireless").mkdir(parents=True)
    (sysn / "wlan0" / "operstate").write_text("up\n")
    (sysn / "lo").mkdir()
    (sysn / "lo" / "operstate").write_text("unknown\n")
    proc.mkdir()
    (proc / "route").write_text("Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\n"
                                "wlan0\t00000000\t0101A8C0\t0003\t0\t0\t600\t00000000\n"
                                "wlan0\t0001A8C0\t00000000\t0001\t0\t0\t600\t00FFFFFF\n")

    def wireless():
        q = round(NET["signal"] * 70 / 100)
        (proc / "wireless").write_text("Inter-| sta-|   Quality        |   Discarded packets\n"
                                       " face | tus | link level noise |  nwid  crypt   frag\n"
                                       f"wlan0: 0000   {q}.  -{110 - q}.  -256        0      0      0\n")
    wireless()
    NET["write"] = wireless

    async def connect(host, port):
        wireless()
        if not NET["internet"] or (not NET["dns"] and not host[0].isdigit()):
            raise OSError("brak polaczenia (atrapa)")
        return 23.0

    async def run(*args):
        return "Connected to 00:11:22:33:44:55 (on wlan0)\n\tSSID: Dom-2.4GHz\n\tsignal: -58 dBm\n"
    h.health.sys_net, h.health.proc_net, h.health.connect, h.health.run = sysn, proc, connect, run


ROT = {"xyz": (0, -1000, 80), "screen": "normal", "calls": []}    # czujnik w pokrywie i obraz (atrapa xrandr)


def fake_rotation(h, d):
    """Czujnik przyspieszenia w /sys/bus/iio (atrapa) i xrandr/xinput bez prawdziwego X: ROT["calls"] = polecenia."""
    iio = d / "iio"
    for dev, loc in (("iio:device0", "base"), ("iio:device1", "lid")):
        (iio / dev).mkdir(parents=True)
        (iio / dev / "name").write_text("cros-ec-accel\n")
        (iio / dev / "location").write_text(loc + "\n")

    def write():
        for i, a in enumerate("xyz"):
            (iio / "iio:device1" / f"in_accel_{a}_raw").write_text(str(ROT["xyz"][i]) + "\n")
            (iio / "iio:device0" / f"in_accel_{a}_raw").write_text(str((0, 0, 1000)[i]) + "\n")
    write()
    ROT["write"] = write

    async def run(prog, *args, env=None, timeout=6.0):
        ROT["calls"].append(" ".join((prog,) + args))
        if prog == "xrandr" and args[:1] == ("--query",):
            geo = "768x1366" if ROT["screen"] in ("left", "right") else "1366x768"
            rot = "" if ROT["screen"] == "normal" else " " + ROT["screen"]
            return 0, (f"Screen 0: minimum 8 x 8, current {geo}\neDP-1 connected primary {geo}+0+0{rot} "
                       "(normal left inverted right x axis y axis) 256mm x 144mm\n   1366x768 60.00*+\nHDMI-1 disconnected (normal left inverted right x axis y axis)\n")
        if prog == "xrandr" and "--rotate" in args:
            ROT["screen"] = args[args.index("--rotate") + 1]
            return 0, ""
        if prog == "xinput" and args[:2] == ("list", "--name-only"):
            return 0, "Virtual core pointer\nElan Touchscreen\nElan Touchpad\nAT Translated Set 2 keyboard\n"
        if prog == "xinput" and args[:2] == ("list", "--id-only"):
            return 0, "10\n"
        return 0, ""
    h.rotation.iio_dir, h.rotation.run = iio, run
    h.rotation.path = d / "rotation.json"
    h.rotation.cfg = dict(rotation.DEFAULTS, calib={})


async def start(port=18600, days=7):
    d = Path(tempfile.mkdtemp(prefix="domhub-demo-"))
    (d / "devices.json").write_text(json.dumps(FIX, ensure_ascii=False), encoding="utf-8")
    (d / "config.toml").write_text(f'''
[general]
port = {port}
panel_file = "{d / 'panel.json'}"
mascot_dir = "{d / 'mascot'}"
[voice]
enabled = false
model_dir = "{d / 'brak-modelu-vosk'}"
piper_voice = "{d / 'brak-glosu.onnx'}"
[screen]
idle_seconds = 0
night_start = "23:59"
night_end = "23:59"
[tuya]
devices_file = "{d / 'devices.json'}"
cloud_vault = "{d / 'tuya_cloud.enc'}"
discovery = false
cloud_state = "{d / 'tuya_cloud.json'}"
scan_seconds = 1
[energy]
poll_seconds = 5
send_minutes = 60
max_gap_seconds = 300
db_file = "{d / 'energy.db'}"
[energy.shelly]
enabled = false
[remote]
state_file = "{d / 'remote_sessions.json'}"
[lan]
enabled = false
[bluetooth]
enabled = false
[battery]
sysfs = "{d}/power_supply"
[alerts]
imgw = false
[backup]
drive = false
[update]
state_dir = "{d}"
revision_file = "{d / 'REVISION'}"
version_file = "{d / 'VERSION'}"
''', encoding="utf-8")
    (d / "REVISION").write_text(OLD_SHA + "\n")
    (d / "VERSION").write_text(OLD_SHA[:7] + " 2026-12-10 Poprzednia wersja\n")
    import os
    os.environ["DOMHUB_CONFIG"] = str(d / "config.toml")
    cfg = load_config(d / "config.toml")
    h = Hub(cfg)
    h.config.path = d / "config.toml"

    async def no_weather(session):
        h.weather.data = WEATHER
    h.weather.refresh = no_weather
    h.weather.data = WEATHER

    async def fake_costs():          # koszty liczy arkusz - w podgladzie przykladowe kwoty
        h.costs.data = {"ok": True, "set": True, "at": int(time.time()), "today": {"zl": 3.84, "kwh": 3.12, "no_rate": 0},
                   "month": {"zl": 41.27, "kwh": 33.5, "no_rate": 0}, "prev": {"zl": 96.15, "kwh": 78.2, "no_rate": 0},
                   "forecast": 104.0, "no_rate": 0,
                   "devices": [{"id": "tuya:bf_test_lodowka", "name": "LODÓWKA", "zl": 14.8, "kwh": 12.0},
                               {"id": "tuya:bf_test_komputer", "name": "KOMPUTER", "zl": 12.1, "kwh": 9.8},
                               {"id": "tuya:bf_test_tv", "name": "TELEWIZOR", "zl": 6.3, "kwh": 5.1}]}
        await h.broadcast()
        return h.costs.data
    h.costs.refresh = fake_costs
    h.updater._get = fake_github
    h.news._get = fake_get
    h.inputs._run = fake_xinput
    h.volume_calls = []

    async def fake_volume():                       # bez prawdziwego wpctl/amixer (glosnik w domu)
        h.volume_calls.append(h.cfg["sound"].get("volume"))
        return True
    h.sound.apply_volume = fake_volume
    h.tuya.fetch, h.tuya.scan, h.tuya.keys_call = fake_cloud_fetch, fake_cloud_scan, fake_keys_call
    h.tuya.keys = {"url": "https://script.google.com/demo", "secret": "demo"}
    # ekran i siec: test na Chromebooku (aktualizacja z panelu) nie moze gasic prawdziwego ekranu
    # ani szturchac prawdziwej sieci domowej
    h.screen.backlight.dir = None
    h.xset_calls = []

    async def fake_xset(calls):
        h.xset_calls.extend(" ".join(c) for c in calls)
    h.screen.run_xset = fake_xset
    h.presence.nb = FakeNeighbors()
    # siec i internet (health.py) na udawanym /sys i /proc: test nie zalezy od prawdziwej sieci Chromebooka
    fake_net(h, d)
    fake_rotation(h, d)
    h.presence.probe_wait = h.presence.scan_wait = 0.05
    app = make_app(h)
    from aiohttp import web
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", port).start()
    await asyncio.sleep(1)
    names = {x["id"]: x["name"] for x in FIX if x.get("category") != "dj"}
    now = int(time.time())
    for ts in range(now - days * 86400, now - 30, 120):
        rows = [Reading(f"tuya:{i}", n, "tuya", ok=True, power_w=round(profile(i, ts), 1), voltage_v=231.8,
                               on=profile(i, ts) > 2) for i, n in names.items()]
        await h.energy.db(h.energy.store.add_samples, ts, rows)
    await h.energy.summary()
    return h, runner, d


# Test wola funkcje panelu po nazwie ("wake()", "S.page"): udostepniamy to, co eksportuja moduly z index.html.
PANEL_NAMES = """document.addEventListener('DOMContentLoaded', async () => {
  for (const l of document.querySelectorAll('link[rel=modulepreload]')) {
    if (l.href.endsWith('/js/main.js')) continue;                    // start panelu robi sama strona
    const mod = await import(l.href);
    for (const k of Object.keys(mod)) Object.defineProperty(window, k, {get: () => mod[k], configurable: true});
  }
  window.__names = true;
});"""


async def open_panel(page, url):
    """Strona panelu z nazwami z modulow dostepnymi dla testu."""
    await page.add_init_script(PANEL_NAMES)
    await page.goto(url)
    await page.wait_for_function("window.__names === true")


async def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 18600
    h, runner, d = await start(port)
    print(f"DEMO: http://127.0.0.1:{port}  (katalog {d})", flush=True)
    while True:
        await asyncio.sleep(3600)


if __name__ == "__main__":
    asyncio.run(main())
