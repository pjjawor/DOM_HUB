"""Slowa budzace dla Vosk (bez zaleznosci - testowalne bez modelu).

Vosk w trybie gramatyki rozpoznaje tylko slowa ze slownika modelu. "Mochi" nie jest polskim slowem, wiec
zamiast niego do gramatyki trafiaja polskie zapisy brzmiace tak samo ("moczi", "moczy", "mocy"...).
Usluga sprawdza w modelu (vosk_model_find_word), ktore z nich istnieja, i rozpoznaje fraze, jesli
w slowniku jest choc jeden wariant kazdego slowa. Gotowe frazy mapuja sie z powrotem na nazwe kanoniczna.

Fraza z brakujacym slowem nie wchodzi do gramatyki wcale - inaczej Vosk zgubilby slowo i "hej mochi"
zamieniloby sie w samo "hej" (budzenie od byle "hej").
"""
from __future__ import annotations

import itertools
import re

DEFAULT_WAKE = ["hej mochi", "hej domu"]

# polskie zapisy fonetyczne slow spoza slownika; pierwszy wariant = zapis kanoniczny
ALIASES = {
    "mochi": ["mochi", "moczi", "moczy", "mocy", "moci"],
    "mocchi": ["mochi", "moczi", "moczy", "mocy", "moci"],
    "moczi": ["mochi", "moczi", "moczy", "mocy", "moci"],
    "hej": ["hej", "hey"],
    "hey": ["hej", "hey"],
}
MAX_VARIANTS = 16
MAX_PHRASES, MAX_WORDS, MAX_LEN = 4, 3, 30


