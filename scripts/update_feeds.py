#!/usr/bin/env python3
"""Update radio RSS feeds.

Each feed gets one new <item> at its program's start time.
Item link is the radiko share URL for that exact broadcast
(https://radiko.jp/share/?t=YYYYMMDDHHMMSS&sid=STATION),
except Sakurabashi 919, whose link is the Mixch archive page.
The script is run by GitHub Actions on the schedule in
.github/workflows/update-rss.yml, and can also be run manually:
    python3 scripts/update_feeds.py [--date YYYY-MM-DD]
--date overrides "today" (JST) for testing / backfilling.
"""
import argparse
import os
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))
FEEDS_DIR = os.path.join(os.path.dirname(__file__), "..", "feeds")

PROGRAMS = [
    {
        "slug": "odoriba",
        "title": "空気階段の踊り場",
        "station": "TBSラジオ",
        "station_id": "TBS",
        "weekday": 0,  # Monday
        "start_hour": 24,  # Mon 24:00 = Tue 00:00 JST
        "duration": "24:00〜25:00",
        "feed": "odoriba.xml",
        "channel_link": "https://radiko.jp/r_seasons/10011876",
        "description": "TBSラジオ「空気階段の踊り場」毎週月曜24:00〜25:00放送。radikoにはRSSがないため、毎週月曜の放送開始時にradikoの最新回へのリンクを出すためのフィードです。",
    },
    {
        "slug": "dcg",
        "title": "アルコ＆ピース D.C.GARAGE",
        "station": "TBSラジオ",
        "station_id": "TBS",
        "weekday": 1,  # Tuesday
        "start_hour": 24,
        "duration": "24:00〜25:00",
        "feed": "dcg.xml",
        "channel_link": "https://radiko.jp/#!/search/history?cur_area_id=JP13&page_idx=0&action_id=0&key=%E3%82%A2%E3%83%AB%E3%82%B3%EF%BC%86%E3%83%94%E3%83%BC%E3%82%B9%20D.C.GARAGE&station_id=TBS",
        "description": "TBSラジオ「アルコ＆ピース D.C.GARAGE」毎週火曜24:00〜25:00放送。radikoにはRSSがないため、毎週火曜の放送開始時にradikoの最新回へのリンクを出すためのフィードです。",
    },
    {
        "slug": "haraichi-turn",
        "title": "ハライチのターン！",
        "station": "TBSラジオ",
        "station_id": "TBS",
        "weekday": 3,  # Thursday
        "start_hour": 24,
        "duration": "24:00〜25:00",
        "feed": "haraichi-turn.xml",
        "channel_link": "https://www.tbsradio.jp/ht/",
        "description": "TBSラジオ「ハライチのターン！」毎週木曜24:00〜25:00放送。radikoにはRSSがないため、毎週木曜の放送開始時にradikoの最新回へのリンクを出すためのフィードです。",
    },
    {
        "slug": "shimofuri-ann",
        "title": "霜降り明星のオールナイトニッポン",
        "station": "ニッポン放送",
        "station_id": "LFR",
        "weekday": 4,  # Friday
        "start_hour": 25,  # Fri 25:00 = Sat 01:00 JST
        "duration": "25:00〜27:00",
        "feed": "shimofuri-ann.xml",
        "channel_link": "https://www.allnightnippon.com/shimofuri/",
        "description": "ニッポン放送「霜降り明星のオールナイトニッポン」毎週金曜25:00〜27:00放送。radikoにはRSSがないため、毎週金曜の放送開始時にradikoの最新回へのリンクを出すためのフィードです。",
    },
    {
        "slug": "sakurabashi919",
        "title": "サクラバシ919",
        "station": "ラジオ大阪 / ミクチャ",
        "station_id": None,
        "weekday": [0, 1, 2],  # Mon, Tue, Wed only
        "start_hour": 23,
        "duration": "23:00〜25:00",
        "feed": "sakurabashi919.xml",
        "channel_link": "https://mixch.tv/official/archive/series/49",
        "description": "ラジオ大阪「サクラバシ919」毎週月〜金曜23:00〜25:00放送・ミクチャ配信。このフィードは月・火・水曜分のみ。放送開始時にミクチャのアーカイブへのリンクを出します。",
    },
]

WEEKDAY_JA = ["月", "火", "水", "木", "金", "土", "日"]
MAX_ITEMS = 12


def rfc2822(dt):
    return dt.strftime("%a, %d %b %Y %H:%M:%S +0900")


