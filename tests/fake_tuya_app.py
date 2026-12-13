"""Udawana chmura Tuya dla logowania kodem QR (tuya_app.py) w testach.

Strona serwera zrobiona od strony protokolu: klucz z X-requestId i refresh tokena, sprawdzenie podpisu
X-sign, odszyfrowanie encdata (base64(nonce) + base64(szyfr)), odpowiedz jako base64(nonce || szyfr).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from urllib.parse import urlparse

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

LOGIN = "https://apigw.iotbing.com"
ENDPOINT = "https://apigw.tuyaeu.com"


class FakeTuyaCloud:
    def __init__(self):
        self.user_code = "abc123XY"
        self.scanned = False
        self.qr_issued = 0
        self.access, self.refresh = "acc-1", "ref-1"
        self.expire = 7200
        self.homes = [{"ownerId": "111", "name": "Dom"}, {"ownerId": "222", "name": "Działka"}]
        self.devices = {"111": [
            {"id": "bfLAMP", "name": "Lampa", "local_key": "k-lamp", "category": "dj", "product_id": "p1",
             "product_name": "Żarówka", "sub": False, "uuid": "u1", "ip": "83.1.2.3"},
            {"id": "bfPLUG", "name": "Gniazdko", "local_key": "k-plug", "category": "cz", "product_id": "p2",
             "product_name": "SP6", "sub": False, "uuid": "u2"},
            {"id": "bfCAM", "name": "Kamera bez klucza", "local_key": "", "category": "sp"}],
            "222": [{"id": "bfPLUG", "name": "Gniazdko (udostępnione)", "local_key": "k-plug", "category": "cz"},
                    {"id": "bfHEAT", "name": "Grzejnik", "local_key": "k-heat", "category": "qn"}]}
        self.calls: list[str] = []
        self.fail_refresh = False
        self.offline = False
        self.bad_sign = 0

    # -- pomocnicze serwera --
    def _secret(self, rid: str) -> tuple[str, str]:
        hk = hashlib.md5((rid + self.refresh).encode()).hexdigest()
        return hk, hmac.new(rid.encode(), hk.encode(), hashlib.sha256).hexdigest()[:16]

    @staticmethod
    def _open(enc: str, secret: str) -> dict:
        nonce = base64.b64decode(enc[:16])
        ct = base64.b64decode(enc[16:])
        return json.loads(AESGCM(secret.encode()).decrypt(nonce, ct, None))

    @staticmethod
    def _seal(obj, secret: str) -> str:
        nonce = b"NONCE12bytes"
        return base64.b64encode(nonce + AESGCM(secret.encode()).encrypt(nonce, json.dumps(obj).encode(), None)).decode()

    def request(self, method, url, params=None, json_body=None, headers=None):
        if self.offline:
            return None
        u = urlparse(url)
        path = u.path
        self.calls.append(f"{method} {path}")
        if url.startswith(LOGIN):
            if path.endswith("/qrcode/tokens") and method == "POST":
                if params.get("usercode") != self.user_code:
                    return {"success": False, "code": 1106, "msg": "user code invalid"}
                assert params["clientid"].startswith("HA_") and params["schema"] == "haauthorize"
                self.qr_issued += 1
                return {"success": True, "result": {"qrcode": f"QR{self.qr_issued}"}}
            if "/qrcode/tokens/" in path and method == "GET":
                if not self.scanned:
                    return {"success": False, "code": 1001, "msg": "not scanned"}
                return {"success": True, "t": int(time.time() * 1000), "result": {
                    "access_token": self.access, "refresh_token": self.refresh, "expire_time": self.expire,
                    "uid": "eu123", "terminal_id": "term-1", "endpoint": ENDPOINT, "username": "piotr@example"}}
            raise AssertionError("nieznany adres logowania " + url)
        # zapytania podpisane
        assert url.startswith(ENDPOINT), url
        rid = headers["X-requestId"]
        hk, secret = self._secret(rid)
        q = (params or {}).get("encdata", "")
        b = (json_body or {}).get("encdata", "")
        parts = [f"{k}={headers[k]}" for k in ("X-appKey", "X-requestId", "X-sid", "X-time", "X-token") if headers.get(k)]
        want = hmac.new(hk.encode(), ("||".join(parts) + q + b).encode(), hashlib.sha256).hexdigest()
        if headers.get("X-sign") != want:
            self.bad_sign += 1
            return {"success": False, "code": 1004, "msg": "sign invalid"}
        qp = self._open(q, secret) if q else {}
        if path.startswith("/v1.0/m/token/") and path != "/v1.0/m/token/terminal/expire":
            if self.fail_refresh:
                return {"success": False, "code": 1010, "msg": "token invalid"}
            self.access, self.refresh = self.access + "x", self.refresh + "x"
            return {"success": True, "t": int(time.time() * 1000),
                    "result": self._seal({"expireTime": 7200, "uid": "eu123", "accessToken": self.access,
                                          "refreshToken": self.refresh}, secret)}
        if headers.get("X-token") != self.access:
            return {"success": False, "code": 1010, "msg": "token invalid"}
        if path == "/v1.0/m/life/users/homes":
            return {"success": True, "result": self._seal(self.homes, secret)}
        if path == "/v1.0/m/life/ha/home/devices":
            return {"success": True, "result": self._seal(self.devices.get(qp.get("homeId"), []), secret)}
        if path.startswith("/v1.0/m/life/devices/") and path.endswith("/status"):
            dev = path.split("/")[5]
            rel = [{"dpId": 1, "statusCode": "switch_1", "valueType": "Boolean", "valueDesc": "{}"}]
            if dev == "bfPLUG":
                rel.append({"dpId": 19, "statusCode": "cur_power", "valueType": "Integer",
                            "valueDesc": '{"unit":"W","min":0,"max":99999,"scale":1,"step":1}'})
            return {"success": True, "result": self._seal({"productKey": "p", "dpStatusRelationDTOS": rel}, secret)}
        if path == "/v1.0/m/token/terminal/expire":
            body = self._open(b, secret)
            assert body["terminalId"] == "term-1"
            return {"success": True, "result": self._seal(True, secret)}
        raise AssertionError("nieznany adres " + url)
