"""Testy glosu: slowa budzace (warianty dla Vosk), wybor mikrofonu i glosnika, nasluch na atrapach
vosk/sounddevice (slowo budzace -> polecenie) i API /api/voice.

Uruchom: python -I tests/test_voice.py
"""
import asyncio
import json
import sys
import threading
import time
import tomllib
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import panel_demo  # noqa: E402  (atrapy tinytuya i speech dla uslugi)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from domhub.voice import audio  # noqa: E402
from domhub.voice import wake  # noqa: E402

N = 0


def ok(cond, msg):
    global N
    if not cond:
        print("BLAD:", msg)
        sys.exit(1)
    N += 1
    print("  OK", msg if len(str(msg)) < 110 else str(msg)[:110] + "...")


print("slowa budzace")
ok(wake.canonical("Hej Mocchi!") == "hej mochi" and wake.canonical("hey  MOCHI") == "hej mochi", "Mocchi/hey -> hej mochi")
ok(wake.check_phrases(["Hej Mocchi", "hej mochi", "Hej domu"]) == ["hej mochi", "hej domu"], "bez dubli")
for bad in ([], ["a b c d"], ["x" * 40], ["123"], ["a", "b", "c", "d", "e"]):
    try:
        wake.check_phrases(bad)
        ok(False, f"przepuscil {bad}")
    except ValueError:
        pass
ok(True, "zle frazy odrzucone (puste, 4 slowa, za dlugie, cyfry, za duzo fraz)")
v = wake.variants("hej mochi")
ok(v[0] == "hej mochi" and "hej moczy" in v and "hej mocy" in v and len(v) <= wake.MAX_VARIANTS, v)
VOCAB = {"hej", "moczy", "mocy", "domu", "komputer", "zgaś", "światło"}
b = wake.build(["hej mochi", "hej domu", "hej zzzq"], lambda w: w in VOCAB)
ok(b["active"]["hej mochi"] == ["hej moczy", "hej mocy"] and b["active"]["hej domu"] == ["hej domu"], b["active"])
ok(b["missing"] == ["hej zzzq"] and "hej" not in b["grammar"] and b["grammar"][-1] == "[unk]",
   "fraza z nieznanym slowem nie trafia do gramatyki (nie zostaje samo 'hej')")
ok(all(all(w in VOCAB for w in g.split()) for g in b["grammar"][:-1]), "w gramatyce tylko slowa ze slownika")
m = b["map"]
ok(wake.match("hej moczy", m) == "hej mochi" and wake.match("[unk] hej mocy", m) == "hej mochi", "rozpoznanie wariantu")
ok(wake.match("ile mocy", m) is None and wake.match("hej", m) is None and wake.match("hejka moczy", m) is None,
   "bez budzenia od pojedynczych slow")
ok(wake.match("Hej, domu!", m) == "hej domu", "interpunkcja i wielkie litery")

print("wolanie Mochi na poczatku polecenia (telefon: rozpoznawanie mowy Google)")
W = ["hej mochi", "hej domu"]
for heard, want in [("emoji Ile prądu Zużyłem", "Ile prądu Zużyłem"), ("Hej Mochi, zgaś światło", "zgaś światło"),
                    ("hey moczi która godzina", "która godzina"), ("Mochi! włącz lampę", "włącz lampę"),
                    ("Hej, Mochi. Hej Mochi zgaś", "zgaś"), ("hej domu, zapal", "zapal"), ("hej moczy", ""), ("emoji", ""), ("hej mafii która jest godzina", "która jest godzina"), ("mafii nie ma", "mafii nie ma"),
                    ("Moc teraz", "Moc teraz"), ("emotikony w telefonie", "emotikony w telefonie"),
                    ("ile prądu zużył komputer", "ile prądu zużył komputer"), ("hej, zgaś światło", "hej, zgaś światło")]:
    ok(wake.strip_wake(heard, W) == want, f"{heard!r} -> {wake.strip_wake(heard, W)!r}")
ok(wake.strip_wake("komputer zgaś", ["komputer"]) == "zgaś" and wake.strip_wake("komputer zgaś", W) == "komputer zgaś",
   "wlasne slowo budzace ucinane tylko, gdy jest ustawione")

