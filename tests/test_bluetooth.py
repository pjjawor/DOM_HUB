"""Bluetooth (bluetooth.py): dekodowanie BTHome v2 i ATC/pvvx, rodzaj urzadzenia, wynik probki obecnosci telefonu, a potem
prawdziwa szyna D-Bus (dbus-daemon) z udawanym BlueZ: skan, czujnik BLE, przycisk, parowanie glosnika.
Obecnosc: telefon Bluetooth, zegarek jako sam znak powrotu, okna z nazwa, restart uslugi w czasie nieobecnosci."""
import asyncio, errno, json, shutil, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from domhub.devices import bluetooth as B  # noqa: E402
from domhub.home import presence as P  # noqa: E402
from domhub.devices import sensors as S  # noqa: E402

N = 0


def ok(cond, msg):
    global N
    if not cond:
        raise AssertionError(msg)
    N += 1


# --- dekodery (pierwszy pakiet to przyklad z bthome.io/format) ---------------------------------------
ok(B.parse_bthome(bytes.fromhex("4002C40903BF13")) == {"temperature": 25.0, "humidity": 50.55}, B.parse_bthome(bytes.fromhex("4002C40903BF13")))
door = bytes.fromhex("44" "0007" "0164" "05100E00" "2D01" "3F0000")        # Shelly BLU Door/Window: pid, bateria, jasnosc, otwarte, kat
ok(B.parse_bthome(door) == {"_pid": 7, "battery": 100, "illuminance": 36.0, "contact": True, "rotation": 0.0}, B.parse_bthome(door))
ok(B.parse_bthome(bytes.fromhex("4400010164" "3A01"))["button"] == "press" and B.parse_bthome(bytes.fromhex("44" "3A04"))["button"] == "long", "przycisk")
ok(B.parse_bthome(bytes.fromhex("44" "3A00" "3A02"))["button"] == "double", "dwa przyciski: drugi podwojnie")
ok(B.parse_bthome(bytes.fromhex("4102C409")) == {"_encrypted": True} and B.parse_bthome(b"\x20\x01") is None and B.parse_bthome(b"") is None, "szyfrowany / v1 / pusty")
ok(B.parse_bthome(bytes.fromhex("4002C4")) == {} and B.parse_bthome(bytes.fromhex("40FF0102C409")) == {}, "uciety albo nieznany obiekt: bez zgadywania")
ok(B.parse_bthome(bytes.fromhex("4045EAFF")) == {"temperature": -2.2}, "temperatura ujemna, 0,1 stopnia")
ok(B.parse_bthome(bytes.fromhex("40" "2101" "2000"))["motion"] is True, "ruch i brak wody")
atc = bytes.fromhex("A4C138112233" "00EA" "2D" "57" "0BB8" "01")
ok(B.parse_atc(atc) == {"temperature": 23.4, "humidity": 45, "battery": 87}, B.parse_atc(atc))
pvvx = bytes.fromhex("332211" "38C1A4") + (2215).to_bytes(2, "little") + (4830).to_bytes(2, "little") + b"\xB8\x0B" + bytes([91, 5, 0])
ok(B.parse_atc(pvvx) == {"temperature": 22.15, "humidity": 48.3, "battery": 91}, B.parse_atc(pvvx))
ok(B.kind_of({"icon": "phone"})[0] == "phone" and B.kind_of({"class": 0x240404})[0] == "audio" and B.kind_of({"name": "OnePlus Watch 3"})[0] == "watch"
   and B.kind_of({"service": {B.UUID_BTHOME: b""}})[0] == "sensor", "rodzaj urzadzenia")
e = lambda n: OSError(n, "x")  # noqa: E731
ok([B.probe_result(x) for x in (None, e(errno.ECONNREFUSED), e(errno.EHOSTDOWN), TimeoutError(), e(errno.EHOSTUNREACH), e(errno.EBUSY))]
   == ["here", "here", "gone", "gone", "error", "error"], "wynik probki: odmowa = telefon jest, brak karty = nie wiadomo")


