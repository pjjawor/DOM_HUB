"""Rozpoznawanie pytania: Gemini (atrapa serwera) z zapasem Vosk, koniec wypowiedzi przy naturalnej mowie
(pauza w zdaniu, samo "Hej Mochi", dlugie pytanie), rozmowa w tle przed slowem budzacym, telefon w trybie
"DomHub + Gemini" i tryb "wszystko model" z poleceniami lokalnymi, gdy model nie odpowiada."""
import asyncio, base64, io, json, sys, time, wave
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "app"))
import panel_demo  # noqa: E402  (atrapa modulu speech dla huba)
from domhub.voice import transcribe  # noqa: E402
from domhub.voice import wake  # noqa: E402
from aiohttp import ClientSession, web  # noqa: E402

N = 0


def ok(cond, msg):
    global N
    if not cond:
        raise AssertionError(msg)
    N += 1


# --- ucinanie wolania i rozmowy sprzed niego ------------------------------------------------------
P = ["hej mochi", "hej domu", "komputer"]
for raw, want in (("no i wtedy, hej Mochi, jakie jest zużycie", "jakie jest zużycie"),
                  ("Hej Mochi, jakie jest teraz zużycie?", "jakie jest teraz zużycie?"),
                  ("hej moczy ile mocy pobiera komputer", "ile mocy pobiera komputer"),
                  ("ile mocy pobiera komputer", "ile mocy pobiera komputer"),
                  ("komputer, zgaś światło", "zgaś światło"),
                  ("tak, hej domu zgaś światło", "zgaś światło"),
                  ("Mochi zgaś lampę", "zgaś lampę"),
                  ("emoji ile prądu", "ile prądu"),
                  ("hej mochi", "")):
    ok(wake.cut_through(raw, P) == want, (raw, wake.cut_through(raw, P), want))
ok(transcribe.clean("„Hej Mochi, zgaś światło.”", P) == "zgaś światło." and transcribe.clean("[cisza]") == "", "czyszczenie tekstu z Gemini")
w = transcribe.pcm_to_wav(b"\1\0" * 16000)
with wave.open(io.BytesIO(w)) as f:
    ok(f.getframerate() == 16000 and f.getnchannels() == 1 and f.getnframes() == 16000, "WAV 16 kHz mono")


# --- koniec wypowiedzi (Utterance) na atrapie rozpoznawania i zegara ------------------------------
sys.modules.pop("domhub.voice.speech", None)
import importlib  # noqa: E402
speech = importlib.import_module("domhub.voice.speech")       # prawdziwy modul (Utterance nie potrzebuje biblioteki vosk)
BUILT = {"map": {"hej moczy": "hej mochi", "hej mocy": "hej mochi", "hej domu": "hej domu"}}


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class Rec:
    """Kolejne porcje dzwieku -> ("f", tekst) wynik koncowy (Vosk skonczyl zdanie po ciszy) albo ("p", tekst)."""

    def __init__(self, script):
        self.script, self.out, self.part = list(script), "", ""

    def AcceptWaveform(self, pcm):
        kind, text = self.script.pop(0) if self.script else ("p", "")
        if kind == "f":
            self.out, self.part = text, ""
            return True
        self.part = text
        return False

    def Result(self):
        return json.dumps({"text": self.out})

    def PartialResult(self):
        return json.dumps({"partial": self.part})

    def FinalResult(self):
        return json.dumps({"text": ""})


from array import array  # noqa: E402
VOICE = array("h", [8000, -8000] * 2000).tobytes()     # 0,25 s "mowy" (glosno) - dla bramki ciszy to glos
QUIET = b"\1" * 8000                                    # 0,25 s cichego tla (-42 dBFS)


def run(script, pre=0, seconds=7.0, step=0.25, grace=0.7, audio=VOICE):
    clk = Clock()
    speech.Utterance.GRACE = grace
    u = speech.Utterance(Rec(script), BUILT, seconds, [b"\0" * 8000] * pre, clock=clk)
    for i in range(400):
        clk.t += step
        done, prev = u.feed(audio)
        if done:
            return u.result(), clk.t - 100.0, len(u.audio())
    return None, clk.t - 100.0, 0