print("mikrofon i glosnik")
devs = [{"name": "default", "max_input_channels": 32}, {"name": "pipewire", "max_input_channels": 64},
        {"name": "HDA Intel PCH: ALC283 Analog (hw:0,0)", "max_input_channels": 2},
        {"name": "Jabra SPEAK 410 USB: Audio (hw:2,0)", "max_input_channels": 1},
        {"name": "HDMI 0", "max_input_channels": 0}]
ins = audio.list_inputs(lambda: devs)
ok([i["name"] for i in ins] == ["HDA Intel PCH", "Jabra SPEAK 410 USB"] and ins[1]["usb"] and not ins[0]["usb"], ins)
ok(audio.pick_input("auto", ins) == "Jabra SPEAK 410 USB", "auto -> mikrofon USB")
ok(audio.pick_input("auto", ins[:1]) is None and audio.pick_input("", ins) is None, "bez USB / puste -> domyslny PipeWire")
ok(audio.pick_input("3", ins) == 3 and audio.pick_input("HDA Intel PCH", ins) == "HDA Intel PCH", "numer i nazwa")
PW = [{"id": 31, "type": "PipeWire:Interface:Metadata", "props": {"metadata.name": "default"},
       "metadata": [{"subject": 0, "key": "default.audio.sink", "type": "Spa:String:JSON",
                     "value": {"name": "alsa_output.pci-0000_00_1f.3.analog-stereo"}}]},
      {"id": 45, "type": "PipeWire:Interface:Node", "info": {"props": {
          "media.class": "Audio/Sink", "node.name": "alsa_output.pci-0000_00_1f.3.analog-stereo",
          "node.description": "Built-in Audio Analog Stereo"}}},
      {"id": 61, "type": "PipeWire:Interface:Node", "info": {"props": {
          "media.class": "Audio/Sink", "node.name": "alsa_output.usb-Jabra_SPEAK_410_USB-00.analog-stereo",
          "node.description": "Jabra SPEAK 410 USB Analog Stereo"}}},
      {"id": 70, "type": "PipeWire:Interface:Node", "info": {"props": {"media.class": "Audio/Source",
                                                                     "node.name": "mic"}}}]
st = audio.parse_pw_dump(PW)
ok([(x["id"], x["usb"], x["default"]) for x in st["sinks"]] == [(45, False, True), (61, True, False)], st)
ok(audio.choose_sink("auto", st["sinks"])["id"] == 61, "auto -> glosnik USB")
BT = {"id": 77, "name": "JBL Flip", "node": "bluez_output.AA_BB.1", "usb": False, "bt": True, "default": False}
ok(audio.choose_sink("auto", st["sinks"] + [BT])["id"] == 77, "auto -> polaczony glosnik Bluetooth przed USB")
ok(audio.choose_sink("Built-in Audio Analog Stereo", st["sinks"])["id"] == 45 and audio.choose_sink("", st["sinks"]) is None,
   "wybor po nazwie, puste = bez zmian")
PW[0]["metadata"][0]["value"] = json.dumps({"name": "alsa_output.usb-Jabra_SPEAK_410_USB-00.analog-stereo"})
ok(audio.parse_pw_dump(PW)["sinks"][1]["default"], "metadane jako tekst JSON (starsze PipeWire)")
peak, rms = audio.level_db([0, 16384, -16384, 0])
ok(abs(peak + 6.0) < 0.1 and rms < peak, (peak, rms))
ok("Cisza" in audio.verdict(-80, -90) and "dobrze" in audio.verdict(-12, -30) and "Za głośno" in audio.verdict(0, -6)
   and "cicho" in audio.verdict(-40, -55), "ocena nagrania")

print("nasluch na atrapach vosk i sounddevice")
SCRIPT = {"wake": ["", "", "hej moczy"], "cmd": ["zgaś światło"]}
GRAMMARS = []


class FakeModel:
    def __init__(self, path):
        if "zepsuty" in str(path):            # jak prawdziwy vosk przy pustym/uszkodzonym katalogu modelu
            raise Exception("Failed to create a model")
        self.path = path

    def vosk_model_find_word(self, w):
        return 1 if w in VOCAB else -1


