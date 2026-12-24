"""Prosty detektor mowy po energii (bez dodatkowych bibliotek): ile sekund nagrania to glos, a ile cisza/szum.

Po co: modele mowy (takze Gemini) potrafia "uslyszec" zdanie w samym szumie - np. "wlacz odkurzacz" z cichego
nagrania po odpowiedzi (2026-12-17). Zanim nagranie pojdzie do modelu, sprawdzamy, czy w ogole ktos mowil.

Metoda (jak klasyczne VAD energetyczne, np. w WebRTC przed siecia neuronowa):
- ramki 30 ms, energia RMS w dBFS (co druga probka - na Celeronie N3150 wystarczy i jest 2x szybciej),
- tlo = 20. percentyl energii ramek (adaptacyjnie: szum lodowki, wentylatora),
- ramka "glosowa": > tlo + 9 dB i > -52 dBFS albo po prostu > -38 dBFS (glos z telefonu z AGC to ok. -35..-15 dBFS),
- wynik: suma ramek glosowych w s i najdluzszy ciagly odcinek (pojedyncze stukniecia to < 0,1 s).
"""
from __future__ import annotations

import math
from array import array

RATE = 16000
FRAME = 480            # 30 ms przy 16 kHz


def frames_db(pcm: bytes, rate: int = RATE) -> list[float]:
    a = array("h")
    a.frombytes(pcm[: len(pcm) - (len(pcm) % 2)])
    step = int(FRAME * rate / RATE) or 1
    out = []
    for i in range(0, len(a) - step + 1, step):
        s = 0
        n = 0
        for j in range(i, i + step, 2):
            v = a[j]
            s += v * v
            n += 1
        rms = math.sqrt(s / n) if n else 0.0
        out.append(20 * math.log10(rms / 32768) if rms > 0 else -120.0)
    return out


def analyze(pcm: bytes, rate: int = RATE) -> dict:
    """{"speech_s": sekundy glosu, "run_s": najdluzszy ciagly glos, "peak_db", "floor_db", "seconds"}."""
    db = frames_db(pcm, rate)
    if not db:
        return {"speech_s": 0.0, "run_s": 0.0, "peak_db": -120.0, "floor_db": -120.0, "seconds": 0.0}
    srt = sorted(db)
    floor = srt[int(len(srt) * 0.2)]
    # glosne ramki (> -38 dBFS) licza sie zawsze: przy ciaglej mowie bez pauz percentyl to juz glos, a bramka
    # ma odrzucac cisze, nie prawdziwe pytanie
    thr = min(max(floor + 9.0, -52.0), -38.0)
    voiced = run = best = 0
    for x in db:
        if x > thr:
            voiced += 1
            run += 1
            best = max(best, run)
        else:
            run = 0
    fs = FRAME / RATE
    return {"speech_s": round(voiced * fs, 2), "run_s": round(best * fs, 2), "peak_db": round(srt[-1], 1),
            "floor_db": round(floor, 1), "seconds": round(len(db) * fs, 2)}


def has_speech(pcm: bytes, min_speech: float = 0.3, min_run: float = 0.15) -> bool:
    """Czy w nagraniu ktos mowil (a nie sam szum / stukniecie)."""
    r = analyze(pcm)
    return r["speech_s"] >= min_speech and r["run_s"] >= min_run
