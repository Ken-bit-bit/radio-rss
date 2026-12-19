#!/usr/bin/env python3
"""Build filtered Yahoo! News category RSS feeds for Feedly.

Sources: https://news.yahoo.co.jp/rss/categories/<category>.xml
The source feeds carry no subcategory per item; the publisher name is
the suffix of each title, e.g. "...(LIMO)". Items whose publisher is
in the feed's excluded_sources (any group -- OR exclusion) are dropped.

  business: A car / bike / transport media,
            B household-money advice media
  world:    A Korean newspaper Japanese editions,
            B columns / weekly magazines / local media
  domestic: A weekly magazines / columns,
            B weather, C local media

Kept items are merged with the previously published feed (deduped by
guid/link, exclusion re-applied) and the newest MAX_ITEMS are kept, so
items do not roll off before Feedly polls. To exclude another
publisher, add its exact title-suffix name to config/yahoo-excluded.json
(the lists below are only the fallback if that file is missing or
invalid).

Usage: python3 scripts/update_yahoo.py [business|world|domestic|all]
Outputs: feeds/yahoo-business.xml, feeds/yahoo-world.xml, feeds/yahoo-domestic.xml
"""
import copy
import html as html_lib
import json
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import format_datetime, parsedate_to_datetime
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_ITEMS = 200
CONFIG_PATH = ROOT / "config" / "yahoo-excluded.json"

FEEDS = {
    "business": {
        "source_url": "https://news.yahoo.co.jp/rss/categories/business.xml",
        "feed_path": "feeds/yahoo-business.xml",
        "title": "経済 - Yahoo!ニュース（車・マネー相談を除く）",
        "link": "https://news.yahoo.co.jp/categories/business",
        "description": (
            "Yahoo!ニュース経済カテゴリから、車・バイク・乗りもの系と"
            "家計・マネー相談系の媒体を除いたフィードです。"
        ),
        "excluded_sources": {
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
        },
    },
    "world": {
        "source_url": "https://news.yahoo.co.jp/rss/categories/world.xml",
        "feed_path": "feeds/yahoo-world.xml",
        "title": "国際 - Yahoo!ニュース（韓国紙・コラム系を除く）",
        "link": "https://news.yahoo.co.jp/categories/world",
        "description": (
            "Yahoo!ニュース国際カテゴリから、韓国紙日本語版と"
            "コラム・週刊誌・ローカル系の媒体を除いたフィードです。"
        ),
        "excluded_sources": {
            # A: 韓国紙日本語版
            "korean": [
                "中央日報日本語版",
                "朝鮮日報日本語版",
                "ハンギョレ新聞",
                "聯合ニュース",
            ],
            # B: コラム・週刊誌・ローカル
            "column": [
                "クーリエ・ジャポン",
                "みんなの経済新聞ネットワーク",
                "NEWSポストセブン",
            ],
        },
    },
    "domestic": {
        "source_url": "https://news.yahoo.co.jp/rss/categories/domestic.xml",
        "feed_path": "feeds/yahoo-domestic.xml",
        "title": "国内 - Yahoo!ニュース（週刊誌・天気・ローカル系を除く）",
        "link": "https://news.yahoo.co.jp/categories/domestic",
        "description": (
            "Yahoo!ニュース国内カテゴリから、週刊誌・コラム系と"
            "天気系、ローカル系の媒体を除いたフィードです。"
        ),
        "excluded_sources": {
            # A: 週刊誌・コラム
            "weekly": [
                "AERA DIGITAL",
                "SPA!",
                "プレジデントオンライン",
                "文春オンライン",
                "FRIDAY",
                "週刊女性PRIME",
            ],
            # B: 天気
            "weather": [
                "日本気象協会tenki.jp",
                "ウェザーマップ",
            ],
            # C: ローカル
            "local": [
                "読売テレビ",
                "西日本新聞me",
                "CBCテレビ",
            ],
        },
    },
}

MEDIA_NS = "http://search.yahoo.com/mrss/"
CONTENT_NS = "http://purl.org/rss/1.0/modules/content/"
ET.register_namespace("media", MEDIA_NS)
ET.register_namespace("content", CONTENT_NS)

SOURCE_RE = re.compile(r"\(([^()]*)\)\s*$")
SOURCE_RE_FW = re.compile(r"（([^（）]*)）\s*$")


def normalise(name):
    return unicodedata.normalize("NFKC", name).strip().lower()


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
        url, headers={"User-Agent": "radio-rss/yahoo-filter (+https://github.com/Ken-bit-bit/radio-rss)"}
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        return res.read()


