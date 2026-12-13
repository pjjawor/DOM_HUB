"""Dostep do panelu z innych urzadzen (komputer w sieci domowej, pozniej telefon przez VPN).

Zasady (szczegoly: docs/ZDALNY-DOSTEP.md):
- Kiosk na Chromebooku dalej laczy sie z 127.0.0.1:8080 bez hasla. Ten port nigdy nie wychodzi poza Chromebooka.
- Dostep zdalny to OSOBNY port (domyslnie 8443, HTTPS) - wlaczany w [remote]. O tym, czy trzeba sie
  zalogowac, decyduje port, na ktory przyszlo polaczenie, a nie adres IP (proxy nie obejdzie hasla).
- Wpuszczane sa tylko adresy z listy `allow` (siec domowa i VPN, np. Tailscale 100.64.0.0/10).
  Przekierowanie portu na routerze z internetu jest odradzane - do tego sluzy VPN.
- Haslo: skrot scrypt w config.toml (hubctl remote-password); sesje: losowy token w ciasteczku
  HttpOnly + Secure + SameSite=Strict, na serwerze tylko skrot SHA-256 (mozna wylogowac urzadzenia).
- Tokeny API (Authorization: Bearer) na przyszla aplikacje na telefon: hubctl remote-token NAZWA.
- Ochrona: blokada po nieudanych logowaniach, sprawdzanie Origin (CSRF i WebSocket), naglowki
  bezpieczenstwa, log logowan.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import secrets
import ssl
import time
from pathlib import Path
from urllib.parse import urlparse

from aiohttp import web

log = logging.getLogger("domhub.remote")

REMOTE_DEFAULTS = {
    "enabled": False,
    "port": 8443,
    "listen": "0.0.0.0",
    "tls": True,
    "tls_cert": "/etc/domhub/remote.crt",
    "tls_key": "/etc/domhub/remote.key",
    "password_hash": "",
    "allow": ["192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12", "100.64.0.0/10", "fd00::/8", "fe80::/10"],
    "session_days": 365,          # zapamietana przegladarka: liczone od OSTATNIEGO uzycia (przedluzane samo)
    "max_failures": 5,
    "lockout_minutes": 15,
    "state_file": "/var/lib/domhub/remote_sessions.json",
}
COOKIE = "domhub_s"
PUBLIC = ("/login", "/api/login", "/static/", "/manifest.webmanifest")
SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}
MIN_PASSWORD = 12


# --- haslo --------------------------------------------------------------------------------
def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"haslo musi miec co najmniej {MIN_PASSWORD} znakow")
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, dklen=32, maxmem=64 * 1024 * 1024, **SCRYPT)
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    return f"scrypt${SCRYPT['n']}${SCRYPT['r']}${SCRYPT['p']}${b64(salt)}${b64(dk)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        kind, n, r, p, salt, dk = stored.split("$")
        if kind != "scrypt":
            return False
        calc = hashlib.scrypt(password.encode("utf-8"), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                              dklen=32, maxmem=64 * 1024 * 1024)
        return hmac.compare_digest(calc, base64.b64decode(dk))
    except (ValueError, TypeError):
        return False


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# --- sesje i tokeny ------------------------------------------------------------------------
class Sessions:
    """Plik JSON (0600) ze skrotami tokenow: sesje przegladarek (wygasaja) i tokeny API (bez terminu)."""

    def __init__(self, path: str, default_days: float = 365):
        self.path = Path(path)
        self.default_days = float(default_days)
        self.data: dict[str, dict] = {}
        self.load()

    def load(self):
        try:
            self.mtime = self.path.stat().st_mtime
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.mtime, self.data = 0.0, {}

    def refresh(self):
        """Tokeny dodane albo odwolane przez hubctl (inny proces) widac bez restartu uslugi."""
        try:
            if self.path.stat().st_mtime != self.mtime:
                self.load()
        except OSError:
            pass

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=1)
        tmp.replace(self.path)
        self.mtime = self.path.stat().st_mtime

    def create(self, kind: str, name: str, ip: str, days: float | None) -> str:
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        self.data[_h(token)] = {"id": secrets.token_hex(4), "kind": kind, "name": name[:60], "ip": ip,
                                "created": now, "last": now, "days": float(days) if days else 0,
                                "expires": now + int(days * 86400) if days else 0}
        self.prune()
        self.save()
        return token

    def check(self, token: str, ip: str, kinds=("session", "token")) -> dict | None:
        if not token:
            return None
        self.refresh()
        s = self.data.get(_h(token))
        now = int(time.time())
        if not s or s["kind"] not in kinds or (s["expires"] and s["expires"] < now):
            return None
        # zapamietana przegladarka: termin liczony od ostatniego uzycia - kto uzywa, nie loguje sie ponownie
        days = s.get("days")
        if days is None and s["expires"] and s["expires"] - s.get("created", now) > 2 * 86400:
            days = self.default_days                      # sesje sprzed tej zmiany (bez "days")
        renewed = False
        if s["kind"] == "session" and days and days >= 1 and s["expires"] - now < days * 86400 - 86400:
            s["expires"], s["days"], renewed = now + int(days * 86400), float(days), True
        if renewed or now - s.get("last", 0) > 300:          # nie zapisuj przy kazdym zapytaniu
            s["last"], s["ip"] = now, ip
            self.save()
        return dict(s, renewed=True) if renewed else s

    def revoke(self, sid: str | None = None, token: str | None = None) -> int:
        before = len(self.data)
        if token:
            self.data.pop(_h(token), None)
        elif sid == "*":
            self.data = {k: v for k, v in self.data.items() if v["kind"] == "token"}
        elif sid:
            self.data = {k: v for k, v in self.data.items() if v["id"] != sid}
        self.save()
        return before - len(self.data)

    def prune(self):
        now = int(time.time())
        self.data = {k: v for k, v in self.data.items() if not v["expires"] or v["expires"] > now}

    def list(self) -> list[dict]:
        return sorted(({k: v[k] for k in ("id", "kind", "name", "ip", "created", "last", "expires")}
                       for v in self.data.values()), key=lambda x: -x["last"])


class Lockout:
    """Blokada adresu po `max_failures` nieudanych logowaniach na `minutes` minut."""

    def __init__(self, max_failures: int, minutes: float):
        self.max, self.window = int(max_failures), float(minutes) * 60
        self.fail: dict[str, list[float]] = {}

    def blocked(self, ip: str) -> float:
        now = time.time()
        hits = [t for t in self.fail.get(ip, []) if now - t < self.window]
        self.fail[ip] = hits
        return (hits[0] + self.window - now) if len(hits) >= self.max else 0.0

    def failed(self, ip: str):
        self.fail.setdefault(ip, []).append(time.time())

    def ok(self, ip: str):
        self.fail.pop(ip, None)


def ip_allowed(ip: str, nets: list[str]) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
        if addr.is_loopback:
            return True
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
            addr = addr.ipv4_mapped
        return any(addr in ipaddress.ip_network(n, strict=False) for n in nets)
    except ValueError:
        return False


def same_origin(request: web.Request) -> bool:
    """Origin (albo Referer) musi wskazywac ten sam host:port. Brak obu = klient nieprzegladarkowy (Bearer)."""
    src = request.headers.get("Origin") or request.headers.get("Referer")
    if not src:
        return True
    try:
        return urlparse(src).netloc.lower() == request.host.lower()
    except ValueError:
        return False


SECURITY_HEADERS = {
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": ("default-src 'self'; img-src * data: blob:; style-src 'self' 'unsafe-inline'; "
                                "script-src 'self' 'unsafe-inline'; connect-src 'self'; font-src 'self'; "
                                "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"),
    "Permissions-Policy": "camera=(), microphone=(self), geolocation=()",   # mikrofon: polecenia glosem z telefonu
}


class Remote:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.sessions = Sessions(cfg["state_file"], cfg.get("session_days", 365))
        self.lock = Lockout(cfg["max_failures"], cfg["lockout_minutes"])
        self.remote_port: int | None = int(cfg["port"]) if cfg.get("enabled") else None

    # --- czy polaczenie przyszlo portem zdalnym -----------------------------------------
    def is_remote(self, request: web.Request) -> bool:
        if self.remote_port is None:
            return False
        sock = request.transport.get_extra_info("sockname") if request.transport else None
        return bool(sock) and int(sock[1]) == self.remote_port

    @staticmethod
    def client_ip(request: web.Request) -> str:
        peer = request.transport.get_extra_info("peername") if request.transport else None
        return peer[0] if peer else (request.remote or "")

    def who(self, request: web.Request) -> dict | None:
        ip = self.client_ip(request)
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            return self.sessions.check(auth[7:].strip(), ip, kinds=("token",))
        return self.sessions.check(request.cookies.get(COOKIE, ""), ip, kinds=("session",))

    def middleware(self):
        remote = self

        @web.middleware
        async def mw(request: web.Request, handler):
            if not remote.is_remote(request):
                request["auth"] = {"local": True}
                return await handler(request)
            ip = remote.client_ip(request)
            if not ip_allowed(ip, remote.cfg["allow"]):
                log.warning("Odrzucono %s (poza lista allow)", ip)
                raise web.HTTPForbidden(text="DomHub: ten adres nie ma dostepu (lista [remote] allow).")
            path = request.path
            public = any(path == p or (p.endswith("/") and path.startswith(p)) for p in PUBLIC)
            user = None if public else remote.who(request)
            if not public and not user:
                if path.startswith("/api/") or path == "/ws" or path.startswith("/ws/"):
                    resp = web.json_response({"ok": False, "error": "wymagane logowanie", "login": True}, status=401)
                else:
                    resp = web.HTTPFound("/login")
                remote._headers(resp)
                if isinstance(resp, web.HTTPException):
                    raise resp
                return resp
            cookie_auth = user and user["kind"] == "session"
            if (cookie_auth and (request.method not in ("GET", "HEAD", "OPTIONS") or path == "/ws" or path.startswith("/ws/"))
                    and not same_origin(request)):
                log.warning("Odrzucono %s %s: obcy Origin", request.method, path)
                raise web.HTTPForbidden(text="DomHub: zapytanie z innej strony (Origin).")
            request["auth"] = {"local": False, "user": user, "ip": ip}
            resp = await handler(request)
            if isinstance(resp, web.StreamResponse) and not resp.prepared:
                remote._headers(resp)
                if user and user.get("renewed") and user["kind"] == "session":   # przedluzone: nowy termin ciasteczka
                    remote.set_cookie(resp, request.cookies.get(COOKIE, ""), user["days"])
            return resp
        return mw

    def _headers(self, resp):
        for k, v in SECURITY_HEADERS.items():
            resp.headers.setdefault(k, v)
        if self.cfg.get("tls", True):
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000")

    # --- logowanie --------------------------------------------------------------------------
    async def login(self, request: web.Request) -> web.Response:
        ip = self.client_ip(request)
        if not self.is_remote(request):
            return web.json_response({"ok": True, "local": True})
        wait = self.lock.blocked(ip)
        if wait:
            return web.json_response({"ok": False, "error": f"Za dużo prób. Spróbuj za {int(wait // 60) + 1} min."},
                                     status=429)
        try:
            body = await request.json()
        except ValueError:
            body = {}
        if not self.cfg.get("password_hash"):
            return web.json_response({"ok": False, "error": "Hasło nie jest ustawione (hubctl remote-password)."},
                                     status=503)
        if not same_origin(request):
            raise web.HTTPForbidden(text="DomHub: obcy Origin")
        if not verify_password(str(body.get("password", "")), self.cfg["password_hash"]):
            self.lock.failed(ip)
            log.warning("Nieudane logowanie z %s", ip)
            await asyncio_sleep(1.0)
            return web.json_response({"ok": False, "error": "Złe hasło."}, status=401)
        self.lock.ok(ip)
        days = float(self.cfg["session_days"]) if body.get("remember", True) else 0.5
        name = str(body.get("name") or request.headers.get("User-Agent", "przegladarka"))[:60]
        token = self.sessions.create("session", name, ip, days)
        log.info("Zalogowano z %s (%s)", ip, name)
        resp = web.json_response({"ok": True})
        self.set_cookie(resp, token, days)
        self._headers(resp)
        return resp

    def set_cookie(self, resp, token: str, days: float):
        # Lax, nie Strict: adres otwarty z innej aplikacji (komunikator, zakladka na ekranie telefonu) tez ma ciasteczko.
        # Przed obcymi stronami chroni sprawdzanie Origin (same_origin) przy kazdej zmianie.
        resp.set_cookie(COOKIE, token, max_age=int(days * 86400), httponly=True, secure=bool(self.cfg.get("tls", True)),
                        samesite="Lax", path="/")

    async def logout(self, request: web.Request) -> web.Response:
        tok = request.cookies.get(COOKIE)
        if tok:
            self.sessions.revoke(token=tok)
        resp = web.json_response({"ok": True})
        resp.del_cookie(COOKIE, path="/")
        return resp

    def status(self) -> dict:
        return {"enabled": bool(self.cfg.get("enabled")), "port": int(self.cfg["port"]), "tls": bool(self.cfg.get("tls")),
                "password_set": bool(self.cfg.get("password_hash")), "allow": list(self.cfg["allow"]),
                "sessions": self.sessions.list()}

    def ssl_context(self) -> ssl.SSLContext | None:
        if not self.cfg.get("tls", True):
            return None
        ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(self.cfg["tls_cert"], self.cfg["tls_key"])
        return ctx


async def asyncio_sleep(s: float):
    import asyncio
    await asyncio.sleep(s)


LOGIN_HTML = """<!DOCTYPE html><html lang="pl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>DomHub - logowanie</title>
<link rel="stylesheet" href="/static/fonts/fonts.css"><style>
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b0e13;color:#eef2f7;font-family:Inter,"DejaVu Sans",sans-serif}
form{width:min(380px,90vw);background:#161c25;border:1px solid #263041;border-radius:20px;padding:28px}
h1{margin:0 0 4px;font-size:24px}p{color:#8a97ab;margin:0 0 18px;font-size:14px}
input{width:100%;box-sizing:border-box;background:#10151c;border:1px solid #263041;border-radius:12px;color:#eef2f7;font:inherit;font-size:17px;padding:13px;margin-bottom:12px}
label{display:flex;gap:8px;align-items:center;color:#8a97ab;font-size:14px;margin-bottom:16px}label input{width:auto;margin:0}
button{width:100%;border:0;border-radius:12px;background:#ffb547;color:#2b1c03;font:inherit;font-weight:700;font-size:17px;padding:13px}
.err{color:#ff6b6b;min-height:20px;font-size:14px;margin-top:10px}</style></head><body>
<form id="f"><h1>DomHub</h1><p>Dostęp zdalny do panelu</p>
<input type="password" id="pw" placeholder="Hasło" autocomplete="current-password" autofocus required>
<input type="text" id="nm" placeholder="Nazwa urządzenia (np. Laptop)" autocomplete="off">
<label><input type="checkbox" id="rm" checked> Zapamiętaj to urządzenie</label>
<button>Zaloguj</button><div class="err" id="e"></div></form>
<script>
// juz zalogowany (zapamietana przegladarka)? od razu do panelu, bez formularza
fetch('/api/whoami', {credentials: 'same-origin'}).then((r) => { if (r.ok) location.replace('/'); }).catch(() => {});
document.getElementById('f').onsubmit = async (ev) => {
  ev.preventDefault();
  const r = await fetch('/api/login', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({password: pw.value, name: nm.value, remember: rm.checked})});
  const j = await r.json().catch(() => ({}));
  if (j.ok) location.href = '/'; else { e.textContent = j.error || 'Błąd logowania'; pw.value = ''; pw.focus(); }
};
</script></body></html>"""
