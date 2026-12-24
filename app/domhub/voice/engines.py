"""Silniki glosu (jak Mochi slucha i rozumie) - opisy do ustawien panelu i wybor silnika w danej chwili.

Silnik wybiera Piotr w ⚙ -> Asystent i mowa. Hub.engine_now() schodzi automatycznie nizej, gdy wybrany silnik
nie moze teraz dzialac: live -> audio (glosnik w domu, brak sesji) -> transcribe (Claude, przerwa po bledzie)
-> local (brak klucza, brak internetu, limit). Pytanie nigdy nie przepada.

Liczby (szybkosc, limity, ceny) z dokumentacji Gemini API, grudzien 2026: aistudio.google.com/docs/pricing,
/docs/rate-limits, /docs/models. Kurs do przeliczen: 1 USD ~ 3,7 zl.
"""
from __future__ import annotations

ENGINE_IDS = ("transcribe", "audio", "live", "local")

ENGINES = [
    {"id": "transcribe", "icon": "📝", "name": "Przepisanie + asystent", "badge": "polecane",
     "how": "DomHub rozpoznaje „Hej Mochi” i koniec Twojej wypowiedzi. Nagranie pytania (przycięte zaraz za "
            "„Hej Mochi”) przepisuje gemini-transcribe-1 — model Google tylko do zamiany mowy na tekst, ustawiony "
            "na polski, ze słownikiem Twoich urządzeń i pokoi. Gotowy tekst dostaje asystent.",
     "pros": ["najdokładniej rozpoznane słowa — model jest zrobiony tylko do tego",
              "widzisz dokładnie, co usłyszał, zanim cokolwiek się wykona",
              "proste polecenia mogą iść lokalnie, od razu (ustawienie „Kto odpowiada”)",
              "odpowiada głos Mochi z DomHuba albo głos telefonu"],
     "cons": ["dwa zapytania po kolei: przepisanie i odpowiedź asystenta"],
     "speed": "odpowiedź po ok. 2–5 s (polecenie lokalne ok. 1,5 s)",
     "cost": "za darmo w limicie Google (przepisywanie: 30 nagrań na minutę, 300 dziennie); płatnie ok. "
             "1 grosz za minutę mowy (0,0019 $ + 0,0013 $), czyli ułamek grosza za pytanie",
     "where": "telefon i głośnik w domu"},
    {"id": "audio", "icon": "🎧", "name": "Jedno zapytanie (dźwięk prosto do asystenta)",
     "how": "Nagranie pytania idzie od razu do modelu asystenta (Gemini) razem z narzędziami do świateł, prądu "
            "i minutnika. Model sam słyszy, rozumie i odpowiada w jednym zapytaniu, a na początku odpowiedzi "
            "zapisuje, co usłyszał.",
     "pros": ["jedno zapytanie zamiast dwóch — zwykle o ok. 1 s szybciej przy pytaniach do modelu",
              "model słyszy intonację, pauzy i kontekst rozmowy"],
     "cons": ["to, co „usłyszał”, podaje sam model — nie da się tego sprawdzić przed wykonaniem",
              "nazwy własne i rzadkie słowa wychodzą zwykle gorzej niż w modelu do przepisywania",
              "działa tylko z Gemini (Claude nie przyjmuje dźwięku) — inaczej „Przepisanie + asystent”"],
     "speed": "odpowiedź po ok. 2–4 s",
     "cost": "w darmowym limicie modelu asystenta; nagranie liczy się jak dźwięk (ok. 25 tokenów na sekundę) — "
             "płatnie ok. 0,1–0,2 grosza za pytanie",
     "where": "telefon i głośnik w domu"},
    {"id": "live", "icon": "⚡", "name": "Rozmowa na żywo (Gemini Live)", "badge": "eksperymentalne",
     "how": "Od „Hej Mochi” dźwięk płynie na bieżąco do Gemini Live. Gdy skończysz mówić, model od razu odpowiada "
            "własnym głosem — zaczyna mówić, zanim wygeneruje całą odpowiedź. Dalsze pytania idą w tej samej "
            "rozmowie, bez ponownego łączenia.",
     "pros": ["najszybszy początek odpowiedzi (ok. 1 s po końcu pytania)",
              "najbardziej naturalny głos i rozmowa, jak z człowiekiem"],
     "cons": ["tylko na telefonie (głośnik w domu używa wtedy „Jednego zapytania”)",
              "głos Google zamiast Mochi",
              "darmowy limit gemini-live-1: 20 rozmów dziennie i 5 na minutę — potem samo przechodzi na "
              "„Przepisanie + asystent”",
              "stałe połączenie z Google przez całą rozmowę; najmłodsza i najmniej sprawdzona część"],
     "speed": "pierwsze słowa ok. 1 s po końcu pytania",
     "cost": "za darmo w limicie; płatnie ok. 8 groszy za minutę rozmowy (wejście 0,005 $ + odpowiedź 0,018 $ za minutę)",
     "where": "tylko telefon"},
    {"id": "local", "icon": "🏠", "name": "Tylko lokalnie (bez internetu)",
     "how": "Wszystko na Chromebooku: Vosk zamienia mowę na tekst, parser poleceń je wykonuje. Nic nie wychodzi z domu.",
     "pros": ["działa bez internetu, za darmo i natychmiast", "pełna prywatność"],
     "cons": ["Vosk często myli słowa", "rozumie tylko proste polecenia: światła, gniazdka, tryby, minutnik, "
              "prąd i koszty, pogoda — bez rozmów i pytań ogólnych"],
     "speed": "ok. 1 s",
     "cost": "0 zł",
     "where": "telefon i głośnik w domu"},
]

# Modele asystenta Gemini do wyboru w panelu (generateContent, darmowy poziom 12.2026)
ASSISTANT_MODELS = [
    {"id": "gemini-3.1-flash-lite", "name": "Gemini 3.1 Flash-Lite", "note": "najszybszy, wystarcza do poleceń i krótkich pytań"},
    {"id": "gemini-3.5-flash-lite", "name": "Gemini 3.5 Flash-Lite", "note": "nowszy, lepiej rozumie swobodne zdania, nadal szybki"},
    {"id": "gemini-3.8-flash", "name": "Gemini 3.8 Flash", "note": "najmądrzejszy darmowy; wolniejszy o ok. 1 s"},
]
STT_MODELS = [
    {"id": "gemini-transcribe-1", "name": "Gemini Transcribe 1", "note": "model tylko do mowy (polecany)"},
    {"id": "gemini-3.5-flash-lite", "name": "Gemini 3.5 Flash-Lite z poleceniem „przepisz”", "note": "zapas, jak do 12.2026"},
]
LIVE_MODEL_OPTS = [
    {"id": "gemini-live-1", "name": "Gemini Live 1", "note": "produkcyjny; darmowo 20 rozmów dziennie"},
    {"id": "gemini-4-live", "name": "Gemini 4 Live", "note": "nowszy; limity darmowe nieopisane w dokumentacji"},
]

ROUTES = [
    {"id": "llm_only", "name": "Asystent odpowiada na wszystko",
     "note": "gdy jest internet, każde pytanie i polecenie obsługuje model (najlepiej rozumie swobodną mowę, "
             "odpowiedź po 2–4 s); bez internetu albo po limicie polecenia wykonuje Chromebook"},
    {"id": "local_first", "name": "Najpierw lokalnie, reszta asystent",
     "note": "proste polecenia (światła, prąd, minutnik) od razu na Chromebooku, nawet bez internetu; "
             "do modelu trafia tylko to, czego parser nie zrozumiał"},
]