def load_excluded(name, cfg):
    """Excluded publishers for one feed, from config/yahoo-excluded.json.

    The JSON file is the editable source of truth (the Muse space for
    picking excluded media writes it); the embedded lists are only a
    fallback so a broken config cannot silently unfilter the feed.
    """
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        groups = data[name]
        names = [s for group in groups.values() for s in group]
        if not all(isinstance(s, str) and s.strip() for s in names):
            raise ValueError("publisher names must be non-empty strings")
        return {normalise(s) for s in names}
    except Exception as e:
        print(f"[{name}] using embedded exclusion list ({e})", file=sys.stderr)
        return {
            normalise(s) for group in cfg["excluded_sources"].values() for s in group
        }


def enrich_item(item):
    """Make Feedly show a large image when the article is opened.

    Yahoo items carry a non-standard <image> element (small, w=450)
    that Feedly ignores in the article view. Reuse that image at its
    original size (drop the w/h sizing parameters) and expose it the
    standard ways: media:content, enclosure, and an <img> at the top
    of content:encoded followed by the description.
    """
    image = (item.findtext("image") or "").strip()
    if not image:
        return
    parts = urllib.parse.urlsplit(image)
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query)
             if k not in ("pri", "w", "h")]
    large = urllib.parse.urlunsplit(
        parts._replace(query=urllib.parse.urlencode(query)))
    img_el = item.find("image")
    if img_el is not None:
        img_el.text = large
    for tag in (f"{{{MEDIA_NS}}}content", f"{{{MEDIA_NS}}}thumbnail",
                "enclosure", f"{{{CONTENT_NS}}}encoded"):
        for old in item.findall(tag):
            item.remove(old)
    ET.SubElement(item, f"{{{MEDIA_NS}}}content",
                  {"url": large, "medium": "image", "type": "image/jpeg"})
    ET.SubElement(item, f"{{{MEDIA_NS}}}thumbnail", {"url": large})
    ET.SubElement(item, "enclosure",
                  {"url": large, "type": "image/jpeg", "length": "0"})
    desc = item.findtext("description") or ""
    encoded = ET.SubElement(item, f"{{{CONTENT_NS}}}encoded")
    encoded.text = (
        f'<p><img src="{html_lib.escape(large, quote=True)}" '
        f'style="max-width:100%;height:auto;" /></p>'
        f"<p>{html_lib.escape(desc)}</p>"
    )


def update_feed(name, cfg):
    excluded = load_excluded(name, cfg)
    feed_path = ROOT / cfg["feed_path"]
    try:
        source_root = parse_feed(fetch(cfg["source_url"]))
    except Exception as e:
        print(f"[{name}] failed to fetch/parse source feed: {e}", file=sys.stderr)
        return 1
    source_channel = source_root.find("channel")
    if source_channel is None:
        print(f"[{name}] source feed has no channel", file=sys.stderr)
        return 1

    fetched = source_channel.findall("item")
    kept, dropped = [], {}
    for item in fetched:
        pub = publisher(item.findtext("title") or "")
        if normalise(pub) in excluded:
            dropped[pub] = dropped.get(pub, 0) + 1
        else:
            kept.append(copy.deepcopy(item))

    # Merge with the previously published feed so items accumulate.
    existing = []
    if feed_path.exists():
        try:
            old_channel = parse_feed(feed_path.read_bytes()).find("channel")
            if old_channel is not None:
                existing = old_channel.findall("item")
        except ET.ParseError:
            existing = []

    merged, seen = [], set()
    for item in kept + existing:
        pub = publisher(item.findtext("title") or "")
        if normalise(pub) in excluded:
            continue
        key = item_key(item)
        if not key or key in seen:
            continue
        seen.add(key)
        if item.find("guid") is None and item.findtext("link"):
            guid = ET.SubElement(item, "guid", {"isPermaLink": "false"})
            guid.text = item.findtext("link").split("?")[0]
        enrich_item(item)
        merged.append(item)

    epoch = parsedate_to_datetime("Thu, 01 Jan 1970 00:00:00 GMT")
    merged.sort(key=lambda i: item_date(i) or epoch, reverse=True)
    merged = merged[:MAX_ITEMS]

    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = cfg["title"]
    ET.SubElement(channel, "link").text = cfg["link"]
    ET.SubElement(channel, "description").text = cfg["description"]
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
    feed_path.parent.mkdir(parents=True, exist_ok=True)
    feed_path.write_bytes(ET.tostring(rss, encoding="utf-8", xml_declaration=True) + b"\n")

    print(f"[{name}] fetched={len(fetched)} kept_new={len(kept)} total={len(merged)}")
    for pub, n in sorted(dropped.items(), key=lambda kv: -kv[1]):
        print(f"  excluded {pub}: {n}")
    return 0


def main(argv=None):
    names = list(argv) if argv else ["all"]
    if names == ["all"]:
        names = list(FEEDS)
    unknown = [n for n in names if n not in FEEDS]
    if unknown:
        print(f"unknown feed(s): {', '.join(unknown)} (choose from {', '.join(FEEDS)}, all)",
              file=sys.stderr)
        return 2
    results = [update_feed(name, FEEDS[name]) for name in names]
    return 1 if any(results) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
