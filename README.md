# radio-rss

radikoにRSSがないラジオ番組を、Feedlyで受け取るための自作RSSフィード集です。
各番組の放送開始時間に、GitHub Actionsがその回のradiko（サクラバシ919はミクチャ）へのリンクをフィードに追加します。Museは毎週の更新には関与しません。

## フィード一覧

| 番組 | 放送 | RSS |
|---|---|---|
| 空気階段の踊り場 | 月曜 24:00〜 TBSラジオ | https://raw.githubusercontent.com/Ken-bit-bit/radio-rss/main/feeds/odoriba.xml |
| アルコ＆ピース D.C.GARAGE | 火曜 24:00〜 TBSラジオ | https://raw.githubusercontent.com/Ken-bit-bit/radio-rss/main/feeds/dcg.xml |
| ハライチのターン！ | 木曜 24:00〜 TBSラジオ | https://raw.githubusercontent.com/Ken-bit-bit/radio-rss/main/feeds/haraichi-turn.xml |
| 霜降り明星のオールナイトニッポン | 金曜 25:00〜 ニッポン放送 | https://raw.githubusercontent.com/Ken-bit-bit/radio-rss/main/feeds/shimofuri-ann.xml |
| サクラバシ919（月・火・水のみ） | 月・火・水曜 23:00〜 ラジオ大阪 / ミクチャ | https://raw.githubusercontent.com/Ken-bit-bit/radio-rss/main/feeds/sakurabashi919.xml |

Feedlyでは「Follow Sources」から上記のURLを貼って購読してください。

## 仕組み

- `scripts/update_feeds.py` が、当日放送の番組の項目を `feeds/*.xml` に追加します（最新12件まで保持）。
- `.github/workflows/update-rss.yml` が、各番組の開始時間（JST）に合わせてGitHub Actionsで上記スクリプトを実行し、変更があればコミットします。
- 手動で更新したい場合は、Actionsタブから `Update radio RSS feeds` を `Run workflow` で実行するか、ローカルで `python3 scripts/update_feeds.py --date YYYY-MM-DD` を実行してください。
