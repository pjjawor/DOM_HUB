"""Testy domhub/devices/tuya_cloud.py: sejf (scrypt + AES-GCM), plik .txt z Dysku, scalanie devices.json,
szukanie nowych urzadzen z atrapa chmury i skanu, blokada po zlych haslach.

Uruchom: python -I tests/test_tuya_cloud.py
"""
import json
import os
import stat
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from domhub.devices import tuya_cloud as tc  # noqa: E402

passed = 0


def ok(cond, msg):
    global passed
    if not cond:
        print("BLAD:", msg)
        sys.exit(1)
    passed += 1
    print("  OK", msg if len(str(msg)) < 110 else str(msg)[:110] + "...")


def err(fn, *a):
    try:
        fn(*a)
    except tc.TuyaCloudError as exc:
        return exc
    return None


KEY, SECRET = "abcd1234efgh5678ijkl", "0123456789abcdef0123456789abcdef"
CREDS = {"api_key": KEY, "api_secret": SECRET, "region": "eu"}

print("sejf")
blob = tc.seal(CREDS, "dlugie-haslo-1")
raw = json.dumps(blob)
ok(KEY not in raw and SECRET not in raw and blob["region"] == "eu", "w sejfie nie ma jawnego Access ID ani Secret")
ok(tc.unseal(blob, "dlugie-haslo-1") == CREDS, "dobre haslo otwiera sejf")
e = err(tc.unseal, blob, "zle-haslo-123")
ok(e and e.code == "password", "zle haslo -> code password")
bad = dict(blob, ct=blob["ct"][:-4] + "AAA=")
ok(err(tc.unseal, bad, "dlugie-haslo-1").code == "password", "zmieniony szyfrogram nie przechodzi (AES-GCM)")
ok(err(tc.unseal, dict(blob, v=9), "dlugie-haslo-1").code == "setup", "nieznana wersja sejfu -> setup")
ok(tc.seal(CREDS, "dlugie-haslo-1")["salt"] != blob["salt"], "sol losowa przy kazdym zapisie")
ok(err(tc.check_password, "krotkie").code == "input", "haslo krotsze niz 10 znakow odrzucone")
ok("takie same" in str(err(tc.check_password, "dlugie-haslo-1", "dlugie-haslo-2")), "rozne hasla odrzucone")
ok(err(tc.check_creds, dict(CREDS, region="mars")).code == "input", "nieznany region odrzucony")
ok(err(tc.check_creds, dict(CREDS, api_secret="krotki")).code == "input", "za krotki Secret odrzucony")

print("plik .txt z Dysku")
p = tc.parse_secrets_txt
ok(p(f"Access ID: {KEY}\nAccess Secret: {SECRET}\nData Center: Central Europe") == CREDS, "etykiety jak na iot.tuya.com")
ok(p(f"client_id={KEY}\nclient_secret = '{SECRET}'\nregion=eu-w")["region"] == "eu-w", "styl config, cudzyslowy, eu-w")
ok(p(f"haslo wifi: SuperTajne123!\nid: {KEY}\nsekret: {SECRET}") == {"api_key": KEY, "api_secret": SECRET},
   "inne linie (Wi-Fi) pominiete, etykieta sekret")
ok(p(f"{KEY}\n{SECRET}\n") == {"api_key": KEY, "api_secret": SECRET}, "same wartosci bez etykiet (20 i 32 znaki)")
ok("region" not in p(f"{KEY}\n{SECRET}\nLogged in to Tuya"), "slowo 'in' w tekscie nie ustawia Indii")
ok(p(f"apiKey: {KEY}\napiSecret: {SECRET}\napiRegion: us")["region"] == "us", "pola z tinytuya.json")
ok(p(f"Device ID: bf980d58815d3709f8fabi\nAccess Secret: {SECRET}") == {"api_secret": SECRET},
   "ID urzadzenia (22 znaki) nie jest brane za Access ID")

print("bledy chmury")
ex = tc.explain_cloud_error
ok("Extend Trial" in ex({"Payload": "code 28841002 No permissions. Your subscription expired"}), "wygasly okres probny")
ok("Access Secret" in ex({"Payload": "sign invalid", "Err": "1004"}), "zly podpis")
ok("Link Tuya App Account" in ex("permission deny 1106"), "brak polaczenia konta")
ok("internet" in ex("Connection timed out"), "brak sieci")

