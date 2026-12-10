#!/usr/bin/env python3
"""Build one deduplicated YouTube news RSS feed for Feedly.

Sources (YouTube channel RSS, latest 15 videos each):
  - ANNnewsCH, TBS NEWS DIG, 日テレNEWS, FNNプライムオンライン, テレ東BIZ
NHK is intentionally NOT included: NHK has no news-only YouTube
channel; its main channel (@NHK) is PR / programme promos, not news.

Dedup (title-based heuristic, newest wins): a video is dropped when
an already-kept video published within DEDUP_WINDOW_HOURS has a
similar normalised title -- character-bigram Jaccard, difflib ratio,
or shared content-word tokens. Paraphrased titles can still slip
through; tune SIMILARITY_THRESHOLD / TOKEN_THRESHOLD if so.
Each item carries a YouTube embed iframe in its description /
content:encoded plus a Media RSS media:group with media:player,
so Feedly shows the video player in the article view.
Excluded: Shorts (#shorts, and /shorts/ links) and daily digest / live-summary videos
(イッキ見, 最新ニュースと生活情報, 国会ライブ, etc.), which cover
many topics in one video and would defeat the one-per-topic goal.
Output: feeds/youtube-news.xml (newest 50 items kept).
"""
import difflib
import re
import sys
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))
FEED_PATH = "feeds/youtube-news.xml"
MAX_ITEMS = 50
DEDUP_WINDOW_HOURS = 12
SIMILARITY_THRESHOLD = 0.45
TOKEN_THRESHOLD = 0.28

CHANNELS = [
    ("ANNnewsCH", "UCGCZAYq5Xxojl_tSXcVJhiQ"),
    ("TBS NEWS DIG", "UC6AG81pAkf6Lbi_1VC5NmPA"),
    ("日テレNEWS", "UCuTAXTexrhetbOe3zgskJBQ"),
    ("FNNプライムオンライン", "UCoQBJMzcwmXrRSHBFAlTsIw"),
    ("テレ東BIZ", "UCkKVQ_GNjd8FbAuT6xDcWgg"),
]

ATOM = "http://www.w3.org/2005/Atom"
YT = "http://www.youtube.com/xml/schemas/2015"
MEDIA = "http://search.yahoo.com/mrss/"
NS = {"a": ATOM, "yt": YT, "m": MEDIA}

BRACKET_RE = re.compile(r"【[^】]*】|\[[^\]]*\]|［[^］]*］")
DATE_RE = re.compile(r"\(?20\d{2}年\d{1,2}月\d{1,2}日[^)]*\)?|20\d{2}/\d{1,2}/\d{1,2}|\(?\d{1,2}月\d{1,2}日\)?")
CHANNEL_WORDS = ["ANN", "テレ朝", "TBS NEWS DIG", "TBS", "日テレNEWS", "日テレ", "FNNプライムオンライン", "FNN", "テレ東BIZ", "テレ東", "ニュースライブ", "LIVE"]
PUNCT_RE = re.compile(r"[^\w\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff]+", re.UNICODE)
EXCLUDE_SUBSTRINGS = ["イッキ見", "最新ニュースと生活情報", "THE LATEST NEWS SUMMARY", "国会ライブ", "【昼ニュースライブ】", "【夕ニュースライブ】", "【朝ニュースライブ】"]
TOKEN_STOP = {"ニュース", "速報", "ライブ", "最新", "動画"}


def normalise(title):
    t = unicodedata.normalize("NFKC", title)
    t = BRACKET_RE.sub(" ", t)
    t = DATE_RE.sub(" ", t)
    for w in CHANNEL_WORDS:
        t = t.replace(w, " ")
    t = PUNCT_RE.sub("", t)
    return t.strip().lower()


def tokens(title):
    toks = re.findall(r"[\u4e00-\u9fff]{2,}|[\u30a0-\u30ff]{2,}|[A-Za-z]{3,}", title)
    return {x for x in toks if x not in TOKEN_STOP}


def bigrams(s):
    return {s[i:i + 2] for i in range(len(s) - 1)} if len(s) > 1 else {s}


def similar(a, b, ta, tb):
    if not a or not b:
        return False
    if a == b:
        return True
    ga, gb = bigrams(a), bigrams(b)
    if ga and gb and len(ga & gb) / len(ga | gb) >= SIMILARITY_THRESHOLD:
        return True
    if difflib.SequenceMatcher(None, a, b).ratio() >= 0.6:
        return True
    inter, union = ta & tb, ta | tb
    return len(inter) >= 2 and union and len(inter) / len(union) >= TOKEN_THRESHOLD