# jednym tchem: cale pytanie juz w dzwieku sprzed wykrycia (pre) -> koniec po zapasie GRACE
t, took, n = run([("f", "hej moczy jakie jest teraz zużycie")] + [("p", "")] * 20, pre=1)
ok(t == "jakie jest teraz zużycie" and took <= 1.0 and n == 8000 + 8000 * int(took / 0.25), ("jednym tchem", t, took, n))
# pauza w srodku zdania: Vosk konczy "jakie jest", mowa wraca w zapasie -> obie czesci razem
t, took, _ = run([("p", "jakie"), ("f", "jakie jest"), ("p", ""), ("p", "teraz"), ("f", "teraz zużycie")] + [("p", "")] * 20)
ok(t == "jakie jest teraz zużycie", ("pauza w zdaniu nie ucina pytania", t))
# bez zapasu (dawne zachowanie) to samo pytanie bylo uciete
t0, _, _ = run([("p", "jakie"), ("f", "jakie jest"), ("p", ""), ("p", "teraz"), ("f", "teraz zużycie")], grace=0)
ok(t0 == "jakie jest", ("bez zapasu: uciete (dla porownania)", t0))
# samo "Hej Mochi", pauza, potem pytanie
t, took, _ = run([("f", "hej moczy"), ("p", ""), ("p", ""), ("p", ""), ("p", "zgaś"), ("f", "zgaś światło")] + [("p", "")] * 20)
ok(t == "zgaś światło", ("samo wolanie i pauza: czeka na pytanie", t))
# dlugie pytanie: mowa trwa dluzej niz czas na polecenie -> termin sie przesuwa
long_script = [("p", "co mogę ugotować")] * 40 + [("f", "co mogę ugotować z ziemniaków jajek i cebuli na obiad dla dwóch osób")] + [("p", "")] * 20
t, took, _ = run(long_script, seconds=3.0)
ok(t.startswith("co mogę ugotować z ziemniaków") and took > 10, ("dlugie pytanie nie urwane po 3 s", t, took))
# cisza: koniec po czasie, pusty wynik
t, took, _ = run([("p", "")] * 100, seconds=3.0)
ok(t == "" and 3.0 <= took <= 3.5, ("cisza: koniec po czasie", t, took))
# granica: najwyzej MAX_SECONDS
t, took, _ = run([("p", "bla bla")] * 200, seconds=3.0)
ok(took <= speech.Utterance.MAX_SECONDS + 0.5, ("ciagla mowa w tle: najwyzej 20 s", took))
# halas, przy ktorym Vosk nie konczy zdania: tekst czesciowy stoi, w dzwieku cisza -> koniec po ok. 1,5 s,
# a nie po 20 s (2026-12-18)
t, took, _ = run([("p", "zgaś")] * 2 + [("p", "zgaś światło")] * 200, seconds=3.0, audio=QUIET)
ok(1.5 <= took <= 2.6, ("stojacy tekst + cisza: koniec bez czekania na termin", took))
# ten sam stojacy tekst, ale ktos dalej mowi (glos w dzwieku) -> nie ucinamy
t, took, _ = run([("p", "co mogę ugotować")] * 40 + [("f", "co mogę ugotować z ziemniaków")] + [("p", "")] * 20, seconds=3.0)
ok(took > 10 and t.startswith("co mogę ugotować z"), ("mowa trwa: stojacy tekst nie konczy pytania", took, t))
speech.Utterance.GRACE = 0.7


# --- Gemini na atrapie serwera ----------------------------------------------------------------------
import math  # noqa: E402
from domhub.voice import vad  # noqa: E402


def voice_pcm(seconds=2.0, quiet=0.5):
    """Nagranie "jak mowa": cisza, ton 220 Hz z modulacja (sylaby) ok. -20 dBFS, cisza."""
    out = bytearray()
    for i in range(int(quiet * 16000)):
        out += (0).to_bytes(2, "little", signed=True)
    for i in range(int(seconds * 16000)):
        env = 0.55 + 0.45 * math.sin(2 * math.pi * 4 * i / 16000)
        out += int(3300 * env * math.sin(2 * math.pi * 220 * i / 16000)).to_bytes(2, "little", signed=True)
    for i in range(int(quiet * 16000)):
        out += (0).to_bytes(2, "little", signed=True)
    return bytes(out)


