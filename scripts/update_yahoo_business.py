#!/usr/bin/env python3
"""Build a filtered Yahoo! News business RSS feed for Feedly.

Source: https://news.yahoo.co.jp/rss/categories/business.xml
The source feed carries no subcategory per item; the publisher name is
the suffix of each title, e.g. "...(LIMO)". Items whose publisher is
in EXCLUDED_SOURCES (any group -- OR exclusion) are dropped:

  A: car / bike / transport media
  B: household-money advice media

Kept items are merged with the previously published feed (deduped by
guid/link, exclusion re-applied) and the newest MAX_ITEMS are kept, so
items do not roll off before Feedly polls. The exclusion list is the
only thing to edit when a new unwanted publisher shows up.
Output: feeds/yahoo-business.xml
"""
import copy
import re
import sys
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import format_datetime, parsedate_to_datetime
from io import BytesIO
from pathlib import Path

SOURCE_URL = "https://news.yahoo.co.jp/rss/categories/business.xml"
ROOT = Path(__file__).resolve().parent.parent
FEED_PATH = ROOT / "feeds" / "yahoo-business.xml"
MAX_ITEMS = 200

EXCLUDED_SOURCES = {
    # A: 車・バイク・乗りもの
    "car": [
        "レスポンス",
        "MotorFan",
        "くるまのニュース",
        "乗りものニュース",
        "ベストカーWeb",
        "WEB CARTOP",
        "Car Watch",
        "carview！",
        "VAGUE",
        "Webモーターマガジン",
        "モーサイ",
    ],
    # B: 家計・マネー相談
    "money": [
        "LIMO",
        "ファイナンシャルフィールド",
    ],
}

SOURCE_RE = re.compile(r"\(([^()]*)\)\s*$")
SOURCE_RE_FW = re.compile(r"（([^（）]*)）\s*$")


def normalise(name):
    return unicodedata.normalize("NFKC", name).strip().lower()


EXCLUDED = {normalise(s) for group in EXCLUDED_SOURCES.values() for s in group}


def publisher(title):
    m = SOURCE_RE.search(title) or SOURCE_RE_FW.search(title)
    return m.group(1).strip() if m else ""


def item_key(item):
    guid = item.findtext("guid")
    link = item.findtext("link") or ""
    return (guid or link.split("?")[0]).strip()


def item_date(item):
    try:
        return parsedate_to_datetime(item.findtext("pubDate"))
    except (TypeError, ValueError):
        return None


def parse_feed(data):
    # Register every namespace in the document so ElementTree keeps the
    # original prefixes (e.g. media:) instead of renaming them ns0:.
    for _, (prefix, uri) in ET.iterparse(BytesIO(data), events=("start-ns",)):
        try:
            ET.register_namespace(prefix, uri)
        except ValueError:
            pass
    return ET.fromstring(data)


def fetch(url):
    req = urllib.request.Request(
        url, headers={"User-Agent": "radio-rss/yahoo-business-filter (+https://github.com/Ken-bit-bit/radio-rss)"}
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        return res.read()


def main():
    try:
        source_root = parse_feed(fetch(SOURCE_URL))
    except Exception as e:
        print(f"failed to fetch/parse source feed: {e}", file=sys.stderr)
        return 1
    source_channel = source_root.find("channel")
    if source_channel is None:
        print("source feed has no channel", file=sys.stderr)
        return 1

    fetched = source_channel.findall("item")
    kept, dropped = [], {}
    for item in fetched:
        pub = publisher(item.findtext("title") or "")
        if normalise(pub) in EXCLUDED:
            dropped[pub] = dropped.get(pub, 0) + 1
        else:
            kept.append(copy.deepcopy(item))

    # Merge with the previously published feed so items accumulate.
    existing = []
    if FEED_PATH.exists():
        try:
            old_channel = parse_feed(FEED_PATH.read_bytes()).find("channel")
            if old_channel is not None:
                existing = old_channel.findall("item")
        except ET.ParseError:
            existing = []

    merged, seen = [], set()
    for item in kept + existing:
        pub = publisher(item.findtext("title") or "")
        if normalise(pub) in EXCLUDED:
            continue
        key = item_key(item)
        if not key or key in seen:
            continue
        seen.add(key)
        if item.find("guid") is None and item.findtext("link"):
            guid = ET.SubElement(item, "guid", {"isPermaLink": "false"})
            guid.text = item.findtext("link").split("?")[0]
        merged.append(item)

    epoch = parsedate_to_datetime("Thu, 01 Jan 1970 00:00:00 GMT")
    merged.sort(key=lambda i: item_date(i) or epoch, reverse=True)
    merged = merged[:MAX_ITEMS]

    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = "経済 - Yahoo!ニュース（車・マネー相談を除く）"
    ET.SubElement(channel, "link").text = "https://news.yahoo.co.jp/categories/business"
    ET.SubElement(channel, "description").text = (
        "Yahoo!ニュース経済カテゴリから、車・バイク・乗りもの系と"
        "家計・マネー相談系の媒体を除いたフィードです。"
    )
    ET.SubElement(channel, "language").text = "ja"
    if merged and item_date(merged[0]):
        # Deterministic (newest item, not wall clock) so unchanged runs
        # produce no diff and no commit.
        ET.SubElement(channel, "lastBuildDate").text = format_datetime(item_date(merged[0]))
    image = source_channel.find("image")
    if image is not None:
        channel.append(copy.deepcopy(image))
    for item in merged:
        channel.append(item)

    ET.indent(rss, space="  ")
    FEED_PATH.parent.mkdir(parents=True, exist_ok=True)
    FEED_PATH.write_bytes(ET.tostring(rss, encoding="utf-8", xml_declaration=True) + b"\n")

    print(f"fetched={len(fetched)} kept_new={len(kept)} total={len(merged)}")
    for pub, n in sorted(dropped.items(), key=lambda kv: -kv[1]):
        print(f"  excluded {pub}: {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