def fetch_channel(name, channel_id):
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        root = ET.fromstring(resp.read())
    videos = []
    for e in root.findall("a:entry", NS):
        title = (e.find("a:title", NS).text or "").strip()
        link = (e.find("a:link", NS).get("href") or "").strip()
        if "#shorts" in title.lower() or "/shorts/" in link:
            continue
        if any(x in title for x in EXCLUDE_SUBSTRINGS):
            continue
        video_id = (e.find("yt:videoId", NS).text or "").strip()
        published = (e.find("a:published", NS).text or "").strip()
        try:
            pub = datetime.fromisoformat(published.replace("Z", "+00:00"))
        except ValueError:
            continue
        thumb = ""
        group = e.find("m:group", NS)
        if group is not None:
            t = group.find("m:thumbnail", NS)
            if t is not None:
                thumb = t.get("url") or ""
        videos.append({"source": name, "title": title, "link": link or f"https://www.youtube.com/watch?v={video_id}", "video_id": video_id, "published": pub, "thumb": thumb, "norm": normalise(title), "tok": tokens(title)})
    return videos


def rfc2822(dt):
    return dt.astimezone(JST).strftime("%a, %d %b %Y %H:%M:%S +0900")


ET.register_namespace("media", "http://search.yahoo.com/mrss/")
ET.register_namespace("content", "http://purl.org/rss/1.0/modules/content/")


def build_feed(items, now):
    # Namespaces are declared by ElementTree from the registered
    # prefixes when media:/content: elements are used below.
    rss = ET.Element("rss", {"version": "2.0"})
    ch = ET.SubElement(rss, "channel")
    ET.SubElement(ch, "title").text = "YouTube ニュース（重複除去）"
    ET.SubElement(ch, "link").text = "https://www.youtube.com/"
    ET.SubElement(ch, "description").text = "ANN・TBS NEWS DIG・日テレNEWS・FNNプライムオンライン・テレ東BIZのYouTube最新動画を1本にまとめ、同じトピックは1本だけ残したフィードです。NHKはニュース専用チャンネルがないため含んでいません。"
    ET.SubElement(ch, "language").text = "ja-JP"
    ET.SubElement(ch, "lastBuildDate").text = rfc2822(now)
    for v in items:
        item = ET.SubElement(ch, "item")
        ET.SubElement(item, "title").text = f"【{v['source']}】{v['title']}"
        ET.SubElement(item, "link").text = v["link"]
        ET.SubElement(item, "guid", {"isPermaLink": "false"}).text = f"yt-{v['video_id']}"
        ET.SubElement(item, "pubDate").text = rfc2822(v["published"])
        embed = f"https://www.youtube.com/embed/{v['video_id']}"
        # Feedly renders an iframe in the item content as an embedded
        # YouTube player; a plain watch link alone does not embed.
        desc = (
            f'<iframe width="560" height="315" src="{embed}" '
            f'title="{v["title"]}" frameborder="0" '
            f'allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" '
            f'allowfullscreen></iframe>'
            f'<p>{v["source"]}のYouTube動画です。</p>'
        )
        if v["thumb"]:
            desc += f'<br><img src="{v["thumb"]}" alt="">'
        ET.SubElement(item, "description").text = desc
        encoded = ET.SubElement(item, "{http://purl.org/rss/1.0/modules/content/}encoded")
        encoded.text = desc
        # Media RSS: the structured form readers use to find the player
        # and thumbnail without parsing HTML.
        group = ET.SubElement(item, "{http://search.yahoo.com/mrss/}group")
        mc = ET.SubElement(group, "{http://search.yahoo.com/mrss/}content", {
            "url": embed, "type": "text/html", "medium": "video",
            "width": "1280", "height": "720",
        })
        ET.SubElement(mc, "{http://search.yahoo.com/mrss/}player", {"url": embed})
        ET.SubElement(group, "{http://search.yahoo.com/mrss/}title").text = v["title"]
        ET.SubElement(group, "{http://search.yahoo.com/mrss/}description").text = f"{v['source']}のYouTube動画です。"
        if v["thumb"]:
            ET.SubElement(group, "{http://search.yahoo.com/mrss/}thumbnail", {
                "url": v["thumb"], "width": "480", "height": "360",
            })
    ET.indent(ET.ElementTree(rss), space="  ")
    return rss


def main():
    all_videos = []
    for name, cid in CHANNELS:
        try:
            got = fetch_channel(name, cid)
            print(f"{name}: {len(got)} videos")
            all_videos.extend(got)
        except Exception as exc:
            print(f"{name}: FAILED {exc}", file=sys.stderr)
    all_videos.sort(key=lambda v: v["published"], reverse=True)
    kept, dropped = [], 0
    for v in all_videos:
        dup = False
        for k in kept:
            if abs((v["published"] - k["published"]).total_seconds()) <= DEDUP_WINDOW_HOURS * 3600:
                if similar(v["norm"], k["norm"], v["tok"], k["tok"]):
                    dup = True
                    print(f"  dup: [{v['source']}] {v['title'][:40]}  <- [{k['source']}] {k['title'][:40]}")
                    break
        if dup:
            dropped += 1
        else:
            kept.append(v)
    kept = kept[:MAX_ITEMS]
    print(f"total {len(all_videos)}, kept {len(kept)}, dropped {dropped}")
    now = datetime.now(JST)
    rss = build_feed(kept, now)
    ET.ElementTree(rss).write(FEED_PATH, encoding="utf-8", xml_declaration=True)
    print(f"wrote {FEED_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
