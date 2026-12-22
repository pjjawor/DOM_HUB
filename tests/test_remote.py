"""Dostep zdalny: osobny port HTTPS z logowaniem, kiosk bez hasla, lista sieci, blokada po zlych haslach,
ciasteczko HttpOnly/Secure/SameSite, Origin (CSRF i WebSocket), tokeny API, wylogowanie, naglowki."""
import asyncio
import time, json, shutil, ssl, subprocess, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import panel_demo  # noqa: E402
import remote  # noqa: E402
import hub  # noqa: E402

N = 0


def ok(cond, msg):
    global N
    if not cond:
        raise AssertionError(msg)
    N += 1


# --- czesci bez sieci ---------------------------------------------------------------------
h1 = remote.hash_password("bardzo-dlugie-haslo")
ok(h1.startswith("scrypt$16384$8$1$") and remote.verify_password("bardzo-dlugie-haslo", h1), h1[:30])
ok(not remote.verify_password("bardzo-dlugie-hasl0", h1) and not remote.verify_password("x", "zle"), "zle haslo")
ok(remote.hash_password("bardzo-dlugie-haslo") != h1, "sol losowa")
try:
    remote.hash_password("krotkie")
    ok(False, "za krotkie haslo")
except ValueError:
    ok(True, "")
nets = remote.REMOTE_DEFAULTS["allow"]
ok(remote.ip_allowed("192.168.1.20", nets) and remote.ip_allowed("100.101.102.103", nets) and remote.ip_allowed("::1", nets)
   and remote.ip_allowed("::ffff:192.168.1.5", nets), "siec domowa, Tailscale, loopback")
ok(not remote.ip_allowed("8.8.8.8", nets) and not remote.ip_allowed("2001:db8::1", nets) and not remote.ip_allowed("zly", nets), "internet odrzucony")
lk = remote.Lockout(3, 1)
for _ in range(3):
    lk.failed("1.2.3.4")
ok(lk.blocked("1.2.3.4") > 0 and lk.blocked("5.6.7.8") == 0, "blokada po 3 bledach")
lk.ok("1.2.3.4")
ok(lk.blocked("1.2.3.4") == 0, "reset po udanym logowaniu")