SPEECH = voice_pcm()
HISS = bytes(b"".join(int(60 * math.sin(i * 1.7)).to_bytes(2, "little", signed=True) for i in range(48000)))
r = vad.analyze(SPEECH)
ok(vad.has_speech(SPEECH) and 1.8 <= r["speech_s"] <= 2.2, ("bramka glosu: mowa", r))
ok(not vad.has_speech(HISS) and not vad.has_speech(b"\0" * 64000), ("bramka glosu: szum i cisza to nie mowa", vad.analyze(HISS)))
loud = voice_pcm(4.0, quiet=0.0)       # ciagla mowa bez pauz (percentyl tla to juz glos)
ok(vad.has_speech(loud), ("ciagla glosna mowa przechodzi", vad.analyze(loud)))
ok(transcribe.clean("yyy włącz eee światło", P) == "włącz światło", transcribe.clean("yyy włącz eee światło", P))
voc = transcribe.vocabulary(["LODÓWKA", "ROOM LED", "Kuchnia", "Pokój"], ["hej mochi", "hej domu"])
ok(voc[:3] == ["Hej Mochi", "Hej Domu", "Mochi"] and "lodówka" in voc and "Kuchnia" in voc, voc)

G = {"mode": "ok", "text": "Hej Mochi, jakie jest teraz zużycie?", "calls": [], "delay": 0}


async def fake_gemini(request):
    body = await request.json()
    model = request.match_info["model"]
    G["calls"].append({"model": model, "key": request.headers.get("x-goog-api-key"), "body": body})
    if G["delay"]:
        await asyncio.sleep(G["delay"])
    gen = body.get("generationConfig", {})
    if "transcribe" in model:
        if G["mode"] == "notrans":
            return web.json_response({"error": {"message": "models/x is not found"}}, status=404)
        if G["mode"] == "novocab" and "customVocabulary" in gen.get("audioTranscriptionConfig", {}):
            return web.json_response({"error": {"message": "Unknown name customVocabulary"}}, status=400)
        if G["mode"] in ("429", "403", "500"):
            return web.json_response({"error": {"message": "x"}}, status=int(G["mode"]))
        return web.json_response({"candidates": [{"content": {"role": "model", "parts": [
            {"audioTranscription": {"text": G["text"], "languageCode": "pl"}}]}, "finishReason": "STOP"}]})
    if G["mode"] == "nothink" and "thinkingConfig" in gen:
        return web.json_response({"error": {"message": "thinkingConfig is not supported (thinking_level)"}}, status=400)
    if G["mode"] in ("429", "403", "500"):
        return web.json_response({"error": {"message": "x"}}, status=int(G["mode"]))
    return web.json_response({"candidates": [{"content": {"parts": [{"text": "myśli...", "thought": True}, {"text": G["text"]}]},
                                              "finishReason": "STOP"}]})


