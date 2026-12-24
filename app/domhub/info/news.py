"""Wiadomosci lokalne na wygaszacz: kanaly RSS (domyslnie Poznan) i czytnik artykulow.

Czytnik pobiera strone artykulu na Chromebooku i wyciaga sam tekst i zdjecia (trafilatura, a bez niej
prosty parser akapitow). Panel pokazuje to w swoim oknie na caly ekran - bez reklam, cookies i stron,
ktore blokuja osadzanie w ramce.
"""
from __future__ import annotations

import asyncio
import html
import logging
import re
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urljoin

from aiohttp import ClientTimeout

log = logging.getLogger("domhub.news")

# Domyslnie: Poznan + nowinki technologiczne (zyczenie Piotra 2026-12-15: nie tylko przykre wiadomosci z miasta).
TECH_DEFAULT = ["spidersweb", "geekweek", "chip"]
DEFAULT_SOURCES = ["epoznan", "radiopoznan"] + TECH_DEFAULT
NEWS_DEFAULTS = {
    "enabled": True,
    "sources": list(DEFAULT_SOURCES),
    "custom": [],
    "refresh_minutes": 20,
    "max_items": 40,
    "hide_sad": True,          # ukrywaj wypadki, przestepstwa, tragedie (slowa ponizej + sad_words)
    "sad_words": [],           # wlasne slowa do ukrycia (poczatki wyrazow), np. ["remont"]
}
# Poczatki wyrazow (bez wielkosci liter). Dobrane tak, zeby nie lapac neutralnych slow:
# "zabił/zabit/zabój" zamiast "zabi" (zabieg), "pobił/pobit" zamiast "pobi" (pobieranie), "gwałt" tylko caly wyraz.
SAD_WORDS = [
    "wypad", "zginął", "zginęł", "zginęli", "nie żyje", "nie żyją", "śmier", "zmarł", "zwłok", "ciało mężczyzny",
    "ciało kobiety", "zabił", "zabit", "zabój", "morderst", "mord", "pożar", "spłon", "płonął", "płonęł",
    "policj", "policyj", "prokurat", "areszt", "zatrzyman", "napad", "napaś", "pobił", "pobit", "kradzież", "ukradł",
    "złodziej", "oszust", "oszuk", "nożem", "dźgn", "strzelanin", "postrzel", "tragedi", "tragiczn", "ofiar",
    "ranny", "ranna", "ranni", "rannych", "potrąc", "zderzen", "zderzył", "karambol", "katastrof", "pijan",
    "nietrzeźw", "przemoc", "gwałt", "gwałc", "samobój", "uton", "zaginion", "zaginął", "zaginęł", "wojn",
    "zamach", "terror", "bomb", "ostrzał", "nalot", "ewakuac", "awari", "paraliż", "wyrok", "skazan", "sąd", "sądu", "sądzie",
    "molest", "pedofil", "porwan", "nielegaln", "przemyt", "narkotyk", "dopalacz",
]

