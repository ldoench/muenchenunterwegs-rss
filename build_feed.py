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
import os
import re
import sys
from datetime import datetime
from html import escape
from pathlib import Path
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup
from feedgen.feed import FeedGenerator

SOURCE_URL = "https://muenchenunterwegs.de/news/"
SITE_URL = "https://muenchenunterwegs.de/"
FEED_TITLE = "München unterwegs – News (inoffiziell)"
FEED_DESC = (
    "Inoffizieller RSS-Feed der News-Seite von München unterwegs "
    "(Mobilitätsreferat der Landeshauptstadt München). Nicht von der Stadt betrieben."
)
OUT_DIR = Path(__file__).parent / "docs"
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
        parts = []
        if it["image"]:
            parts.append(f'<p><img src="{escape(it["image"])}" alt=""></p>')
        if it["subtitle"]:
            parts.append(f"<p>{escape(it['subtitle'])}</p>")
        parts.append(f'<p><a href="{escape(it["url"])}">Weiterlesen auf muenchenunterwegs.de</a></p>')
        fe.description("".join(parts))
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
    args = ap.parse_args()

    base_url = os.environ.get("FEED_BASE_URL", "https://example.github.io/muenchenunterwegs-rss")
    items = parse_items(fetch_html(args.file))
    if not items:
        # Seite umgebaut oder Fehlerseite: bestehenden Feed NICHT überschreiben.
        print("FEHLER: keine Beiträge gefunden – Seitenstruktur geändert?", file=sys.stderr)
        return 1

    OUT_DIR.mkdir(exist_ok=True)
    build_feed(items, base_url).rss_file(str(OUT_DIR / "feed.xml"), pretty=True)
    write_index(base_url)
    print(f"{len(items)} Beiträge geschrieben nach {OUT_DIR / 'feed.xml'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