async def gemini_tests():
    app = web.Application()
    app.router.add_post("/m/{model}", fake_gemini)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 18671).start()
    transcribe.URL = "http://127.0.0.1:18671/m/{model}"
    vcfg = dict(transcribe.STT_DEFAULTS, stt_timeout=1.5)
    gcfg = {"api_key": "", "model": "gemini-test"}
    async with ClientSession() as s:
        st = transcribe.Transcriber(vcfg, gcfg, lambda: s, hints=lambda: ["LODÓWKA", "ROOM LED"])
        pcm = SPEECH
        r = await st.transcribe(pcm, "jakie jest zużycie", P)
        ok(r == {"text": "jakie jest zużycie", "source": "vosk", "error": ""} and not G["calls"], "bez klucza: Vosk, bez zapytania")
        gcfg["api_key"] = "klucz-test"
        # model do przepisywania mowy (gemini-transcribe-1): pl-PL, slownik, bez polecenia
        r = await st.transcribe(pcm, "szczególnie", P)
        c = G["calls"][-1]
        parts = c["body"]["contents"][0]["parts"]
        conf = c["body"]["generationConfig"]["audioTranscriptionConfig"]
        ok(r["source"] == "gemini" and r["text"] == "jakie jest teraz zużycie?", r)
        ok(c["model"] == "gemini-transcribe-1" and c["key"] == "klucz-test", ("model do mowy i klucz", c["model"]))
        ok(len(parts) == 1 and parts[0]["inlineData"]["mimeType"] == "audio/wav"
           and base64.b64decode(parts[0]["inlineData"]["data"])[:4] == b"RIFF", "samo nagranie WAV, bez polecenia")
        ok(conf["languageCodes"] == ["pl-PL"] and conf["mode"] == "VERBATIM" and "Hej Mochi" in conf["customVocabulary"]
           and "lodówka" in conf["customVocabulary"], ("polski i slownik", conf))
        ok(st.status()["model"] == "gemini-transcribe-1" and st.status()["last_model"] == "gemini-transcribe-1", st.status())
        G["text"] = "no i wtedy hej Mochi zgaś światło w kuchni"
        r = await st.transcribe(pcm, "", P)
        ok(r["text"] == "zgaś światło w kuchni", ("rozmowa przed wolaniem ucieta", r))
        # cisza: Vosk nic nie slyszal i nie ma glosu -> nic nie idzie do Google (model nie zgaduje z szumu)
        n0 = len(G["calls"])
        r = await st.transcribe(HISS, "", P)
        ok(r == {"text": "", "source": "silence", "error": ""} and len(G["calls"]) == n0 and st.status()["silence"] == 1,
           ("szum bez mowy: nic nie wyslane", r))
        # Vosk cos slyszal -> nagranie idzie, nawet ciche (Vosk rzadko zmysla dlugie zdania)
        r = await st.transcribe(HISS, "zgaś światło", P)
        ok(len(G["calls"]) == n0 + 1, "z tekstem Vosk nagranie idzie mimo cichego dzwieku")
        # slownik odrzucony -> bez niego, zapamietane
        G.update(mode="novocab", text="zapal lampę")
        n0 = len(G["calls"])
        r = await st.transcribe(pcm, "zapal", P)
        ok(r["text"] == "zapal lampę" and len(G["calls"]) == n0 + 2 and not st.vocab_ok, ("bez slownika", r))
        st.vocab_ok = True
        # model do mowy niedostepny dla klucza -> ogolny model z poleceniem "przepisz" (przez godzine)
        G.update(mode="notrans", text="Hej Mochi, zgaś światło")
        n0 = len(G["calls"])
        r = await st.transcribe(pcm, "zgaś", P)
        c = G["calls"][-1]
        ok(r["text"] == "zgaś światło" and len(G["calls"]) == n0 + 2 and c["model"] == "gemini-test" and st.alt_until > time.time() + 3000,
           ("zapas: ogolny model", r, c["model"]))
        gparts = c["body"]["contents"][0]["parts"]
        ok("LODÓWKA" in gparts[1]["text"] and "PO słowie wywołującym" in gparts[1]["text"], "polecenie i nazwy dla ogolnego modelu")
        ok(c["body"]["generationConfig"].get("thinkingConfig") == {"thinkingLevel": "minimal"}, "bez dlugiego myslenia")
        # ogolny model nie zna thinkingLevel -> ponowienie bez niego, zapamietane
        G.update(mode="nothink", text="zgaś światło")
        n0 = len(G["calls"])
        r = await st.transcribe(pcm, "zgaś", P)
        ok(r["text"] == "zgaś światło" and len(G["calls"]) == n0 + 2 and not st.thinking, ("ponowienie bez thinkingLevel", r))
        r = await st.transcribe(pcm, "zgaś", P)
        ok(r["source"] == "gemini" and len(G["calls"]) == n0 + 3, "kolejne od razu bez thinkingLevel")
        st.alt_until = 0
        # nic nie uslyszal: przy 1-2 slowach z Vosk wierzymy Gemini, przy dluzszym tekscie zostaje Vosk
        G.update(mode="ok", text="")
        r = await st.transcribe(pcm, "yyy", P)
        ok(r == {"text": "", "source": "gemini", "error": ""}, ("szum: pusto", r))
        r = await st.transcribe(pcm, "włącz światło w kuchni", P)
        ok(r["text"] == "włącz światło w kuchni" and r["source"] == "vosk", ("Gemini pusto, Vosk ma pytanie", r))
        G["text"] = "Oczywiście! " + "Zużycie prądu to ilość energii... " * 20
        r = await st.transcribe(pcm, "ile prądu", P)
        ok(r["source"] == "vosk" and r["text"] == "ile prądu", "odpowiedz zamiast przepisania -> Vosk")
        r = await st.transcribe(b"\0" * 1000, "ile", P)
        ok(r["source"] == "vosk", "za krotkie nagranie -> Vosk")
        # limit -> Vosk i chwilowa przerwa (bez czekania przy kolejnych pytaniach)
        G.update(mode="429", text="x")
        r = await st.transcribe(pcm, "zgaś światło", P)
        n1 = len(G["calls"])
        ok(r["source"] == "vosk" and r["text"] == "zgaś światło" and "limit" in r["error"] and st.status()["paused_s"] > 60, r)
        r = await st.transcribe(pcm, "zapal", P)
        ok(r["text"] == "zapal" and len(G["calls"]) == n1, "w przerwie bez zapytan do Gemini")
        st.block_until = 0
        # brak odpowiedzi w czasie -> Vosk po stt_timeout i przerwa 30 s
        G.update(mode="ok", text="zgaś", delay=3)
        t0 = time.monotonic()
        r = await st.transcribe(pcm, "zgaś światło", P)
        took = time.monotonic() - t0
        ok(r["source"] == "vosk" and r["text"] == "zgaś światło" and took < 2.2 and st.status()["paused_s"] > 20, ("za dlugo -> Vosk", r, took))
        G["delay"] = 0
        st.block_until = 0
        vcfg["stt"] = "vosk"
        n2 = len(G["calls"])
        r = await st.transcribe(pcm, "zgaś", P)
        ok(r["source"] == "vosk" and len(G["calls"]) == n2 and not st.enabled(), "tryb tylko Vosk")
        vcfg["stt"] = "auto"
        ok(st.status()["gemini"] >= 5 and st.status()["vosk"] >= 5, st.status())
    await runner.cleanup()


