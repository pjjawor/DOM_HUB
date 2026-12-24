"""Glos: polecenie tekstem, mowa, mikrofon i glosnik, nasluch na telefonie."""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from aiohttp import web

from domhub.api.http import body_of, fail, HUB, reply
from domhub.voice import audio, wake
from domhub.voice.phone_session import PhoneSession

log = logging.getLogger("domhub.api")
routes = web.RouteTableDef()


@routes.post("/api/command")
async def command(request):
    hub = request.app[HUB]
    body = await request.json()
    raw = str(body.get("text", ""))[:500]
    text = wake.strip_wake(raw, hub.voice.wake_words())       # "Hej Mochi, zgas swiatlo" / "emoji ..." -> samo polecenie
    if raw.strip() and not text:
        return reply({"reply": "Słucham? Powiedz albo wpisz, co mam zrobić.", "wake_only": True})
    answer = await hub.dialog.handle_text(text, speak=bool(body.get("speak", True)))
    return reply({"reply": answer, "heard": text})


@routes.get("/api/tts")
async def tts(request):
    hub = request.app[HUB]
    # glos Mochi (Piper z DomHuba) jako WAV - odpowiedz czytana na telefonie
    text = request.query.get("text", "").strip()[:500]
    if not text:
        return fail("pusty tekst")
    try:
        data = await hub.sound.speaker.synth(text)
    except Exception as exc:  # noqa: BLE001
        log.warning("Synteza dla telefonu: %s", exc)
        data = None
    if not data:
        return fail("mowa na DomHubie wyłączona", 503)
    return web.Response(body=data, content_type="audio/wav", headers={"Cache-Control": "no-store"})


@routes.get("/ws/wake")
async def ws_wake(request):
    """Nasluch slowa budzacego na telefonie; przebieg i komunikaty: voice/phone_session.py."""
    hub = request.app[HUB]
    ws = web.WebSocketResponse(heartbeat=30, max_msg_size=1 << 16)
    hub.ws_open.add(ws)
    await ws.prepare(request)
    await PhoneSession(hub, ws, request.query).run()
    return ws


@routes.post("/api/say")
async def say(request):
    hub = request.app[HUB]
    body = await request.json()
    asyncio.create_task(hub.voice.say(body.get("text", "")))
    return reply({"ok": True})


@routes.post("/api/voice/listen")
async def listen(request):
    hub = request.app[HUB]
    if not hub.voice.listener:
        return fail(hub.voice.state.get("error") or "głos wyłączony", 200)
    hub.voice.listener.push_to_talk()
    return reply({"ok": True})


@routes.get("/api/voice")
async def voice_get(request):
    hub = request.app[HUB]
    return reply(await hub.voice.info())


@routes.put("/api/voice")
async def voice_put(request):
    hub = request.app[HUB]
    body = await body_of(request)
    try:
        return reply(await hub.voice.save(body))
    except (ValueError, TypeError) as exc:
        return fail(str(exc))


@routes.post("/api/voice/test-mic")
async def voice_test_mic(request):
    hub = request.app[HUB]
    import tempfile
    dev = audio.pick_input(str(hub.cfg["voice"].get("input_device", "auto")), await audio.list_inputs_async())
    out = Path(tempfile.gettempdir()) / "domhub-mic-test.wav"
    if hub.voice.listener:
        hub.voice.listener.muted = True
    try:
        res = await asyncio.get_running_loop().run_in_executor(None, audio.record_test, dev, 3.0, out)
    except Exception as exc:  # noqa: BLE001
        return fail(f"Nie mogę nagrywać: {exc}", 500)
    finally:
        if hub.voice.listener:
            hub.voice.listener.muted = False
    await hub.sound.speaker._play(out)
    return reply(dict(res, ok=True, device=dev if isinstance(dev, str) else "domyślny"))


@routes.post("/api/sound/test")
async def sound_test(request):
    hub = request.app[HUB]
    ok = await hub.sound.apply_volume()
    await hub.sound.speaker.beep()
    return reply({"ok": True, "volume_set": ok})