# Katalog sprawdzonych kanalow (grudzien 2026). Wybor w panelu: ⚙ -> Wiadomosci; wlasne kanaly RSS tez.
CATALOG = [
    {"id": "epoznan", "name": "epoznan.pl", "url": "https://epoznan.pl/rss", "group": "Poznań"},
    {"id": "radiopoznan", "name": "Radio Poznań", "url": "https://radiopoznan.fm/rss/informacje", "group": "Poznań"},
    {"id": "tvn24", "name": "TVN24 – najnowsze", "url": "https://tvn24.pl/najnowsze.xml", "group": "Polska i świat"},
    {"id": "rmf24", "name": "RMF24", "url": "https://www.rmf24.pl/feed", "group": "Polska i świat"},
    {"id": "rmf24_fakty", "name": "RMF24 – fakty", "url": "https://www.rmf24.pl/fakty/feed", "group": "Polska i świat"},
    {"id": "polsat", "name": "Polsat News – wszystkie", "url": "https://www.polsatnews.pl/rss/wszystkie.xml", "group": "Polska i świat"},
    {"id": "polsat_polska", "name": "Polsat News – Polska", "url": "https://www.polsatnews.pl/rss/polska.xml", "group": "Polska i świat"},
    {"id": "polsat_swiat", "name": "Polsat News – świat", "url": "https://www.polsatnews.pl/rss/swiat.xml", "group": "Polska i świat"},
    {"id": "wyborcza", "name": "Wyborcza.pl", "url": "https://wyborcza.pl/pub/rss/najnowsze_wyborcza.xml", "group": "Polska i świat"},
    {"id": "polsat_biznes", "name": "Polsat News – biznes", "url": "https://www.polsatnews.pl/rss/biznes.xml", "group": "Biznes i technologie"},
    {"id": "pb", "name": "Puls Biznesu", "url": "https://www.pb.pl/rss/najnowsze.xml", "group": "Biznes i technologie"},
    {"id": "polsat_tech", "name": "Polsat News – technologie", "url": "https://www.polsatnews.pl/rss/technologie.xml", "group": "Biznes i technologie"},
    # sprawdzone 2026-12-15: poprawne RSS 2.0, swieze wpisy (zdjecia: enclosure albo <img> w opisie)
    {"id": "spidersweb", "name": "Spider's Web", "url": "https://spidersweb.pl/feed", "group": "Technologie"},
    {"id": "geekweek", "name": "GeekWeek (Interia) – technologie i nauka", "url": "https://geekweek.interia.pl/feed", "group": "Technologie"},
    {"id": "chip", "name": "CHIP", "url": "https://www.chip.pl/feed", "group": "Technologie"},
    {"id": "antyweb", "name": "AntyWeb", "url": "https://antyweb.pl/feed", "group": "Technologie"},
    {"id": "telepolis", "name": "Telepolis (telefony, sieci)", "url": "https://www.telepolis.pl/rss", "group": "Technologie"},
    {"id": "benchmark", "name": "benchmark.pl (sprzęt)", "url": "https://www.benchmark.pl/rss/aktualnosci.xml", "group": "Technologie"},
    {"id": "sekurak", "name": "Sekurak (bezpieczeństwo IT)", "url": "https://sekurak.pl/feed/", "group": "Technologie"},
    {"id": "rmf24_nauka", "name": "RMF24 – nauka", "url": "http://www.rmf24.pl/nauka/feed", "group": "Nauka"},
    {"id": "crazynauka", "name": "Crazy Nauka", "url": "https://crazynauka.pl/feed/", "group": "Nauka"},
    {"id": "naukawpolsce", "name": "Nauka w Polsce (PAP)", "url": "https://naukawpolsce.pl/rss.xml", "group": "Nauka"},
    {"id": "urania", "name": "Urania – astronomia", "url": "https://www.urania.edu.pl/rss.xml", "group": "Nauka"},
    {"id": "polsat_sport", "name": "Polsat News – sport", "url": "https://www.polsatnews.pl/rss/sport.xml", "group": "Sport i kultura"},
    {"id": "polsat_kultura", "name": "Polsat News – kultura", "url": "https://www.polsatnews.pl/rss/kultura.xml", "group": "Sport i kultura"},
]
CATALOG_IDS = {c["id"]: c for c in CATALOG}
MAX_CUSTOM = 10


def parse_custom(lines) -> list[dict]:
    """["Nazwa|https://..."] -> [{name, url}] (zapis w config.toml jako lista napisow)."""
    out = []
    for raw in lines or []:
        name, _, url = str(raw).partition("|")
        if not url:
            name, url = "", name
        url = url.strip()
        if url.startswith(("http://", "https://")) and len(url) < 500:
            out.append({"name": (name.strip() or url.split("/")[2])[:40], "url": url})
    return out[:MAX_CUSTOM]


def merged_config(user: dict | None) -> dict:
    """[news] z config.toml + domyslne. Przenosi stary zapis:
    - tylko `feeds` (lista kanalow sprzed katalogu) -> sources (znane adresy) + custom (reszta),
    - zapisane wczesniej `sources` bez znacznika tech_added -> dopisuje nowinki technologiczne raz
      (pole _save mowi usludze, co zapisac w config.toml; potem tech_added = true i wybor Piotra zostaje)."""
    user = dict(user or {})
    cfg = dict(NEWS_DEFAULTS, **user)
    save: dict = {}
    if "sources" not in user and "custom" not in user and user.get("feeds"):
        by_url = {c["url"].rstrip("/"): c["id"] for c in CATALOG}
        ids, custom = [], []
        for f in user["feeds"]:
            url = str(f.get("url", "") if isinstance(f, dict) else f)
            cid = by_url.get(url.rstrip("/"))
            if cid:
                ids.append(cid)
            elif url:
                custom.append(f"{(f.get('name') if isinstance(f, dict) else '') or ''}|{url}")
        cfg["sources"], cfg["custom"] = ids, custom
        save.update(sources=ids, custom=custom)
    if "sources" in user and not user.get("tech_added"):
        cur = list(cfg.get("sources") or [])
        cfg["sources"] = cur + [t for t in TECH_DEFAULT if t not in cur]
        save["sources"] = cfg["sources"]
    if save or ("sources" in user and not user.get("tech_added")):
        save["tech_added"] = True
        cfg["tech_added"] = True
    if save:
        cfg["_save"] = save
    return cfg


