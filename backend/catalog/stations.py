"""Which TV stations a prefecture receives, and the number to press for each (specs/tv-area/requirements.md).

- Terrestrial: the remote key a station broadcasts itself (ARIB TR-B14 table 9-1, as listed by ja.wikipedia
  日本のリモコンキーID). TOKYO MX is also given to 埼玉・千葉・神奈川, most of which its signal reaches.
  shortcut: no other spill over a border, and one prefecture at a time; a second area if someone lives between two
- BS: A-PAB's list (apab.or.jp/bs). CS: SKY PerfecTV!'s programme guide (skyperfectv.co.jp). Both read 2026-12-29.

The names are しょぼいカレンダー's (ChName), without the 「イレブン」「トゥエルビ」 after BS11 and BS12.
"""

from __future__ import annotations

from typing import Optional

DEFAULT_AREA = "東京都"

AREAS: dict[str, dict[str, int]] = {
    "北海道": {"HBC北海道放送": 1, "STV札幌テレビ": 5, "HTB北海道テレビ": 6, "TVhテレビ北海道": 7, "UHB北海道文化放送": 8},
    "青森県": {"青森放送": 1, "青森朝日放送": 5, "青森テレビ": 6},
    "岩手県": {"テレビ岩手": 4, "岩手朝日テレビ": 5, "IBC岩手放送": 6, "岩手めんこいテレビ": 8},
    "宮城県": {"東北放送": 1, "ミヤギテレビ": 4, "東日本放送": 5, "仙台放送": 8},
    "秋田県": {"秋田放送": 4, "秋田朝日放送": 5, "秋田テレビ": 8},
    "山形県": {"山形放送": 4, "山形テレビ": 5, "テレビユー山形": 6, "さくらんぼテレビジョン": 8},
    "福島県": {"福島中央テレビ": 4, "福島放送": 5, "テレビユー福島": 6, "福島テレビ": 8},
    "茨城県": {"日本テレビ": 4, "テレビ朝日": 5, "TBS": 6, "テレビ東京": 7, "フジテレビ": 8},
    "栃木県": {"とちぎテレビ": 3, "日本テレビ": 4, "テレビ朝日": 5, "TBS": 6, "テレビ東京": 7, "フジテレビ": 8},
    "群馬県": {"群馬テレビ": 3, "日本テレビ": 4, "テレビ朝日": 5, "TBS": 6, "テレビ東京": 7, "フジテレビ": 8},
    "埼玉県": {"テレ玉": 3, "日本テレビ": 4, "テレビ朝日": 5, "TBS": 6, "テレビ東京": 7, "フジテレビ": 8, "TOKYO MX": 9},
    "千葉県": {"チバテレビ": 3, "日本テレビ": 4, "テレビ朝日": 5, "TBS": 6, "テレビ東京": 7, "フジテレビ": 8, "TOKYO MX": 9},
    "東京都": {"日本テレビ": 4, "テレビ朝日": 5, "TBS": 6, "テレビ東京": 7, "フジテレビ": 8, "TOKYO MX": 9},
    "神奈川県": {"tvk": 3, "日本テレビ": 4, "テレビ朝日": 5, "TBS": 6, "テレビ東京": 7, "フジテレビ": 8, "TOKYO MX": 9},
    "山梨県": {"山梨放送": 4, "テレビ山梨": 6},
    "新潟県": {"TeNY": 4, "新潟テレビ21": 5, "BSN": 6, "NST": 8},
    "長野県": {"テレビ信州": 4, "長野朝日放送": 5, "信越放送": 6, "長野放送": 8},
    "富山県": {"北日本放送": 1, "チューリップテレビ": 6, "富山テレビ放送": 8},
    "石川県": {"テレビ金沢": 4, "北陸朝日放送": 5, "北陸放送": 6, "石川テレビ放送": 8},
    "福井県": {"福井放送": 7, "福井テレビ": 8},
    "静岡県": {"だいいちテレビ": 4, "静岡朝日テレビ": 5, "SBSテレビ": 6, "テレビ静岡": 8},
    "岐阜県": {"東海テレビ": 1, "中京テレビ": 4, "CBCテレビ": 5, "メ～テレ": 6, "ぎふチャン": 8},
    "愛知県": {"東海テレビ": 1, "中京テレビ": 4, "CBCテレビ": 5, "メ～テレ": 6, "テレビ愛知": 10},
    "三重県": {"東海テレビ": 1, "中京テレビ": 4, "CBCテレビ": 5, "メ～テレ": 6, "三重テレビ": 7},
    "滋賀県": {"ＢＢＣびわ湖放送": 3, "MBS毎日放送": 4, "ABCテレビ": 6, "関西テレビ": 8, "読売テレビ": 10},
    "京都府": {"MBS毎日放送": 4, "KBS京都": 5, "ABCテレビ": 6, "関西テレビ": 8, "読売テレビ": 10},
    "大阪府": {"MBS毎日放送": 4, "ABCテレビ": 6, "テレビ大阪": 7, "関西テレビ": 8, "読売テレビ": 10},
    "兵庫県": {"サンテレビジョン": 3, "MBS毎日放送": 4, "ABCテレビ": 6, "関西テレビ": 8, "読売テレビ": 10},
    "奈良県": {"MBS毎日放送": 4, "ABCテレビ": 6, "関西テレビ": 8, "奈良テレビ": 9, "読売テレビ": 10},
    "和歌山県": {"MBS毎日放送": 4, "テレビ和歌山": 5, "ABCテレビ": 6, "関西テレビ": 8, "読売テレビ": 10},
    "鳥取県": {"日本海テレビ": 1, "山陰放送": 6, "さんいん中央テレビ": 8},
    "島根県": {"日本海テレビ": 1, "山陰放送": 6, "さんいん中央テレビ": 8},
    "広島県": {"中国放送": 3, "広島テレビ": 4, "広島ホームテレビ": 5, "テレビ新広島": 8},
    "山口県": {"テレビ山口": 3, "山口放送": 4, "山口朝日放送": 5},
    "岡山県": {"西日本放送": 4, "瀬戸内海放送": 5, "山陽放送": 6, "テレビせとうち": 7, "岡山放送": 8},
    "香川県": {"西日本放送": 4, "瀬戸内海放送": 5, "山陽放送": 6, "テレビせとうち": 7, "岡山放送": 8},
    "徳島県": {"四国放送": 1},
    "愛媛県": {"南海放送": 4, "愛媛朝日テレビ": 5, "あいテレビ": 6, "テレビ愛媛": 8},
    "高知県": {"高知放送": 4, "テレビ高知": 6, "高知さんさんテレビ": 8},
    "福岡県": {"九州朝日放送": 1, "RKB毎日放送": 4, "福岡放送": 5, "TVQ九州放送": 7, "テレビ西日本": 8},
    "佐賀県": {"サガテレビ": 3},
    "長崎県": {"長崎放送": 3, "長崎国際テレビ": 4, "長崎文化放送": 5, "テレビ長崎": 8},
    "熊本県": {"熊本放送": 3, "熊本県民テレビ": 4, "熊本朝日放送": 5, "テレビ熊本": 8},
    "大分県": {"大分放送": 3, "テレビ大分": 4, "大分朝日放送": 5},
    "宮崎県": {"テレビ宮崎": 3, "宮崎放送": 6},
    "鹿児島県": {"南日本放送": 1, "鹿児島読売テレビ": 4, "鹿児島放送": 5, "鹿児島テレビ放送": 8},
    "沖縄県": {"琉球放送": 3, "琉球朝日放送": 5, "沖縄テレビ": 8},
}
_NHK_ON_3 = {"北海道", "青森県", "宮城県", "富山県", "岐阜県", "愛知県", "三重県", "鳥取県", "島根県", "徳島県", "福岡県", "鹿児島県"}  # elsewhere on 1
_FREE_BS = {
    "NHK BS": 101, "BS日テレ": 141, "BS朝日": 151, "BS-TBS": 161, "BSテレ東": 171, "BSフジ": 181, "BS10": 200, "BS11": 211, "BS12": 222,
    "J:COM BS": 260, "BSよしもと": 265,
}
_PAY = {
    "WOWOWプライム": "BS191", "WOWOWライブ": "BS192", "WOWOWシネマ": "BS193", "BS10スターチャンネル": "BS201", "BSアニマックス": "BS236",
    "アニマックス": "BS236", "WOWOWプラス": "BS252", "ディズニー・チャンネル": "BS256",
    "東映チャンネル": "CS218", "ファミリー劇場": "CS293", "テレ朝チャンネル1": "CS298", "日テレプラス": "CS300", "フジテレビONE": "CS307",
    "MUSIC ON! TV": "CS325", "キッズステーション": "CS330", "カートゥーンネットワーク": "CS331", "AT-X": "CS333",
}
_TERRESTRIAL = {name for stations in AREAS.values() for name in stations}
# しょぼいカレンダー has next to no programmes of the local stations of the other prefectures (counted over three weeks, 2026-12-29)
COVERED = {
    "北海道", "茨城県", "栃木県", "群馬県", "埼玉県", "千葉県", "東京都", "神奈川県", "岐阜県", "愛知県", "三重県",
    "滋賀県", "京都府", "大阪府", "兵庫県", "奈良県", "和歌山県",
}