print("scalanie devices.json")
old = [{"id": "bf1", "name": "ODKURZACZ", "key": "stary", "ip": "192.168.1.20", "version": "3.5", "category": "cz"},
       {"id": "bf2", "name": "LODÓWKA", "key": "k2", "ip": "192.168.1.21", "version": "3.5"},
       {"id": "bf9", "name": "Usunięte", "key": "k9"}]
cloud = [{"id": "bf1", "name": "SP6 7", "key": "nowy", "mapping": {"19": {"code": "cur_power"}}, "product_id": "p"},
         {"id": "bf2", "name": "LODÓWKA", "key": "k2"},
         {"id": "bf3", "name": "Nowa lampka", "key": "k3", "category": "dj", "ip": "1.2.3.4"},
         {"id": "bf4", "name": "Bez IP", "key": "k4", "category": "cz"}]
merged, rep = tc.merge_devices(old, cloud, {"bf3": {"ip": "192.168.1.30", "version": "3.5"},
                                            "bf2": {"ip": "192.168.1.25", "version": "3.5"}})
by = {d["id"]: d for d in merged}
ok(by["bf1"]["name"] == "ODKURZACZ" and by["bf1"]["key"] == "nowy", "nazwa zmieniona recznie zostaje, klucz z chmury")
ok(by["bf1"]["mapping"] and by["bf1"]["product_id"] == "p" and by["bf1"]["ip"] == "192.168.1.20", "mapa z chmury, stare IP zostaje")
ok(by["bf2"]["ip"] == "192.168.1.25", "nowe IP ze skanu")
ok(by["bf3"]["ip"] == "192.168.1.30" and by["bf3"]["version"] == "3.5", "nowe urzadzenie z IP i wersja ze skanu (nie z chmury)")
ok("ip" not in by["bf4"], "IP z chmury (publiczne) nie trafia do devices.json")
ok([a["name"] for a in rep["added"]] == ["Nowa lampka", "Bez IP"] and rep["updated"] == ["ODKURZACZ"]
   and rep["unchanged"] == 1, rep)
ok(rep["no_ip"] == ["Bez IP"] and rep["missing"] == ["Usunięte"] and "bf9" in by, "brak w chmurze: zostaje i jest zgloszone")
ok([d["id"] for d in merged] == ["bf1", "bf2", "bf3", "bf4", "bf9"], "kolejnosc: stare, nowe, brakujace")

print("szukanie nowych urzadzen (atrapy chmury, skanu i arkusza)")
d = Path(tempfile.mkdtemp(prefix="domhub-tc-"))
devfile = d / "devices.json"
devfile.write_text(json.dumps(old[:2], ensure_ascii=False), encoding="utf-8")
calls = []
SHEET = {"txt": f"Tuya\nAccess ID: {KEY}\nAccess Secret: {SECRET}\nWi-Fi: xyz", "sejf": None}


def fake_keys(payload):
    calls.append(payload["action"])
    if payload["action"] == "sekrety":
        return {"ok": True, "name": "secrets.txt", "text": SHEET["txt"]}
    if payload["action"] == "sejf_zapisz":
        SHEET["sejf"] = payload["sejf"]
        return {"ok": True}
    if payload["action"] == "sejf_wczytaj":
        if not SHEET["sejf"]:
            raise tc.TuyaCloudError("brak sejfu w arkuszu", "sheet")
        return {"ok": True, "sejf": SHEET["sejf"]}
    if payload["action"] == "save":
        return {"ok": True, "backup": "20261211-190000", "devices": len(payload["devices"])}
    raise AssertionError(payload)


seen = {}


def fake_fetch(creds, old_list):
    seen["creds"], seen["old"] = creds, [x["id"] for x in old_list]
    return [dict(c) for c in cloud[:3]]


cfg = {"tuya": {"devices_file": str(devfile), "cloud_vault": str(d / "vault.enc"),
                "cloud_state": str(d / "state.json")},
       "keys": {"url": "https://script.google.com/x", "secret": "s"}}
