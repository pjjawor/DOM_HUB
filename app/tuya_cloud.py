"""DomHub - nowe urzadzenia Tuya bez wizarda i bez konsoli.

Jak to dziala:
  1. Dane projektu iot.tuya.com (Access ID, Access Secret, region) leza w "sejfie": pliku zaszyfrowanym
     haslem Piotra (scrypt -> klucz 256 bit, AES-GCM). Haslo nie jest nigdzie zapisywane, wpisuje sie je
     w panelu przy kazdym dodawaniu urzadzen. Kopia sejfu (dalej zaszyfrowana) trafia do arkusza
     KLUCZE na Dysku (plik sejf.json przez skrypt arkusza "DomHub - klucze"), wiec po reinstalacji wystarczy haslo.
  2. Sejf zaklada sie raz: z pliku .txt w folderze KLUCZE na Dysku (przez Apps Script arkusza kluczy),
     z kopii sejf.json albo wpisujac dane recznie.
  2a. Opcja "dodawaj automatycznie" (wybor Piotra przy zakladaniu sejfu albo pozniej, haslem): dane chmury zostaja
     dodatkowo na tym Chromebooku w cloud_auto (/etc/domhub, prawa 600 - jak klucze lokalne w devices.json).
     Wtedy usluga sama szuka, gdy w sieci odezwie sie nieznane urzadzenie albo ktores odrzuca klucz.
  3. "Szukaj nowych": chmura Tuya zwraca liste urzadzen z kluczami lokalnymi (to samo co tinytuya wizard),
     skan sieci dopisuje IP i wersje protokolu, devices.json jest scalany (nazwy zmienione recznie
     zostaja), kopia kluczy idzie do arkusza, usluga wczytuje urzadzenia ponownie.

Komunikaty i komentarze bez polskich znakow (konsola), teksty dla panelu z polskimi znakami.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import time
from datetime import datetime
from pathlib import Path

log = logging.getLogger("domhub.tuya_cloud")

VAULT_VERSION = 1
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 15, 8, 1
SCRYPT_MAXMEM = 64 * 1024 * 1024
AAD = b"domhub-tuya-cloud-v1"
MIN_PASSWORD = 10
REGIONS = {"eu": "Europa Środkowa", "eu-w": "Europa Zachodnia", "us": "Ameryka Zachodnia",
           "us-e": "Ameryka Wschodnia", "cn": "Chiny", "in": "Indie", "sg": "Singapur"}
MAX_FAILURES, LOCK_SECONDS = 5, 15 * 60

CLOUD_DEFAULTS = {"cloud_vault": "/etc/domhub/tuya_cloud.enc",
                  "cloud_state": "/var/lib/domhub/tuya_cloud.json",
                  "scan_seconds": 10}


class TuyaCloudError(Exception):
    """Blad z czytelnym komunikatem dla panelu. code: password|blocked|busy|setup|cloud|sheet|input."""

    def __init__(self, message: str, code: str = "cloud"):
        super().__init__(message)
        self.code = code


# --------------------------------------------------------------------------
# Sejf: szyfrowanie danych chmury haslem
# --------------------------------------------------------------------------
def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def _kdf(password: str, salt: bytes, n: int = SCRYPT_N, r: int = SCRYPT_R, p: int = SCRYPT_P) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=SCRYPT_MAXMEM, dklen=32)


def check_password(password: str, password2: str | None = None) -> None:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD:
        raise TuyaCloudError(f"Hasło musi mieć co najmniej {MIN_PASSWORD} znaków.", "input")
    if password2 is not None and password != password2:
        raise TuyaCloudError("Hasła nie są takie same.", "input")


def seal(creds: dict, password: str) -> dict:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    salt, nonce = os.urandom(16), os.urandom(12)
    ct = AESGCM(_kdf(password, salt)).encrypt(nonce, json.dumps(creds).encode(), AAD)
    return {"v": VAULT_VERSION, "kdf": "scrypt", "n": SCRYPT_N, "r": SCRYPT_R, "p": SCRYPT_P,
            "salt": _b64(salt), "nonce": _b64(nonce), "ct": _b64(ct),
            "region": creds.get("region", ""), "saved_at": datetime.now().isoformat(timespec="seconds")}


def unseal(blob: dict, password: str) -> dict:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    try:
        if blob.get("v") != VAULT_VERSION or blob.get("kdf") != "scrypt":
            raise ValueError("wersja")
        key = _kdf(password, base64.b64decode(blob["salt"]), int(blob["n"]), int(blob["r"]), int(blob["p"]))
        raw = AESGCM(key).decrypt(base64.b64decode(blob["nonce"]), base64.b64decode(blob["ct"]), AAD)
    except InvalidTag:
        raise TuyaCloudError("Złe hasło.", "password") from None
    except (KeyError, ValueError, TypeError) as exc:
        raise TuyaCloudError(f"Sejf jest uszkodzony ({exc}). Załóż go ponownie.", "setup") from None
    return json.loads(raw)


def check_creds(c: dict) -> dict:
    out = {"api_key": str(c.get("api_key") or "").strip(), "api_secret": str(c.get("api_secret") or "").strip(),
           "region": str(c.get("region") or "eu").strip().lower()}
    if not re.fullmatch(r"[A-Za-z0-9]{10,64}", out["api_key"]):
        raise TuyaCloudError("Access ID wygląda na niepoprawny (oczekiwane ok. 20 liter i cyfr).", "input")
    if not re.fullmatch(r"[A-Za-z0-9]{16,64}", out["api_secret"]):
        raise TuyaCloudError("Access Secret wygląda na niepoprawny (oczekiwane ok. 32 litery i cyfry).", "input")
    if out["region"] not in REGIONS:
        raise TuyaCloudError("Nieznany region: " + out["region"], "input")
    return out


# --------------------------------------------------------------------------
# Plik .txt z Dysku: wyciagniecie Access ID / Secret / regionu
# --------------------------------------------------------------------------
_LABELS = [
    ("api_secret", r"(access|client|api)[\s_-]*secret|secret|sekret"),
    ("api_key", r"(access|client|api)[\s_-]*(id|key)|accessid|apikey|clientid"),
    ("region", r"region|data[\s_-]*cent(er|re)|centrum\s+danych"),
]
_REGION_WORDS = [("eu-w", r"western\s+europe|eu-w|weaz|zachodni"), ("us-e", r"eastern\s+america|us-e|ueaz"),
                 ("eu", r"central\s+europe|\beu\b|europ"), ("us", r"western\s+america|\bus\b|americ"),
                 ("cn", r"china|\bcn\b|chiny"), ("in", r"india|\bin\b|indie"), ("sg", r"singapore|\bsg\b")]


_REGION_PHRASES = [("eu-w", r"western\s+europe"), ("us-e", r"eastern\s+america"), ("eu", r"central\s+europe"),
                   ("us", r"western\s+america"), ("cn", r"china\s+data"), ("in", r"india\s+data"),
                   ("sg", r"singapore\s+data")]


def _region_of(text: str, strict: bool = False) -> str | None:
    """Region z opisu. strict=True: tylko pelne nazwy centrow danych (do szukania w calym pliku)."""
    t = text.lower()
    for code, rx in (_REGION_PHRASES if strict else _REGION_WORDS):
        if re.search(rx, t):
            return code
    return None


def parse_secrets_txt(text: str) -> dict:
    """Szuka danych projektu Tuya w dowolnym pliku tekstowym (etykiety albo same wartosci).

    Zwraca tylko znalezione pola: api_key, api_secret, region. Inne linie (np. haslo Wi-Fi) sa pomijane.
    """
    found: dict[str, str] = {}
    for line in (text or "").splitlines():
        m = re.match(r"\s*([^:=]{1,40}?)\s*[:=]\s*(.+?)\s*$", line)
        if not m:
            continue
        label, value = m.group(1).lower(), m.group(2).strip().strip("\"'`")
        for field, rx in _LABELS:
            if field in found or not re.search(rx, label):
                continue
            if field == "region":
                reg = value.lower() if value.lower() in REGIONS else _region_of(value)
                if reg:
                    found["region"] = reg
            elif re.fullmatch(r"[A-Za-z0-9]{10,64}", value):
                found[field] = value
            break
    # bez etykiet: Access ID ma 20 znakow, Access Secret 32 (male litery i cyfry)
    tokens = re.findall(r"(?<![A-Za-z0-9])[a-z0-9]{20,32}(?![A-Za-z0-9])", text or "")
    if "api_key" not in found:
        ids = [t for t in tokens if len(t) == 20 and t != found.get("api_secret")]
        if len(set(ids)) == 1:
            found["api_key"] = ids[0]
    if "api_secret" not in found:
        sec = [t for t in tokens if len(t) == 32 and t != found.get("api_key")]
        if len(set(sec)) == 1:
            found["api_secret"] = sec[0]
    if "region" not in found:
        reg = _region_of(text or "", strict=True)
        if reg:
            found["region"] = reg
    return found


# --------------------------------------------------------------------------
# Chmura Tuya i skan sieci (tinytuya)
# --------------------------------------------------------------------------
def explain_cloud_error(err) -> str:
    txt = json.dumps(err, ensure_ascii=False) if isinstance(err, (dict, list)) else str(err)
    low = txt.lower()
    if "28841002" in txt or "subscription" in low or "expire" in low:
        return ("Wygasł darmowy okres usługi IoT Core w projekcie Tuya. Przedłuż go na iot.tuya.com: "
                "Cloud → Cloud Services → IoT Core → View Details → Extend Trial Period, potem spróbuj ponownie.")
    if "1004" in txt or "sign invalid" in low:
        return "Tuya odrzuca podpis: zły Access Secret albo region. Sprawdź dane projektu i załóż sejf ponownie."
    if "1005" in txt or "clientid" in low or "client_id" in low:
        return "Tuya nie zna tego Access ID. Sprawdź dane projektu i załóż sejf ponownie."
    if "1106" in txt or "permission" in low or "uid" in low:
        return ("Brak dostępu do urządzeń: połącz konto aplikacji z projektem na iot.tuya.com "
                "(Devices → Link Tuya App Account) i spróbuj ponownie.")
    if "1010" in txt or "token" in low:
        return ("Chmura Tuya nie wydała tokenu: brak internetu, zły region albo chwilowy problem. "
                "Sprawdź połączenie i spróbuj ponownie za chwilę.")
    if "timed out" in low or "connection" in low or "resolve" in low:
        return "Brak połączenia z chmurą Tuya. Sprawdź internet i spróbuj ponownie."
    return "Chmura Tuya zwróciła błąd: " + txt[:300]


def fetch_cloud(creds: dict, old: list[dict]) -> list[dict]:
    """Lista urzadzen z kluczami lokalnymi i mapa DPS (jak tinytuya wizard). Blokujace."""
    import tinytuya
    ids = ",".join(d["id"] for d in old if isinstance(d, dict) and d.get("id") and not d.get("sub")) or None
    last_err = None
    for dev_ids in ([ids, None] if ids else [None]):
        try:
            cloud = tinytuya.Cloud(apiRegion=creds["region"], apiKey=creds["api_key"],
                                   apiSecret=creds["api_secret"], apiDeviceID=dev_ids,
                                   configFile="/nonexistent/tinytuya.json")
            if cloud.error:
                last_err = cloud.error
                break       # bez tokenu nie ma sensu probowac innej metody
            devs = cloud.getdevices(False, oldlist=old, include_map=True)
        except Exception as exc:  # noqa: BLE001
            last_err = str(exc)
            continue
        if isinstance(devs, list):
            return devs
        last_err = devs
    raise TuyaCloudError(explain_cloud_error(last_err), "cloud")


def scan_lan(devices: list[dict], seconds: int = 10) -> dict[str, dict]:
    """IP i wersja protokolu z rozgloszen UDP urzadzen w sieci domowej. Blokujace."""
    try:
        import tinytuya.scanner as scanner
        found = scanner.devices(verbose=False, scantime=seconds, color=False, poll=False,
                                         byID=True, show_timer=False, discover=True, assume_yes=True,
                                         tuyadevices=devices,
                                         wantids=[d["id"] for d in devices if d.get("id") and not d.get("sub")])
    except Exception as exc:  # noqa: BLE001
        log.warning("Skan sieci Tuya nieudany: %s", exc)
        return {}
    out = {}
    for dev_id, info in (found or {}).items():
        if isinstance(info, dict) and info.get("ip"):
            out[str(dev_id)] = {"ip": info["ip"], "version": str(info.get("version") or "")}
    return out


def merge_devices(old: list[dict], cloud: list[dict], scan: dict[str, dict]) -> tuple[list[dict], dict]:
    """Scala devices.json z lista z chmury. Nazwy z devices.json zostaja, klucze i mapy z chmury."""
    old_by = {d["id"]: d for d in old if isinstance(d, dict) and d.get("id")}
    out, report = [], {"added": [], "updated": [], "unchanged": 0, "no_ip": [], "missing": []}
    cloud_by = {d["id"]: d for d in cloud if isinstance(d, dict) and d.get("id") and d.get("key")}
    order = [i for i in old_by if i in cloud_by] + [i for i in cloud_by if i not in old_by]
    for dev_id in order:
        c = cloud_by[dev_id]
        if dev_id in old_by:
            e = dict(old_by[dev_id])
            changed = e.get("key") != c["key"]
            e["key"] = c["key"]
            for k, v in c.items():          # nowe pola z chmury (mapping, product_id...) bez psucia nazwy
                if k in ("name", "ip", "version", "key"):
                    continue
                if k == "mapping" and isinstance(v, dict) and v:
                    e[k] = v
                elif k not in e or e[k] in ("", None):
                    e[k] = v
            if not e.get("name"):
                e["name"] = c.get("name") or dev_id
        else:
            e, changed = dict(c), False
            e.pop("ip", None)
        hit = scan.get(dev_id)
        if hit:
            e["ip"] = hit["ip"]
            if hit.get("version"):
                e["version"] = hit["version"]
        label = e.get("name") or dev_id
        if dev_id not in old_by:
            report["added"].append({"id": dev_id, "name": label, "ip": e.get("ip", ""),
                                    "category": e.get("category", "")})
        elif changed:
            report["updated"].append(label)
        else:
            report["unchanged"] += 1
        if not e.get("sub") and not e.get("ip"):
            report["no_ip"].append(label)
        out.append(e)
    for dev_id, d in old_by.items():       # nie ma ich w chmurze: zostaja (moze usuniete z aplikacji)
        if dev_id not in cloud_by:
            out.append(d)
            report["missing"].append(d.get("name") or dev_id)
    return out, report


def qr_svg(text: str, border: int = 3) -> str:
    """Kod QR jako SVG (qrcodegen, Project Nayuki, MIT) - bez nowych paczek na Chromebooku."""
    from qrcodegen import QrCode
    qr = QrCode.encode_text(text, QrCode.Ecc.MEDIUM)
    n = qr.get_size()
    parts = [f"M{x + border},{y + border}h1v1h-1z" for y in range(n) for x in range(n) if qr.get_module(x, y)]
    size = n + border * 2
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" shape-rendering="crispEdges">'
            f'<rect width="100%" height="100%" fill="#fff"/><path d="{" ".join(parts)}" fill="#000"/></svg>')


def write_devices(path: Path, devices: list[dict]) -> None:
    if path.exists():
        bak = path.with_suffix(".json.bak")
        bak.write_bytes(path.read_bytes())
        os.chmod(bak, 0o600)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(devices, ensure_ascii=False, indent=4), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(path)


# --------------------------------------------------------------------------
# Obsluga dla uslugi (panel, hubctl)
# --------------------------------------------------------------------------
class TuyaCloud:
    def __init__(self, cfg: dict):
        tcfg = dict(CLOUD_DEFAULTS, **(cfg.get("tuya") or {}))
        self.vault_path = Path(tcfg["cloud_vault"])
        # zawsze obok sejfu: testy z tymczasowym sejfem nie moga dotknac prawdziwego pliku w /etc/domhub
        self.auto_path = Path(tcfg.get("cloud_auto") or self.vault_path.with_name("tuya_cloud_auto.json"))
        self.state_path = Path(tcfg["cloud_state"])
        self.devices_file = Path(tcfg.get("devices_file") or "/etc/domhub/devices.json")
        self.scan_seconds = int(tcfg.get("scan_seconds") or 10)
        self.keys = cfg.get("keys") or {}
        self.fetch, self.scan = fetch_cloud, scan_lan     # podmieniane w testach
        # logowanie kodem QR z aplikacji (bez projektu iot.tuya.com): sesja obok sejfu, prawa 600
        import tuya_app
        self.app = tuya_app.TuyaApp(Path(tcfg.get("cloud_app") or self.vault_path.with_name("tuya_app.json")))
        self.app_fetch = lambda old: self.app.fetch_devices(old)
        self.keys_call = self._keys_call
        self.fails: list[float] = []
        self.busy = False

    # --- skrypt kluczy (pliki w folderze KLUCZE) ---------------------------------------------
    def keys_ready(self) -> bool:
        return bool(self.keys.get("url") and self.keys.get("secret"))

    def _keys_call(self, payload: dict) -> dict:
        import keysync
        try:
            return keysync.call(self.keys, payload)
        except SystemExit as exc:          # keysync zglasza bledy przez SystemExit (CLI)
            raise TuyaCloudError(str(exc), "sheet") from None
        except Exception as exc:  # noqa: BLE001
            raise TuyaCloudError(f"Skrypt kluczy na Dysku nie odpowiada: {exc}", "sheet") from None

    # --- blokada po zlych haslach ---------------------------------------------
    def blocked(self) -> int:
        now = time.time()
        self.fails = [t for t in self.fails if now - t < LOCK_SECONDS]
        return int(self.fails[0] + LOCK_SECONDS - now) + 1 if len(self.fails) >= MAX_FAILURES else 0

    def _open(self, blob: dict, password: str) -> dict:
        wait = self.blocked()
        if wait:
            raise TuyaCloudError(f"Za dużo złych haseł. Spróbuj za {wait // 60 + 1} min.", "blocked")
        try:
            creds = unseal(blob, password or "")
        except TuyaCloudError as exc:
            if exc.code == "password":
                self.fails.append(time.time())
                left = MAX_FAILURES - len(self.fails)
                if left > 0:
                    raise TuyaCloudError(f"Złe hasło (zostało prób: {left}).", "password") from None
                raise TuyaCloudError("Złe hasło. Blokada na 15 min.", "blocked") from None
            raise
        self.fails.clear()
        return creds

    # --- stan ------------------------------------------------------------------
    def vault(self) -> dict | None:
        try:
            return json.loads(self.vault_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def last(self) -> dict:
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    # --- automatyczne dodawanie: dane chmury zapamietane na tym Chromebooku ------------------
    def auto_creds(self) -> dict | None:
        try:
            return check_creds(json.loads(self.auto_path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TuyaCloudError):
            return None

    def auto_ready(self) -> bool:
        if self.app.logged() and self.app.auto():
            return True
        return bool(self.vault()) and self.auto_creds() is not None

    # --- logowanie aplikacja Tuya (kod QR) ---------------------------------------------------
    def _app(self, fn, *args) -> dict:
        import tuya_app
        try:
            return fn(*args)
        except tuya_app.TuyaAppError as exc:
            raise TuyaCloudError(str(exc), {"input": "input", "busy": "busy"}.get(exc.code, "cloud")) from None

    def app_start(self, user_code: str) -> dict:
        res = self._app(self.app.start, user_code)
        try:
            res["svg"] = qr_svg(res["qr"])
        except Exception as exc:  # noqa: BLE001
            log.warning("Kod QR jako obrazek: %s", exc)
        return res

    def app_poll(self) -> dict:
        return self._app(self.app.poll)

    def app_cancel(self) -> dict:
        return self.app.cancel()

    def app_logout(self) -> dict:
        return self._app(self.app.logout)

    def app_auto(self, on: bool) -> dict:
        return self._app(self.app.set_auto, on)

    def _save_auto(self, creds: dict) -> None:
        self.auto_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.auto_path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)   # od razu 600, bez chwili z prawami 644
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({k: creds[k] for k in ("api_key", "api_secret", "region")} |
                      {"saved_at": datetime.now().isoformat(timespec="seconds")}, fh)
        os.chmod(tmp, 0o600)
        tmp.replace(self.auto_path)

    def set_auto(self, on: bool, password: str = "") -> dict:
        """Wlacz (haslem sejfu) albo wylacz automatyczne dodawanie."""
        if not on:
            self.auto_path.unlink(missing_ok=True)
            return {"ok": True, "auto": False}
        blob = self.vault()
        if not blob:
            raise TuyaCloudError("Najpierw załóż sejf z danymi chmury Tuya.", "setup")
        self._save_auto(check_creds(self._open(blob, password)))
        return {"ok": True, "auto": True}

    def status(self) -> dict:
        v = self.vault()
        return {"ok": True, "configured": bool(v), "auto": self.auto_ready(), "app": self.app.status(),
                "ready": bool(v) or self.app.logged(), "region": (v or {}).get("region", ""),
                "region_name": REGIONS.get((v or {}).get("region", ""), ""),
                "saved_at": (v or {}).get("saved_at", ""), "keys_sheet": self.keys_ready(),
                "last_sync": self.last(), "busy": self.busy, "blocked_seconds": self.blocked(),
                "min_password": MIN_PASSWORD, "regions": REGIONS}

    def _save_vault(self, blob: dict) -> None:
        self.vault_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.vault_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(blob), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self.vault_path)

    # --- zalozenie sejfu (blokujace: arkusz, scrypt) ------------------------------
    def setup(self, body: dict) -> dict:
        source = body.get("source") or "manual"
        password = body.get("password") or ""
        if source == "sheet":
            if not self.keys_ready():
                raise TuyaCloudError("Kopia na Dysku nie jest skonfigurowana ([keys] w config.toml, hubctl sheet-setup).", "sheet")
            blob = (self.keys_call({"action": "sejf_wczytaj"}) or {}).get("sejf")
            if not isinstance(blob, dict):
                raise TuyaCloudError("W folderze KLUCZE nie ma pliku sejf.json.", "sheet")
            creds = check_creds(self._open(blob, password))
            self._save_vault(blob)
            self._apply_auto_choice(body, creds)
            return {"ok": True, "region": creds["region"], "source": source, "sheet_saved": True, "auto": self.auto_ready()}
        check_password(password, body.get("password2"))
        if source == "drive":
            if not self.keys_ready():
                raise TuyaCloudError("Kopia na Dysku nie jest skonfigurowana ([keys] w config.toml, hubctl sheet-setup), "
                                     "więc DomHub nie ma dostępu do Dysku.", "sheet")
            res = self.keys_call({"action": "sekrety"}) or {}
            found = parse_secrets_txt(res.get("text") or "")
            missing = [n for f, n in (("api_key", "Access ID"), ("api_secret", "Access Secret")) if f not in found]
            if missing:
                raise TuyaCloudError(f"W pliku {res.get('name') or '.txt'} nie znalazłem: {', '.join(missing)}. "
                                     "Dopisz linie np. „Access ID: …” i „Access Secret: …”.", "input")
            found.setdefault("region", body.get("region") or "eu")
            creds = check_creds(found)
            file_name = res.get("name", "")
        elif source == "manual":
            creds, file_name = check_creds(body), ""
        else:
            raise TuyaCloudError("Nieznane źródło: " + str(source), "input")
        blob = seal(creds, password)
        self._save_vault(blob)
        self._apply_auto_choice(body, creds)
        sheet_saved, sheet_error = False, ""
        if self.keys_ready():
            try:
                self.keys_call({"action": "sejf_zapisz", "sejf": blob})
                sheet_saved = True
            except TuyaCloudError as exc:
                sheet_error = str(exc)
        return {"ok": True, "region": creds["region"], "source": source, "file": file_name,
                "sheet_saved": sheet_saved, "sheet_error": sheet_error, "auto": self.auto_ready()}

    def _apply_auto_choice(self, body: dict, creds: dict) -> None:
        # nowe dane chmury: zapamietane tylko, jesli Piotr tak wybral; stare zapamietane nie moga zostac
        if body.get("auto"):
            self._save_auto(creds)
        else:
            self.auto_path.unlink(missing_ok=True)

    def forget(self, password: str) -> dict:
        blob = self.vault()
        if not blob:
            return {"ok": True}
        self._open(blob, password)
        self.vault_path.unlink(missing_ok=True)
        self.auto_path.unlink(missing_ok=True)
        return {"ok": True}

    # --- szukanie nowych urzadzen (blokujace: chmura, skan) -----------------------
    def sync(self, password: str) -> dict:
        blob = self.vault()
        use_app = self.app.logged() and not password
        if not blob and not use_app:
            raise TuyaCloudError("Najpierw zaloguj się aplikacją Tuya (kod QR) albo załóż sejf z danymi projektu Tuya.", "setup")
        if self.busy:
            raise TuyaCloudError("Szukanie już trwa.", "busy")
        self.busy = True
        try:
            creds = None
            if not use_app:
                # bez hasla tylko przy wlaczonym automatycznym dodawaniu (wtedy dane chmury sa na Chromebooku)
                auto = None if password else self.auto_creds()
                if auto is None and not password:
                    raise TuyaCloudError("Wpisz hasło sejfu (automatyczne dodawanie jest wyłączone).", "password")
                creds = auto or check_creds(self._open(blob, password))
            old = []
            if self.devices_file.exists():
                try:
                    old = json.loads(self.devices_file.read_text(encoding="utf-8"))
                except ValueError:
                    old = []
            old = [d for d in old if isinstance(d, dict)] if isinstance(old, list) else []
            if use_app:
                import tuya_app
                try:
                    cloud = self.app_fetch(old)
                except tuya_app.TuyaAppError as exc:
                    fallback = self.auto_creds() if blob else None    # projekt iot.tuya.com jako zapas
                    if not fallback:
                        raise TuyaCloudError(str(exc), "cloud") from None
                    log.warning("Aplikacja Tuya: %s - szukam przez projekt iot.tuya.com", exc)
                    cloud = self.fetch(fallback, old)
                if not cloud:
                    raise TuyaCloudError("Konto aplikacji Tuya nie ma urządzeń z kluczem lokalnym (Wi-Fi). "
                                         "Czy urządzenie jest sparowane na tym samym koncie, którym się logowałeś?", "cloud")
            else:
                cloud = self.fetch(creds, old)
            if not cloud:
                raise TuyaCloudError("Chmura Tuya nie zwróciła żadnych urządzeń. Czy konto aplikacji jest "
                                     "połączone z projektem (Devices → Link Tuya App Account)?", "cloud")
            scan = self.scan(cloud, self.scan_seconds)
            merged, report = merge_devices(old, cloud, scan)
            changed = merged != old
            if changed:
                write_devices(self.devices_file, merged)
            report["changed"] = changed
            report["backup"] = ""
            if changed and self.keys_ready():
                try:
                    r = self.keys_call({"action": "save", "devices": merged})
                    report["backup"] = r.get("backup") or "ok"
                except TuyaCloudError as exc:
                    report["backup_error"] = str(exc)
            report["at"] = datetime.now().isoformat(timespec="seconds")
            report["total"] = len(merged)
            try:
                self.state_path.parent.mkdir(parents=True, exist_ok=True)
                self.state_path.write_text(json.dumps({k: report[k] for k in ("at", "total", "changed")} |
                                                      {"added": [a["name"] for a in report["added"]],
                                                       "updated": report["updated"]}, ensure_ascii=False),
                                           encoding="utf-8")
            except OSError:
                pass
            return dict(report, ok=True)
        finally:
            self.busy = False
