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

NEWS_DEFAULTS = {
    "enabled": True,
    "feeds": [
        {"name": "epoznan.pl", "url": "https://epoznan.pl/rss"},
        {"name": "Radio Poznań", "url": "https://radiopoznan.fm/rss/informacje"},
    ],
    "refresh_minutes": 20,
    "max_items": 30,
}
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
        self.cache: dict[str, tuple[float, dict]] = {}
        self.session = None

    async def _get(self, url: str, limit: int = 3_000_000) -> str:
        async with self.session.get(url, headers=UA, timeout=ClientTimeout(total=20)) as r:
            if r.status != 200:
                raise RuntimeError(f"HTTP {r.status}")
            data = await r.content.read(limit)
            return data.decode(r.charset or "utf-8", "replace")

    async def refresh(self) -> list[dict]:
        items = []
        for f in self.cfg.get("feeds", []):
            try:
                items += parse_feed(await self._get(f["url"]), f.get("name") or f["url"])
                self.errors.pop(f["url"], None)
            except Exception as exc:  # noqa: BLE001
                self.errors[f["url"]] = str(exc)
                log.warning("Kanal %s: %s", f.get("name"), exc)
        if items:
            seen, uniq = set(), []
            for it in sorted(items, key=lambda x: -x["ts"]):
                key = it["title"].lower()[:60]
                if key not in seen:
                    seen.add(key)
                    uniq.append(it)
            self.items = uniq[: int(self.cfg.get("max_items", 30))]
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
                "errors": self.errors, "feeds": self.cfg.get("feeds", [])}

    async def loop(self, session):
        self.session = session
        await asyncio.sleep(5)
        while True:
            if self.cfg.get("enabled", True):
                await self.refresh()
            await asyncio.sleep(max(5, int(self.cfg.get("refresh_minutes", 20))) * 60)
