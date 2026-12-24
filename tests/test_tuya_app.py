"""Testy domhub/devices/tuya_app.py (logowanie kodem QR z aplikacji Tuya) i jego wpiecia w tuya_cloud.py.

Chmura Tuya udawana w tests/fake_tuya_app.py (podpis, szyfrowanie, odpowiedzi jak w protokole).
Uruchom: python -I tests/test_tuya_app.py
"""
from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "tests"))
from domhub.devices import tuya_app  # noqa: E402
from domhub.devices import tuya_cloud as tc  # noqa: E402
from fake_tuya_app import FakeTuyaCloud  # noqa: E402

N = 0


def ok(cond, msg):
    global N
    if not cond:
        print("BLAD:", msg)
        sys.exit(1)
    N += 1


def raises(fn, *a, code=None):
    try:
        fn(*a)
    except (tuya_app.TuyaAppError, tc.TuyaCloudError) as exc:
        return exc if code is None or exc.code == code else None
    return None


d = Path(tempfile.mkdtemp())
srv = FakeTuyaCloud()
app = tuya_app.TuyaApp(d / "tuya_app.json", http=srv)

# --- logowanie -------------------------------------------------------------------------
ok(raises(app.start, "  ") and raises(app.start, "ab cd!") , "pusty albo dziwny kod odrzucony od razu")
e = raises(app.start, "zlyKOD99", code="login")
ok(e and "kodu użytkownika" in str(e), ("zly kod uzytkownika: czytelny komunikat", e))
r = app.start(" abc123XY ")
ok(r["qr"] == "tuyaSmart--qrLogin?token=QR1" and r["seconds"] > 100, r)
ok(app.poll()["state"] == "waiting" and not app.logged(), "przed zeskanowaniem: czekam")
srv.scanned = True
r = app.poll()
ok(r["state"] == "ok" and r["user"] == "piotr@example" and app.logged() and app.pending is None, r)
mode = stat.S_IMODE(os.stat(d / "tuya_app.json").st_mode)
ok(mode == 0o600, oct(mode))
s = json.loads((d / "tuya_app.json").read_text())
ok(s["terminal_id"] == "term-1" and s["endpoint"].startswith("https://") and s["token_info"]["refresh_token"] == "ref-1"
   and s["auto"] is True, s)
st = app.status()
ok(st["logged"] and st["auto"] and st["server"] == "apigw.tuyaeu.com" and "access" not in json.dumps(st), st)

# kod wygasl
app2 = tuya_app.TuyaApp(d / "inny.json", http=srv)
app2.start("abc123XY")
app2.pending["until"] = time.time() - 1
ok(app2.poll()["state"] == "expired" and not app2.logged(), "wygasly kod QR")

# --- urzadzenia -------------------------------------------------------------------------
devs = app.fetch_devices([])
by = {x["id"]: x for x in devs}
ok(set(by) == {"bfLAMP", "bfPLUG", "bfHEAT"}, ("wszystkie domy, bez dubli i bez urzadzen bez klucza", list(by)))
ok(by["bfPLUG"]["key"] == "k-plug" and by["bfPLUG"]["mapping"]["19"] == {"code": "cur_power", "type": "Integer",
   "values": {"unit": "W", "min": 0, "max": 99999, "scale": 1, "step": 1}}, by["bfPLUG"])
ok("ip" not in by["bfLAMP"], "publiczne IP z chmury nie trafia do devices.json")
ok(srv.bad_sign == 0, "podpis zapytan zgodny")
n_status = sum(1 for c in srv.calls if c.endswith("/status"))
srv.calls.clear()
app.fetch_devices([dict(by["bfPLUG"]), dict(by["bfLAMP"])])
ok(sum(1 for c in srv.calls if c.endswith("/status")) == 1 and n_status == 3, "znane urzadzenia z tym samym kluczem: bez ponownego pytania o mape")

# odswiezenie tokenu
s = json.loads((d / "tuya_app.json").read_text())
s["token_info"]["t"] = int(time.time() * 1000) - 8000 * 1000
(d / "tuya_app.json").write_text(json.dumps(s))
app.fetch_devices([])
s2 = json.loads((d / "tuya_app.json").read_text())
ok(s2["token_info"]["access_token"] == "acc-1x" and s2["token_info"]["refresh_token"] == "ref-1x", "token odswiezony i zapisany")
ok(stat.S_IMODE(os.stat(d / "tuya_app.json").st_mode) == 0o600, "po odswiezeniu dalej 600")
s2["token_info"]["t"] = 0
(d / "tuya_app.json").write_text(json.dumps(s2))
srv.fail_refresh = True
e = raises(app.fetch_devices, [], code="auth")
ok(e and "Zaloguj się ponownie" in str(e), e)
srv.fail_refresh = False
srv.offline = True
s2 = json.loads((d / "tuya_app.json").read_text())
s2["token_info"]["t"] = int(time.time() * 1000)
(d / "tuya_app.json").write_text(json.dumps(s2))
e = raises(app.fetch_devices, [], code="cloud")
ok(e and "internet" in str(e), e)
srv.offline = False