# --- obecnosc --------------------------------------------------------------------------------------
async def presence_test():
    d = Path(tempfile.mkdtemp())
    res = {}
    asked = []

    def bt(mac):
        asked.append(mac)
        return res.get(mac, "gone")
    PH, WA = "AA:BB:CC:DD:EE:01", "AA:BB:CC:DD:EE:02"
    cfg = dict(P.PRESENCE_DEFAULTS, bt_phones=[f"Telefon|{PH}"], bt_watches=[f"Zegarek|{WA}"], away_minutes=10,
               schedule=["1-7 00:00-23:59|Praca"])
    p = P.Presence(cfg, bt=bt, state_file=d / "presence.json")
    ok(P.parse_schedule(cfg["schedule"])[0]["name"] == "Praca" and P.schedule_text(P.parse_schedule(["1-5 08:00-16:00|Praca"])[0]) == "1-5 08:00-16:00|Praca", "okno z nazwa")
    t0 = time.time()
    res[PH] = "here"
    await p.probe_bt(force=True)
    st = p.evaluate(t0)
    ok(st["home"] and "Bluetooth" in st["reasons"][0] and set(asked) == {PH, WA}, st)
    asked.clear()
    await p.probe_bt()
    ok(asked == [WA] or asked == [], "telefon w domu: rzadsze pytania")
    # telefon znika -> po 10 min nikogo; godzina wyjscia = ostatni znak
    res[PH] = "gone"
    p.bt_seen[PH.lower()].update(ts=t0 - 3700, res="gone")
    p.last_sign = t0 - 3700
    st = p.evaluate(t0)
    ok(not st["home"] and abs(st["left_at"] - (t0 - 3700)) < 3 and p.window == "Praca", (st, p.window))
    saved = json.loads((d / "presence.json").read_text())
    ok(saved["home"] is False, saved)
    # restart uslugi w czasie nieobecnosci: dalej nikogo, bez falszywego "witaj"
    p2 = P.Presence(cfg, bt=bt, state_file=d / "presence.json")
    st = p2.evaluate(time.time())
    ok(st["home"] is False and abs(p2.left_at - p.left_at) < 2, st)
    # powrot: ile go nie bylo i z ktorego okna
    res[PH] = "here"
    await p2.probe_bt(force=True)
    st = p2.evaluate(time.time())
    ok(st["home"] and 60 <= p2.last_away["minutes"] <= 63 and p2.last_away["window"] == "Praca", p2.last_away)
    # przerwa miedzy powitaniami, osobno dla kazdego urzadzenia
    ok(p2.last_away["gap"] == 30 and p2.last_away["gap_ok"] and "quiet" not in st, ("telefon: domyslnie po 30 min", p2.last_away))
    ok(P.parse_gaps([f"{PH}|45", "zle|5", f"{WA}|x", f"{WA}|99999"]) == {PH.lower(): 45, WA.lower(): 1440}, "zapis przerw")

    async def trip(minutes, gaps, who=PH, wifi=False):
        c = dict(cfg, schedule=[], greet_gap=gaps, phones=[f"Wifi|{WI}"] if wifi else [])
        q = P.Presence(c, bt=bt)
        q.started = q.last_sign = time.time() - minutes * 60
        for m in (PH, WI):
            q.bt_seen[m.lower()] = {"ts": time.time() - minutes * 60, "res": "gone", "at": 0}
        q.bt_seen[WA.lower()] = {"ts": time.time() - 5 * 3600, "res": "gone", "at": 0}
        ok(not q.evaluate()["home"], "wyszedl")
        q.changed_at -= 1
        res.update({PH: "gone", WA: "gone"})
        res[who] = "here"
        await q.probe_bt(force=True)
        if wifi:
            q.seen[WI.lower()] = {"ts": time.time(), "ip": ""}
        s = q.evaluate()
        ok(s["home"], s)
        return q, s
    WI = "AA:BB:CC:DD:EE:03"
    q, s = await trip(18, [])
    ok(s.get("quiet") and not q.last_away["gap_ok"] and q.last_away["minutes"] == 18, ("krotkie wyjscie: bez powitania", q.last_away))
    ok(q.evaluate().get("quiet"), "cisza trwa do nastepnego wyjscia")
    q, s = await trip(18, [f"{PH}|15"])
    ok(not s.get("quiet") and q.last_away["gap_ok"], "wlasna przerwa 15 min")
    q, s = await trip(40, [f"{WI}|60"], wifi=True)
    ok(s.get("quiet") and q.last_away["gap"] == 60, ("ten sam telefon w Wi-Fi i Bluetooth: dluzsza przerwa", q.last_away))
    q, s = await trip(120, [], who=WA)
    ok(s.get("quiet") and q.last_away["gap"] == 180, ("zegarek ma wlasna przerwe", q.last_away))
    res.update({PH: "gone", WA: "gone"})
    # Bluetooth nie dziala: to nie jest dowod nieobecnosci
    cfg2 = dict(cfg, schedule=[])
    p3 = P.Presence(cfg2, bt=bt)
    p3.started -= 7200
    p3.bt_seen[PH.lower()] = {"ts": time.time() - 7200, "res": "error", "at": 0}
    ok(p3.evaluate()["home"], "blad karty Bluetooth nie znaczy, ze nikogo nie ma")
    p3.bt_seen[PH.lower()]["res"] = "gone"
    ok(not p3.evaluate()["home"], "brak odpowiedzi przez dluzszy czas = nikogo")
    # zegarek: zostawiony w domu nic nie mowi, wraca po 3 h -> znak powrotu
    now = time.time()
    p3.bt_seen[WA.lower()] = {"ts": now - 600, "res": "here", "at": 0}
    res[WA] = "here"
    res[PH] = "gone"
    await p3.probe_bt(force=True)
    ok(not p3.evaluate()["home"], "zegarek widziany 10 min temu (lezy w domu) to nie znak powrotu")
    p3.bt_seen[WA.lower()].update(ts=now - 4 * 3600, res="gone")
    await p3.probe_bt(force=True)
    st = p3.evaluate()
    ok(st["home"] and "zegarek" in st["reasons"][0], st)
    p4 = P.Presence(dict(P.PRESENCE_DEFAULTS, schedule=["1-7 00:00-23:59"]), motion=lambda: ["Radar"])
    ok(p4.evaluate()["home"] and "Radar" in p4.state["reasons"][0], "czujnik obecnosci w pokoju")