def resolve_feeds(cfg: dict) -> list[dict]:
    """Kanaly do pobierania: wybrane z katalogu + wlasne (stara lista feeds tylko, gdy nie ma sources)."""
    if "sources" not in cfg and "custom" not in cfg:
        return list(cfg.get("feeds", []))
    feeds = [{"name": CATALOG_IDS[i]["name"], "url": CATALOG_IDS[i]["url"], "group": CATALOG_IDS[i]["group"]}
             for i in cfg.get("sources") or [] if i in CATALOG_IDS]
    return feeds + [dict(c, group="Własne") for c in parse_custom(cfg.get("custom"))]


def sad_pattern(extra=()) -> re.Pattern:
    words = [w.strip().lower() for w in list(SAD_WORDS) + [str(x) for x in extra or []] if str(w).strip()]
    whole = {"gwałt", "mord", "bomb", "sąd", "sądu", "sądzie"}   # tylko caly wyraz (gwałtowne, mordka, Sądecki)
    parts = [re.escape(w) + (r"\b" if w in whole else "") for w in words]
    return re.compile(r"(?<!\w)(?:" + "|".join(parts) + ")", re.I)


def is_sad(item: dict, pat: re.Pattern) -> bool:
    return bool(pat.search(item.get("title", "")) or pat.search(item.get("summary", "")[:200]))


def interleave(items: list[dict], limit: int, per_source: int) -> list[dict]:
    """Najnowsze z kazdej grupy na zmiane (Poznan, technologie, ...), zeby jedna grupa nie zajela wygaszacza."""
    seen, per, groups = set(), {}, {}
    for it in sorted(items, key=lambda x: -x["ts"]):
        key = it["title"].lower()[:60]
        if key in seen or per.get(it["source"], 0) >= per_source:
            continue
        seen.add(key)
        per[it["source"]] = per.get(it["source"], 0) + 1
        groups.setdefault(it.get("group") or "", []).append(it)
    order = sorted(groups.values(), key=lambda g: -g[0]["ts"])
    out = []
    while len(out) < limit and any(order):
        for g in order:
            if g and len(out) < limit:
                out.append(g.pop(0))
    return out


UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) DomHub/1.0 (panel domowy)"}
MEDIA = "{http://search.yahoo.com/mrss/}"
ATOM = "{http://www.w3.org/2005/Atom}"
IMG_RE = re.compile(r'<img[^>]+src=["\']([^"\']+)["\']', re.I)
TAG_RE = re.compile(r"<[^>]+>")


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(TAG_RE.sub(" ", text or ""))).strip()


def parse_feed(xml_text: str, source: str) -> list[dict]:
    """RSS 2.0 i Atom -> [{title, link, summary, image, ts, source}]."""
    try:
        root = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    except ET.ParseError as exc:
        log.warning("Kanal %s: zly XML (%s)", source, exc)
        return []
    items = root.findall(".//item") or root.findall(f".//{ATOM}entry")
    out = []
    for it in items:
        def t(tag):
            el = it.find(tag)
            return (el.text or "").strip() if el is not None and el.text else ""
        title = clean(t("title") or t(f"{ATOM}title"))
        link = t("link")
        if not link:
            el = it.find(f"{ATOM}link")
            link = el.get("href", "") if el is not None else ""
        desc_raw = t("description") or t(f"{ATOM}summary") or t(f"{ATOM}content")
        image = ""
        enc = it.find("enclosure")
        if enc is not None and (enc.get("type", "").startswith("image") or re.search(r"\.(jpe?g|png|webp)", enc.get("url", ""), re.I)):
            image = enc.get("url", "")
        for tag in (f"{MEDIA}content", f"{MEDIA}thumbnail"):
            el = it.find(tag)
            if not image and el is not None and el.get("url"):
                image = el.get("url")
        if not image:
            m = IMG_RE.search(desc_raw or "")
            image = m.group(1) if m else ""
        ts = 0
        date = t("pubDate") or t(f"{ATOM}updated") or t(f"{ATOM}published")
        if date:
            try:
                ts = int(parsedate_to_datetime(date).timestamp())
            except (TypeError, ValueError):
                try:
                    from datetime import datetime
                    ts = int(datetime.fromisoformat(date.replace("Z", "+00:00")).timestamp())
                except ValueError:
                    ts = 0
        if title and link:
            out.append({"title": title, "link": link, "summary": clean(desc_raw)[:300], "image": image,
                        "ts": ts, "source": source})
    return out


