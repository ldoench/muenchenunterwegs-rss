#!/usr/bin/env python3
"""Baut aus https://muenchenunterwegs.de/news/ einen RSS-Feed (inoffiziell).

Aufruf:
    python build_feed.py                       # lädt die Live-Seite
    python build_feed.py --file seite.html     # liest eine lokal gespeicherte Seite (Test)

Umgebungsvariablen:
    FEED_BASE_URL   öffentliche Basis-URL des Feeds, z. B. https://name.github.io/repo
    CONTACT         Kontakt für den User-Agent (Mail oder Repo-URL), höflich gegenüber dem Betreiber
"""
import argparse
import json
import mimetypes
import os
import re
import sys
import time
from datetime import datetime
from html import escape
from pathlib import Path
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup, Comment, Doctype
from feedgen.feed import FeedGenerator

SOURCE_URL = "https://muenchenunterwegs.de/news/"
SITE_URL = "https://muenchenunterwegs.de/"
FEED_TITLE = "München unterwegs – News (inoffiziell)"
FEED_DESC = (
    "Inoffizieller RSS-Feed der News-Seite von München unterwegs "
    "(Mobilitätsreferat der Landeshauptstadt München). Nicht von der Stadt betrieben."
)
OUT_DIR = Path(__file__).parent / "docs"
CACHE_FILE = Path(__file__).parent / "data" / "articles.json"
# "enclosure": Bild nur als Anhang (Reader zeigen es einmal oben an) – verhindert doppelte Bilder
# "inline":    Bild steht im Text (für Reader, die Anhänge nicht anzeigen)
IMAGE_MODE = os.environ.get("IMAGE_MODE", "enclosure")
TZ = ZoneInfo("Europe/Berlin")

MONTHS = {
    "januar": 1, "februar": 2, "märz": 3, "april": 4, "mai": 5, "juni": 6,
    "juli": 7, "august": 8, "september": 9, "oktober": 10, "november": 11, "dezember": 12,
}
CATEGORIES = {
    "zu-fuss": "zu Fuß", "fahrrad": "Fahrrad", "bus-bahn": "Bus & Bahn",
    "auto": "Auto", "sharing": "Shared Mobility",
}


def parse_german_date(text: str) -> datetime:
    m = re.search(r"(\d{1,2})\.\s*([A-Za-zÄÖÜäöü]+)\s+(\d{4})", text)
    if not m or m.group(2).lower() not in MONTHS:
        raise ValueError(f"Datum nicht lesbar: {text!r}")
    day, month, year = int(m.group(1)), MONTHS[m.group(2).lower()], int(m.group(3))
    # Die Seite nennt nur den Tag; feste Uhrzeit, damit die Einträge stabil bleiben.
    return datetime(year, month, day, 12, 0, tzinfo=TZ)


def fetch_html(path: str | None) -> str:
    if path:
        return Path(path).read_text(encoding="utf-8")
    contact = os.environ.get("CONTACT", "https://github.com/")
    headers = {"User-Agent": f"muenchenunterwegs-rss/1.0 (inoffizieller Feed; {contact})"}
    resp = requests.get(SOURCE_URL, headers=headers, timeout=30)
    resp.raise_for_status()
    resp.encoding = "utf-8"
    return resp.text