class FakeRec:
    def __init__(self, model, rate, grammar=None):
        self.kind = "wake" if grammar else "cmd"
        if grammar:
            GRAMMARS.append(json.loads(grammar))
        self.out, self.part = "", ""

    def AcceptWaveform(self, data):     # ("p", tekst) w SCRIPT = wynik czesciowy (rozpoznawanie jeszcze trwa)
        q = SCRIPT[self.kind]
        item = q.pop(0) if q else ""
        if isinstance(item, tuple):
            self.out, self.part = "", item[1]
            return False
        self.out, self.part = item, ""
        return True

    def Result(self):
        return json.dumps({"text": self.out})

    def PartialResult(self):
        return json.dumps({"partial": self.part})

    def FinalResult(self):
        return json.dumps({"text": ""})

    def Reset(self):
        pass


class FakeStream:
    OPENED = []

    def __init__(self, samplerate, blocksize, dtype, channels, device, callback):
        FakeStream.OPENED.append(device)
        self.cb, self.stop = callback, threading.Event()

    def __enter__(self):
        def feed():
            while not self.stop.is_set():
                self.cb(b"\0" * 8000, 4000, None, None)
                time.sleep(0.02)
        threading.Thread(target=feed, daemon=True).start()
        return self

    def __exit__(self, *a):
        self.stop.set()


vosk_mod = types.ModuleType("vosk")
vosk_mod.Model, vosk_mod.KaldiRecognizer, vosk_mod.SetLogLevel = FakeModel, FakeRec, lambda n: None
sd_mod = types.ModuleType("sounddevice")
sd_mod.RawInputStream, sd_mod.query_devices = FakeStream, lambda: devs
sys.modules["vosk"], sys.modules["sounddevice"] = vosk_mod, sd_mod
del sys.modules["domhub.voice.speech"]                      # prawdziwy modul mowy zamiast atrapy z panel_demo
import importlib  # noqa: E402
speech = importlib.import_module("domhub.voice.speech")
speech.Utterance.GRACE = 0          # testy ponizej: wynik od razu po koncu zdania; zapas na pauze - osobny test
events = []
tmp = Path(panel_demo.tempfile.mkdtemp())
lis = speech.VoiceListener({"model_dir": str(tmp), "wake_words": ["Hej Mocchi", "hej domu", "hej zzzq"],
                            "input_device": "auto", "listen_seconds": 2}, lambda e, t="": events.append((e, t)))
ok(lis.available(), lis.problem)
lis.start()
deadline = time.time() + 5
while time.time() < deadline and not any(e == "command" for e, _ in events):
    time.sleep(0.05)
lis.stop()
lis.join(3)
ok([e for e, _ in events][:3] == ["ready", "wake", "command"] and events[2][1] == "zgaś światło", events)
ok(GRAMMARS[0] == ["hej moczy", "hej mocy", "hej domu", "[unk]"], GRAMMARS[0])
ok(FakeStream.OPENED[0] == "Jabra SPEAK 410 USB" and lis.report["device"] == "Jabra SPEAK 410 USB", "nasluch na mikrofonie USB")
ok(lis.report["active"]["hej mochi"] == ["hej moczy", "hej mocy"] and lis.report["missing"] == ["hej zzzq"], lis.report)
ok(isinstance(lis.model, FakeModel) and lis.built["map"]["hej moczy"] == "hej mochi", "model Vosk dostepny dla telefonow")
SCRIPT.update(wake=["", "ile mocy", "hej moczy", "hej moczy"])
sw = speech.StreamWake(lis.model, lis.built)
ok([sw.feed(b"\0" * 3200) for _ in range(3)] == [None, None, "hej mochi"], "telefon: slowo budzace w strumieniu PCM")
ok(GRAMMARS[-1] == GRAMMARS[0], "telefon: ta sama gramatyka co w domu")

