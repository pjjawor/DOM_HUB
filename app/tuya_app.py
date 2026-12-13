"""DomHub - logowanie do chmury Tuya kodem QR z aplikacji (bez konta Tuya Developer).

Jak to dziala (ta sama droga co integracja Tuya w Home Assistant od 2024.2 i tuya-local "cloud assisted"):
  1. Piotr wpisuje "Kod uzytkownika" z aplikacji Smart Life / Tuya Smart (Ja -> Ustawienia -> Konto i
     bezpieczenstwo -> Kod uzytkownika).
  2. DomHub prosi Tuya o jednorazowy kod QR (wazny ok. 3 minut) i pokazuje go w panelu.
  3. Piotr skanuje go TA SAMA aplikacja i potwierdza logowanie. DomHub dostaje token sesji (access + refresh)
     oraz adres serwera Tuya dla regionu konta.
  4. Przy szukaniu urzadzen DomHub pyta chmure o domy i urzadzenia: id, nazwa, kategoria i klucz lokalny
     (local_key) - to samo, co daje projekt iot.tuya.com, ale bez Access ID/Secret i bez okresu probnego.

Zastrzezenia (mowione wprost w panelu):
  - To nieoficjalna droga: Tuya wydala SDK (tuya-device-sharing-sdk) dla Home Assistant i ten identyfikator
    aplikacji (HA_...). DomHub korzysta z niego tak samo jak inne projekty. Tuya moze to kiedys zablokowac;
    wtedy zostaje stara droga przez projekt iot.tuya.com (sejf), ktora dalej dziala.
  - Sesja daje dostep do urzadzen konta (jak aplikacja), wiec plik sesji lezy obok sejfu w /etc/domhub
    z prawami 600 i nigdy nie trafia na Dysk ani do arkusza. Wylogowanie w panelu uniewaznia sesje po stronie
    Tuya i usuwa plik.

Podpisywanie zapytan przeniesione z tuya-device-sharing-sdk 0.2.15 (MIT, Tuya Inc.): AES-GCM z kluczem
z HMAC-SHA256, podpis HMAC-SHA256 naglowkow. Bez paho-mqtt i bez calego SDK (nie potrzeba nowych paczek
na Chromebooku: requests i cryptography instaluja sie z tinytuya).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import random
import time
import uuid
from datetime import datetime
from pathlib import Path

log = logging.getLogger("domhub.tuya_app")

CLIENT_ID = "HA_3y9q4ak7g4ephrvke"      # jak w Home Assistant (homeassistant/components/tuya/const.py)
SCHEMA = "haauthorize"
LOGIN_HOST = "https://apigw.iotbing.com"
QR_PREFIX = "tuyaSmart--qrLogin?token="
QR_SECONDS = 170                         # Tuya: ok. 3 minuty; nowy kod chwile wczesniej
TIMEOUT = 20


class TuyaAppError(Exception):
    """code: input|login|auth|cloud|busy"""

    def __init__(self, message: str, code: str = "cloud"):
        super().__init__(message)
        self.code = code


# --------------------------------------------------------------------------
# Szyfrowanie i podpis zapytan (jak tuya_sharing.customerapi)
# --------------------------------------------------------------------------
_NONCE_CHARS = "ABCDEFGHJKMNPQRSTWXYZabcdefhijkmnprstwxyz2345678"


def _nonce(n: int = 12) -> str:
    return "".join(random.choice(_NONCE_CHARS) for _ in range(n))


def _secret(rid: str, hash_key: str) -> str:
    return hmac.new(rid.encode(), hash_key.encode(), hashlib.sha256).hexdigest()[:16]


def _encrypt(raw: str, secret: str, nonce: str | None = None) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = nonce or _nonce()
    ct = AESGCM(secret.encode()).encrypt(nonce.encode(), raw.encode(), None)
    return (base64.b64encode(nonce.encode()) + base64.b64encode(ct)).decode()


def _decrypt(data: str, secret: str) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    raw = base64.b64decode(data)
    return AESGCM(secret.encode()).decrypt(raw[:12], raw[12:], None).decode()


def _sign(hash_key: str, headers: dict, query_enc: str, body_enc: str) -> str:
    parts = [f"{k}={headers[k]}" for k in ("X-appKey", "X-requestId", "X-sid", "X-time", "X-token") if headers.get(k)]
    msg = "||".join(parts) + (query_enc or "") + (body_enc or "")
    return hmac.new(hash_key.encode(), msg.encode(), hashlib.sha256).hexdigest()


def explain(resp: dict | None) -> str:
    """Czytelny komunikat z odpowiedzi Tuya."""
    resp = resp or {}
    code, msg = str(resp.get("code", "")), str(resp.get("msg", "") or "")
    low = msg.lower()
    if "user" in low and "code" in low or code in ("1106", "1107"):
        return "Tuya nie zna tego kodu użytkownika. Skopiuj go jeszcze raz z aplikacji (Ja → Ustawienia → Konto i bezpieczeństwo → Kod użytkownika)."
    if "token" in low and ("invalid" in low or "expire" in low) or code in ("1010", "1011"):
        return "Sesja z aplikacją Tuya wygasła. Zaloguj się ponownie kodem QR (Dodaj urządzenia → Aplikacja Tuya)."
    return "Chmura Tuya odpowiedziała: " + (msg or json.dumps(resp, ensure_ascii=False)[:200]) + (f" (kod {code})" if code else "")


# --------------------------------------------------------------------------
# Sesja aplikacji
# --------------------------------------------------------------------------
class TuyaApp:
    """Logowanie kodem QR, sesja w pliku 600, lista urzadzen z kluczami."""

    def __init__(self, path: Path, http=None):
        self.path = Path(path)
        self.http = http or _Http()
        self.pending: dict | None = None      # trwajace logowanie: kod QR i kod uzytkownika (tylko w pamieci)

    # --- plik sesji ---------------------------------------------------------------
    def session(self) -> dict | None:
        try:
            s = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        need = ("user_code", "endpoint", "terminal_id", "token_info")
        return s if isinstance(s, dict) and all(s.get(k) for k in need) else None

    def logged(self) -> bool:
        return self.session() is not None

    def auto(self) -> bool:
        s = self.session()
        return bool(s and s.get("auto", True))

    def _save(self, s: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)   # od razu 600
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(s, fh)
        os.chmod(tmp, 0o600)
        tmp.replace(self.path)

    def status(self) -> dict:
        s = self.session()
        out = {"logged": bool(s), "auto": bool(s and s.get("auto", True)), "pending": bool(self.pending)}
        if s:
            out.update({"user": s.get("username", ""), "since": s.get("saved_at", ""),
                        "server": s.get("endpoint", "").replace("https://", "")})
        if self.pending:
            out["qr_left"] = max(0, int(self.pending["until"] - time.time()))
        return out

    def set_auto(self, on: bool) -> dict:
        s = self.session()
        if not s:
            raise TuyaAppError("Najpierw zaloguj się kodem QR z aplikacji.", "input")
        s["auto"] = bool(on)
        self._save(s)
        return {"ok": True, "auto": bool(on)}

    # --- logowanie --------------------------------------------------------------------
    def start(self, user_code: str) -> dict:
        code = "".join(str(user_code or "").split())
        if not (4 <= len(code) <= 64) or not code.isalnum():
            raise TuyaAppError("Wpisz kod użytkownika z aplikacji (same litery i cyfry, bez spacji).", "input")
        resp = self.http.request("POST", f"{LOGIN_HOST}/v1.0/m/life/home-assistant/qrcode/tokens",
                                 params={"clientid": CLIENT_ID, "usercode": code, "schema": SCHEMA})
        qr = ((resp or {}).get("result") or {}).get("qrcode") if (resp or {}).get("success") else None
        if not qr:
            raise TuyaAppError(explain(resp), "login")
        self.pending = {"user_code": code, "qr": str(qr), "until": time.time() + QR_SECONDS}
        return {"ok": True, "qr": QR_PREFIX + str(qr), "seconds": QR_SECONDS}

    def poll(self) -> dict:
        """Czy aplikacja potwierdzila logowanie? waiting | expired | ok."""
        p = self.pending
        if not p:
            return {"ok": True, "state": "logged" if self.logged() else "idle"}
        if time.time() > p["until"]:
            return {"ok": True, "state": "expired"}
        resp = self.http.request("GET", f"{LOGIN_HOST}/v1.0/m/life/home-assistant/qrcode/tokens/{p['qr']}",
                                 params={"clientid": CLIENT_ID, "usercode": p["user_code"]})
        if not (resp or {}).get("success"):
            return {"ok": True, "state": "waiting"}           # jeszcze nie zeskanowany / niepotwierdzony
        info = resp.get("result") or {}
        need = ("access_token", "refresh_token", "expire_time", "uid", "terminal_id", "endpoint")
        if not all(info.get(k) for k in need):
            raise TuyaAppError("Tuya potwierdziła logowanie, ale bez kompletu danych sesji. Spróbuj jeszcze raz.", "login")
        old = self.session() or {}
        self._save({"user_code": p["user_code"], "terminal_id": info["terminal_id"], "endpoint": info["endpoint"],
                    "username": info.get("username", ""), "auto": old.get("auto", True),
                    "token_info": {"t": resp.get("t") or int(time.time() * 1000), "uid": info["uid"],
                                   "expire_time": info["expire_time"], "access_token": info["access_token"],
                                   "refresh_token": info["refresh_token"]},
                    "saved_at": datetime.now().isoformat(timespec="seconds")})
        self.pending = None
        return {"ok": True, "state": "ok", "user": info.get("username", "")}

    def cancel(self) -> dict:
        self.pending = None
        return {"ok": True}

    def logout(self) -> dict:
        s = self.session()
        self.pending = None
        if s:
            try:      # uniewaznij sesje po stronie Tuya; brak internetu nie blokuje usuniecia pliku
                self._call(s, "POST", "/v1.0/m/token/terminal/expire", None,
                           {"accessToken": s["token_info"]["access_token"], "terminalId": s["terminal_id"]})
            except Exception as exc:  # noqa: BLE001
                log.warning("Wylogowanie po stronie Tuya nieudane: %s", exc)
        self.path.unlink(missing_ok=True)
        return {"ok": True}

    # --- zapytania podpisane ---------------------------------------------------------
    def _refresh_if_needed(self, s: dict) -> dict:
        ti = s["token_info"]
        expires = int(ti.get("t", 0)) + int(ti.get("expire_time", 0)) * 1000
        if expires - 60_000 > time.time() * 1000:
            return s
        resp = self._raw(s, "GET", "/v1.0/m/token/" + ti["refresh_token"], None, None)
        res = (resp or {}).get("result") or {}
        if not (resp or {}).get("success") or not res.get("accessToken"):
            raise TuyaAppError(explain(resp), "auth")
        s = dict(s, token_info={"t": resp.get("t") or int(time.time() * 1000), "uid": res.get("uid", ti.get("uid")),
                                "expire_time": res["expireTime"], "access_token": res["accessToken"],
                                "refresh_token": res["refreshToken"]})
        self._save(s)
        return s

    def _raw(self, s: dict, method: str, path: str, params: dict | None, body: dict | None) -> dict:
        ti = s["token_info"]
        rid = str(uuid.uuid4())
        hash_key = hashlib.md5((rid + ti["refresh_token"]).encode()).hexdigest()
        secret = _secret(rid, hash_key)
        q_enc = _encrypt(json.dumps(params, separators=(",", ":")), secret) if params else ""
        b_enc = _encrypt(json.dumps(body, separators=(",", ":")), secret) if body else ""
        headers = {"X-appKey": CLIENT_ID, "X-requestId": rid, "X-sid": "", "X-time": str(int(time.time() * 1000))}
        if ti.get("access_token"):
            headers["X-token"] = ti["access_token"]
        headers["X-sign"] = _sign(hash_key, headers, q_enc, b_enc)
        resp = self.http.request(method, s["endpoint"] + path, params={"encdata": q_enc} if q_enc else None,
                                 json_body={"encdata": b_enc} if b_enc else None, headers=headers)
        if resp is None:
            raise TuyaAppError("Brak połączenia z chmurą Tuya. Sprawdź internet i spróbuj ponownie.", "cloud")
        if resp.get("success") and isinstance(resp.get("result"), str):
            txt = _decrypt(resp["result"], secret)
            try:
                resp["result"] = json.loads(txt)
            except ValueError:
                resp["result"] = txt
        return resp

    def _call(self, s: dict, method: str, path: str, params: dict | None = None, body: dict | None = None):
        s = self._refresh_if_needed(s)
        resp = self._raw(s, method, path, params, body)
        if not resp.get("success"):
            code = str(resp.get("code", ""))
            raise TuyaAppError(explain(resp), "auth" if code in ("1010", "1011") else "cloud")
        return resp.get("result")

    # --- urzadzenia ----------------------------------------------------------------------
    def fetch_devices(self, old: list[dict]) -> list[dict]:
        """Urzadzenia ze wszystkich domow konta, w formacie devices.json (jak tinytuya wizard). Blokujace."""
        s = self.session()
        if not s:
            raise TuyaAppError("Nie jesteś zalogowany aplikacją Tuya.", "auth")
        known = {d.get("id"): d for d in old if isinstance(d, dict)}
        homes = self._call(s, "GET", "/v1.0/m/life/users/homes") or []
        out, seen = [], set()
        for home in homes:
            home_id = str(home.get("ownerId") or home.get("homeId") or "")
            if not home_id:
                continue
            for item in self._call(self.session() or s, "GET", "/v1.0/m/life/ha/home/devices", {"homeId": home_id}) or []:
                dev_id = item.get("id")
                if not dev_id or dev_id in seen or not item.get("local_key"):
                    continue
                seen.add(dev_id)
                dev = {"name": item.get("name") or dev_id, "id": dev_id, "key": item["local_key"],
                       "uuid": item.get("uuid", ""), "category": item.get("category", ""),
                       "product_id": item.get("product_id", ""), "product_name": item.get("product_name", ""),
                       "sub": bool(item.get("sub")), "icon": item.get("icon", "")}
                if item.get("node_id"):
                    dev["node_id"] = item["node_id"]
                prev = known.get(dev_id) or {}
                if prev.get("mapping") and prev.get("key") == dev["key"]:
                    dev["mapping"] = prev["mapping"]          # znane i bez zmian: bez dodatkowego zapytania
                else:
                    dev["mapping"] = self._mapping(dev_id)
                out.append(dev)
        return out

    def _mapping(self, dev_id: str) -> dict:
        """Mapa DPS -> kod (np. 19 -> cur_power, skala) jak w tinytuya; potrzebna do pomiaru pradu."""
        try:
            res = self._call(self.session(), "GET", f"/v1.0/m/life/devices/{dev_id}/status") or {}
        except TuyaAppError as exc:
            log.warning("Mapa DPS %s: %s", dev_id, exc)
            return {}
        out = {}
        for rel in res.get("dpStatusRelationDTOS") or []:
            dp, code = rel.get("dpId"), rel.get("statusCode")
            if dp is None or not code:
                continue
            values = rel.get("valueDesc")
            try:
                values = json.loads(values) if isinstance(values, str) and values else (values or {})
            except ValueError:
                values = {}
            out[str(dp)] = {"code": code, "type": rel.get("valueType", ""), "values": values}
        return out


class _Http:
    """Cienka warstwa nad requests (podmieniana w testach)."""

    def request(self, method: str, url: str, params=None, json_body=None, headers=None) -> dict | None:
        import requests
        try:
            r = requests.request(method, url, params=params, json=json_body, headers=headers, timeout=TIMEOUT)
        except requests.RequestException as exc:
            log.warning("Tuya %s %s: %s", method, url.split("?")[0], exc)
            return None
        try:
            return r.json()
        except ValueError:
            return {"success": False, "code": r.status_code, "msg": r.text[:200]}