def parse_items(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    root = soup.select_one("#content-pre-loaded") or soup
    items, seen = [], set()
    for a in root.select('a[href*="/news/"]'):
        href = urljoin(SOURCE_URL, a["href"])
        if href.rstrip("/") == SOURCE_URL.rstrip("/") or "#" in href or href in seen:
            continue
        title_el = a.select_one(".title")
        if not title_el:
            continue
        box = a.parent
        date_el = None
        for info in box.select(".info"):
            if "news-box-breadcrumb" not in (info.get("class") or []) and info.get_text(strip=True):
                date_el = info
                break
        if not date_el:
            continue
        seen.add(href)

        subtitle_el = a.select_one(".box-text")
        img_div = a.select_one(".news-img")
        img_url = None
        if img_div and img_div.get("style"):
            m = re.search(r"url\(['\"]?([^'\")]+)", img_div["style"])
            if m:
                img_url = urljoin(SOURCE_URL, m.group(1))
        cats = []
        for img in a.select(".offer-icons img"):
            stem = Path(img.get("src", "")).stem
            if stem in CATEGORIES:
                cats.append(CATEGORIES[stem])

        items.append({
            "url": href,
            "title": " ".join(title_el.get_text().split()),
            "subtitle": " ".join(subtitle_el.get_text().split()) if subtitle_el else "",
            "date": parse_german_date(date_el.get_text(" ", strip=True)),
            "image": img_url,
            "categories": cats,
        })
    return items


ALLOWED_TAGS = {
    "p", "h2", "h3", "h4", "h5", "ul", "ol", "li", "a", "strong", "b", "em", "i", "u",
    "br", "blockquote", "img", "figure", "figcaption", "table", "thead", "tbody", "tr",
    "th", "td", "hr", "sup", "sub",
}
DROP_TAGS = {"script", "style", "iframe", "form", "button", "noscript", "svg", "object", "embed", "input"}
ALLOWED_ATTRS = {"a": {"href"}, "img": {"src", "alt"}, "td": {"colspan", "rowspan"}, "th": {"colspan", "rowspan"}}


def _http_headers() -> dict:
    contact = os.environ.get("CONTACT", "https://github.com/")
    return {"User-Agent": f"muenchenunterwegs-rss/1.0 (inoffizieller Feed; {contact})"}


def sanitize(wrapper, base_url: str) -> str:
    """Reduziert den eingebetteten Artikel-HTML auf sichere, reader-taugliche Tags."""
    for node in wrapper.find_all(string=lambda t: isinstance(t, (Comment, Doctype))):
        node.extract()
    for tag in wrapper.find_all(DROP_TAGS):
        tag.decompose()
    for tag in wrapper.find_all(True):
        if tag.name == "h1":
            tag.name = "h2"
        if tag.name not in ALLOWED_TAGS:
            tag.unwrap()  # html/head/body/div/span ... -> Inhalt bleibt
            continue
        keep = ALLOWED_ATTRS.get(tag.name, set())
        tag.attrs = {k: v for k, v in tag.attrs.items() if k in keep}
        for attr in ("href", "src"):
            if attr in tag.attrs:
                url = urljoin(base_url, tag.attrs[attr])
                if not re.match(r"(https?:|mailto:|tel:)", url):
                    del tag.attrs[attr]
                else:
                    tag.attrs[attr] = url
    for p in wrapper.find_all("p"):
        if not p.get_text(strip=True).replace("\xa0", "") and not p.find("img"):
            p.decompose()
    return wrapper.decode_contents().strip()


def parse_article(html: str, url: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")

    def meta(prop: str) -> str | None:
        tag = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
        return tag["content"].strip() if tag and tag.get("content") else None

    wrappers = soup.select(".content-html-wrapper")
    if not wrappers:
        raise ValueError("Artikeltext nicht gefunden (.content-html-wrapper fehlt)")
    body = "".join(sanitize(w, url) for w in wrappers)
    if not BeautifulSoup(body, "html.parser").get_text(strip=True):
        raise ValueError("Artikeltext ist leer")
    return {
        "content": body,
        "description": meta("og:description") or meta("description") or "",
        "image": meta("og:image"),
    }


def fetch_article(url: str) -> dict:
    resp = requests.get(url, headers=_http_headers(), timeout=30)
    resp.raise_for_status()
    resp.encoding = "utf-8"
    return parse_article(resp.text, url)


def load_cache() -> dict:
    try:
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_cache(cache: dict) -> None:
    CACHE_FILE.parent.mkdir(exist_ok=True)
    CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def enrich(items: list[dict], fetch: bool = True) -> None:
    """Holt den Volltext für neue Beiträge (bereits bekannte kommen aus dem Cache)."""
    cache = load_cache()
    for it in items:
        if it["url"] not in cache and fetch:
            try:
                time.sleep(1)  # höflich gegenüber dem Server
                cache[it["url"]] = fetch_article(it["url"])
            except Exception as exc:  # Teaser-Fallback, nächster Lauf versucht es erneut
                print(f"WARNUNG: Volltext für {it['url']} fehlgeschlagen: {exc}", file=sys.stderr)
        it["article"] = cache.get(it["url"])
    save_cache({u: v for u, v in cache.items() if u in {i["url"] for i in items}})


def build_feed(items: list[dict], base_url: str) -> FeedGenerator:
    base_url = base_url.rstrip("/")
    feed_url = f"{base_url}/feed.xml"
    newest = max(i["date"] for i in items)

    fg = FeedGenerator()
    fg.id(SITE_URL + "news/")
    fg.title(FEED_TITLE)
    fg.link(href=feed_url, rel="self", type="application/rss+xml")
    fg.link(href=SOURCE_URL, rel="alternate")
    fg.description(FEED_DESC)
    fg.language("de")
    fg.image(url=urljoin(SITE_URL, "mu/img/logo-standard.svg"), title=FEED_TITLE, link=SOURCE_URL)
    fg.generator("muenchenunterwegs-rss")
    fg.lastBuildDate(newest)  # nur vom Inhalt abhängig -> keine unnötigen Commits

    for it in sorted(items, key=lambda i: i["date"], reverse=True):  # neueste zuerst
        fe = fg.add_entry(order="append")
        fe.id(it["url"])
        fe.guid(it["url"], permalink=True)
        fe.title(it["title"])
        fe.link(href=it["url"])
        fe.pubDate(it["date"])
        for c in it["categories"]:
            fe.category(term=c)
        art = it.get("article")
        image = (art or {}).get("image") or it["image"]
        teaser = (art or {}).get("description") or it["subtitle"]
        fe.description(teaser)

        parts = []
        if image and IMAGE_MODE == "inline":
            parts.append(f'<p><img src="{escape(image)}" alt=""></p>')
        if art:
            body = art["content"]
            if image:  # Bild nicht doppelt zeigen, falls es auch im Text vorkommt
                body = re.sub(
                    r'<img[^>]*src="[^"]*' + re.escape(Path(image).name) + r'[^"]*"[^>]*>', "", body
                )
            parts.append(body)
        elif it["subtitle"]:
            parts.append(f"<p>{escape(it['subtitle'])}</p>")
        parts.append(f'<p><a href="{escape(it["url"])}">Original auf muenchenunterwegs.de</a></p>')
        fe.content("".join(parts), type="CDATA")

        if image and IMAGE_MODE == "enclosure":
            mime = mimetypes.guess_type(image.split("?")[0])[0] or "image/jpeg"
            fe.enclosure(url=image, length="0", type=mime)
    return fg


def write_index(base_url: str) -> None:
    base_url = base_url.rstrip("/")
    (OUT_DIR / "index.html").write_text(f"""<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(FEED_TITLE)}</title>
<meta name="description" content="{escape(FEED_DESC)}">
<link rel="alternate" type="application/rss+xml" title="{escape(FEED_TITLE)}" href="{base_url}/feed.xml">
</head>
<body style="font-family:system-ui,sans-serif;max-width:40rem;margin:3rem auto;padding:0 1rem;line-height:1.5">
<h1>München unterwegs – News als RSS</h1>
<p>Inoffizieller RSS-Feed für die <a href="{SOURCE_URL}">News-Seite von München unterwegs</a>.
Er wird automatisch alle 30 Minuten aktualisiert und steht in keiner Verbindung zur Landeshauptstadt München.</p>
<p><strong>Feed-URL:</strong> <a href="{base_url}/feed.xml">{base_url}/feed.xml</a></p>
<p>Die Inhalte (Titel, Teaser, Bilder) gehören der Landeshauptstadt München.</p>
</body>
</html>
""", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", help="lokale HTML-Datei statt Live-Abruf")
    ap.add_argument("--no-articles", action="store_true", help="keine Artikelseiten abrufen (Test)")
    args = ap.parse_args()

    base_url = os.environ.get("FEED_BASE_URL", "https://example.github.io/muenchenunterwegs-rss")
    items = parse_items(fetch_html(args.file))
    if not items:
        # Seite umgebaut oder Fehlerseite: bestehenden Feed NICHT überschreiben.
        print("FEHLER: keine Beiträge gefunden – Seitenstruktur geändert?", file=sys.stderr)
        return 1

    enrich(items, fetch=not args.no_articles)
    OUT_DIR.mkdir(exist_ok=True)
    build_feed(items, base_url).rss_file(str(OUT_DIR / "feed.xml"), pretty=True)
    write_index(base_url)
    full = sum(1 for i in items if i.get("article"))
    print(f"{len(items)} Beiträge ({full} mit Volltext) geschrieben nach {OUT_DIR / 'feed.xml'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
