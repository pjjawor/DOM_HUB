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
import audio  # noqa: E402
import wake  # noqa: E402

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
        self.path = path

    def vosk_model_find_word(self, w):
        return 1 if w in VOCAB else -1


class FakeRec:
    def __init__(self, model, rate, grammar=None):
        self.kind = "wake" if grammar else "cmd"
        if grammar:
            GRAMMARS.append(json.loads(grammar))
        self.out = ""

    def AcceptWaveform(self, data):
        q = SCRIPT[self.kind]
        self.out = q.pop(0) if q else ""
        return True

    def Result(self):
        return json.dumps({"text": self.out})

    def PartialResult(self):
        return json.dumps({"partial": ""})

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
del sys.modules["speech"]                      # prawdziwy modul mowy zamiast atrapy z panel_demo
import importlib  # noqa: E402
speech = importlib.import_module("speech")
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
    await runner.cleanup()


asyncio.run(api_test())
print(f"\nWSZYSTKO OK: {N} sprawdzen")