print("czulosc slowa budzacego (jak trigger level w openWakeWord)")
g = speech.WakeGate("high")
ok(g.check(True, False), "wysoka: pierwsze dopasowanie czesciowe wystarcza")
g = speech.WakeGate("normal")
ok([g.check(True, False), g.check(True, False)] == [False, True], "srednia: dwa kolejne dopasowania czesciowe")
ok([g.check(True, False), g.check(False, False), g.check(True, False)] == [False, False, False], "srednia: przerwa zeruje licznik")
g.reset()
ok(g.check(True, True), "srednia: wynik koncowy od razu")
g = speech.WakeGate("low")
ok([g.check(True, False), g.check(True, False), g.check(True, True)] == [False, False, True], "niska: tylko wynik koncowy")
ok(speech.WakeGate("cos").level == "high", "nieznana czulosc -> wysoka (jak dotad)")
SCRIPT.update(wake=[("p", "hej moczy"), ("p", "hej moczy")])
sw = speech.StreamWake(lis.model, lis.built, "normal")
ok([sw.feed(b"\0" * 3200) for _ in range(2)] == [None, "hej mochi"], "telefon, srednia czulosc: obudzony przy drugiej porcji")
SCRIPT.update(wake=[("p", "hej moczy"), ("p", "hej moczy"), "hej moczy"])
sw = speech.StreamWake(lis.model, lis.built, "low")
ok([sw.feed(b"\0" * 3200) for _ in range(3)] == [None, None, "hej mochi"], "telefon, niska czulosc: dopiero wynik koncowy")

print("pytanie rozpoznawane na DomHubie (tryb prywatny telefonu)")
sw.listen(5)
SCRIPT.update(cmd=[("p", "ile"), ("p", "ile prądu"), "ile prądu zużyłem"])
ok([sw.feed_command(b"\0" * 3200) for _ in range(3)] == [(None, "ile"), (None, "ile prądu"), ("ile prądu zużyłem", "")],
   "podglad na zywo, potem cale pytanie")
sw.listen(5)
SCRIPT.update(cmd=["", "zgaś"])
ok([sw.feed_command(b"\0" * 3200) for _ in range(2)] == [(None, ""), ("zgaś", "")], "cisza przed pytaniem nie konczy sluchania")
sw.listen(0.05)
time.sleep(0.1)
SCRIPT.update(cmd=[("p", "yyy")])
ok(sw.feed_command(b"\0" * 3200) == ("", "") and sw.cmd is None, "po czasie: koniec (pusty wynik)")

print("pytanie jednym tchem po slowie budzacym (bez utraty poczatku)")
SCRIPT.update(wake=[("p", "hej moczy")], cmd=["hej moczy jakie jest teraz", ("p", "zużycie"), "zużycie"])
sw = speech.StreamWake(lis.model, lis.built, "high")
ok(sw.feed(b"\1" * 3200) == "hej mochi", "obudzony")
sw.listen(5, pre=True)
ok(sw.pending == "hej moczy jakie jest teraz" and not sw.recent, ("dzwiek sprzed wykrycia trafia do pytania", sw.pending))
ok([sw.feed_command(b"\0" * 3200) for _ in range(2)] == [(None, "jakie jest teraz zużycie"), ("jakie jest teraz zużycie", "")],
   "telefon: cale pytanie, bez 'hej mochi'")
SCRIPT.update(wake=[("p", "hej moczy")], cmd=["hej moczy", "", "zgaś światło"])
sw = speech.StreamWake(lis.model, lis.built, "high")
sw.feed(b"\1" * 3200)
sw.listen(5, pre=True)
ok([sw.feed_command(b"\0" * 3200) for _ in range(2)] == [(None, ""), ("zgaś światło", "")], "samo 'hej mochi' i pauza: slucha dalej")
sw.listen(5)
ok(sw.pending == "", "bez slowa budzacego (dalsza rozmowa): bez starego dzwieku")
ok(speech.cut_wake("hej moczy ile prądu", lis.built) == "ile prądu" and speech.cut_wake("hej domu zgaś", lis.built) == "zgaś",
   "odcinanie slowa budzacego")
events3 = []
SCRIPT.update(wake=["", "", "hej moczy"], cmd=["hej moczy jakie jest teraz", "zużycie", ""])
lis3 = speech.VoiceListener({"model_dir": str(tmp), "wake_words": ["hej mochi"], "input_device": "auto", "listen_seconds": 2},
                            lambda e, t="": events3.append((e, t)))
