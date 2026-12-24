"""Urzadzenia LAN bez Tuya (lan_devices.py): Shelly Gen1/Gen3 (HTTP, haslo Digest SHA-256), WLED, Tasmota, WiZ (UDP) na
udawanych serwerach; skaner (scanner.py), automatyczne dodawanie, zmiana adresu IP, pomiar pradu w bazie, API panelu."""
import asyncio, hashlib, json, re, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "app"))
import panel_demo  # noqa: E402
from domhub.devices import lan as L  # noqa: E402
from domhub.devices import scanner  # noqa: E402
from aiohttp import ClientSession, web  # noqa: E402

N = 0


def ok(cond, msg):
    global N
    if not cond:
        raise AssertionError(msg)
    N += 1


async def serve(routes, port=0):
    app = web.Application()
    app.add_routes(routes)
    r = web.AppRunner(app)
    await r.setup()
    s = web.TCPSite(r, "127.0.0.1", port)
    await s.start()
    return r, f"127.0.0.1:{s._server.sockets[0].getsockname()[1]}"


class Shelly3:
    """Gen3: gniazdko z pomiarem (switch:0) i zarowka RGBCCT (rgbcct:0); opcjonalne haslo (Digest SHA-256)."""

    def __init__(self, comp, password="", mac="AABBCCDDEEFF"):
        self.comp, self.password, self.mac, self.calls, self.down = comp, password, mac, [], 0
        self.st = {"output": False, "apower": 0.0, "voltage": 231.0, "current": 0.0} if comp == "switch:0" else \
            {"output": True, "mode": "cct", "ct": 2700, "rgb": [255, 0, 0], "brightness": 40, "apower": 6.1}

    def auth(self, req):
        if not self.password:
            return None
        h = req.headers.get("Authorization", "")
        sha = lambda s: hashlib.sha256(s.encode()).hexdigest()  # noqa: E731
        p = {k: v.strip('"') for k, v in re.findall(r'(\w+)=("[^"]*"|[^,\s]+)', h)}
        if h.startswith("Digest"):
            want = sha(f"{sha('admin:shelly:' + self.password)}:{p['nonce']}:{p['nc']}:{p['cnonce']}:auth:{sha(req.method + ':' + p['uri'])}")
            if p["response"] == want and p["uri"] == req.path_qs:
                return None
        return web.Response(status=401, headers={"WWW-Authenticate": 'Digest qop="auth", realm="shelly", nonce="60dc2c69", algorithm=SHA-256'})

    def routes(self):
        async def info(_):
            return web.json_response({"name": None, "id": "shellytest-" + self.mac.lower(), "mac": self.mac, "gen": 3, "app": "PlugSG3" if self.comp == "switch:0" else "MultiColorBulbG3",
                                      "auth_en": bool(self.password)})

        async def rpc(req):
            if self.down > 0:                       # zgubione polaczenie
                self.down -= 1
                req.transport.close()
                return web.Response()
            a = self.auth(req)
            if a:
                return a
            m = req.match_info["m"]
            if m == "Shelly.GetConfig":
                return web.json_response({self.comp: {"name": "Pralka"}, "sys": {}})
            if m == "Shelly.GetStatus":
                return web.json_response({self.comp: dict(self.st, id=0), "sys": {"mac": self.mac}, "wifi": {}, "temperature:100": {"tC": 21.4}})
            body = await req.json()
            self.calls.append((m, body))
            if "on" in body:
                self.st["output"] = body["on"]
                if self.comp == "switch:0":
                    self.st["apower"] = 512.5 if body["on"] else 0.0
            for k in ("brightness", "ct", "rgb", "mode"):
                if k in body:
                    self.st[k] = body[k]
            return web.json_response({"was_on": False})
        return [web.get("/shelly", info), web.route("*", "/rpc/{m}", rpc)]


