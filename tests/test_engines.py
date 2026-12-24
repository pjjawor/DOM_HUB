"""Silniki glosu (voice_engines.py): wybor i schodzenie nizej, przyciecie nagrania za "Hej Mochi", potwierdzenie
glosem dla urzadzen z ochrona "Pytaj", "Jedno zapytanie" (nagranie prosto do Gemini z narzedziami) i "Rozmowa na
zywo" (Gemini Live na atrapie serwera WebSocket) - z telefonu przez /ws/wake, tak jak w domu."""
import asyncio, base64, json, math, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "app"))
import panel_demo  # noqa: E402  (atrapa modulu speech dla huba)
from domhub.assistant import llm as assistant  # noqa: E402
from domhub.voice import live  # noqa: E402
from domhub.voice import transcribe  # noqa: E402
from domhub.voice import wake  # noqa: E402
from aiohttp import ClientSession, WSMsgType, web  # noqa: E402

N = 0


def ok(cond, msg):
    global N
    if not cond:
        raise AssertionError(msg)
    N += 1


def voice_pcm(seconds=1.5, quiet=0.3):
    out = bytearray(b"\0\0" * int(quiet * 16000))
    for i in range(int(seconds * 16000)):
        env = 0.55 + 0.45 * math.sin(2 * math.pi * 4 * i / 16000)
        out += int(3300 * env * math.sin(2 * math.pi * 220 * i / 16000)).to_bytes(2, "little", signed=True)
    out += b"\0\0" * int(quiet * 16000)
    return bytes(out)


SPEECH = voice_pcm()
HISS = b"".join(int(60 * math.sin(i * 1.7)).to_bytes(2, "little", signed=True) for i in range(32000))

# --- przyciecie nagrania tuz za "Hej Mochi" (czasy slow z Vosk) -------------------------------------
sys.modules.pop("domhub.voice.speech", None)
import importlib  # noqa: E402
speech = importlib.import_module("domhub.voice.speech")
sys.modules["domhub.voice.speech"] = panel_demo.speech          # hub dalej z atrapa


class WRec:
    """Atrapa rozpoznawania z czasami slow: kazda porcja 0,5 s; wynik koncowy na zadanie."""

    def __init__(self, finals):
        self.finals, self.n, self.words_on = dict(finals), 0, False

    def SetWords(self, on):
        self.words_on = on

    def AcceptWaveform(self, pcm):
        self.n += 1
        if self.n in self.finals:
            self.res = self.finals[self.n]
            return True
        return False

    def Result(self):
        text, words = self.res
        return json.dumps({"text": text, "result": words if self.words_on else []})

    def PartialResult(self):
        return json.dumps({"partial": ""})

    def FinalResult(self):
        return json.dumps({"text": ""})


def W(text, t0=0.0, step=0.4):
    return [{"word": w, "start": round(t0 + i * step, 2), "end": round(t0 + i * step + 0.3, 2), "conf": 1}
            for i, w in enumerate(text.split())]


BUILT = {"map": {"hej moczy": "hej mochi", "hej mocy": "hej mochi", "hej domu": "hej domu"}}
chunk = b"\x01\x00" * 8000                       # 0,5 s
words = W("no i wtedy hej moczy zgaś światło")   # "moczy" konczy sie w 1,9 s
u = speech.Utterance(WRec({6: ("no i wtedy hej moczy zgaś światło", words)}), BUILT, 7.0, [chunk] * 3)
for _ in range(3):
    u.feed(chunk)
ok(u.result() == "zgaś światło", u.result())
ok(abs(u.wake_end() - 1.9) < 1e-6, u.wake_end())
cut = int((1.9 - 0.12) * 16000) * 2
ok(len(u.audio()) == len(chunk) * 6 - cut, ("nagranie od konca wolania", len(u.audio())))
u2 = speech.Utterance(WRec({1: ("ile mocy pobiera komputer", W("ile mocy pobiera komputer"))}), BUILT, 7.0, [])
u2.feed(chunk)
ok(u2.wake_end() is None and len(u2.audio()) == len(chunk), "bez wolania (dalsza rozmowa): cale nagranie")
ok(wake.call_end(W("zgaś światło hej moczy"), ["hej mochi"]) is None, "wolanie na koncu nie przycina")