lis3.start()
deadline = time.time() + 5
while time.time() < deadline and not any(e == "command" for e, _ in events3):
    time.sleep(0.05)
lis3.stop()
lis3.join(3)
cmds3 = [t for e, t in events3 if e == "command"]
ok(cmds3 and cmds3[0] == "jakie jest teraz zużycie", ("dom: poczatek pytania nie ginie", events3))

print("dlugosc nagrania sprzed slowa budzacego zalezy od tego, kiedy je potwierdzono")
SCRIPT.update(wake=[("p", "")] * 79 + [("p", "hej moczy")], cmd=[""] * 200)
sw = speech.StreamWake(lis.model, lis.built, "high")
res = [sw.feed(b"\0" * 3200) for _ in range(80)]          # 80 x 0,1 s
ok(res[-1] == "hej mochi" and not sw.wake_final, "wykryte z wyniku czesciowego")
sw.listen(5, pre=True)
ok(len(sw.cmd.audio()) == 2 * 16000 * 2, ("czesciowy: 2 s sprzed", len(sw.cmd.audio())))
SCRIPT.update(wake=[("p", "")] * 79 + ["hej moczy"], cmd=[""] * 200)
sw = speech.StreamWake(lis.model, lis.built, "low")
res = [sw.feed(b"\0" * 3200) for _ in range(80)]
ok(res[-1] == "hej mochi" and sw.wake_final, "wykryte dopiero z wyniku koncowego (niska czulosc)")
sw.listen(5, pre=True)
ok(len(sw.cmd.audio()) == 6 * 16000 * 2, ("koncowy: 6 s sprzed, bo wynik przychodzi po calym zdaniu", len(sw.cmd.audio())))

print("glosnik w domu milczy, gdy odpowiada telefon")
events2 = []
SCRIPT.update(wake=["hej moczy"] * 5, cmd=[])
lis2 = speech.VoiceListener({"model_dir": str(tmp), "wake_words": ["hej mochi"], "input_device": "auto", "listen_seconds": 2},
                            lambda e, t="": events2.append(e))
lis2.allow_wake = lambda: False
lis2.start()
time.sleep(0.6)
lis2.stop()
lis2.join(3)
ok("ready" in events2 and "wake" not in events2, f"slowo budzace przejete przez telefon: {events2}")
SCRIPT.update(wake=["ile mocy", "hej", "", ""], cmd=["nie powinno"])
events.clear()
lis2 = speech.VoiceListener({"model_dir": str(tmp), "wake_words": ["hej mochi"], "input_device": ""},
                            lambda e, t="": events.append((e, t)))
lis2.start()
time.sleep(0.6)
lis2.stop()
lis2.join(3)
ok([e for e, _ in events] == ["ready"] and FakeStream.OPENED[-1] is None, f"bez budzenia od 'ile mocy' i 'hej': {events}")


print("API /api/voice")