# --- udawany BlueZ na prawdziwej szynie ----------------------------------------------------------------
def prune_test():
    """Staly nasluch: telefony z okolicy zmieniaja adres losowy, lista nie rosnie bez konca."""
    class Sens:
        cfg = {"ble:A4:C1:38:00:00:01": {"added": True}}

        def added(self, _):
            return list(self.cfg)
    bt = B.Bluetooth({}, Sens())
    bt._merge("/org/bluez/hci0/dev_A4_C1_38_00_00_01", {"RSSI": -60})
    bt._merge("/org/bluez/hci0/dev_00_11_22_33_44_55", {"Paired": True, "Name": "Glosnik"})
    for i in range(3000):
        bt._merge(f"/org/bluez/hci0/dev_5A_00_00_00_{i // 256:02X}_{i % 256:02X}", {"RSSI": -80})
    ok(len(bt.devices) <= B.KEEP_DEVICES + 1, ("lista urzadzen ograniczona", len(bt.devices)))
    ok("A4:C1:38:00:00:01" in bt.devices and "00:11:22:33:44:55" in bt.devices, "dodany czujnik i sparowany glosnik zostaja")
    ok(f"5A:00:00:00:{2999 // 256:02X}:{2999 % 256:02X}" in bt.devices, "ostatnio slyszane zostaja")


prune_test()


async def no_library_test():
    """Instalacja bez dbus-fast (wolny internet, 2026-12-22): panel dostaje czytelny powod zamiast bledu importu."""
    old = {k: sys.modules.pop(k) for k in list(sys.modules) if k.split(".")[0] == "dbus_fast"}
    sys.modules["dbus_fast"] = None
    try:
        bt = B.Bluetooth({})
        try:
            await bt.scan(0.01)
            ok(False, "skan bez biblioteki powinien zglosic problem")
        except B.BluetoothError as exc:
            ok("dbus-fast" in str(exc) and "hubctl update" in str(exc), ("czytelny powod", exc))
        ok(not bt.status()["powered"] and "dbus-fast" in bt.status()["problem"], bt.status())
    finally:
        del sys.modules["dbus_fast"]
        sys.modules.update(old)