# --- wpiecie w tuya_cloud: szukanie bez sejfu i bez hasla ------------------------------------
cfg = {"tuya": {"cloud_vault": str(d / "tuya_cloud.enc"), "cloud_state": str(d / "state.json"),
                "devices_file": str(d / "devices.json")}}
cloud = tc.TuyaCloud(cfg)
ok(cloud.app.path == d / "tuya_app.json", "sesja obok sejfu (testy nie dotykaja /etc/domhub)")
cloud.app.http = srv
cloud.scan = lambda devs, secs: {"bfPLUG": {"ip": "192.168.1.30", "version": "3.5"}}
st = cloud.status()
ok(st["ready"] and not st["configured"] and st["app"]["logged"] and st["auto"], ("gotowe bez sejfu", st))
ok(cloud.auto_ready(), "automatyczne dodawanie dziala po samym logowaniu")
r = cloud.sync("")
ok(r["ok"] and {a["id"] for a in r["added"]} == {"bfLAMP", "bfPLUG", "bfHEAT"}, r)
saved = json.loads((d / "devices.json").read_text())
plug = next(x for x in saved if x["id"] == "bfPLUG")
ok(plug["key"] == "k-plug" and plug["ip"] == "192.168.1.30" and plug["version"] == "3.5" and plug["mapping"]["19"]["code"] == "cur_power", plug)
ok(stat.S_IMODE(os.stat(d / "devices.json").st_mode) == 0o600, "devices.json 600")
# ponowne sparowanie: nowy klucz
srv.devices["111"][0]["local_key"] = "k-lamp2"
r = cloud.sync("")
ok(r["updated"] == ["Lampa"] and not r["added"], r)
# wylaczone automatyczne
cloud.app_auto(False)
ok(not cloud.auto_ready() and cloud.status()["app"]["auto"] is False, "automatyczne wylaczone")
ok(cloud.sync("")["ok"], "reczne szukanie dalej bez hasla")
cloud.app_auto(True)
# blad aplikacji bez sejfu: czytelny komunikat (kod cloud -> powiadomienie raz na dobe w hubie)
srv.offline = True
e = raises(cloud.sync, "", code="cloud")
ok(e and "internet" in str(e), e)
# zapas: sejf z automatycznym dodawaniem
creds = {"api_key": "abcd1234efgh5678ijkl", "api_secret": "0123456789abcdef0123456789abcdef", "region": "eu"}
(d / "tuya_cloud.enc").write_text(json.dumps(tc.seal(creds, "dlugie-haslo-1")))
cloud.set_auto(True, "dlugie-haslo-1")
used = []
cloud.fetch = lambda c, old: used.append(c["api_key"]) or [{"id": "bfLAMP", "key": "k-lamp3", "name": "Lampa"}]
r = cloud.sync("")
ok(r["ok"] and used == [creds["api_key"]] and r["updated"] == ["Lampa"], ("aplikacja nie odpowiada -> projekt iot.tuya.com", r, used))
srv.offline = False
# kod QR jako SVG (qrcodegen)
srv.scanned = False
r = cloud.app_start("abc123XY")
ok(r["svg"].startswith("<svg") and r["svg"].count("h1v1h-1z") > 200, "kod QR jako obrazek SVG")
cloud.app_cancel()
ok(cloud.app.pending is None, "anulowanie logowania")

# --- wylogowanie ------------------------------------------------------------------------
srv.calls.clear()
cloud.app_logout()
ok("POST /v1.0/m/token/terminal/expire" in srv.calls and not (d / "tuya_app.json").exists(), "wylogowanie uniewaznia sesje i usuwa plik")
ok(not cloud.status()["app"]["logged"], "po wylogowaniu: niezalogowany")
app3 = tuya_app.TuyaApp(d / "t3.json", http=srv)
srv.scanned = True
app3.start("abc123XY")
app3.poll()
srv.offline = True
app3.logout()
ok(not (d / "t3.json").exists(), "bez internetu plik sesji i tak znika")

print(f"TEST APLIKACJI TUYA (KOD QR) OK: {N} sprawdzen")
