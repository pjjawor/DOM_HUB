"""Zapis plikow uslugi: zawsze przez plik tymczasowy i podmiane, wiec brak pradu nie zostawia pol pliku."""
from __future__ import annotations

import json
import os
import re
import tomllib
from pathlib import Path

PRIVATE = 0o600          # klucze, sesje, hasla: tylko dla uzytkownika uslugi


def write_text(path: Path, text: str, mode: int | None = None) -> None:
    """mode: prawa pliku od pierwszej chwili (bez momentu, w ktorym sekret moze przeczytac kazdy)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    if mode is None:
        tmp.write_text(text, encoding="utf-8")
    else:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(tmp, mode)                       # tmp mogl zostac po przerwanym zapisie z innymi prawami
    tmp.replace(path)


def write_json(path: Path, data, mode: int | None = None, indent: int | None = 1) -> None:
    write_text(path, json.dumps(data, ensure_ascii=False, indent=indent), mode)


def write_private_with_backup(path: Path, data) -> None:
    """Klucze urzadzen: poprzednia wersja zostaje obok jako .json.bak."""
    if path.exists():
        bak = path.with_suffix(".json.bak")
        bak.write_bytes(path.read_bytes())
        os.chmod(bak, PRIVATE)
    write_json(path, data, PRIVATE, indent=4)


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


def update_toml(path: Path, section: str, values: dict) -> None:
    """Zapis kilku wartosci do [section]: komentarze i prawa pliku zostaja, zepsuty TOML nie trafi na dysk."""
    text = path.read_text(encoding="utf-8")
    for key, value in values.items():
        text = set_value(text, section, key, value)
    tomllib.loads(text)
    write_text(path, text, path.stat().st_mode & 0o777)          # config ma sekrety: zostaje 640