asyncio.run(no_library_test())


async def bus_test():
    exe = shutil.which("dbus-daemon")
    try:
        import dbus_fast  # noqa: F401
    except ImportError:
        exe = None
    if not exe:
        print("pominiete: brak dbus-daemon albo dbus-fast")
        return
    from dbus_fast import DBusError, Variant
    from dbus_fast.aio import MessageBus
    from dbus_fast.service import PropertyAccess, ServiceInterface, dbus_property, method, signal
    d = Path(tempfile.mkdtemp())
    (d / "bus.conf").write_text(f'''<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN" "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig><type>session</type><listen>unix:path={d}/bus</listen><policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>''')
    proc = subprocess.Popen([exe, f"--config-file={d}/bus.conf", "--nofork"], stderr=subprocess.DEVNULL)
    addr = f"unix:path={d}/bus"
    try:
        for _ in range(50):
            if (d / "bus").exists():
                break
            await asyncio.sleep(0.05)
        calls = []

        class Adapter(ServiceInterface):
            def __init__(self):
                super().__init__("org.bluez.Adapter1")
                self.powered = False
                self.broken = False

            @dbus_property()
            def Powered(self) -> "b":
                return self.powered

            @Powered.setter
            def Powered(self, v: "b"):
                if self.broken:
                    raise DBusError("org.bluez.Error.Failed", "Failed")
                self.powered = v

            @method()
            def SetDiscoveryFilter(self, f: "a{sv}"):
                calls.append(("filter", f["Transport"].value))

            @method()
            def StartDiscovery(self):
                calls.append("start")

            @method()
            def StopDiscovery(self):
                calls.append("stop")

            @method()
            def RemoveDevice(self, p: "o"):
                calls.append(("remove", p))

        class Dev(ServiceInterface):
            def __init__(self, props, mac):
                super().__init__("org.bluez.Device1")
                self.p = props
                self.mac = mac

            @dbus_property(access=PropertyAccess.READ)
            def Address(self) -> "s":
                return self.mac

            @dbus_property(access=PropertyAccess.READ)
            def Alias(self) -> "s":
                return self.p.get("Alias", self.mac.replace(":", "-"))

            @dbus_property(access=PropertyAccess.READ)
            def Icon(self) -> "s":
                return self.p.get("Icon", "")

            @dbus_property(access=PropertyAccess.READ)
            def RSSI(self) -> "n":
                return self.p.get("RSSI", -60)

            @dbus_property()
            def Trusted(self) -> "b":
                return self.p.get("Trusted", False)

            @Trusted.setter
            def Trusted(self, v: "b"):
                self.p["Trusted"] = v

            @dbus_property(access=PropertyAccess.READ)
            def ServiceData(self) -> "a{sv}":
                return self.p.get("ServiceData", {})

            @method()
            def Pair(self):
                calls.append("pair")

            @method()
            def Connect(self):
                calls.append("connect")

        class Agents(ServiceInterface):
            def __init__(self):
                super().__init__("org.bluez.AgentManager1")

            @method()
            def RegisterAgent(self, p: "o", cap: "s"):
                calls.append(("agent", cap))

            @method()
            def UnregisterAgent(self, p: "o"):
                calls.append("agent-off")
        srv = await MessageBus(bus_address=addr).connect()
        ad = Adapter()
        srv.export("/org/bluez", Agents())
        srv.export("/org/bluez/hci0", ad)
        usb = Adapter()                           # adapter USB bez sterownika: widoczny, ale nie wlacza sie
        usb.broken = True
        srv.export("/org/bluez/hci1", usb)
        bth = lambda hexs: {B.UUID_BTHOME: Variant("ay", bytes.fromhex(hexs))}  # noqa: E731
        sensor = Dev({"Alias": "SBDW-002C", "ServiceData": bth("4400010164" "2D00")}, "11:22:33:44:55:66")
        srv.export("/org/bluez/hci0/dev_11_22_33_44_55_66", sensor)
        spk = Dev({"Alias": "JBL Flip", "Icon": "audio-headset"}, "11:22:33:44:55:77")
        srv.export("/org/bluez/hci0/dev_11_22_33_44_55_77", spk)
        await srv.request_name("org.bluez")

        sens = S.Sensors(d / "sensors.json")
        events, found = [], []
        sens.on_event = lambda sid, m, v, old: events.append((sid, m, v))
        bt = B.Bluetooth({}, sens, bus_address=addr)
        bt.on_found = lambda mac, dd: found.append(mac)
        ok(bt.want() == "", "bez czujnikow: zadnego nasluchu w tle")
        rows = await bt.scan(0.3)
        ok(ad.powered and ("filter", "auto") in calls and "start" in calls and calls[-1] == "stop", calls)
        by = {r["mac"]: r for r in rows}
        ok(by["11:22:33:44:55:66"]["kind"] == "sensor" and by["11:22:33:44:55:66"]["values"] == {"battery": 100, "contact": False} and not by["11:22:33:44:55:66"]["added"], by)
        ok(by["11:22:33:44:55:77"]["name"] == "JBL Flip" and by["11:22:33:44:55:77"]["kind"] == "audio" and found == ["11:22:33:44:55:66"], (by, found))
        # dodany czujnik: nasluch BLE w tle i zdarzenia
        sid = "ble:11:22:33:44:55:66"
        sens.set(sid, {"added": True, "name": "Okno kuchnia"})
        ok(bt.want() == "le", "czujnik dodany: nasluch BLE")
        await bt.apply()
        ok(calls[-2:] == [("filter", "le"), "start"], calls[-3:])

        async def adv(hexs):
            sensor.p["ServiceData"] = bth(hexs)
            sensor.emit_properties_changed({"ServiceData": sensor.p["ServiceData"], "RSSI": -55})
            await asyncio.sleep(0.15)
        await adv("4400020164" "2D01")
        ok(sens.get(sid, "contact") is True and (sid, "contact", True) in events and sens.list()[0]["text"]["contact"] == "otwarte" and sens.list()[0]["name"] == "Okno kuchnia", (sens.list(), events))
        events.clear()
        await adv("440003" "3A01")
        await adv("440003" "3A01")
        await adv("440004" "3A01")
        ok([x[2] for x in events if x[1] == "button"] == ["press", "press"], ("powtorzony pakiet to jedno nacisniecie", events))
        # glosnik: parowanie, zaufanie, polaczenie; agent tylko na czas parowania
        calls.clear()
        r = await bt.audio("11:22:33:44:55:77", "connect")
        ok(r["connected"] and calls == [("agent", "NoInputNoOutput"), "pair", "agent-off", "connect"] and spk.p["Trusted"], calls)
        await bt.audio("11:22:33:44:55:77", "forget")
        ok(calls[-1] == ("remove", "/org/bluez/hci0/dev_11_22_33_44_55_77"), calls)
        b3 = B.Bluetooth({"adapter": "hci1"}, sens, bus_address=addr)
        ok(await b3.connect() and b3.status()["adapter"] == "hci0" and not b3.problem, ("zepsuty adapter USB -> wbudowany", b3.status()))
        b3.close()
        # usluga Bluetooth pada: czytelny powod, bez wyjatku w petli
        bt.close()
        bt2 = B.Bluetooth({}, sens, bus_address=f"unix:path={d}/nie-ma")
        ok(await bt2.connect() is False and "Bluetooth" in bt2.problem, bt2.problem)
        try:
            await bt2.scan(0.1)
            ok(False, "skan bez Bluetooth")
        except B.BluetoothError as exc:
            ok("Bluetooth" in str(exc), exc)
        srv.disconnect()
    finally:
        proc.terminate()


asyncio.run(presence_test())
asyncio.run(bus_test())
print(f"TEST BLUETOOTH OK: {N} sprawdzen")