# --- atrapy: Gemini (generateContent) i Gemini Live (WebSocket) --------------------------------------
G = {"calls": [], "mode": "ok", "reply": "Usłyszałam: zgaś światło w pokoju\nGotowe, zgasiłam."}
LV = {"setups": [], "msgs": [], "conns": 0, "reject": 0, "turn": 0, "tool_resp": []}


async def fake_generate(request):
    body = await request.json()
    model = request.match_info["model"]
    G["calls"].append({"model": model, "body": body})
    if "transcribe" in model:
        return web.json_response({"candidates": [{"content": {"parts": [{"audioTranscription": {"text": G.get("tr", "tak")}}]}}]})
    if G["mode"] == "429":
        return web.json_response({"error": {"code": 429}}, status=429)
    last = body["contents"][-1]
    if G["mode"] == "tool" and not any("functionResponse" in p for p in last["parts"]):
        return web.json_response({"candidates": [{"finishReason": "STOP", "content": {"role": "model", "parts": [
            {"functionCall": {"id": "z1", "name": "ustaw_urzadzenie", "args": {"id": "bf_test_room_led", "on": False}}}]}}]})
    return web.json_response({"candidates": [{"finishReason": "STOP", "content": {"role": "model", "parts": [{"text": G["reply"]}]}}]})


async def fake_live(request):
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    LV["conns"] += 1
    ok(request.query.get("key") == "AIza-test", "klucz w adresie Live")
    async for msg in ws:
        m = json.loads(msg.data)
        LV["msgs"].append(m)
        if "setup" in m:
            LV["setups"].append(m["setup"])
            if LV["reject"]:
                LV["reject"] -= 1
                await ws.close(code=1007, message=b"Invalid argument: inputAudioTranscription.customVocabulary")
                return ws
            await ws.send_bytes(json.dumps({"setupComplete": {}}).encode())     # Google: JSON w ramkach binarnych
        elif m.get("realtimeInput", {}).get("activityEnd") is not None:
            LV["turn"] += 1
            q = "zgaś światło w pokoju" if LV["turn"] == 1 else "dziękuję"
            await ws.send_str(json.dumps({"serverContent": {"inputTranscription": {"text": "Hej Mochi, " + q}}}))
            if LV["turn"] == 1:
                await ws.send_str(json.dumps({"toolCall": {"functionCalls": [
                    {"id": "L1", "name": "ustaw_urzadzenie", "args": {"id": "bf_test_room_led", "on": False}}]}}))
                continue
            await ws.send_str(json.dumps({"serverContent": {"outputTranscription": {"text": "Proszę bardzo."}}}))
            await ws.send_str(json.dumps({"serverContent": {"turnComplete": True}}))
        elif "toolResponse" in m:
            LV["tool_resp"].append(m["toolResponse"])
            pcm = base64.b64encode(b"\x10\x00" * 2400).decode()
            await ws.send_str(json.dumps({"serverContent": {"modelTurn": {"parts": [{"inlineData": {"mimeType": "audio/pcm;rate=24000", "data": pcm}}]}}}))
            await ws.send_str(json.dumps({"serverContent": {"outputTranscription": {"text": "Gotowe,"}}}))
            await ws.send_str(json.dumps({"serverContent": {"outputTranscription": {"text": " zgasiłam."}}}))
            await ws.send_str(json.dumps({"serverContent": {"turnComplete": True}}))
    return ws


class FakeCmd:
    def __init__(self, pre):
        self.pcm = bytearray(pre)


class FakeDet:
    """Atrapa StreamWake: pierwsza porcja = slowo budzace, potem `steps` porcji pytania; nagranie = `audio`."""

    def __init__(self, vosk_text, audio, steps=2):
        self.vosk_text, self.audio, self.steps = vosk_text, audio, steps
        self.cmd, self.n, self.gate = None, 0, type("G", (), {"level": "normal"})()

    def feed(self, pcm):
        return "hej mochi"

    def listen(self, seconds=7, pre=False):
        self.cmd, self.n, self.pre = FakeCmd(b"\x02\x00" * 1600 if pre else b""), 0, pre

    def feed_command(self, pcm):
        self.n += 1
        return (self.vosk_text, "") if self.n >= self.steps else (None, "")

    def take_audio(self):
        return self.audio

    def reset(self):
        self.cmd = None