def station_name(raw: str) -> str:
    """しょぼいカレンダー's name as the app shows it."""
    return "NHK BS" if raw == "NHK-BS1" else raw.removesuffix("イレブン").removesuffix("トゥエルビ")


def receives(name: str, area: str) -> bool:
    """BS, CS, NHK and a station this table does not know count as received everywhere."""
    return _broadcaster(name) in AREAS[area] or _broadcaster(name) not in _TERRESTRIAL


def _broadcaster(name: str) -> str:
    return "TOKYO MX" if name == "TOKYO MX2" else name


def number(name: str, area: str) -> Optional[str]:
    """'6ch' / 'BS211' / 'CS333'. None for a station this table does not know."""
    if name == "TOKYO MX2":
        return "093ch"  # the second programme on key 9
    if name.startswith("NHK Eテレ"):
        return "2ch"
    key = (3 if area in _NHK_ON_3 else 1) if name == "NHK総合" else AREAS[area].get(name)
    if key is not None:
        return f"{key}ch"
    return f"BS{_FREE_BS[name]}" if name in _FREE_BS else _PAY.get(name)


def is_pay(name: str) -> bool:
    return name in _PAY


def all_numbers(area: str) -> dict[str, str]:
    """Every station that can be seen in the area and its number."""
    names = ["NHK総合", "NHK Eテレ", *AREAS[area], "TOKYO MX2", *_FREE_BS, *_PAY]
    return {name: key for name in names if receives(name, area) and (key := number(name, area))}


def pay_stations() -> list[str]:
    return list(_PAY)


def elsewhere(area: str) -> list[str]:
    return sorted(name for name in _TERRESTRIAL | {"TOKYO MX2"} if not receives(name, area))