async def main():
    from aiohttp import ClientSession, CookieJar, TCPConnector, WSServerHandshakeError, web
    if not shutil.which("openssl"):
        print("POMINIETO czesc HTTPS: brak openssl")
        return
    tmp = Path(tempfile.mkdtemp(prefix="domhub-remote-"))
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-days", "2",
                    "-nodes", "-subj", "/CN=test", "-addext", "subjectAltName=IP:127.0.0.1",
                    "-keyout", str(tmp / "k.pem"), "-out", str(tmp / "c.pem")], check=True, capture_output=True)
    h, runner, d = await panel_demo.start(18640, days=1)
    h.cfg["remote"].update(enabled=True, port=18641, tls_cert=str(tmp / "c.pem"), tls_key=str(tmp / "k.pem"),
                           password_hash=remote.hash_password("haslo-do-testow-123"), max_failures=3,
                           state_file=str(tmp / "sessions.json"), allow=["10.0.0.0/8"])
    h.remote.__init__(h.cfg["remote"])
    await web.TCPSite(runner, "127.0.0.1", 18641, ssl_context=h.remote.ssl_context()).start()
    R = "https://127.0.0.1:18641"
    sslctx = ssl.create_default_context(cafile=str(tmp / "c.pem"))
    O = {"Origin": R}

    async with ClientSession() as local:
        async with local.get("http://127.0.0.1:18640/api/state") as r:
            ok(r.status == 200, "kiosk (port lokalny) bez hasla")
        async with local.get("http://127.0.0.1:18640/api/whoami") as r:
            ok((await r.json())["local"] is True, "whoami lokalnie")

    async with ClientSession(connector=TCPConnector(ssl=sslctx), cookie_jar=CookieJar(unsafe=True)) as s:  # ciasteczka dla adresu IP
        # 127.0.0.1 jest zawsze dozwolony (loopback), nawet gdy allow ma tylko 10/8
        async with s.get(R + "/api/state") as r:
            ok(r.status == 401 and (await r.json())["login"], "port zdalny wymaga logowania")
        try:
            async with s.ws_connect(R + "/ws/wake"):
                ok(False, "nasluch telefonu bez logowania")
        except WSServerHandshakeError as e:
            ok(e.status == 401, "nasluch telefonu (mikrofon) wymaga logowania")
        async with s.get(R + "/", allow_redirects=False) as r:
            ok(r.status == 302 and r.headers["Location"] == "/login", "strona -> /login")
        async with s.get(R + "/login") as r:
            ok(r.status == 200 and "Zaloguj" in await r.text() and r.headers.get("X-Frame-Options") == "DENY"
               and "frame-ancestors 'none'" in r.headers.get("Content-Security-Policy", ""), "strona logowania i naglowki")
        async with s.get(R + "/static/panel.css") as r:
            ok(r.status == 200, "pliki statyczne publiczne")
        for _ in range(3):
            async with s.post(R + "/api/login", json={"password": "zle-haslo-zle-haslo"}, headers=O) as r:
                ok(r.status == 401, "zle haslo")
        async with s.post(R + "/api/login", json={"password": "haslo-do-testow-123"}, headers=O) as r:
            ok(r.status == 429 and "Za dużo prób" in (await r.json())["error"], "blokada po 3 bledach")
        h.remote.lock.ok("127.0.0.1")
        async with s.post(R + "/api/login", json={"password": "haslo-do-testow-123"}, headers={"Origin": "https://zla.strona"}) as r:
            ok(r.status == 403, "logowanie z obcej strony odrzucone")
        async with s.post(R + "/api/login", json={"password": "haslo-do-testow-123", "name": "Laptop"}, headers=O) as r:
            ok(r.status == 200 and (await r.json())["ok"], "logowanie")
            sc = r.headers.get("Set-Cookie", "")
            ok("HttpOnly" in sc and "Secure" in sc and "SameSite=Lax" in sc and "domhub_s=" in sc and "Max-Age=31536000" in sc, sc)
        ok("domhub_s" not in (tmp / "sessions.json").read_text() and len(json.loads((tmp / "sessions.json").read_text())) == 1,
           "na dysku tylko skrot tokenu")
        async with s.get(R + "/api/state") as r:
            ok(r.status == 200, "po zalogowaniu dziala")
        async with s.get(R + "/api/whoami") as r:
            w = await r.json()
            ok(w["local"] is False and w["name"] == "Laptop", w)
        async with s.post(R + "/api/device/bf_test_room_led", json={"on": True}, headers={"Origin": "https://zla.strona"}) as r:
            ok(r.status == 403, "CSRF: zmiana z obcej strony odrzucona")
        async with s.post(R + "/api/device/bf_test_room_led", json={"on": True}, headers=O) as r:
            ok(r.status == 200 and panel_demo.STATE["bf_test_room_led"]["20"] is True, "sterowanie zdalne")
        t0 = h.presence.last_touch
        for p, b in (("/api/screen", {"action": "wake"}), ("/api/presence/touch", {})):
            async with s.post(R + p, json=b, headers=O) as r:
                ok(r.status == 200 and h.presence.last_touch == t0, ("panel zdalny nie udaje dotyku w domu", p))
        async with ClientSession() as local:
            async with local.post("http://127.0.0.1:18640/api/presence/touch", json={}) as r:
                ok(r.status == 200 and h.presence.last_touch > t0, "dotyk na ekranie DomHuba liczy sie dalej")
        try:
            async with s.ws_connect(R + "/ws", headers={"Origin": "https://zla.strona"}):
                ok(False, "WebSocket z obcej strony")
        except WSServerHandshakeError as e:
            ok(e.status == 403, "WebSocket z obcej strony odrzucony")
        async with s.ws_connect(R + "/ws", headers=O) as ws:
            msg = await ws.receive(timeout=5)
            ok("devices" in json.loads(msg.data), "WebSocket po zalogowaniu")
        try:
            async with s.ws_connect(R + "/ws/wake", headers={"Origin": "https://zla.strona"}):
                ok(False, "nasluch telefonu z obcej strony")
        except WSServerHandshakeError as e:
            ok(e.status == 403, "nasluch telefonu (mikrofon) z obcej strony odrzucony")
        async with s.ws_connect(R + "/ws/wake", headers=O) as ws:
            m = await ws.receive_json(timeout=5)
            ok(m["ev"] in ("ready", "error"), "nasluch telefonu po zalogowaniu")
        # zapamietana przegladarka: termin od OSTATNIEGO uzycia - bliski koniec sam sie przedluza, z nowym ciasteczkiem
        rec = next(iter(h.remote.sessions.data.values()))
        rec["expires"] = int(time.time()) + 3 * 86400
        async with s.get(R + "/api/state") as r:
            sc2 = r.headers.get("Set-Cookie", "")
            ok(r.status == 200 and "Max-Age=31536000" in sc2 and "SameSite=Lax" in sc2, ("przedluzone ciasteczko", sc2))
        ok(rec["expires"] > time.time() + 364 * 86400, "sesja przedluzona o rok od teraz")
        async with s.get(R + "/api/state") as r:
            ok(r.status == 200 and "domhub_s" not in r.headers.get("Set-Cookie", ""), "bez przedluzania przy kazdym zapytaniu")
        old = {"id": "x1", "kind": "session", "name": "stara", "ip": "", "created": int(time.time()) - 29 * 86400,
               "last": 0, "expires": int(time.time()) + 86400}          # sesja sprzed zmiany: bez pola "days"
        h.remote.sessions.data[remote._h("stary-token")] = old
        ok(h.remote.sessions.check("stary-token", "127.0.0.1").get("renewed") and old["expires"] > time.time() + 300 * 86400,
           "stare zapamietane sesje tez sie przedluzaja")
        h.remote.sessions.data.pop(remote._h("stary-token"))
        short = h.remote.sessions.create("session", "bez zapamietania", "", 0.5)
        ok(not h.remote.sessions.check(short, "127.0.0.1").get("renewed"), "sesja bez 'Zapamiętaj' sie nie przedluza")
        h.remote.sessions.revoke(token=short)
        async with s.get(R + "/login") as r:
            ok("api/whoami" in await r.text(), "strona logowania sama przechodzi do panelu, gdy zalogowany")
        async with s.get(R + "/api/state") as r:
            ok("microphone=(self)" in r.headers.get("Permissions-Policy", ""), "mikrofon dla polecen z telefonu")
        async with s.get(R + "/api/remote") as r:
            st = await r.json()
            ok(st["enabled"] and st["password_set"] and len(st["sessions"]) == 1 and "password_hash" not in json.dumps(st), st.keys())
        # token API (przyszla aplikacja na telefon): bez ciasteczka, bez Origin
        tok = h.remote.sessions.create("token", "telefon", "", None)
        async with ClientSession(connector=TCPConnector(ssl=sslctx)) as app:
            async with app.get(R + "/api/state", headers={"Authorization": "Bearer " + tok}) as r:
                ok(r.status == 200, "token API")
            async with app.get(R + "/api/state", headers={"Authorization": "Bearer zly"}) as r:
                ok(r.status == 401, "zly token")
        # wylogowanie wszystkich przegladarek (token zostaje)
        async with s.post(R + "/api/remote/revoke", json={"id": "*"}, headers=O) as r:
            ok((await r.json())["removed"] == 1, "wylogowano przegladarki")
        async with s.get(R + "/api/state") as r:
            ok(r.status == 401, "po wylogowaniu znowu logowanie")
        ok(len(h.remote.sessions.list()) == 1 and h.remote.sessions.list()[0]["kind"] == "token", "token zostal")
    # sesja utworzona przez hubctl (inny proces) widoczna bez restartu
    other = remote.Sessions(str(tmp / "sessions.json"))
    t2 = other.create("token", "hubctl", "", None)
    await asyncio.sleep(0.05)
    ok(h.remote.sessions.check(t2, "127.0.0.1") is not None, "token z hubctl dziala od razu")
    # adres spoza listy allow: atrapa zapytania z IP 8.8.8.8
    class Tr:
        def get_extra_info(self, k):
            return ("127.0.0.1", 18641) if k == "sockname" else ("8.8.8.8", 5555)
    from aiohttp.test_utils import make_mocked_request
    req = make_mocked_request("GET", "/api/state", transport=Tr())
    try:
        await h.remote.middleware()(req, lambda r: web.json_response({}))
        ok(False, "IP spoza allow")
    except web.HTTPForbidden:
        ok(True, "")
    await runner.cleanup()
    shutil.rmtree(tmp, ignore_errors=True)


asyncio.run(main())
print(f"TEST DOSTEPU ZDALNEGO OK: {N} sprawdzen")