t = tc.TuyaCloud(cfg)
t.fetch, t.scan, t.keys_call = fake_fetch, lambda devs, secs: {"bf3": {"ip": "192.168.1.30", "version": "3.5"}}, fake_keys
st = t.status()
ok(st["configured"] is False and st["keys_sheet"] is True, "bez sejfu: niezalozony, arkusz kluczy dostepny")
ok(err(t.sync, "dlugie-haslo-1").code == "setup", "szukanie bez sejfu -> najpierw zaloz")
ok(err(t.setup, {"source": "drive", "password": "dlugie-haslo-1", "password2": "inne-haslo-12"}).code == "input",
   "rozne hasla przy zakladaniu")
r = t.setup({"source": "drive", "password": "dlugie-haslo-1", "password2": "dlugie-haslo-1"})
ok(r["ok"] and r["file"] == "secrets.txt" and r["region"] == "eu" and r["sheet_saved"], r)
vault_txt = (d / "vault.enc").read_text()
ok(KEY not in vault_txt and SECRET not in vault_txt and stat.S_IMODE(os.stat(d / "vault.enc").st_mode) == 0o600,
   "sejf na dysku zaszyfrowany, prawa 600")
ok(SHEET["sejf"] and SECRET not in json.dumps(SHEET["sejf"]), "do arkusza trafia tylko zaszyfrowany sejf")
ok(json.dumps(t.status()).count(KEY) == 0 and t.status()["configured"], "status nie zdradza Access ID")
SHEET["txt"] = "tu nic nie ma"
ok("Access ID" in str(err(t.setup, {"source": "drive", "password": "dlugie-haslo-1", "password2": "dlugie-haslo-1"})),
   "plik bez danych -> komunikat co dopisac")

res = t.sync("dlugie-haslo-1")
ok(seen["creds"] == CREDS and seen["old"] == ["bf1", "bf2"], "chmura dostaje odszyfrowane dane i stara liste")
ok(res["ok"] and res["changed"] and [a["name"] for a in res["added"]] == ["Nowa lampka"] and res["updated"] == ["ODKURZACZ"], res)
ok(res["backup"] == "20261211-190000" and calls.count("save") == 1, "kopia kluczy do arkusza po zmianie")
saved = json.loads(devfile.read_text(encoding="utf-8"))
ok(len(saved) == 3 and saved[2]["ip"] == "192.168.1.30" and stat.S_IMODE(os.stat(devfile).st_mode) == 0o600,
   "devices.json zapisany (600) z nowym urzadzeniem")
ok(json.loads((d / "devices.json.bak").read_text(encoding="utf-8"))[0]["key"] == "stary", "poprzedni devices.json w .bak")
ok(t.status()["last_sync"]["added"] == ["Nowa lampka"], "ostatnie szukanie zapisane (bez kluczy)")
ok(KEY not in (d / "state.json").read_text() and "k3" not in (d / "state.json").read_text(), "w stanie nie ma kluczy")
res2 = t.sync("dlugie-haslo-1")
ok(res2["changed"] is False and res2["unchanged"] == 3 and calls.count("save") == 1, "drugie szukanie: bez zmian, bez kopii")

print("blokada po zlych haslach")
for i in range(4):
    e = err(t.sync, "zle-haslo-xx")
    ok(e.code == "password", e)
e = err(t.sync, "zle-haslo-xx")
ok(e.code == "blocked" and t.blocked() > 800, "piate zle haslo -> blokada 15 min")
ok(err(t.sync, "dlugie-haslo-1").code == "blocked", "w czasie blokady nawet dobre haslo nie przejdzie")
t.fails.clear()

print("odtworzenie sejfu z arkusza (nowa instalacja)")
(d / "vault.enc").unlink()
t2 = tc.TuyaCloud(cfg)
t2.fetch, t2.scan, t2.keys_call = fake_fetch, lambda devs, secs: {}, fake_keys
ok(err(t2.setup, {"source": "sheet", "password": "zle-haslo-xx"}).code == "password", "zle haslo do kopii z arkusza")
r = t2.setup({"source": "sheet", "password": "dlugie-haslo-1"})
ok(r["ok"] and (d / "vault.enc").exists() and t2.status()["configured"], "sejf odtworzony z arkusza samym haslem")

print("reczne wpisanie i usuniecie")
r = t2.setup({"source": "manual", "api_key": KEY, "api_secret": SECRET, "region": "eu-w",
              "password": "inne-dlugie-haslo", "password2": "inne-dlugie-haslo"})