async def drivers():
    # --- Shelly Gen3 gniazdko z haslem
    s = Shelly3("switch:0", "tajne")
    r1, host = await serve(s.routes())
    run = asyncio.get_running_loop().run_in_executor
    info = await run(None, L.identify, host)
    ok(info["driver"] == "shelly" and info["gen"] == 3 and info["auth"] and info["id"] == "shelly_aabbccddeeff", info)
    d = L.ShellyDevice({"id": info["id"], "native": info["native"], "host": host, "gen": 3, "name": "Shelly"})
    await run(None, d.poll)
    ok(not d.online and "hasła" in d.error, d.error)
    d = L.ShellyDevice({"id": info["id"], "native": info["native"], "host": host, "gen": 3, "name": "Shelly", "password": "tajne"})
    await run(None, d.poll)
    e = d.entities()[0]
    ok(d.online and e["kind"] == "switch" and e["on"] is False and e["name"] == "Pralka", (d.error, e))
    await run(None, d.write, d.command(e["id"], on=True))
    ok(s.calls == [("Switch.Set", {"id": 0, "on": True})] and d.entities()[0]["on"], s.calls)
    await run(None, d.poll)
    rd = d.readings()[0]
    ok(rd.ok and rd.power_w == 512.5 and rd.uid == "shelly:shellytest-aabbccddeeff:switch:0" and rd.name == "Pralka" and d.sensor_data[""]["temperature"] == 21.4, rd)
    s.down = 1
    await run(None, d.poll)
    ok(d.online and d.fresh, "zgubione jedno polaczenie: druga proba od razu, bez 'offline'")
    s.down = 1
    await run(None, d.write, d.command(e["id"], on=False))
    ok(s.st["output"] is False, "polecenie ponowione po zgubionym polaczeniu")
    await r1.cleanup()
    await run(None, d.poll)
    ok(d.online and not d.readings()[0].ok, "jeden nieudany odczyt: jeszcze 'online', ale pomiar nie jest zmyslany")
    await run(None, d.poll)
    ok(not d.online, "dwa nieudane odczyty = nie odpowiada")

    # --- Shelly Multicolor Bulb Gen3 (RGBCCT)
    b = Shelly3("rgbcct:0", mac="112233445566")
    r2, host = await serve(b.routes())
    info = await run(None, L.identify, host)
    d = L.ShellyDevice({"id": info["id"], "native": info["native"], "host": host, "gen": 3, "name": "Lampa"})
    await run(None, d.poll)
    e = d.entities()[0]
    ok(e["kind"] == "bulb" and e["caps"] == ["brightness", "temp", "color"] and e["brightness"] == 40 and e["temp"] == 0 and e["mode"] == "white", e)
    await run(None, d.write, d.command(e["id"], temp=100, brightness=80))
    ok(b.calls[-1] == ("RGBCCT.Set", {"id": 0, "on": True, "brightness": 80, "ct": 6500, "mode": "cct"}), b.calls[-1])
    await run(None, d.write, d.command(e["id"], color="#00ff80"))
    ok(b.calls[-1] == ("RGBCCT.Set", {"id": 0, "on": True, "rgb": [0, 255, 128], "mode": "rgb"}), b.calls[-1])
    await run(None, d.poll)
    ok(d.entities()[0]["mode"] == "colour" and d.entities()[0]["color"] == "#00ff80", d.entities()[0])
    await r2.cleanup()

    # --- Shelly Gen1: zarowka z kolorem i przekaznik z miernikiem
    g1 = {"q": [], "light": {"ison": True, "mode": "white", "red": 0, "green": 0, "blue": 0, "gain": 30, "brightness": 55, "temp": 4600}}

    async def g1_light(req):
        g1["q"].append(dict(req.query))
        return web.json_response({})
    r3, host = await serve([web.get("/shelly", lambda _: web.json_response({"type": "SHCB-1", "mac": "A1B2C3D4E5F6", "auth": False})),
                            web.get("/status", lambda _: web.json_response({"lights": [g1["light"]], "meters": [{"power": 9.0}]})), web.get("/light/0", g1_light)])
    info = await run(None, L.identify, host)
    ok(info["gen"] == 1 and info["id"] == "shelly_a1b2c3d4e5f6", info)
    d = L.ShellyDevice(dict(info, host=host))
    await run(None, d.poll)
    e = d.entities()[0]
    ok(e["brightness"] == 55 and e["temp"] == 50 and d.readings()[0].uid == "shelly:a1b2c3d4e5f6:meter0", (e, d.readings()))
    await run(None, d.write, d.command(e["id"], color="#ff0000", brightness=70))
    ok(g1["q"][-1] == {"turn": "on", "mode": "color", "red": "255", "green": "0", "blue": "0", "white": "0", "gain": "70"}, g1["q"][-1])
    await run(None, d.write, d.command(e["id"], temp=0))
    ok(g1["q"][-1] == {"turn": "on", "mode": "white", "temp": "2700"}, g1["q"][-1])
    await r3.cleanup()

    # --- WLED
    w = {"on": True, "bri": 128, "seg": [{"id": 0, "col": [[0, 0, 128]]}]}

    async def wset(req):
        w.setdefault("posts", []).append(await req.json())
        return web.json_response({"success": True})
    r4, host = await serve([web.get("/json/info", lambda _: web.json_response({"name": "Listwa TV", "mac": "aa11bb22cc33", "ver": "0.15", "leds": {}})),
                            web.get("/json/si", lambda _: web.json_response({"state": w, "info": {}})), web.post("/json/state", wset)])
    info = await run(None, L.identify, host)
    d = L.WledDevice(dict(info, host=host))
    await run(None, d.poll)
    e = d.entities()[0]
    ok(info["driver"] == "wled" and e["name"] == "Listwa TV" and e["brightness"] == 50 and e["color"] == "#0000ff", (info, e))
    await run(None, d.write, d.command(e["id"], color="#ff8000", brightness=100))
    ok(w["posts"][-1] == {"on": True, "bri": 255, "seg": [{"id": 0, "fx": 0, "col": [[255, 128, 0]]}]}, w["posts"][-1])
    await r4.cleanup()

    # --- Tasmota: gniazdko z pomiarem
    t = {"POWER": "OFF", "cmds": []}

    async def cm(req):
        c = req.query["cmnd"]
        t["cmds"].append(c)
        if c == "Status 0":
            return web.json_response({"Status": {"DeviceName": "Router", "FriendlyName": ["Router"], "Topic": "t1"}, "StatusNET": {"Mac": "24:62:AB:00:11:22"},
                                      "StatusSTS": {"POWER": t["POWER"]}, "StatusSNS": {"ENERGY": {"Power": 11, "Voltage": 229}, "AM2301": {"Temperature": 22.5, "Humidity": 41}}})
        t["POWER"] = c.split()[1]
        return web.json_response({"POWER": t["POWER"]})
    r5, host = await serve([web.get("/cm", cm)])
    info = await run(None, L.identify, host)
    d = L.TasmotaDevice(dict(info, host=host))
    await run(None, d.poll)
    ok(info["driver"] == "tasmota" and info["mac"] == "2462ab001122" and d.readings()[0].power_w == 11 and d.sensor_data[""] == {"temperature": 22.5, "humidity": 41}, (info, d.readings(), d.sensor_data))
    await run(None, d.write, d.command(d.id, on=True))
    ok(t["cmds"][-1] == "Power ON" and d.entities()[0]["on"], t["cmds"])
    await r5.cleanup()

    # --- WiZ po UDP
    wz = {"state": False, "dimming": 60, "temp": 2700, "got": []}

    class P(asyncio.DatagramProtocol):
        def connection_made(self, tr):
            self.tr = tr

        def datagram_received(self, data, addr):
            j = json.loads(data)
            wz["got"].append(j)
            if j["method"] == "getSystemConfig":
                res = {"mac": "a8bb50000001", "moduleName": "ESP01_SHRGB_03"}
            elif j["method"] == "getPilot":
                res = {"mac": "a8bb50000001", "state": wz["state"], "sceneId": 0, "temp": wz["temp"], "dimming": wz["dimming"]}
            else:
                wz.update(j["params"])
                res = {"success": True}
            self.tr.sendto(json.dumps({"method": j["method"], "env": "pro", "result": res}).encode(), addr)
    tr, _ = await asyncio.get_running_loop().create_datagram_endpoint(P, local_addr=("127.0.0.1", 0))
    host = f"127.0.0.1:{tr.get_extra_info('sockname')[1]}"
    info = await run(None, lambda: L.identify(host, http=False))
    d = L.WizDevice(dict(info, host=host))
    await run(None, d.poll)
    e = d.entities()[0]
    ok(info["driver"] == "wiz" and e["kind"] == "bulb" and "color" in e["caps"] and not e["on"] and e["brightness"] == 60, (info, e))
    await run(None, d.write, d.command(e["id"], brightness=5, temp=100))
    ok(wz["got"][-1]["params"] == {"state": True, "temp": 6500, "dimming": 10}, wz["got"][-1])
    tr.close()
    ok(await run(None, lambda: L.identify("127.0.0.1:9", timeout=0.3)) is None, "pusty adres: nic")
    for bad in ("8.8.8.8", "http://x", "a b", "192.168.1.999", ""):
        try:
            L.valid_host(bad)
            ok(False, f"powinien odrzucic {bad}")
        except ValueError:
            ok(True, bad)
    ok(L.valid_host("192.168.1.50") == "192.168.1.50" and L.valid_host("shelly-abc.local") == "shelly-abc.local", "dobre adresy")