def broadcast_datetime(broadcast_date, start_hour):
    """Return the actual JST datetime a broadcast starts.
    24:00 on D => 00:00 on D+1, 25:00 on D => 01:00 on D+1."""
    base = datetime(broadcast_date.year, broadcast_date.month, broadcast_date.day, tzinfo=JST)
    return base + timedelta(hours=start_hour)


def item_link(program, broadcast_date):
    if program["station_id"] is None:
        return program["channel_link"]
    t = f"{broadcast_date:%Y%m%d}{program['start_hour']:02d}0000"
    return f"https://radiko.jp/share/?t={t}&sid={program['station_id']}"


def load_or_create_feed(program):
    path = os.path.join(FEEDS_DIR, program["feed"])
    if os.path.exists(path):
        tree = ET.parse(path)
        return tree, path
    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = f"{program['title']}（最新回）"
    ET.SubElement(channel, "link").text = program["channel_link"]
    ET.SubElement(channel, "description").text = program["description"]
    ET.SubElement(channel, "language").text = "ja-JP"
    ET.SubElement(channel, "lastBuildDate").text = rfc2822(datetime.now(JST))
    tree = ET.ElementTree(rss)
    return tree, path


def add_item(program, broadcast_date, now):
    tree, path = load_or_create_feed(program)
    channel = tree.getroot().find("channel")
    guid = f"{program['slug']}-{broadcast_date:%Y-%m-%d}"
    for item in channel.findall("item"):
        g = item.find("guid")
        if g is not None and g.text == guid:
            return False, path  # already present
    start = broadcast_datetime(broadcast_date, program["start_hour"])
    weekday_ja = WEEKDAY_JA[broadcast_date.weekday()]
    item = ET.Element("item")
    ET.SubElement(item, "title").text = (
        f"{program['title']} — {broadcast_date:%Y年%-m月%-d日}（{weekday_ja}）放送"
    )
    ET.SubElement(item, "link").text = item_link(program, broadcast_date)
    ET.SubElement(item, "guid", {"isPermaLink": "false"}).text = guid
    ET.SubElement(item, "pubDate").text = rfc2822(start)
    ET.SubElement(item, "description").text = (
        f"{program['station']}「{program['title']}」"
        f"{broadcast_date:%Y年%-m月%-d日}（{weekday_ja}）{program['duration']}放送。"
        "リンク先で最新回を聴けます。"
    )
    # Insert in newest-first order (by actual pubDate, not by string).
    def _pub_dt(el):
        pub = el.find("pubDate")
        if pub is None or not pub.text:
            return datetime.min.replace(tzinfo=JST)
        return datetime.strptime(pub.text, "%a, %d %b %Y %H:%M:%S +0900")

    channel.append(item)
    items = channel.findall("item")
    items.sort(key=_pub_dt, reverse=True)
    for old in channel.findall("item"):
        channel.remove(old)
    for it in items:
        channel.append(it)
    # Keep only the newest MAX_ITEMS.
    for old in channel.findall("item")[MAX_ITEMS:]:
        channel.remove(old)
    channel.find("lastBuildDate").text = rfc2822(now)
    ET.indent(tree, space="  ")
    tree.write(path, encoding="utf-8", xml_declaration=True)
    return True, path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", help="Broadcast date YYYY-MM-DD (JST), default: today")
    args = parser.parse_args()
    if args.date:
        today = datetime.strptime(args.date, "%Y-%m-%d").date()
    else:
        today = datetime.now(JST).date()
    now = datetime.now(JST)
    changed = []
    for program in PROGRAMS:
        weekdays = program["weekday"]
        if isinstance(weekdays, int):
            weekdays = [weekdays]
        # Add the most recent broadcast that has already started, not
        # only one dated "today": the 24:00/25:00 programs start after
        # midnight JST, and a delayed Actions run crosses the date
        # boundary, which used to skip the episode entirely. With
        # --date, "today" is that date (end of day) for backfilling.
        horizon = now if not args.date else datetime(
            today.year, today.month, today.day, 23, 59, 59, tzinfo=JST)
        broadcast_date = None
        for back in range(8):
            candidate = horizon.date() - timedelta(days=back)
            if candidate.weekday() not in weekdays:
                continue
            if broadcast_datetime(candidate, program["start_hour"]) <= horizon:
                broadcast_date = candidate
                break
        if broadcast_date is None:
            continue
        added, path = add_item(program, broadcast_date, now)
        print(f"{program['slug']} {broadcast_date}: {'added' if added else 'already present'} -> {path}")
        if added:
            changed.append(path)
    if not changed:
        print("No new items.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
