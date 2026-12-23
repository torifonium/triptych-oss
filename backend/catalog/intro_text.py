"""Reads what the story is about out of an anime's official page (「INTRODUCTION」「STORY」「あらすじ」)."""

from __future__ import annotations

import html
import re

from .ticket_text import page_lines

MIN_INTRO = 40
FULL_INTRO = 120  # from here on it is the passage itself, not a catchphrase above it
MAX_INTRO = 900

_WORDS = r"intro(?:duction)?|story|about|あらすじ|ストーリー|イントロダクション|物語|作品紹介|作品概要"
_HEAD_RE = re.compile(rf"^\W*(?:{_WORDS})(?:\W*(?:{_WORDS}))*\W*$", re.IGNORECASE)
# the next part of the page
_NEXT_RE = re.compile(
    r"^\W*(?:(?:characters?|staff|cast|news|music|movies?|special|on\s*air|broadcast|blu-?ray|disc|goods|books?|comics?|gallery|twitter|x|"
    r"share|link|top|back|menu|close|next|prev|more|キャラクター|登場人物|スタッフ|キャスト|ニュース|音楽|ムービー|放送|配信|放送情報|放送・配信情報|"
    r"原作|原作情報|商品情報|コメント|トップページへ戻る|もっと見る)\W*)+$",
    re.IGNORECASE,
)
_NOTICE_RE = re.compile(r"[©Ⓒ]|製作委員会|解禁|公開しました|放送(?:開始)?決定|Copyright", re.IGNORECASE)
_NEWS_RE = re.compile(r"決定|発売|を公開|開催|特典|発表|情報はこちら|お知らせ|20\d\d\s*[年./]\s*\d{1,2}\s*[月./]")
_TAIL_RE = re.compile(r"[。．！？!?…―—─」』】）)♪★☆♡、‼]$")
_KANA_RE = re.compile(r"[ぁ-んァ-ヶ]")
_JAPANESE_RE = re.compile(r"[ぁ-んァ-ヶ一-龠]")
_META_RE = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
_DESCRIPTION_RE = re.compile(r"(?:property|name)\s*=\s*[\"'](?:og:|twitter:)?description[\"']", re.IGNORECASE)
_CONTENT_RE = re.compile(r"content\s*=\s*(?:\"([^\"]*)\"|'([^']*)')", re.IGNORECASE)


def _after(lines: list[str]) -> str:
    """The prose under a heading, up to the next part of the page."""
    kept: list[str] = []
    for line in lines:
        if _NEXT_RE.match(line) or _NOTICE_RE.search(line):
            if kept:
                break
            continue
        if _HEAD_RE.match(line):
            continue
        if not kept and (len(line) < 8 or len(_KANA_RE.findall(line)) < 3):
            continue  # menu items before the text
        if not _JAPANESE_RE.search(line):
            break
        if sum(map(len, kept)) + len(line) > MAX_INTRO:
            break
        kept.append(line)
    while kept and len(kept[-1]) < 16 and not _TAIL_RE.search(kept[-1]):
        kept.pop()  # a menu item after the text
    return "\n".join(kept)


def introduction(page: str) -> str:
    """The passage under an introduction or story heading (the first full one, news aside); "" when the page has none."""
    lines = page_lines(page)
    found = [_after(lines[i + 1 : i + 80]) for i, line in enumerate(lines) if len(line) <= 40 and _HEAD_RE.match(line)]
    found = [
        text for text in found
        # a long passage may end in news; a short one that has any is news
        if len(text) >= MIN_INTRO and re.search(r"[。！？!?…]", text) and not _NEWS_RE.search(text if len(text) < FULL_INTRO else text.split("\n")[0])
    ]
    return next((text for text in found if len(text) >= FULL_INTRO), max(found, key=len, default=""))


def description(page: str) -> str:
    """The page's own one-line description (for sites that draw everything with scripts); "" when it only gives dates."""
    found = [
        html.unescape(content[1] or content[2] or "").strip()
        for tag in _META_RE.findall(page)
        if _DESCRIPTION_RE.search(tag) and (content := _CONTENT_RE.search(tag))
    ]
    text = max(found, key=len, default="")
    told = re.sub(r"[^。！？!?]*(?:公式|放送|公開|配信|アニメ化|TVアニメ)[^。！？!?]*[。！？!?]*", "", text)
    return text if len(told) >= MIN_INTRO // 2 and len(_KANA_RE.findall(told)) >= 5 else ""