async def phone(cs, port, frames, until=("text", "answer", "live_done"), query="stt=gemini", collect=None):
    """Polaczenie telefonu: ready, potem porcje dzwieku; zwraca zdarzenia do pierwszego z `until`."""
    evs, audio = [], []
    async with cs.ws_connect(f"ws://127.0.0.1:{port}/ws/wake?{query}") as ws:
        evs.append(await ws.receive_json(timeout=5))
        for f in frames:
            await ws.send_bytes(f)
        while True:
            msg = await ws.receive(timeout=8)
            if msg.type == WSMsgType.BINARY:
                audio.append(msg.data)
                continue
            if msg.type != WSMsgType.TEXT:
                break
            m = json.loads(msg.data)
            evs.append(m)
            if m["ev"] in until:
                if collect is not None:
                    await collect(ws, evs, audio)
                break
    return evs, audio


async def main():
    h, runner, _ = await panel_demo.start(18690, days=1)
    app = web.Application()
    app.router.add_post("/v1beta/models/{model}:generateContent", fake_generate)
    app.router.add_get("/live", fake_live)
    r2 = web.AppRunner(app)
    await r2.setup()
    await web.TCPSite(r2, "127.0.0.1", 18691).start()
    gurl = "http://127.0.0.1:18691/v1beta/models/{model}:generateContent"
    transcribe.URL = gurl
    h.cfg["assistant"].update(provider="gemini", gemini_url=gurl, route="llm_only")
    h.voice.live_url = "ws://127.0.0.1:18691/live?key={key}"
    try:
        # --- wybor silnika i schodzenie nizej ---------------------------------------------------------
        ok(h.voice.engine() == "transcribe" and h.voice.engine_now() == "local", "bez klucza: lokalnie")
        h.cfg["gemini"]["api_key"] = "AIza-test"
        ok(h.voice.engine_now() == "transcribe", h.voice.engine_now())
        h.cfg["voice"]["engine"] = "live"
        ok(h.voice.engine_now("phone") == "live" and h.voice.engine_now("home") == "audio", "Live tylko z telefonu, w domu jedno zapytanie")
        h.cfg["assistant"]["provider"] = "claude"
        h.cfg["assistant"]["claude_api_key"] = "sk-test"
        ok(h.voice.engine_now("home") == "transcribe", "Claude nie przyjmuje dzwieku -> przepisanie")
        h.cfg["assistant"].update(provider="gemini", claude_api_key="")
        h.voice.live_block_until = time.time() + 60
        ok(h.voice.engine_now("phone") == "audio", "Live po bledzie: chwilowo jedno zapytanie")
        h.voice.live_block_until = 0
        h.cfg["voice"]["stt"] = "vosk"
        h.cfg["voice"]["engine"] = "transcribe"
        ok(h.voice.engine() == "local", "stary wybor 'tylko Vosk' = lokalnie")
        h.cfg["voice"]["stt"] = "auto"

        # --- potwierdzenie glosem: ochrona "Pytaj" (domyslna dla gniazdek) -------------------------------
        panel_demo.STATE["bf_test_piekarnik"]["1"] = False
        h.cfg["assistant"]["route"] = "local_first"
        r = await h.dialog.handle_text("włącz piekarnik", speak=False)
        ok(r.startswith("Czy na pewno włączyć") and "PIEKARNIK" in r and panel_demo.STATE["bf_test_piekarnik"]["1"] is False,
           ("najpierw pytanie, nic nie wlaczone", r))
        ok(h.voice.engine_now() == "transcribe", "przy pytaniu o potwierdzenie: tekst (przepisanie)")
        r = await h.dialog.handle_text("tak", speak=False)
        ok(r.startswith("Gotowe, włączyłam") and panel_demo.STATE["bf_test_piekarnik"]["1"] is True and h.confirm.pending is None, r)
        r = await h.dialog.handle_text("wyłącz piekarnik", speak=False)
        r = await h.dialog.handle_text("nie", speak=False)
        ok(r.startswith("Dobrze") and panel_demo.STATE["bf_test_piekarnik"]["1"] is True, ("'nie' anuluje", r))
        r = await h.dialog.handle_text("wyłącz piekarnik", speak=False)
        r = await h.dialog.handle_text("jaka jest godzina", speak=False)
        ok(h.confirm.pending is None and panel_demo.STATE["bf_test_piekarnik"]["1"] is True, "inne polecenie: potwierdzenie przepada")
        r = await h.dialog.handle_text("tak", speak=False)
        ok(panel_demo.STATE["bf_test_piekarnik"]["1"] is True, "samo 'tak' bez pytania nic nie wlacza")
        h.prefs.save({"bf_test_piekarnik": {"protect": "none"}})
        r = await h.dialog.handle_text("wyłącz piekarnik", speak=False)
        ok(r == "Gotowe." and panel_demo.STATE["bf_test_piekarnik"]["1"] is False, ("bez ochrony: od razu", r))
        h.prefs.save({"bf_test_piekarnik": {"protect": "confirm"}})
        # model z narzedziem: dostaje "wymaga_potwierdzenia", nic sie nie dzieje
        out = await h.tools.call("ustaw_urzadzenie", {"id": "bf_test_piekarnik", "on": True})
        ok(out["ok"] is False and out["wymaga_potwierdzenia"] and "Czy na pewno włączyć PIEKARNIK?" in out["polecenie"]
           and panel_demo.STATE["bf_test_piekarnik"]["1"] is False, out)
        h.confirm.last_user = ("tak, włącz", time.time())
        out = await h.tools.call("ustaw_urzadzenie", {"id": "bf_test_piekarnik", "on": True})
        ok(out["ok"] is True and panel_demo.STATE["bf_test_piekarnik"]["1"] is True, ("Live: drugie wywolanie po 'tak'", out))
        await h.tools.call("ustaw_urzadzenie", {"id": "bf_test_piekarnik", "on": False})
        h.confirm.last_user = ("nie wiem", time.time())
        out = await h.tools.call("ustaw_urzadzenie", {"id": "bf_test_piekarnik", "on": False})
        ok(out["ok"] is False and panel_demo.STATE["bf_test_piekarnik"]["1"] is True, "bez 'tak' model sam nie potwierdzi")
        h.confirm.pending = None
        # silnik lokalny: bez modelu, nawet przy "wszystko model"
        h.cfg["assistant"]["route"] = "llm_only"
        h.cfg["voice"]["engine"] = "local"
        n0 = len(G["calls"])
        r = await h.dialog.handle_text("zgaś światło", speak=False)
        ok(r == "Gotowe." and len(G["calls"]) == n0, ("tylko lokalnie: bez zapytan do Google", r))

        # --- "Jedno zapytanie": nagranie + narzedzia w jednym zapytaniu --------------------------------
        h.cfg["voice"]["engine"] = "audio"
        h.llm.history = []
        panel_demo.STATE["bf_test_room_led"]["20"] = True
        G["mode"] = "tool"
        res = await h.voice.question(SPEECH, "zgaś", "phone")
        c = [x for x in G["calls"] if "transcribe" not in x["model"]]
        b0 = c[-2]["body"]
        parts = b0["contents"][-1]["parts"]
        ok(res == {"q": "zgaś światło w pokoju", "a": "Gotowe, zgasiłam.", "via": "audio"}, res)
        ok(parts[0]["inlineData"]["mimeType"] == "audio/wav" and "Usłyszałam:" in parts[1]["text"]
           and b0["tools"][0]["functionDeclarations"], "nagranie, instrukcja i narzedzia w jednym zapytaniu")
        ok(panel_demo.STATE["bf_test_room_led"]["20"] is False, "model wykonal polecenie narzedziem")
        ok(h.llm.history[-2] == {"role": "user", "content": "zgaś światło w pokoju"}, "historia z tekstem, nie z nagraniem")
        # cisza: nic nie idzie do Google
        n0 = len(G["calls"])
        res = await h.voice.question(HISS, "", "phone")
        ok(res["via"] == "silence" and len(G["calls"]) == n0, ("szum: nic nie wyslane", res))
        # model nic nie uslyszal
        G.update(mode="ok", reply="Usłyszałam: (nic)")
        res = await h.voice.question(SPEECH, "", "phone")
        ok(res["q"] == "" and res["a"] == "", res)
        # limit -> przepisanie + asystent (pytanie nie przepada), przez minute bez prob
        G.update(mode="429", tr="która godzina")
        res = await h.voice.question(SPEECH, "która", "phone")
        ok(res == {"q": "która godzina", "a": None, "via": "gemini"} and h.voice.audio_block_until > time.time() + 50, res)
        h.voice.audio_block_until = 0
        G.update(mode="ok", reply="Usłyszałam: jaka pogoda\nSłonecznie, 5 stopni.")
        # telefon: odpowiedz od razu w zdarzeniu "answer"
        det = FakeDet("jaka pogoda", SPEECH)

        async def pw(level):
            return det
        h.phones.detector = pw
        h.phones._claim = ("", 0.0)
        async with ClientSession() as cs:
            evs, _ = await phone(cs, 18690, [b"\0" * 3200] * 4)
            ok(evs[0]["engine"] == "audio" and evs[1]["ev"] == "wake" and "live" not in evs[1], evs[:2])
            ok(evs[-1] == {"ev": "answer", "q": "jaka pogoda", "a": "Słonecznie, 5 stopni.", "via": "audio"}, evs[-1])

            # --- Gemini Live: dzwiek na zywo, narzedzie, glos odpowiedzi, dalsza rozmowa w tej samej sesji ----
            h.cfg["voice"]["engine"] = "live"
            panel_demo.STATE["bf_test_room_led"]["20"] = True
            det2 = FakeDet("zgaś światło w pokoju", SPEECH, steps=4)

            async def pw2(level):
                return det2
            h.phones.detector = pw2
            h.phones._claim = ("", 0.0)

            async def follow(ws, evs, audio):
                await ws.send_json({"op": "listen", "seconds": 8})      # dalsza rozmowa bez "Hej Mochi"
                for _ in range(4):
                    await ws.send_bytes(b"\x05\x00" * 800)
                while True:
                    m = await ws.receive(timeout=8)
                    if m.type == WSMsgType.TEXT:
                        evs.append(json.loads(m.data))
                        if evs[-1]["ev"] == "live_done":
                            break
            evs, audio = await phone(cs, 18690, [b"\x03\x00" * 1600] * 6, until=("live_done",), collect=follow)
            kinds = [e["ev"] for e in evs]
            ok(evs[1] == {"ev": "wake", "phrase": "hej mochi", "listen": True, "live": True}, evs[1])
            ok("live_start" in kinds and kinds.count("live_done") == 2, kinds)
            done = [e for e in evs if e["ev"] == "live_done"]
            ok(done[0] == {"ev": "live_done", "q": "zgaś światło w pokoju", "a": "Gotowe, zgasiłam."}, done[0])
            ok(done[1]["q"] == "dziękuję" and done[1]["a"] == "Proszę bardzo.", done[1])
            ok(audio and audio[0] == b"\x10\x00" * 2400, "glos odpowiedzi trafia do telefonu (PCM 24 kHz)")
            ok(panel_demo.STATE["bf_test_room_led"]["20"] is False, "Live: narzedzie zgasilo swiatlo")
            ok(LV["conns"] == 1 and len(LV["setups"]) == 1, ("dalsza rozmowa w tej samej sesji", LV["conns"]))
            su = LV["setups"][0]
            ok(su["model"] == "models/gemini-live-1" and su["generationConfig"]["responseModalities"] == ["AUDIO"]
               and su["realtimeInputConfig"]["automaticActivityDetection"]["disabled"] is True
               and su["inputAudioTranscription"]["languageCodes"] == ["pl-PL"] and "Hej Mochi" in su["inputAudioTranscription"]["customVocabulary"]
               and su["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Kore", su)
            decl = su["tools"][0]["functionDeclarations"]
            ok(all(d.get("behavior") == "BLOCKING" for d in decl), "narzedzia w Live czekaja na wynik")
            ok('id="bf_test_room_led"' in su["systemInstruction"]["parts"][0]["text"], "urzadzenia w instrukcji")
            rt = [m["realtimeInput"] for m in LV["msgs"] if "realtimeInput" in m]
            ok("activityStart" in rt[0] and rt[1]["audio"]["mimeType"] == "audio/pcm;rate=16000"
               and base64.b64decode(rt[1]["audio"]["data"]) == b"\x02\x00" * 1600, "start, potem dzwiek sprzed wolania")
            ok(sum(1 for x in rt if "activityStart" in x) == 2 and sum(1 for x in rt if "activityEnd" in x) == 2, "dwie wypowiedzi")
            ok(LV["tool_resp"][0]["functionResponses"][0]["id"] == "L1" and LV["tool_resp"][0]["functionResponses"][0]["response"]["ok"],
               LV["tool_resp"])
            # serwer odrzuca rozszerzona transkrypcje -> druga proba bez niej; potem blad polaczenia -> nizszy silnik
            LV.update(reject=1, turn=0, conns=0, setups=[])
            det3 = FakeDet("zgaś światło w pokoju", SPEECH, steps=4)

            async def pw3(level):
                return det3
            h.phones.detector = pw3
            h.phones._claim = ("", 0.0)
            evs, _ = await phone(cs, 18690, [b"\x03\x00" * 1600] * 6, until=("live_done", "answer", "text"))
            ok(LV["conns"] == 2 and "inputAudioTranscription" in LV["setups"][1] and not LV["setups"][1]["inputAudioTranscription"],
               ("druga proba bez slownika", LV["setups"]))
            ok(evs[-1]["ev"] == "live_done", evs[-1])
            h.voice.live_url = "ws://127.0.0.1:1/brak?key={key}"
            h.phones._claim = ("", 0.0)
            det3.n = 0
            G.update(mode="ok", reply="Usłyszałam: zgaś światło w pokoju\nGotowe.")
            evs, _ = await phone(cs, 18690, [b"\x03\x00" * 1600] * 6, until=("live_done", "answer", "text"))
            ok(evs[-1]["ev"] == "answer" and evs[-1]["a"] == "Gotowe." and h.voice.live_block_until > time.time() + 200 and h.voice.live_error,
               ("Live nie dziala: odpowiada jedno zapytanie", evs[-1], h.voice.live_error))
            h.voice.live_block_until = 0

        # --- martwy mikrofon DomHuba: panel podpowiada, zeby mowic przez telefon ----------------------------
        lis = speech.VoiceListener({"wake_words": ["hej mochi"], "model_dir": "/brak"}, lambda *a: None)
        lis.started_at = time.time() - 600
        lis.heard_at = time.time() - 400
        h.voice.listener = lis
        ok(h.voice.mic_silent() and h.voice.info and (await h.voice.info())["mic_silent"] is True, "od kilku minut cisza -> podpowiedz")
        lis.heard_at = time.time() - 10
        ok(not h.voice.mic_silent(), "cos slychac -> bez podpowiedzi")
        h.voice.listener = None

        # --- ustawienia przez API --------------------------------------------------------------------
        async with ClientSession() as cs:
            async with cs.get("http://127.0.0.1:18690/api/settings") as rr:
                st = await rr.json()
            v = st["voice"]
            ok([e["id"] for e in v["engines"]] == ["transcribe", "audio", "live", "local"] and v["engine"] == "live"
               and all(e["how"] and e["pros"] and e["cons"] and e["speed"] and e["cost"] for e in v["engines"]), "opisy silnikow")
            async with cs.put("http://127.0.0.1:18690/api/settings", json={"voice": {"engine": "audio", "live_voice": "Aoede"},
                                                                           "assistant": {"gemini_model": "gemini-3.5-flash-lite"}}) as rr:
                st = await rr.json()
            ok(st["ok"] and st["voice"]["engine"] == "audio" and st["voice"]["live_voice"] == "Aoede"
               and st["assistant"]["gemini_model"] == "gemini-3.5-flash-lite", st.get("voice", {}).get("engine"))
            import tomllib
            cfgt = tomllib.loads(h.config.path.read_text(encoding="utf-8"))
            ok(cfgt["voice"]["engine"] == "audio" and cfgt["gemini"]["model"] == "gemini-3.5-flash-lite", cfgt.get("voice"))
            async with cs.put("http://127.0.0.1:18690/api/settings", json={"voice": {"engine": "zly"}}) as rr:
                ok(rr.status == 400, "zly silnik odrzucony")
            async with cs.put("http://127.0.0.1:18690/api/settings", json={"voice": {"live_voice": "Nieznany"}}) as rr:
                ok(rr.status == 400, "zly glos odrzucony")
    finally:
        await r2.cleanup()
        await runner.cleanup()


asyncio.run(main())
print(f"TEST SILNIKOW GLOSU OK: {N} sprawdzen")
