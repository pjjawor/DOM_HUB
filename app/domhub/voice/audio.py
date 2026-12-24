"""Mikrofon i glosnik: lista urzadzen, wybor (takze "auto" = USB, gdy podlaczone), test mikrofonu.

Wejscie: sounddevice (PortAudio przez ALSA/PipeWire); urzadzenie zapisywane po NAZWIE (fragment), bo numery
zmieniaja sie po przelozeniu USB. Wyjscie: PipeWire (pw-dump do listy, wpctl set-default do wyboru) -
wszystkie dzwieki (pw-play, glosnosc @DEFAULT_AUDIO_SINK@) ida wtedy do wybranego glosnika.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import shutil
import struct
import wave
from pathlib import Path

log = logging.getLogger("domhub.audio")
AUTO = "auto"
SKIP_INPUTS = {"default", "sysdefault", "pipewire", "pulse", "dmix", "dsnoop", "jack", "lavrate", "samplerate",
               "speexrate", "upmix", "vdownmix", "spdif", "hdmi"}


def is_usb(name: str) -> bool:
    n = (name or "").lower()
    return "usb" in n or "headset" in n or "speakerphone" in n


def list_inputs(query=None) -> list[dict]:
    """Mikrofony widziane przez sounddevice (bez wirtualnych urzadzen ALSA)."""
    try:
        if query is None:
            import sounddevice as sd
            query = sd.query_devices
        devs = query()
    except Exception as exc:  # noqa: BLE001
        log.warning("Lista mikrofonow: %s", exc)
        return []
    out, seen = [], set()
    for d in devs:
        name = str(d.get("name", ""))
        base = name.split(":")[0].strip()
        if d.get("max_input_channels", 0) <= 0 or base.lower() in SKIP_INPUTS or base in seen:
            continue
        seen.add(base)
        out.append({"name": base, "usb": is_usb(name)})
    return out


_LAST_INPUTS: list[dict] = []


async def list_inputs_async(timeout: float = 4.0) -> list[dict]:
    """list_inputs w osobnym watku z limitem czasu (2026-12-19: PortAudio na Chromebooku potrafil zawiesic sie na
    liscie urzadzen ALSA, a wtedy stalo cale asyncio - panel i testy aktualizacji). Watek demon: zawieszony nie
    blokuje wyjscia z programu. Po przekroczeniu czasu: ostatnia znana lista."""
    import threading
    global _LAST_INPUTS
    loop = asyncio.get_running_loop()
    fut = loop.create_future()

    def work():
        res = list_inputs()
        loop.call_soon_threadsafe(lambda: fut.done() or fut.set_result(res))
    threading.Thread(target=work, name="lista-mikrofonow", daemon=True).start()
    try:
        _LAST_INPUTS = await asyncio.wait_for(fut, timeout)
    except asyncio.TimeoutError:
        log.warning("Lista mikrofonow: brak odpowiedzi PortAudio po %.0f s - ostatnia znana lista", timeout)
    return list(_LAST_INPUTS)


def pick_input(setting: str, inputs: list[dict]):
    """Wartosc dla sounddevice: None = domyslne PipeWire, inaczej fragment nazwy."""
    s = (setting or "").strip()
    if s == AUTO:
        usb = [i for i in inputs if i["usb"]]
        return usb[0]["name"] if usb else None
    if not s:
        return None
    if s.isdigit():
        return int(s)
    return s


def parse_pw_dump(data: list) -> dict:
    """Glosniki z pw-dump: [{"id", "name", "node", "usb", "default"}]."""
    default = ""
    for o in data:
        if o.get("type") == "PipeWire:Interface:Metadata" and (o.get("props") or {}).get("metadata.name") == "default":
            for m in o.get("metadata") or []:
                if m.get("key") == "default.audio.sink":
                    v = m.get("value")
                    default = (v.get("name") if isinstance(v, dict) else json.loads(v or "{}").get("name")) or ""
    sinks = []
    for o in data:
        p = ((o.get("info") or {}).get("props")) or {}
        if o.get("type") == "PipeWire:Interface:Node" and p.get("media.class") == "Audio/Sink":
            node = p.get("node.name", "")
            name = p.get("node.description") or p.get("node.nick") or node
            sinks.append({"id": o.get("id"), "name": name, "node": node,
                          "usb": is_usb(name) or "usb" in node.lower(),
                          "bt": node.startswith("bluez_output") or p.get("device.api") == "bluez5", "default": node == default})
    return {"sinks": sinks, "default": default}


async def _run(*cmd, timeout=8) -> tuple[int, str]:
    if not shutil.which(cmd[0]):
        return 127, ""
    proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.DEVNULL)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        return 124, ""
    return proc.returncode, out.decode("utf-8", "replace")


async def list_sinks() -> dict:
    code, out = await _run("pw-dump")
    if code != 0:
        return {"sinks": [], "default": ""}
    try:
        return parse_pw_dump(json.loads(out))
    except ValueError:
        return {"sinks": [], "default": ""}


def choose_sink(setting: str, sinks: list[dict]) -> dict | None:
    """Ktory glosnik ma byc domyslny wg ustawienia (auto/nazwa wezla/opis). None = nic nie zmieniaj."""
    s = (setting or "").strip()
    if not s:
        return None
    if s == AUTO:
        ext = [x for x in sinks if x.get("bt")] + [x for x in sinks if x["usb"]]     # polaczony glosnik Bluetooth, potem USB
        return ext[0] if ext else None
    return next((x for x in sinks if s in (x["node"], x["name"])), None)


async def apply_sink(setting: str) -> str:
    """Ustawia domyslny glosnik w PipeWire, jesli trzeba. Zwraca nazwe aktywnego albo ''."""
    st = await list_sinks()
    want = choose_sink(setting, st["sinks"])
    if want and not want["default"]:
        code, _ = await _run("wpctl", "set-default", str(want["id"]))
        if code == 0:
            log.info("Glosnik: %s", want["name"])
            return want["name"]
    cur = next((x for x in st["sinks"] if x["default"]), None)
    return cur["name"] if cur else ""


def level_db(samples) -> tuple[float, float]:
    """(szczyt, RMS) w dBFS dla probek int16."""
    if not samples:
        return -120.0, -120.0
    peak = max(abs(x) for x in samples) / 32768
    rms = math.sqrt(sum(x * x for x in samples) / len(samples)) / 32768
    db = lambda v: round(20 * math.log10(v), 1) if v > 1e-6 else -120.0  # noqa: E731
    return db(peak), db(rms)


def verdict(peak_db: float, rms_db: float) -> str:
    if peak_db <= -60:
        return "Cisza — mikrofon nie nagrywa (zły wybór, wyciszony albo niepodłączony)."
    if peak_db >= -1:
        return "Za głośno, dźwięk się przesterowuje — odsuń mikrofon albo zmniejsz czułość."
    if peak_db < -30:
        return "Słychać bardzo cicho — mów bliżej albo zwiększ czułość mikrofonu."
    return "Słychać dobrze."


def record_test(device, seconds: float, out: Path, rate: int = 16000) -> dict:
    """Nagrywa probe (blokujace) i zapisuje WAV do odsluchu."""
    import sounddevice as sd
    data = sd.rec(int(seconds * rate), samplerate=rate, channels=1, dtype="int16", device=device)
    sd.wait()
    raw = data.tobytes()
    samples = struct.unpack(f"<{len(raw) // 2}h", raw)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(raw)
    peak, rms = level_db(samples)
    return {"peak_db": peak, "rms_db": rms, "verdict": verdict(peak, rms)}