async def hub_side():
    h, runner, d = await panel_demo.start(18645, days=1)
    base = "http://127.0.0.1:18645"
    s = Shelly3("switch:0")
    rs, host = await serve(s.routes())
    async with ClientSession() as cs:
        async def call(m, p, body=None):
            async with cs.request(m, base + p, json=body) as r:
                return r.status, await r.json()
        # reczne dodanie po adresie
        st, res = await call("POST", "/api/lan/add", {"host": host, "name": "PRALKA", "room": "Łazienka"})
        ok(st == 200 and res["ok"] and res["id"] == "shelly_aabbccddeeff", res)
        st, state = await call("GET", "/api/state")
        e = next(x for x in state["devices"] if x["id"] == "shelly_aabbccddeeff")
        ok(e["name"] == "PRALKA" and e["room"] == "Łazienka" and e["brand"] == "Shelly" and e["protect"] == "confirm", e)
        st, res = await call("POST", "/api/device/shelly_aabbccddeeff", {"on": True})
        ok(res["ok"] and s.st["output"], res)
        await h.devices.poll_all()
        await h.energy.tick(time.time())
        lv = h.energy.live["shelly:shellytest-aabbccddeeff:switch:0"]
        ok(lv["power_w"] == 512.5, "pomiar Shelly w kolektorze pradu (jedno polaczenie)")
        e = next(x for x in h.catalog.entities() if x["id"] == "shelly_aabbccddeeff")
        ok(e["power_w"] == 512.5 and e["uid"].startswith("shelly:"), e)
        ok(h.state()["status"]["items"][1]["short"].startswith("Razem"), "pasek stanu: nie tylko Tuya")
        h.feed.from_devices()
        ok(any(x["values"].get("temperature") == 21.4 for x in h.sensors.list()), "czujnik temperatury z Shelly")
        ok(not any(r[0]["id"] == "shelly_aabbccddeeff" for r in h.est_source.device_rows()), "gniazdko z licznikiem nie jest szacowane")
        # zapis i ponowne wczytanie
        ok(oct((d / "lan_devices.json").stat().st_mode)[-3:] == "600", "plik z haslami tylko dla uzytkownika")
        h.devices.load()
        ok("shelly_aabbccddeeff" in h.devices.devices and len(h.devices.devices) == 8, "po wczytaniu od nowa jest")
        await h.devices.poll_all()
        # skaner: to samo id pod nowym adresem -> nowy adres, bez dubla
        rs2, host2 = await serve(s.routes())
        await h.lan.scanner.check(host2)
        ok(h.devices.devices["shelly_aabbccddeeff"].host == host2 and h.devices.lan.find("shelly_aabbccddeeff")["host"] == host2, "nowy adres IP")
        # nowe Shelly z mDNS dodaje sie samo
        h.lan.scanner.cfg["auto_add"] = ["shelly"]        # panel_demo ma [energy.shelly] enabled = false
        s2 = Shelly3("rgbcct:0", mac="112233445566")
        rs3, host3 = await serve(s2.routes())
        await h.lan.scanner.check(host3)
        ok("shelly_112233445566" in h.devices.devices and "Dodano" in h.flash["text"], h.flash)
        # usuniete nie wraca samo
        st, res = await call("POST", "/api/lan/remove", {"id": "shelly_112233445566"})
        ok(res["ok"] and "shelly_112233445566" not in h.devices.devices, res)
        h.lan.told.clear()
        await h.lan.scanner.check(host3)
        ok("shelly_112233445566" not in h.devices.devices, "usuniete przez uzytkownika nie dodaje sie samo")
        # z haslem: panel pyta o haslo
        s3 = Shelly3("switch:0", "abc", mac="0000000000AA")
        rs4, host4 = await serve(s3.routes())
        st, res = await call("POST", "/api/lan/add", {"host": host4})
        ok(st == 401 and res["need_password"], res)
        st, res = await call("POST", "/api/lan/add", {"host": host4, "password": "zle"})
        ok(not res["ok"] and "shelly_0000000000aa" not in h.devices.devices, res)
        st, res = await call("POST", "/api/lan/add", {"host": host4, "password": "abc"})
        ok(res["ok"], res)
        st, res = await call("POST", "/api/lan/add", {"host": "8.8.8.8"})
        ok(st == 400, res)
        # skan: tabela ARP, port 80, mDNS, Tuya nieznana
        h.ip = "192.168.1.10"
        nb = h.presence.nb
        nb.rows = [{"ip": "192.168.1.1", "mac": "a4:aa:aa:00:00:01", "state": "REACHABLE"}, {"ip": "192.168.1.30", "mac": "da:a1:19:00:00:01", "state": "STALE"},
                   {"ip": "192.168.1.40", "mac": "a4:aa:aa:00:00:40", "state": "REACHABLE"}]
        sc = h.lan.scanner
        sc.scan_wait = 0.01

        async def none():
            return {}

        async def nowiz():
            return []

        async def web80(ips):
            return [i for i in ips if i == "192.168.1.40"]

        async def check(ip, password="", **kw):
            sc.known[ip] = {"driver": "wled", "id": "wled_x", "name": "Listwa", "model": "WLED", "auth": False, "tried": 0}
        real = sc.check
        sc.ssdp, sc.wiz, sc.port80, sc.check = none, nowiz, web80, check
        sc.heard("192.168.1.50", "_googlecast._tcp.local.", "Telewizor salon._googlecast._tcp.local.")
        res = await sc.scan({}, {}, {"bf_obce_123456": {"ip": "192.168.1.60", "version": "3.5"}})
        by = {r["ip"]: r for r in res["rows"]}
        ok(by["192.168.1.40"]["state"] == "new" and res["rows"][0]["ip"] == "192.168.1.40", res["rows"])
        ok(by["192.168.1.60"]["state"] == "tuya_new" and "Smart Life" in by["192.168.1.60"]["desc"], by["192.168.1.60"])
        ok(by["192.168.1.50"]["name"] == "Telewizor salon" and by["192.168.1.1"]["icon"] == "📡" and by["192.168.1.30"]["icon"] == "📱", by)
        ok(set(nb.poked) <= set(scanner.presence.subnet_hosts("192.168.1.10")), "szturchana tylko wlasna podsiec")
        sc.check = real
        st, view = await call("GET", "/api/scan")
        ok(view["ok"] and len(view["net"]["rows"]) == 5 and view["bt"]["enabled"] is False, view["bt"])
        # nie odpowiada -> szukanie po MAC (router dal nowy adres)
        dev = h.devices.devices["shelly_aabbccddeeff"]
        nb.rows = [{"ip": "192.168.1.77", "mac": "aa:bb:cc:dd:ee:ff", "state": "REACHABLE"}]
        seen = []

        async def check2(ip, *a, **k):
            seen.append(ip)
        sc.check = check2
        await h.lan.seek([dev])
        ok(seen == ["192.168.1.77"], seen)
        for r in (rs, rs2, rs3, rs4):
            await r.cleanup()
    await runner.cleanup()


asyncio.run(drivers())
asyncio.run(hub_side())
print(f"TEST URZADZEN LAN OK: {N} sprawdzen")
