"""Nieuwskoppen uit openbare RSS/Atom-feeds (geen account nodig)."""

import html
import logging
import re
import urllib.request
import xml.etree.ElementTree as ET

log = logging.getLogger("radio.news")

SOURCES = {
    "nos": ("NOS", "https://feeds.nos.nl/nosnieuwsalgemeen"),
    "nu": ("NU.nl", "https://www.nu.nl/rss/Algemeen"),
    "vrt": ("VRT NWS", "https://www.vrt.be/vrtnws/nl.rss.articles.xml"),
    "bbc": ("BBC News", "https://feeds.bbci.co.uk/news/rss.xml"),
}
ORDER = ["nos", "nu", "vrt", "bbc", "off"]
REFRESH_S = 15 * 60
MAX_ITEMS = 12


def source_name(key):
    return SOURCES[key][0] if key in SOURCES else "Uit"


def _text(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def parse(data):
    """Koppen uit RSS 2.0 of Atom: [{'title', 'summary'}]."""
    root = ET.fromstring(data)
    items = []
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        fields = {c.tag.split("}")[-1]: (c.text or "") for c in el}
        title = _text(fields.get("title"))
        summary = _text(fields.get("description") or fields.get("summary") or fields.get("content"))
        if title:
            items.append({"title": title, "summary": summary[:600]})
        if len(items) >= MAX_ITEMS:
            break
    return items


def fetch(key):
    url = SOURCES[key][1]
    req = urllib.request.Request(url, headers={"User-Agent": "RadioOS"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return parse(resp.read())