def normalize(text: str) -> str:
    t = (text or "").lower()
    t = re.sub(r"[^a-ząćęłńóśźż ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def canonical(phrase: str) -> str:
    """'Hej Mocchi!' -> 'hej mochi' (pierwszy wariant kazdego slowa)."""
    return " ".join(ALIASES.get(w, [w])[0] for w in normalize(phrase).split())


def check_phrases(phrases) -> list[str]:
    """Walidacja z panelu: 1-4 frazy, 1-3 slowa, tylko litery. Zwraca znormalizowane, bez dubli."""
    if not isinstance(phrases, list) or not 1 <= len(phrases) <= MAX_PHRASES:
        raise ValueError(f"podaj od 1 do {MAX_PHRASES} słów budzących")
    out = []
    for p in phrases:
        c = canonical(str(p))
        if not c or len(c) > MAX_LEN or len(c.split()) > MAX_WORDS:
            raise ValueError(f"słowo budzące „{p}”: 1–{MAX_WORDS} słowa, same litery, do {MAX_LEN} znaków")
        if c not in out:
            out.append(c)
    return out


def variants(phrase: str) -> list[str]:
    words = normalize(phrase).split()
    opts = [ALIASES.get(w, [w]) for w in words]
    out = []
    for combo in itertools.product(*opts):
        v = " ".join(combo)
        if v not in out:
            out.append(v)
        if len(out) >= MAX_VARIANTS:
            break
    return out


def build(phrases: list[str], has_word) -> dict:
    """has_word(slowo) -> bool. Zwraca gramatyke dla Vosk i mape wariant -> fraza kanoniczna."""
    grammar, mapping, active, missing = [], {}, {}, []
    for p in phrases:
        canon = canonical(p)
        ok = [v for v in variants(canon) if all(has_word(w) for w in v.split())]
        if not ok:
            missing.append(canon)
            continue
        active[canon] = ok
        for v in ok:
            mapping.setdefault(v, canon)
            if v not in grammar:
                grammar.append(v)
    return {"grammar": grammar + ["[unk]"], "map": mapping, "active": active, "missing": missing}


def match(heard: str, mapping: dict) -> str | None:
    """Czy w rozpoznanym tekscie jest cala fraza (slowo po slowie)? Zwraca fraze kanoniczna."""
    words = normalize(heard).split()
    for variant, canon in sorted(mapping.items(), key=lambda kv: -len(kv[0])):
        vw = variant.split()
        for i in range(len(words) - len(vw) + 1):
            if words[i:i + len(vw)] == vw:
                return canon
    return None


# Poczatek polecenia, ktory jest tylko wolaniem Mochi. Rozpoznawanie mowy w telefonie (Google) zapisuje
# "hej mochi" roznie: "Hej Moczi", "hey mochi", a czesto "emoji". Ucinamy to, zanim tekst trafi do asystenta.
_SEP = r"(?=$|[\s,.!?:;])[\s,.!?:;]*"
_LEAD = re.compile(r"^\s*(?:(?:hej|hey|hejka|ej|hi|hello|halo)[\s,.!?]*)?"
                   r"(?:mochi|mocchi|moczi|moczy|mocy|moci|moji|mochy|moshi|mohi|motchi|mo chi)" + _SEP, re.I)
# "hej mafii": tak Vosk zapisal "Hej Mochi" w pelnym slowniku (2026-12-22); tylko po "hej", bo to zwykle slowo
_MISHEARD = re.compile(r"^\s*(?:emoji|emotki|emocji|emoci|emotji|(?:hej|hey|hejka|ej)[\s,.!?]+mafii?)" + _SEP, re.I)


def strip_wake(text: str, phrases=()) -> str:
    """'Hej Mochi, zgaś światło' -> 'zgaś światło'; samo 'emoji' -> ''. Reszta tekstu bez zmian."""
    t = str(text or "").strip()
    own = []
    for p in phrases or ():
        words = normalize(str(p)).split()
        if words:
            own.append(re.compile(r"^\s*" + r"[\s,.!?]+".join(re.escape(w) for w in words) + _SEP, re.I))
    prev = None
    while t and t != prev:
        prev = t
        t = _MISHEARD.sub("", t)
        t = _LEAD.sub("", t)
        for rx in own:
            t = rx.sub("", t)
        t = t.strip()
    return t


# Slowo budzace W SRODKU tekstu: nagranie pytania zaczyna sie ok. 2 s przed wykryciem "Hej Mochi", wiec moze objac
# koniec innej rozmowy albo telewizor ("...no i wtedy, hej Mochi, jakie jest zuzycie"). Ucinamy wszystko do
# OSTATNIEGO jednoznacznego wolania. Jednoznaczne: "hej/hey/ej + mochi i warianty", samo "mochi/moczi/mochy"
# (nie sa polskimi slowami) i wlasne frazy z co najmniej dwoch slow (np. "hej domu"). Samo "mocy"/"moczy" albo
# "komputer" w srodku zdania to zwykle slowa ("ile mocy pobiera komputer") - tych nie ruszamy.
_CALL = (r"(?:(?:hej|hey|hejka|ej|hi|hello|halo)[\s,.!?]+(?:mochi|mocchi|moczi|moczy|mocy|moci|moji|mochy|moshi|mohi|motchi)"
         r"|\b(?:hej|hey|hejka|ej)[\s,.!?]+mafii?\b|\bmochi\b|\bmocchi\b|\bmoczi\b|\bmochy\b|\bmoshi\b)")


def cut_through(text: str, phrases=()) -> str:
    t = str(text or "").strip()
    pats = [_CALL]
    for p in phrases or ():
        words = normalize(str(p)).split()
        if len(words) >= 2:
            pats.append(r"\b" + r"[\s,.!?]+".join(re.escape(w) for w in words) + r"\b")
    rx = re.compile("(?:" + "|".join(pats) + r")[\s,.!?:;]*", re.I)
    last = None
    for m in rx.finditer(t):
        last = m
    if last is not None:
        rest = t[last.end():].strip()
        t = rest if rest else t[:last.start()].strip(" ,.!?")
    return strip_wake(t, phrases)


def call_end(words, phrases=()) -> float | None:
    """Gdzie w nagraniu konczy sie OSTATNIE jednoznaczne wolanie (te same zasady co cut_through).
    words: [{"word", "start", "end"}] z Vosk (SetWords). Zwraca sekunde konca wolania albo None.
    Tylko gdy po wolaniu cos jeszcze padlo - samo "Hej Mochi" na koncu nie przycina (pytanie bylo przed nim)."""
    items = [w for w in (words or []) if isinstance(w, dict) and str(w.get("word", "")).strip()]
    if not items:
        return None
    pats = [_CALL]
    for p in phrases or ():
        ws = normalize(str(p)).split()
        if len(ws) >= 2:
            pats.append(r"\b" + r"[\s,.!?]+".join(re.escape(w) for w in ws) + r"\b")
    rx = re.compile("(?:" + "|".join(pats) + r")", re.I)
    text, spans = "", []
    for w in items:
        if text:
            text += " "
        spans.append((len(text), len(text) + len(str(w["word"]))))
        text += str(w["word"])
    last = None
    for m in rx.finditer(text):
        last = m
    if last is None:
        return None
    idx = max(i for i, (a, _) in enumerate(spans) if a < last.end())
    if idx >= len(items) - 1:
        return None
    try:
        return float(items[idx]["end"])
    except (KeyError, TypeError, ValueError):
        return None