async def api_test():
    from aiohttp import ClientSession
    h, runner, d = await panel_demo.start(18650, days=1)
    base = "http://127.0.0.1:18650"
    async with ClientSession() as cs:
        async with cs.get(base + "/api/voice") as r:
            v = await r.json()
        ok(v["ok"] and v["wake_words"] == ["hej mochi", "hej domu"] and v["input_device"] == "auto"
           and v["output_device"] == "auto" and v["enabled"] is False, v)
        async with cs.put(base + "/api/voice", json={"wake_words": ["Hej Mocchi", "komputer"], "listen_seconds": 99,
                                                      "input_device": "Jabra SPEAK 410 USB"}) as r:
            v = await r.json()
        cfg = tomllib.loads((d / "config.toml").read_text(encoding="utf-8"))
        ok(v["ok"] and cfg["voice"]["wake_words"] == ["hej mochi", "komputer"] and cfg["voice"]["listen_seconds"] == 15
           and cfg["voice"]["input_device"] == "Jabra SPEAK 410 USB", cfg["voice"])
        async with cs.put(base + "/api/voice", json={"wake_words": ["a b c d"]}) as r:
            ok(r.status == 400, "zla fraza -> 400")
        async with cs.put(base + "/api/voice", json={"input_device": 'x"\ny'}) as r:
            ok(r.status == 400, "nazwa urzadzenia z cudzyslowem/nowa linia -> 400")
        async with cs.get(base + "/api/state") as r:
            s = await r.json()
        ok(s["wake_words"] == [], "nasluch wylaczony -> brak podpowiedzi slowa budzacego")
        async with cs.put(base + "/api/voice", json={"wake_sensitivity": "bardzo"}) as r:
            ok(r.status == 400, "zla czulosc odrzucona")
        async with cs.put(base + "/api/voice", json={"wake_sensitivity": "normal"}) as r:
            ok((await r.json())["wake_sensitivity"] == "normal" and h.cfg["voice"]["wake_sensitivity"] == "normal", "czulosc zapisana")
        ok(h.phones.claim("dom") and not h.phones.claim("telefon-1") and h.phones.claim("dom"), "jedno slowo budzace = jedno urzadzenie")
        h.phones._claim = ("dom", time.monotonic() - 2)
        ok(h.phones.claim("telefon-1"), "po 1,5 s kolejne wolanie moze przejac inne urzadzenie")
        h.phones._claim = ("", 0.0)

        # telefon: /ws/wake na modelu z dysku (nasluch w domu wylaczony), atrapa vosk
        async with cs.ws_connect(base + "/ws/wake") as ws:
            m = await ws.receive_json(timeout=5)
            ok(m == {"ev": "error", "error": m.get("error")} and "modelu" in m["error"], f"bez modelu: czytelny blad {m}")
        zepsuty = tmp / "zepsuty-model"
        zepsuty.mkdir()
        h.cfg["voice"]["model_dir"] = str(zepsuty)
        async with cs.ws_connect(base + "/ws/wake") as ws:
            m = await ws.receive_json(timeout=5)
            ok(m["ev"] == "error" and "wczytać modelu" in m["error"] and h.phones._model is None,
               f"uszkodzony model: czytelny blad zamiast zerwanego polaczenia {m}")
        h.cfg["voice"]["model_dir"] = str(tmp)
        h.phones._model = None
        SCRIPT.update(wake=["", "hej moczy", "hej moczy"])
        async with cs.ws_connect(base + "/ws/wake") as ws:
            m = await ws.receive_json(timeout=5)
            ok(m["ev"] == "ready" and m["words"] == ["hej mochi", "komputer"], m)
            await ws.send_bytes(b"\0" * 3201)                 # nieparzysta dlugosc -> pominiete
            await ws.send_bytes(b"\0" * 3200)
            await ws.send_bytes(b"\0" * 3200)
            m = await ws.receive_json(timeout=5)
            ok(m == {"ev": "wake", "phrase": "hej mochi", "listen": False}, m)
            ok(len(h.phones.listening) == 1, "telefon zapisany na liscie nasluchujacych")
            SCRIPT.update(wake=["hej moczy"])
            await ws.send_bytes(b"\0" * 3200)                 # po budzeniu wstrzymane do "resume"
            await asyncio.sleep(0.3)
            ok(SCRIPT["wake"] == ["hej moczy"], "po slowie budzacym DomHub nie slucha, az telefon wznowi")
            await ws.send_str(json.dumps({"op": "resume"}))
            await ws.send_bytes(b"\0" * 3200)
            m = await ws.receive_json(timeout=5)
            ok(m["ev"] == "wake", "po wznowieniu znowu slucha")
        await asyncio.sleep(0.2)
        ok(not h.phones.listening, "rozlaczony telefon usuniety z listy")
        # glosnik w domu uslyszal pierwszy -> telefon dostaje "dup" i dalej czeka na slowo budzace
        async with cs.ws_connect(base + "/ws/wake?level=high") as ws:
            m = await ws.receive_json(timeout=5)
            ok(m["ev"] == "ready" and m["level"] == "high" and m["stt"] == "browser", m)
            h.phones._claim = ("dom", time.monotonic())
            SCRIPT.update(wake=["hej moczy", "hej moczy"])
            await ws.send_bytes(b"\0" * 3200)
            m = await ws.receive_json(timeout=5)
            ok(m == {"ev": "dup"}, f"odpowiada glosnik w domu: {m}")
            h.phones._claim = ("", 0.0)
            await ws.send_bytes(b"\0" * 3200)
            m = await ws.receive_json(timeout=5)
            ok(m["ev"] == "wake" and m["listen"] is False, "bez blokady telefon budzi sie od razu (bez 'resume')")
            ok(h.phones._claim[0].startswith("telefon-"), "telefon zapisany jako ten, ktory odpowiada")
        h.phones._claim = ("", 0.0)
        # pytanie rozpoznaje DomHub (?stt=hub): po slowie budzacym ten sam strumien, podglad i wynik
        async with cs.ws_connect(base + "/ws/wake?stt=hub") as ws:
            m = await ws.receive_json(timeout=5)
            ok(m["stt"] == "hub" and m["level"] == "normal", m)
            # pierwsza pozycja "cmd" = dzwiek sprzed wykrycia (pre-roll ~2 s), tu cisza
            SCRIPT.update(wake=["hej moczy"], cmd=["", ("p", "ile prądu"), "ile prądu zużyłem"])
            await ws.send_bytes(b"\0" * 3200)
            ok(await ws.receive_json(timeout=5) == {"ev": "wake", "phrase": "hej mochi", "listen": True}, "obudzony, slucha pytania")
            await ws.send_bytes(b"\0" * 3200)
            ok(await ws.receive_json(timeout=5) == {"ev": "partial", "text": "ile prądu"}, "podglad pytania")
            await ws.send_bytes(b"\0" * 3200)
            ok(await ws.receive_json(timeout=5) == {"ev": "text", "text": "ile prądu zużyłem", "via": "vosk"}, "cale pytanie")
            SCRIPT.update(wake=["hej moczy"])
            await ws.send_bytes(b"\0" * 3200)
            await asyncio.sleep(0.3)
            ok(SCRIPT["wake"] == ["hej moczy"], "po pytaniu wstrzymane (telefon odpowiada)")
            # dalsza rozmowa: pytanie bez slowa budzacego
            SCRIPT.update(cmd=["a jutro"])
            await ws.send_str(json.dumps({"op": "listen", "seconds": 8}))
            await ws.send_bytes(b"\0" * 3200)
            ok(await ws.receive_json(timeout=5) == {"ev": "text", "text": "a jutro", "via": "vosk"}, "dalsza rozmowa bez 'Hej Mochi'")
        h.phones._claim = ("", 0.0)
        socks = [await cs.ws_connect(base + "/ws/wake") for _ in range(4)]
        msgs = [await w.receive_json(timeout=5) for w in socks]
        ok([x["ev"] for x in msgs] == ["ready", "ready", "ready", "error"], "najwyzej 3 telefony naraz")
        for w in socks:
            await w.close()
        # polecenie: wolanie Mochi uciete przed asystentem
        said = []
        orig = h.dialog.handle_text

        async def spy(text, speak=True):
            said.append((text, speak))
            return "ok"
        h.dialog.handle_text = spy
        async with cs.post(base + "/api/command", json={"text": "emoji Ile prądu Zużyłem", "speak": False}) as r:
            c = await r.json()
        ok(said == [("Ile prądu Zużyłem", False)] and c["heard"] == "Ile prądu Zużyłem", f"'emoji ...' -> samo pytanie {said}")
        async with cs.post(base + "/api/command", json={"text": "Hej Mochi"}) as r:
            c = await r.json()
        ok(c.get("wake_only") and "Słucham" in c["reply"] and len(said) == 1, "samo 'Hej Mochi' -> prosba o pytanie, bez asystenta")
        h.dialog.handle_text = orig
        # glos Mochi dla telefonu
        async with cs.get(base + "/api/tts?text=" + "Dzień dobry") as r:
            ok(r.status == 200 and r.content_type == "audio/wav" and (await r.read())[:4] == b"RIFF", "glos Mochi jako WAV")
        async with cs.get(base + "/api/tts") as r:
            ok(r.status == 400, "pusty tekst -> 400")
    await runner.cleanup()


asyncio.run(api_test())
print(f"\nWSZYSTKO OK: {N} sprawdzen")