class _Paragraphs(HTMLParser):
    """Zapasowy ekstraktor: akapity <p>, naglowki i zdjecia z <article> (albo calej strony)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth_skip = 0
        self.in_article = 0
        self.cur = None
        self.blocks: list[tuple[bool, str, str]] = []   # (w_article, typ, tekst/url)
        self.meta: dict[str, str] = {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style", "nav", "footer", "aside", "form", "noscript", "header"):
            self.depth_skip += 1
        elif tag == "article":
            self.in_article += 1
        elif tag == "meta" and a.get("content"):
            key = a.get("property") or a.get("name") or ""
            if key in ("og:image", "og:title", "og:description", "og:site_name"):
                self.meta.setdefault(key, a["content"])
        elif self.depth_skip == 0 and tag in ("p", "h2", "h3", "li", "blockquote"):
            self.cur = [tag, ""]
        elif self.depth_skip == 0 and tag == "img" and a.get("src") and self.in_article:
            self.blocks.append((True, "img", a["src"]))

    def handle_endtag(self, tag):
        if tag in ("script", "style", "nav", "footer", "aside", "form", "noscript", "header"):
            self.depth_skip = max(0, self.depth_skip - 1)
        elif tag == "article":
            self.in_article = max(0, self.in_article - 1)
        elif self.cur and tag == self.cur[0]:
            text = re.sub(r"\s+", " ", self.cur[1]).strip()
            if len(text) > 30 or (tag in ("h2", "h3") and text):
                self.blocks.append((bool(self.in_article), "h" if tag in ("h2", "h3") else "p", text))
            self.cur = None

    def handle_data(self, data):
        if self.cur is not None and self.depth_skip == 0:
            self.cur[1] += data


def extract_article(page: str, url: str) -> dict:
    """HTML strony -> {title, image, site, blocks: [{t: p|h|img, v}]}. Bez surowego HTML (bezpieczne w panelu)."""
    p = _Paragraphs()
    try:
        p.feed(page)
    except Exception:  # noqa: BLE001
        pass
    title = html.unescape(p.meta.get("og:title", ""))
    image = urljoin(url, p.meta.get("og:image", "")) if p.meta.get("og:image") else ""
    blocks: list[dict] = []
    try:
        import trafilatura  # noqa: PLC0415  opcjonalnie: lepsza jakosc
        txt = trafilatura.extract(page, url=url, include_comments=False, include_tables=False,
                                  favor_precision=True)
        if txt:
            blocks = [{"t": "p", "v": s.strip()} for s in txt.split("\n") if s.strip()]
    except ImportError:
        pass
    except Exception as exc:  # noqa: BLE001
        log.debug("trafilatura: %s", exc)
    if not blocks:
        art = [b for b in p.blocks if b[0]]
        use = art if sum(1 for b in art if b[1] == "p") >= 2 else p.blocks
        for _, typ, val in use:
            if typ == "img":
                val = urljoin(url, val)
                if val != image and not val.startswith("data:"):
                    blocks.append({"t": "img", "v": val})
            else:
                blocks.append({"t": typ, "v": val})
    if not title:
        m = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
        title = clean(m.group(1)) if m else ""
    return {"title": title, "image": image, "site": p.meta.get("og:site_name", ""), "blocks": blocks[:120]}


class News:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.items: list[dict] = []
        self.updated = 0.0
        self.errors: dict[str, str] = {}
        self.hidden = 0
        self.cache: dict[str, tuple[float, dict]] = {}
        self.session = None

    async def _get(self, url: str, limit: int = 3_000_000) -> str:
        async with self.session.get(url, headers=UA, timeout=ClientTimeout(total=20)) as r:
            if r.status != 200:
                raise RuntimeError(f"HTTP {r.status}")
            # content.read(n) oddaje tylko to, co juz doszlo (czesto pierwszy kawalek) - czytamy do konca albo do limitu
            data = bytearray()
            async for part in r.content.iter_chunked(65536):
                data += part
                if len(data) >= limit:
                    break
            return bytes(data[:limit]).decode(r.charset or "utf-8", "replace")

    async def refresh(self) -> list[dict]:
        items = []
        feeds = resolve_feeds(self.cfg)
        for f in feeds:
            try:
                got = parse_feed(await self._get(f["url"]), f.get("name") or f["url"])
                for it in got:
                    it["group"] = f.get("group", "")
                items += got
                self.errors.pop(f["url"], None)
            except Exception as exc:  # noqa: BLE001
                self.errors[f["url"]] = str(exc)
                log.warning("Kanal %s: %s", f.get("name"), exc)
        if items:
            limit = int(self.cfg.get("max_items", 40))
            self.hidden = 0
            if self.cfg.get("hide_sad", True):
                pat = sad_pattern(self.cfg.get("sad_words"))
                kept = [it for it in items if not is_sad(it, pat)]
                self.hidden = len(items) - len(kept)
                items = kept
            # zeby jeden czesto piszacy kanal nie zagluszyl reszty: najwyzej tyle z jednego zrodla
            cap = max(4, -(-limit // max(1, len(feeds))) + 2)
            self.items = interleave(items, limit, cap)
            self.updated = time.time()
        return self.items

    async def article(self, url: str) -> dict:
        if not any(url.startswith(it["link"].split("?")[0]) or url == it["link"] for it in self.items):
            raise PermissionError("czytnik otwiera tylko artykuły z kanałów wiadomości")
        hit = self.cache.get(url)
        if hit and time.time() - hit[0] < 1800:
            return hit[1]
        page = await self._get(url)
        art = await asyncio.get_running_loop().run_in_executor(None, extract_article, page, url)
        art["url"] = url
        self.cache[url] = (time.time(), art)
        if len(self.cache) > 30:
            self.cache.pop(next(iter(self.cache)))
        return art

    def status(self) -> dict:
        return {"enabled": bool(self.cfg.get("enabled", True)), "items": self.items, "updated": int(self.updated),
                "errors": self.errors, "feeds": resolve_feeds(self.cfg), "hidden": self.hidden}

    def sources(self) -> dict:
        active = resolve_feeds(self.cfg)
        urls = {f["url"] for f in active}
        counts: dict[str, int] = {}
        for it in self.items:
            counts[it["source"]] = counts.get(it["source"], 0) + 1
        return {"catalog": [dict(c, on=c["url"] in urls) for c in CATALOG],
                "custom": parse_custom(self.cfg.get("custom")) if ("sources" in self.cfg or "custom" in self.cfg)
                else [f for f in active if f["url"] not in {c["url"] for c in CATALOG}],
                "errors": self.errors, "counts": counts, "updated": int(self.updated),
                "hide_sad": bool(self.cfg.get("hide_sad", True)), "sad_words": list(self.cfg.get("sad_words") or []),
                "hidden": self.hidden}

    async def test_feed(self, url: str) -> dict:
        """Sprawdzenie wlasnego kanalu przed dodaniem: czy to RSS/Atom i ile ma wiadomosci."""
        if not str(url).startswith(("http://", "https://")):
            return {"ok": False, "error": "Adres musi zaczynać się od http:// albo https://"}
        try:
            items = parse_feed(await self._get(url), "test")
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"Nie udało się pobrać kanału ({exc})"}
        if not items:
            return {"ok": False, "error": "To nie wygląda na kanał RSS (brak wiadomości)."}
        return {"ok": True, "count": len(items), "first": items[0]["title"]}

    async def loop(self, session):
        self.session = session
        await asyncio.sleep(5)
        while True:
            if self.cfg.get("enabled", True):
                await self.refresh()
            await asyncio.sleep(max(5, int(self.cfg.get("refresh_minutes", 20))) * 60)
