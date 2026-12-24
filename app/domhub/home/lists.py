"""Lista zakupow i zadan (lists.json): panel, telefon i glos."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from domhub.storage import write_json

LIST_TITLES = {"zakupy": "Lista zakupów", "zadania": "Zadania"}
LIST_MAX = 100


class Lists:
    """Lista zakupow i zadan (lists.json): panel, telefon i glos ("dodaj mleko do listy zakupow")."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.data: dict[str, list[dict]] = {k: [] for k in LIST_TITLES}
        self.load()

    def load(self):
        self.data = {k: [] for k in LIST_TITLES}
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            for k in LIST_TITLES:
                self.data[k] = [{"id": str(x["id"]), "text": str(x["text"])[:120], "done": bool(x.get("done"))} for x in d.get(k) or [] if isinstance(x, dict) and x.get("text")]
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            pass

    def save(self):
        write_json(self.path, self.data)

    def _get(self, name: str) -> list[dict]:
        if name not in self.data:
            raise ValueError("Nie ma takiej listy.")
        return self.data[name]

    def add(self, name: str, texts) -> list[str]:
        items, out = self._get(name), []
        for t in texts:
            t = " ".join(str(t).split())[:120]
            if not t:
                continue
            t = t[0].upper() + t[1:]
            old = next((x for x in items if x["text"].lower() == t.lower()), None)
            if old:
                old["done"] = False                    # juz byla (np. skreslona): wraca na liste, bez dubla
            elif len(items) < LIST_MAX:
                items.append({"id": uuid.uuid4().hex[:8], "text": t, "done": False})
            else:
                raise ValueError(f"Lista jest pełna ({LIST_MAX} pozycji).")
            out.append(t)
        if not out:
            raise ValueError("Wpisz, co dodać.")
        self.save()
        return out

    def op(self, name: str, op: str, item_id: str = "") -> None:
        items = self._get(name)
        if op == "clear":
            self.data[name] = []
        elif op == "clear_done":
            self.data[name] = [x for x in items if not x["done"]]
        else:
            it = next((x for x in items if x["id"] == item_id), None)
            if not it:
                raise ValueError("Nie ma takiej pozycji.")
            if op == "toggle":
                it["done"] = not it["done"]
            elif op == "delete":
                items.remove(it)
            else:
                raise ValueError("Nieznana operacja.")
        self.save()

    def match(self, name: str, text: str) -> dict | None:
        from domhub.assistant.intents import norm, stem
        want = {stem(w) for w in norm(text).split()}
        best = [(len(want & {stem(w) for w in norm(x["text"]).split()}), x) for x in self._get(name) if not x["done"]]
        best = [b for b in best if b[0]]
        return max(best, key=lambda b: b[0])[1] if best else None