ok(r["ok"] and t2.status()["region"] == "eu-w", "reczne dane, region eu-w")
ok(err(t2.forget, "dlugie-haslo-1").code == "password", "usuniecie wymaga aktualnego hasla")
ok(t2.forget("inne-dlugie-haslo")["ok"] and not (d / "vault.enc").exists(), "usuniecie sejfu z Chromebooka")

print("automatyczne dodawanie (dane chmury zapamietane na Chromebooku, tylko z wyboru Piotra)")
auto_file = d / "tuya_cloud_auto.json"
ok(t2.auto_path == auto_file, "plik zawsze obok sejfu (testy nie dotkna /etc/domhub)")
t2.setup({"source": "manual", "api_key": KEY, "api_secret": SECRET, "password": "dlugie-haslo-1", "password2": "dlugie-haslo-1"})
ok(not auto_file.exists() and t2.status()["auto"] is False, "bez zaznaczenia: nic nie zapamietane")
e = err(t2.sync, "")
ok(e and e.code == "password" and not t2.fails, "bez hasla i bez automatu: prosba o haslo, bez liczenia jako zla proba")
ok(err(t2.set_auto, True, "zle-haslo-xx").code == "password" and not auto_file.exists(), "wlaczenie wymaga hasla sejfu")
t2.fails.clear()
r = t2.set_auto(True, "dlugie-haslo-1")
mode = stat.S_IMODE(os.stat(auto_file).st_mode)
ok(r["auto"] and t2.status()["auto"] and mode == 0o600, ("wlaczone, plik 600", oct(mode)))
saved = json.loads(auto_file.read_text())
ok(saved["api_key"] == KEY and saved["region"] == "eu" and "password" not in json.dumps(saved), "zapamietane dane chmury, bez hasla")
seen.clear()
res = t2.sync("")
ok(res["ok"] and seen["creds"]["api_key"] == KEY, "szukanie bez hasla przy wlaczonym automacie")
ok(t2.set_auto(False)["auto"] is False and not auto_file.exists() and err(t2.sync, "").code == "password", "wylaczenie usuwa plik")
r = t2.setup({"source": "manual", "api_key": KEY, "api_secret": SECRET, "region": "eu-w", "password": "dlugie-haslo-1",
              "password2": "dlugie-haslo-1", "auto": True})
ok(r["auto"] and json.loads(auto_file.read_text())["region"] == "eu-w", "zaznaczone przy zakladaniu sejfu")
t2.setup({"source": "manual", "api_key": KEY, "api_secret": SECRET, "region": "eu", "password": "dlugie-haslo-1",
          "password2": "dlugie-haslo-1"})
ok(not auto_file.exists(), "nowe dane chmury bez zaznaczenia: stare zapamietane znikaja")
t2.set_auto(True, "dlugie-haslo-1")
auto_file.write_text("{zepsuty")
ok(t2.status()["auto"] is False and err(t2.sync, "").code == "password", "uszkodzony plik = automat wylaczony")
t2.set_auto(True, "dlugie-haslo-1")
ok(t2.forget("dlugie-haslo-1")["ok"] and not auto_file.exists() and t2.status()["auto"] is False, "usuniecie sejfu usuwa tez zapamietane")
ok(not tc.TuyaCloud({"tuya": {"cloud_vault": str(d / "nie-ma.enc")}}).auto_ready(), "bez sejfu automat nie dziala")

print("chmura bez urzadzen, blad chmury")
t3 = tc.TuyaCloud(cfg)
t3.keys_call = fake_keys
t3.setup({"source": "manual", "api_key": KEY, "api_secret": SECRET, "password": "dlugie-haslo-1",
          "password2": "dlugie-haslo-1"})
t3.fetch = lambda c, o: []
ok("Link Tuya App Account" in str(err(t3.sync, "dlugie-haslo-1")), "pusta lista z chmury -> wskazowka")


def boom(c, o):
    raise tc.TuyaCloudError(tc.explain_cloud_error("28841002"), "cloud")


t3.fetch = boom
e = err(t3.sync, "dlugie-haslo-1")
ok(e.code == "cloud" and "Extend Trial" in str(e) and t3.busy is False, "blad chmury: czytelny, flaga busy zdjeta")

print(f"\nWSZYSTKO OK: {passed} sprawdzen")
