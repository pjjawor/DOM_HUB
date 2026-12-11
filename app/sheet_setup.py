#!/usr/bin/env python3
"""DomHub - polaczenie z arkuszami Google (hubctl sheet-setup).

1. Generuje dwa tajne klucze (arkusz zuzycia i arkusz kluczy) albo bierze istniejace z config.toml.
2. Pokazuje je, zebys wkleil je we Wlasciwosciach skryptu obu Apps Script.
3. Pyta o adresy Web App (/exec), sprawdza polaczenie i zapisuje wszystko w config.toml.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import sys
import tomllib
import urllib.request
from pathlib import Path

CFG = Path(os.environ.get("DOMHUB_CONFIG", "/etc/domhub/config.toml"))


def set_value(text: str, section: str, key: str, value) -> str:
    """Ustawia key = value w sekcji [section] pliku TOML (tekst w cudzyslowie, liczby bez), zachowujac komentarze."""
    if isinstance(value, (list, tuple)):
        line = f"{key} = " + json.dumps([str(v) for v in value], ensure_ascii=False)
    elif isinstance(value, bool):
        line = f"{key} = {'true' if value else 'false'}"
    elif isinstance(value, (int, float)):
        line = f"{key} = {value}"
    else:
        line = f'{key} = "{value}"'
    lines = text.splitlines()
    start = None
    for i, ln in enumerate(lines):
        if ln.strip() == f"[{section}]":
            start = i
            break
    if start is None:
        return text.rstrip("\n") + f"\n\n[{section}]\n{line}\n"
    end = len(lines)
    for j in range(start + 1, len(lines)):
        if lines[j].lstrip().startswith("["):
            end = j
            break
    pat = re.compile(rf"^\s*{re.escape(key)}\s*=")
    for j in range(start + 1, end):
        if pat.match(lines[j]):
            comment = ""
            m = re.search(r'(?:"|\d|true|false|\])\s*(#.*)$', lines[j])
            if m:
                comment = "  " + m.group(1)
            lines[j] = line + comment
            return "\n".join(lines) + "\n"
    lines.insert(start + 1, line)
    return "\n".join(lines) + "\n"


def post(url: str, payload: dict, timeout: int = 60) -> dict:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        text = resp.read().decode("utf-8", "replace")
    try:
        return json.loads(text)
    except ValueError:
        return {"ok": False, "error": f"odpowiedz nie jest JSON (sprawdz dostep 'Kazdy' we wdrozeniu): {text[:150]}"}


def check_energy(url: str, secret: str) -> str:
    r = post(url, {"secret": secret, "batch": "test-polaczenia", "hour": [], "min": [], "devices": []})
    if r.get("ok") and r.get("batch") == "test-polaczenia":
        return ""
    return r.get("error") or str(r)


def check_keys(url: str, secret: str) -> str:
    r = post(url, {"secret": secret, "action": "load"})
    if r.get("ok") or r.get("error") == "brak kopii":
        return ""
    return r.get("error") or str(r)


def ask(prompt: str, current: str) -> str:
    hint = f" [Enter = zostaw {current[:45]}...]" if current else ""
    val = input(f"{prompt}{hint}: ").strip()
    return val or current


def main() -> int:
    text = CFG.read_text(encoding="utf-8") if CFG.exists() else ""
    cfg = tomllib.loads(text) if text else {}
    e, k = cfg.get("energy") or {}, cfg.get("keys") or {}
    s_energy = e.get("sheet_secret") or secrets.token_urlsafe(32)
    s_keys = k.get("secret") or secrets.token_urlsafe(32)
    print("Krok 1. W arkuszu \"DomHub – zużycie prądu\": Rozszerzenia -> Apps Script -> Ustawienia projektu ->")
    print("        Wlasciwosci skryptu -> dodaj DOMHUB_SECRET o wartosci:")
    print(f"\n        {s_energy}\n")
    print("Krok 2. W arkuszu \"DomHub – klucze\" tak samo, wlasciwosc DOMHUB_KEYS_SECRET o wartosci:")
    print(f"\n        {s_keys}\n")
    print("Krok 3. W obu: Wdroz -> Nowe wdrozenie -> Aplikacja internetowa (wykonuj jako: Ja, dostep: Kazdy).")
    print("        Skopiuj adresy konczace sie na /exec.\n")
    url_e = ask("Adres Web App arkusza zuzycia", e.get("sheet_url", ""))
    url_k = ask("Adres Web App arkusza kluczy (Enter = pomin)", k.get("url", ""))
    ok = True
    if url_e:
        err = check_energy(url_e, s_energy)
        print("Arkusz zuzycia: " + ("polaczenie OK" if not err else f"BLAD: {err}"))
        ok &= not err
    if url_k:
        err = check_keys(url_k, s_keys)
        print("Arkusz kluczy: " + ("polaczenie OK" if not err else f"BLAD: {err}"))
        ok &= not err
    text = set_value(text, "energy", "sheet_url", url_e)
    text = set_value(text, "energy", "sheet_secret", s_energy)
    text = set_value(text, "keys", "url", url_k)
    text = set_value(text, "keys", "secret", s_keys)
    tomllib.loads(text)  # nie zapisuj zepsutego pliku
    tmp = CFG.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.chmod(tmp, 0o640)
    tmp.replace(CFG)
    print(f"\nZapisano {CFG}." + ("" if ok else " Popraw bledy powyzej i uruchom ponownie hubctl sheet-setup."))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