asyncio.run(gemini_tests())


# --- usluga: glosnik w domu, telefon (stt=gemini), tryb "wszystko model" ----------------------------
class FakeDet:
    """Atrapa StreamWake: pierwsza porcja = slowo budzace, potem pytanie; nagranie oddaje take_audio."""

    def __init__(self, vosk_text):
        self.vosk_text, self.cmd, self.n, self.gate = vosk_text, None, 0, type("G", (), {"level": "normal"})()

    def feed(self, pcm):
        return "hej mochi"

    def listen(self, seconds=7, pre=False):
        self.cmd, self.n, self.pre = True, 0, pre

    def feed_command(self, pcm):
        self.n += 1
        return (self.vosk_text, "") if self.n >= 2 else (None, "jakie")

    def take_audio(self):
        return SPEECH

    def reset(self):
        self.cmd = None


async def hub_tests():
    h, runner, _ = await panel_demo.start(18672, days=1)
    app = web.Application()
    app.router.add_post("/m/{model}", fake_gemini)
    grun = web.AppRunner(app)
    await grun.setup()
    await web.TCPSite(grun, "127.0.0.1", 18673).start()
    transcribe.URL = "http://127.0.0.1:18673/m/{model}"
    G.update(mode="ok", text="Hej Mochi, jakie jest teraz zużycie", delay=0)
    h.cfg["gemini"]["api_key"] = "klucz-test"
    h.stt.block_until = 0
    heard = []
    orig = h.dialog.handle_text

    async def spy(text, speak=True):
        heard.append(text)
        return "ok"
    h.dialog.handle_text = spy
    try:
        # glosnik w domu: tekst z Vosk ("zużycie") + nagranie -> Gemini daje cale pytanie
        h.voice.listener = type("L", (), {"last_pcm": SPEECH, "report": {"active": {}, "missing": [], "device": ""}})()
        h.voice.on_event("command", "zużycie")
        for _ in range(50):
            await asyncio.sleep(0.05)
            if heard:
                break
        ok(heard == ["jakie jest teraz zużycie"] and h.voice.state.get("stt") == "gemini", ("dom: Gemini zamiast samego 'zużycie'", heard))
        # bez internetu do Gemini (blad serwera) -> tekst z Vosk, pytanie nie przepada
        G["mode"] = "500"
        heard.clear()
        h.voice.on_event("command", "jakie jest zużycie")
        for _ in range(50):
            await asyncio.sleep(0.05)
            if heard:
                break
        ok(heard == ["jakie jest zużycie"] and h.voice.state.get("stt") == "vosk", ("dom: blad Gemini -> Vosk", heard))
        G["mode"] = "ok"
        h.voice.listener = None
        # telefon: /ws/wake?stt=gemini
        det = FakeDet("zużycie")

        async def fake_phone_wake(level):
            return det
        h.phones.detector = fake_phone_wake
        async with ClientSession() as cs:
            async with cs.ws_connect("ws://127.0.0.1:18672/ws/wake?stt=gemini") as ws:
                m = await ws.receive_json(timeout=5)
                ok(m["stt"] == "gemini" and m["gemini"] is True, m)
                await ws.send_bytes(b"\0" * 3200)
                m = await ws.receive_json(timeout=5)
                ok(m["ev"] == "wake" and m["listen"] is True and det.pre is True, ("telefon: pytanie z dzwiekiem sprzed wolania", m))
                await ws.send_bytes(b"\0" * 3200)
                ok((await ws.receive_json(timeout=5))["ev"] == "partial", "podglad")
                await ws.send_bytes(b"\0" * 3200)
                m = await ws.receive_json(timeout=5)
                if m["ev"] == "partial":
                    m = await ws.receive_json(timeout=5)
                ok(m == {"ev": "text", "text": "jakie jest teraz zużycie", "via": "gemini"}, ("telefon: tekst z Gemini", m))
            # tryb tylko DomHub (stt=hub): bez Gemini
            n0 = len(G["calls"])
            det2 = FakeDet("zgaś światło")

            async def fake_phone_wake2(level):
                return det2
            h.phones.detector = fake_phone_wake2
            h.phones._claim = ("", 0.0)          # nowe "Hej Mochi" (poprzednie w oknie 1,5 s = duplikat)
            async with cs.ws_connect("ws://127.0.0.1:18672/ws/wake?stt=hub") as ws:
                await ws.receive_json(timeout=5)
                await ws.send_bytes(b"\0" * 3200)
                await ws.receive_json(timeout=5)
                await ws.send_bytes(b"\0" * 3200)
                await ws.receive_json(timeout=5)
                await ws.send_bytes(b"\0" * 3200)
                m = await ws.receive_json(timeout=5)
                ok(m == {"ev": "text", "text": "zgaś światło", "via": "vosk"} and len(G["calls"]) == n0, ("stt=hub bez Gemini", m))
        h.dialog.handle_text = orig
        # tryb "wszystko model": odpowiada model; gdy nie odpowiada - polecenie lokalnie
        asked = []

        async def fake_ask(text, ctx):
            asked.append(text)
            h.llm.last_failed = False
            return "Teraz dom pobiera 230 W."
        h.cfg["assistant"]["provider"] = "gemini"
        h.cfg["assistant"]["route"] = "llm_only"
        real_ask = h.llm.ask
        h.llm.ask = fake_ask
        r = await h.dialog.handle_text("jaka jest godzina", speak=False)
        ok(r == "Teraz dom pobiera 230 W." and asked == ["jaka jest godzina"], ("wszystko model: nawet proste pytanie", r))

        async def dead_ask(text, ctx):
            asked.append(text)
            h.llm.last_failed = True
            return "Nie udało się połączyć z Gemini. Sprawdź internet."
        h.llm.ask = dead_ask
        r = await h.dialog.handle_text("jaka jest godzina", speak=False)
        ok(r.startswith("Jest ") and ":" in r, ("model nie odpowiada -> godzina lokalnie", r))
        r = await h.dialog.handle_text("napisz wiersz o kotach", speak=False)
        ok(r.startswith("Nie udało się połączyć"), ("czego nie umie lokalnie: komunikat modelu", r))
        h.cfg["assistant"]["route"] = "local_first"
        h.llm.ask = fake_ask
        asked.clear()
        r = await h.dialog.handle_text("jaka jest godzina", speak=False)
        ok(r.startswith("Jest ") and asked == [], "najpierw lokalnie: godzina bez modelu")
        h.llm.ask = real_ask
        # ustawienia przez API
        async with ClientSession() as cs:
            async with cs.put("http://127.0.0.1:18672/api/settings", json={"assistant": {"route": "llm_only"}}) as r2:
                res = await r2.json()
            ok(res["assistant"]["route"] == "llm_only", res.get("assistant"))
            async with cs.put("http://127.0.0.1:18672/api/settings", json={"assistant": {"route": "zle"}}) as r2:
                ok(r2.status == 400, "zla trasa odrzucona")
            async with cs.get("http://127.0.0.1:18672/api/voice") as r2:
                v = await r2.json()
            ok(v["stt"]["mode"] == "auto" and v["stt"]["enabled"] is True, v["stt"])
    finally:
        await grun.cleanup()
        await runner.cleanup()


asyncio.run(hub_tests())
print(f"TEST ROZPOZNAWANIA MOWY OK: {N} sprawdzen")
