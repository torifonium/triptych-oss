"""Reads advance tickets (前売券・ムビチケ) out of a film's official page: name, price, sale dates, bonus.

Official sites share no markup, only wording: a heading naming the ticket, then labelled values (発売日 / 価格 / 特典,
on the same line or the next ones), or one sentence (「5/29（金）より…ムビチケカードの発売が決定」). So the page is read
as lines of text: a heading opens an offer, the labelled lines after it fill it, and an offer with neither a date nor
a price is a menu item. What cannot be read stays None: `has_bonus` without `bonus` means "there is a bonus, see the
official page", never a guess.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Optional

TICKET_RE = re.compile(r"前売|ムビチケ")
MAX_OFFER_LINES = 40
MAX_BONUS = 120

_DROP_RE = re.compile(r"(?is)<(script|style|noscript|template)\b.*?</\1>|<!--.*?-->")
_BLOCK_RE = re.compile(
    r"</?(?:p|div|li|ul|ol|dl|dt|dd|h[1-6]|section|article|tr|td|th|table|br|header|footer|a|figure|figcaption|main|nav|title|button)\b[^>]*>",
    re.IGNORECASE,
)
_TAG_RE = re.compile(r"<[^>]+>")
# one character to one, so a position in the folded line is the same position in the line as written
_FOLD = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)} | {0x301C: ord("~"), 0x3000: ord(" "), 0x2013: ord("~")}

_DATE = r"(?:(?P<y>20\d\d)\s*[年./]\s*)?(?P<m>\d{1,2})\s*[月./]\s*(?P<d>\d{1,2})\s*日?\s*(?:\((?P<w>[月火水木金土日])[^)]{0,4}\))?"
_CLOCK = r"(?:\s*(?:AM|午前)?\s*(?P<h>\d{1,2})(?::(?P<min>\d{2})|時(?:(?P<min2>\d{2})分)?))?"
_DATE_RE = re.compile(_DATE + _CLOCK)
_PRICE_RE = re.compile(r"(\d{1,3}(?:,\s?\d{3})+|\d{3,6})(?:\.\d+)?\s*円")
_POST_DATE_RE = re.compile(r"^20\d\d[./-]\d{1,2}[./-]\d{1,2}$")

_LABELS = (
    ("date", r"(?:ムビチケ)?(?:コンビニ券|カード)?(?:発売|販売)日時?|発売期間|(?:ムビチケ)?(?:コンビニ券|カード)?販売期間|受注期間|予約期間|ご?予約受付期間|ご予約期間|予約受付開始日?|予約開始日?|発売開始日?|販売開始日?"),
    ("price", r"(?:税込|発売|販売)?価格|金額|料金"),
    ("bonus", r"(?:(?:数量|劇場|店舗)?限定|先着|オリジナル|前売り?券?|ムビチケ(?:カード)?|購入者?|店舗)*特典(?:情報|内容)?"),
    ("set", r"セット内容|商品内容"),
    ("other", r"仕様|サイズ|材質|素材|絵柄|販売場所|発売場所|販売箇所|取扱い?劇場|お取り扱い劇場|商品説明|商品名|商品|注意事項|映画館|会場|日時"),
)
# 「★発売日：」「【特 典】」「【料金(税込)】一般：」「価格」; a sentence (「特典はなくなり次第…」) has no colon, bracket or line end
_LABEL_RES = tuple(
    (kind, re.compile(r"^[^\w\[(【]*【?\s*(?:" + words + r")\s*(?:\([^)]*\))?\s*(?:】\s*:?|:|$)\s*")) for kind, words in _LABELS
)
_SENTENCE_END_RE = re.compile(r"(?:。|です|ます|ました|ください|下さい)[!♪]*$")
_NOT_HEAD_RE = re.compile(r"^\s*[※*]|円|Widgets by|(?:前売券|ムビチケ)\)?:\s*(?:約|紙|\d)|(?:前売券|ムビチケ)\)?\s*\d+枚|(?:前売券|ムビチケ)\)?と[、\w]|引換|ご使用|ご利用|\d名様|メイジャー|期間:|。")
_SALE_FROM_RE = re.compile(_DATE + _CLOCK + r"(?:(?!公開|ロードショー|ROADSHOW)[^。※]){0,12}?(?:より|から|~|(?:に|オープン|OPEN)[^。]{0,6}(?:発売|販売)|発売|販売|予約)", re.IGNORECASE)
_SALE_WORD_RE = re.compile(r"発売|販売|予約")
_LIMITED_RE = re.compile(r"数量限定|数に限り|[なな無]くなり次第|上限(?:数)?に達し|先着|数量の上限")
_NO_BONUS_RE = re.compile(r"特典[^。]{0,12}?(?:ありません|ございません|付きません|付属しません|つきません)|特典\s*:?\s*なし")
_GIVEN_RES = (
    re.compile(r"特典として(?P<what>[^。、!]{2,60}?)を(?:ランダムで)?\s*(?:\d+\s*[枚つ個])?\s*(?:プレゼント|配布|お渡し)"),
    re.compile(r"(?:購入|お買い求め)[^。]{0,16}?(?:方|お客様|人)(?:全員)?に[、]?(?P<what>[^。、「」]{2,40}?)を\s*(?:\d+\s*[枚つ個])?\s*プレゼント"),
    re.compile(r"(?P<what>「[^」]{2,50}」)を\s*(?:\d+\s*[枚つ個])?\s*プレゼント"),
)
_WITH_RE = re.compile(r"(?P<what>[^!！。＜<『』【】\[\]]{2,50}?)(?:付き?|つき)[!！]?(?:の)?(?=[^付つ]{0,40}(?:ムビチケ|前売))")
_FRAMED_RE = re.compile(r"(?P<what>[^!！。＜<『』【】「」]{2,40}?)\s*[（(]ムビチケ[）)]\s*$")
_GENERIC_WITH = re.compile(r"^(?:.*限定)?(?:グッズ|特典|プレゼント|購入特典)$")
_BONUS_WORD_RE = re.compile(r"(?:特典|プレゼント|グッズ)(?:付き?|つき)|(?:付き?|つき)(?:の)?(?:ムビチケ|前売)|特典として|プレゼント!")
_TAIL_RE = re.compile(r"(?:の|が|は|、)*\s*(?:" + _DATE + _CLOCK + r")?\s*(?:より|から)?(?:[^」』）)]{0,24}にて)?(?:の|が|、|、)*\s*(?:ご?予約)?(?:の)?(?:受付|再販受注販売|発売|販売|予約)(?:が|を)?(?:開始|決定|中)?(?:いたしました|しました)?(?:決定)?[!！♪]*$")
# what an offer does not run into: gifts for seeing the film, campaigns, prize draws
_OTHER_SECTION_RE = re.compile(r"入場者|来場者|来場特典|鑑賞特典|鑑賞者|キャンペーン|抽選")
_EVENT_RE = re.compile(r"(?:作品|原画|企画|展覧|展示)(?:展|会)|舞台|ライブ|コンサート|ミュージカル")  # these sell 前売券 too, never ムビチケ
_ENDED_RE = re.compile(r"(?:販売|受付|発売)(?:は)?(?:を)?終了(?!と)")
_PART_RE = re.compile(r"第\s*([0-9一二三四五六七八九]+)\s*([作章部幕])")
_KANJI = {c: str(i) for i, c in enumerate("〇一二三四五六七八九")}


@dataclass(frozen=True)
class Ticket:
    name: str
    price: Optional[int] = None  # yen, tax included; the general ticket when several are listed
    sale_from: Optional[str] = None  # YYYY-MM-DD
    sale_from_time: Optional[str] = None  # HH:MM
    sale_until: Optional[str] = None
    sale_until_time: Optional[str] = None
    has_bonus: bool = False
    bonus: Optional[str] = None  # the bonus as the page words it; None with has_bonus = could not be read
    limited: bool = False
    ended: bool = False  # the heading says 「販売終了」
    page: str = ""
    excerpt: str = ""  # the lines it was read from, to check a reading against the page


def _fold(line: str) -> str:
    return line.translate(_FOLD)


def page_lines(page: str) -> list[str]:
    """The visible text, one line per block element."""
    page = _BLOCK_RE.sub("\n", _DROP_RE.sub(" ", page))
    text = html.unescape(_TAG_RE.sub("", page))
    lines = (re.sub(r"[\s​﻿]+", " ", line).strip() for line in text.split("\n"))
    return [line for line in lines if line]


def _year_of(month: int, day: int, weekday: Optional[str], near: date) -> Optional[date]:
    """The year of a date written without one: the weekday settles it, else the one closest to `near`."""
    days = []
    for year in (near.year - 1, near.year, near.year + 1):
        try:
            days.append(date(year, month, day))
        except ValueError:
            continue
    exact = [d for d in days if weekday and "月火水木金土日"[d.weekday()] == weekday]
    return min(exact or days, key=lambda d: abs((d - near).days), default=None)


def _when(match: re.Match[str], near: date) -> Optional[tuple[str, Optional[str]]]:
    month, day = int(match["m"]), int(match["d"])
    if match["y"]:
        try:
            found: Optional[date] = date(int(match["y"]), month, day)
        except ValueError:
            return None
    else:
        found = _year_of(month, day, match["w"], near)
    if found is None:
        return None
    clock = None
    if match["h"] and int(match["h"]) <= 24:
        clock = f"{int(match['h']):02d}:{match['min'] or match['min2'] or '00'}"
    return found.isoformat(), clock


Span = tuple[Optional[tuple[str, Optional[str]]], Optional[tuple[str, Optional[str]]]]  # ((day, clock) it opens, it closes)


def read_span(text: str, near: date) -> Span:
    """(from, until) of 「2026年12月11日(金)10:00~2027年3月4日(木)23:59」; either side may be missing."""
    start = _DATE_RE.search(text)
    if not start:
        return None, None
    if text[: start.start()].rstrip().endswith("~"):  # 「~9月29日 23:59」
        return None, _when(start, near)
    first = _when(start, near)
    rest = re.match(r"\s*~\s*", text[start.end():])
    second = _DATE_RE.match(text, start.end() + rest.end()) if rest else None
    until = _when(second, date.fromisoformat(first[0]) if first else near) if second else None
    if first and until and until[0] < first[0]:  # a wrong year on one side
        until = None
    if first and not until and (more := re.match(r"\s*・\s*(\d{1,2})日", text[start.end():])):  # 「11月10日(火)・11日(水)」
        try:
            until = (date.fromisoformat(first[0]).replace(day=int(more.group(1))).isoformat(), None)
        except ValueError:
            pass
    return first, until


def _whole_span(spans: list[Span]) -> Span:
    starts = [s[0] for s in spans if s[0]]
    ends = [s[1] for s in spans if s[1]]
    return (
        min(starts, key=lambda w: (w[0], w[1] or "")) if starts else None,
        max(ends, key=lambda w: (w[0], w[1] or "99")) if ends and len(ends) == len(spans) else None,  # an open end stays open
    )


def _label(folded: str) -> Optional[tuple[str, int]]:
    """(kind, where the value starts) when the line is a label, alone or with its value."""
    for kind, pattern in _LABEL_RES:
        match = pattern.match(folded)
        if match:
            return kind, match.end()
    return None


def _is_head(folded: str) -> bool:
    if len(folded) > 90 or not TICKET_RE.search(folded) or _NOT_HEAD_RE.search(folded):
        return False
    return not _SENTENCE_END_RE.search(folded) and _label(folded) is None


def clean_name(line: str) -> str:
    """The heading without its date, 「発売決定！」 and decoration."""
    line = next((c for c in re.split(r"(?<=[!！])", line) if TICKET_RE.search(c)), line) if not _WITH_RE.search(line) else line
    boxed = re.match(r"^＜([^＞]+)＞", line)
    if boxed and TICKET_RE.search(boxed.group(1)):
        return boxed.group(1)
    name = re.sub(r"^\D{0,4}" + _DATE + r"(?:より|から)?\s*[-ー~、]?", "", _fold(line))
    name = line[len(line) - len(name):] if name else line
    name = re.sub(r"^[^\w「『【＜<（(]+", "", name)
    name = re.sub(r"\s*[※|｜].*$", "", name)
    dated = re.search(r"[がは]\s*" + _DATE, _fold(name))
    if dated and TICKET_RE.search(name[: dated.start()]):
        name = name[: dated.start()]
    cut = _TAIL_RE.search(_fold(name))
    if cut and TICKET_RE.search(name[: cut.start()]):
        name = name[: cut.start()]
    name = re.sub(r"[＜＞<>]", "", name).strip(" 　・:：-!！")
    if re.fullmatch(r"【[^】]+】", name):
        name = name[1:-1]
    return name or line


def _clip(text: str) -> str:
    text = text.strip(" 　・:：")
    return text if len(text) <= MAX_BONUS else text[: MAX_BONUS - 1] + "…"


def _bonus_in_name(name: str) -> Optional[str]:
    """「特製クリアファイル付きムビチケカード」 -> 特製クリアファイル."""
    match = _WITH_RE.search(name) or _FRAMED_RE.search(name)
    if not match:
        return None
    what = match["what"].strip(" 　・")
    what = re.sub(r"^.{0,12}限定(?=.{2,})", "", what)
    return None if not what or _GENERIC_WITH.match(what) or TICKET_RE.search(what) else what


def _read_offer(head: str, body: list[str], near: date) -> Optional[Ticket]:
    lines = [head, *body]
    folded = [_fold(line) for line in lines]
    values: dict[str, str] = {}
    labels: set[str] = set()
    spans: list[Span] = []  # one per shop; the offer runs from the first opening to the last closing
    index = 1
    while index < len(lines):
        label = _label(folded[index])
        if label is None:
            index += 1
            continue
        kind, start = label
        labels.add(kind)
        value, value_folded = lines[index][start:].strip(), folded[index][start:].strip()
        following = index + 1
        while not value and following < len(lines) and _label(folded[following]) is None and not folded[following].startswith("※"):
            value, value_folded = lines[following], folded[following]
            following += 1
            break
        if kind == "date":
            if value_folded.endswith("~") and following < len(lines) and _DATE_RE.match(folded[following]):
                value_folded += folded[following]
                following += 1
            span = read_span(value_folded, near)
            if span[0] and not span[1] and "期間" in folded[index] and "~" not in value_folded:
                span = (span[0], (span[0][0], None))  # a one-day event
            if span != (None, None):
                spans.append(span)
        elif kind == "bonus" and following < len(lines) and re.match(r"^[(（]", lines[following]) and value:
            value += lines[following]  # 「特製ステッカー」「（5種ランダム／…）」
        if kind in ("price", "bonus", "set") and value and kind not in values:
            values[kind] = value
        index = max(following, index + 1)

    text = "\n".join(folded)
    sale = _whole_span(spans)
    if sale == (None, None):
        for n, line in enumerate(folded):
            dated_first = n <= 6 and _DATE_RE.match(line)  # 「3月7日(金)劇場OPEN時より発売予定」 under the heading
            if line.startswith("※") or not _SALE_WORD_RE.search(line) or not (TICKET_RE.search(line) or dated_first):
                continue
            match = _SALE_FROM_RE.search(line)
            if match and (found := _when(match, near)):
                sale = (found, None)
                break
    price_match = _PRICE_RE.search(_fold(values.get("price", "")))
    if not price_match:
        price_match = next((m for line in folded[1:6] if not line.startswith("※") and re.search("券|一般|税込|ムビチケ", line) and (m := _PRICE_RE.search(line))), None)
    price = int(re.sub(r"[,\s]", "", price_match.group(1))) if price_match else None
    if sale == (None, None) and price is None:
        return None

    name = clean_name(head)
    clause = next((c for c in re.split(r"[!！]", head) if TICKET_RE.search(c)), head)  # 「…が発売開始！さらに、…も発売決定！」
    none_said = bool(_NO_BONUS_RE.search(text))
    bonus = values.get("bonus")
    if bonus and (_NO_BONUS_RE.search("特典" + _fold(bonus)) or re.fullmatch(r"なし|無し", bonus)):
        bonus, none_said = None, True
    if not bonus:
        # デジタルカード: what every online ticket of ムビチケ comes with
        given = next((m for pattern in _GIVEN_RES if (m := pattern.search(text)) and "デジタルカード" not in m["what"]), None)
        bonus = given["what"].strip("「」 ") if given else None
    if not bonus:
        bonus = _bonus_in_name(name)
    if not bonus and "set" in values:
        parts = [p for p in re.split(r"[、,]", values["set"]) if not TICKET_RE.search(p)]
        bonus = "、".join(parts) or None
    # 「特典」 with only a picture under it: there is one, what it is cannot be read
    has_bonus = bool(bonus) or (("bonus" in labels or bool(_BONUS_WORD_RE.search(_fold(clause)))) and not none_said)
    return Ticket(
        name=name,
        price=price,
        sale_from=sale[0][0] if sale[0] else None,
        sale_from_time=sale[0][1] if sale[0] else None,
        sale_until=sale[1][0] if sale[1] else None,
        sale_until_time=sale[1][1] if sale[1] else None,
        has_bonus=has_bonus,
        bonus=_clip(bonus) if bonus else None,
        limited=bool(_LIMITED_RE.search(text)),
        ended=bool(_ENDED_RE.search(folded[0])),
        excerpt="\n".join(lines[:14])[:600],
    )


def read_page(page: str, near: date) -> list[Ticket]:
    """The tickets a page describes, in page order. `near` settles years that are not written (the page's day, or today)."""
    lines = page_lines(page)
    folded = [_fold(line) for line in lines]
    heads: list[int] = []
    for i, line in enumerate(folded):
        after_label = i > 0 and (label := _label(folded[i - 1])) is not None and label[1] >= len(folded[i - 1].rstrip()) and label[0] != "other"
        if not after_label and (_is_head(line) or line == "オンライン券"):
            heads.append(i)
    out: list[Ticket] = []
    for n, start in enumerate(heads):
        if not TICKET_RE.search(folded[start]):
            continue
        stop = heads[n + 1] if n + 1 < len(heads) else len(lines)
        body = lines[start + 1 : min(stop, start + MAX_OFFER_LINES)]
        cut = next((k for k, line in enumerate(body) if _POST_DATE_RE.match(_fold(line)) or _OTHER_SECTION_RE.search(line)), len(body))
        around = "\n".join(lines[max(start - 3, 0) : start + 1])
        if "ムビチケ" not in "\n".join([lines[start], *body[:cut]]) and _EVENT_RE.search(around):
            continue
        posted = next((d for k in range(start - 1, -1, -1) if (d := _posted(folded[k]))), None)  # the article's day
        ticket = _read_offer(lines[start], body[:cut], posted or near)
        if ticket:
            out.append(ticket)
    return _share_sale(out)


def _posted(folded: str) -> Optional[date]:
    if not _POST_DATE_RE.match(folded):
        return None
    try:
        return date(*(int(part) for part in re.split(r"[./-]", folded)))
    except ValueError:
        return None


def _share_sale(tickets: list[Ticket]) -> list[Ticket]:
    """「セブンネット限定グッズ付き…／予約受付開始 12/3」 followed by two priced items: the items take its date."""
    out: list[Ticket] = []
    parent: Optional[Ticket] = None
    used = told = False  # an item took the date; an item names a bonus

    def close() -> None:
        if parent and (not used or (parent.has_bonus and not told)):
            out.append(parent)

    for ticket in tickets:
        if ticket.sale_from and ticket.price is None:
            close()
            parent, used, told = ticket, False, False
        elif parent and ticket.price is not None and not ticket.sale_from and not ticket.sale_until:
            used, told = True, told or ticket.has_bonus
            out.append(replace(ticket, sale_from=parent.sale_from, sale_from_time=parent.sale_from_time,
                               sale_until=parent.sale_until, sale_until_time=parent.sale_until_time,
                               limited=ticket.limited or parent.limited))
        else:
            close()
            parent = None
            out.append(ticket)
    close()
    return out


def _core(text: Optional[str]) -> str:
    return re.sub(r"[（(].*?[）)]|特製|オリジナル|[「」\s　・]|\d+[枚冊体つ個]", "", text or "")


def same_ticket(a: Ticket, b: Ticket) -> bool:
    """The same ticket told twice (ticket page and news), one possibly with less detail."""
    if a.price is not None and b.price is not None and a.price != b.price:
        return False
    if a.sale_from and b.sale_from and a.sale_from != b.sale_from:
        return False
    if a.sale_from and a.sale_from == b.sale_from and a.name == b.name and (a.price is None or b.price is None):
        return True
    if a.has_bonus != b.has_bonus:
        return False
    shared = (a.price is not None and a.price == b.price) or (a.sale_from is not None and a.sale_from == b.sale_from)
    if not shared:
        return False
    one, two = _core(a.bonus), _core(b.bonus)
    if one and two:
        return one in two or two in one
    if a.has_bonus:  # one side did not say which bonus: only the date can tell
        return a.sale_from is not None and a.sale_from == b.sale_from
    return True


def merge(tickets: list[Ticket]) -> list[Ticket]:
    """One row per ticket; the first page it was read on (the ticket page comes before the news) gives the name."""
    once = _merge(tickets)
    return _merge(once)  # a date found on a later page can join two rows that shared nothing before


def _merge(tickets: list[Ticket]) -> list[Ticket]:
    out: list[Ticket] = []
    for ticket in tickets:
        for i, kept in enumerate(out):
            if same_ticket(kept, ticket):
                longer = ticket.bonus and len(ticket.bonus) > len(kept.bonus or "")
                out[i] = replace(
                    kept,
                    # the bonus has its own field, so the plainer of two names is enough
                    name=min(kept.name, ticket.name, key=len) if kept.bonus or ticket.bonus or not kept.has_bonus else kept.name,
                    price=kept.price if kept.price is not None else ticket.price,
                    sale_from=kept.sale_from or ticket.sale_from,
                    sale_from_time=kept.sale_from_time or (ticket.sale_from_time if ticket.sale_from in (None, kept.sale_from or ticket.sale_from) else None),
                    sale_until=kept.sale_until or ticket.sale_until,
                    sale_until_time=kept.sale_until_time or ticket.sale_until_time,
                    has_bonus=kept.has_bonus or ticket.has_bonus,
                    bonus=ticket.bonus if longer else kept.bonus,
                    limited=kept.limited or ticket.limited,
                    ended=kept.ended or ticket.ended,
                    page=ticket.page if longer and not kept.bonus else kept.page,
                )
                break
        else:
            out.append(ticket)
    return out


def _parts(text: str) -> set[tuple[str, str]]:
    return {("".join(_KANJI.get(c, c) for c in n), unit) for n, unit in _PART_RE.findall(_fold(text))}


def of_film(ticket: Ticket, title: str, opens: Optional[date], siblings: list[tuple[str, Optional[date]]], today: date) -> bool:
    """False for a ticket of another film on the same site (a series keeps one site for all its films).

    siblings: (title, opening day) of the other films on that site or of the same work."""
    text = f"{ticket.name}\n{ticket.excerpt}"
    mine, named = _parts(title), _parts(ticket.name)
    if mine and named and {unit for _, unit in mine} & {unit for _, unit in named}:
        return named <= mine  # 「第2作 ムビチケカード」, not 「第1作・第2作 セット券」
    siblings = [(other, day) for other, day in siblings if not (opens and day and day > opens)]  # a later film sells later
    for other, _ in siblings:
        rest = other[len(_common_prefix(other, title)):].strip(" 　")
        if len(rest) >= 3 and rest in text and rest not in title:
            return False
    sold = date.fromisoformat(ticket.sale_from or ticket.sale_until) if ticket.sale_from or ticket.sale_until else None
    recent = today - timedelta(days=600)  # an undated ticket on the site of a film that opened lately is that film's
    if any(day and (sold <= day if sold else recent <= day <= today) for _, day in siblings):
        return False
    if sold and (sold < today - timedelta(days=400) or (opens and sold > opens)):
        return False
    return True


def _common_prefix(a: str, b: str) -> str:
    size = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return a[:size]
