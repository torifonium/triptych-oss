"""Linker: cross-source links, works (clusters), list summaries and the search index.

`run_link(conn, today=...)` rebuilds `links`, `clusters`, `cluster_summary` and
`entries_fts` from `entries` / `relations` in one transaction (and mends the series / volume
of JPRO rows, below).

1. Title matching ties every non-AniList row to at most one AniList entry
   (syoboi -> anime, narou / kakuyomu -> novel or manga, ndl -> novel or manga). A match through an
   AniList synonym only makes a candidate when the authors differ, and a Web novel joins a manga only
   when they share an author or the manga says it adapts a novel (an ORIGINAL manga of the title is another work).
2. Works are made with union-find over the merge relations
   (ADAPTATION / SOURCE / SEQUEL / PREQUEL, and SIDE_STORY / PARENT between entries of the
   same name, season markers aside: a season's OVA) and the links whose
   confidence is >= MERGE_THRESHOLD. Weaker links stay in `links` as candidates.
3. NDL books that joined no work are grouped per (series, kindHint, line). A JPRO book
   (`extra.via = "jpro"`, not catalogued yet) joins its series' catalogued shelf when its
   label is a variant of that shelf's line, or when the series has only that one shelf,
   unless the authors of both sides differ. Otherwise it joins the work of a catalogued book,
   a Web novel or an AniList novel / manga titled like it (below) whose authors overlap
   with its own, else a shelf of JPRO books.
4. `cluster_id` is the smallest member id, so it is stable across runs.

A JPRO book's series and volume are split again from the record's own title (`extra.jpro`,
`text.split_volume_title`) and written back to `extra.series` / `extra.volume` when they differ,
so `link` alone mends rows an older harvester stored. Its own title is the title without the
volume, notes such as "(コミック)" / "〈完全版〉" kept (NDL names those series "… : コミック").
A book whose own title names a catalogued shelf follows those volumes. One without also
matches by further forms, which only count when the authors overlap: the title without its
notes, the series cut before the text after its volume ("山、買いました10 ~…~" -> "山、買いました")
and the heads before a subtitle, a volume title or " : " ("仏の辰捕物帳 老いた掏摸" -> "仏の辰捕物帳").

A catalogued book whose series matches no AniList entry of its kind well enough also matches, with
the authors overlapping, by its series without the words of a comic ("… : コミック", "…@COMIC",
"… : THE COMIC") and the heads of that ("十番目のユナス : 呪いの伯爵と死なない生贄" -> "十番目のユナス"),
and the other kind by those keys (not by synonyms): the comic of a novel joins the novel, the novel the
comic. A volume without authors uses its shelf's. Authors written in the other order ("とち うえやま" /
"うえやまとち") are the same, and between entries of one title the one sharing more authors wins. A JPRO
book whose catalogued volumes all joined a work follows them there.
"""

from __future__ import annotations

import bisect
import calendar
import json
import re
import sqlite3
import time
from collections import Counter
from datetime import date, datetime
from typing import Any, Iterable, Optional

from .names import mend_names
from .text import (
    VolumeTitle,
    after_title,
    align_line,
    book_label,
    fold_for_search,
    normalize_title,
    search_text,
    season_in_japanese,
    series_name,
    shared_head,
    split_volume_title,
    strip_adaptation,
    strip_notes,
    strip_season,
    strip_subtitle,
    title_key,
)

JPRO_VIA = "jpro"  # extra.via of an NDL row the JPRO harvester wrote (not catalogued yet)
MERGE_THRESHOLD = 0.8
# PARENT は SIDE_STORY / SPIN_OFF の逆向き。統合に使うと共通の特番を介して別シリーズがつながる
MERGE_RELATIONS = ("ADAPTATION", "SOURCE", "SEQUEL", "PREQUEL")
# ただし相手と同じ名前（期の表記を除く。記号は残す）の SIDE_STORY / PARENT は統合する: 各期の OVA
# （「ゆるキャン△ SEASON 2 OVA」）は入り、記号で分けたスピンオフ（「呪術廻戦≡」）や別の名前の作品は入らない
NAMED_RELATIONS = ("SIDE_STORY", "PARENT")

# syoboi <-> AniList anime
CONF_TITLE_YEAR = 0.95
CONF_TITLE_ONLY = 0.7
CONF_SEQUEL = 0.9  # a later season (「第2期」) of the title whose own AniList entry is missing: the work, not the season
CONF_TITLE_DATE = 0.85  # titles written apart (「…件2」 / 「… 第2期」) of shows that started together
SYNONYM_PENALTY = 0.1  # the match went through a synonym (略称 / AniList synonyms)
YEAR_WINDOW = 1
START_WINDOW = 45  # days between the starts of one show (the site gives the month, AniList the day)
START_KEY_MIN = 4  # the shorter title of a CONF_TITLE_DATE match is at least this long
# What the season of a broadcast row is not: the live-action film "DEATH NOTE the Last name" opened while the series ran
OTHER_FORMATS = {"TV": ("MOVIE",), "映画": ("TV", "TV_SHORT"), "OVA": ("TV", "TV_SHORT")}
# narou / kakuyomu <-> AniList novel (else manga)
CONF_WEB_TITLE = 0.9
CONF_WEB_SYNONYM = 0.85
CONF_WEB_PREFIX = 0.6
PREFIX_MIN = 8  # the shorter key of a prefix match must be at least this long
BASE_KEY_MIN = 4  # subtitle-stripped keys shorter than this are too generic to match on
# ndl book <-> AniList novel / manga
CONF_SERIES = 0.85
# 部・巻ごとに分かれた AniList 原作（「本好きの下剋上 ~…~ 第一部」）と副題を除いた題名で一致
CONF_BASE = 0.82
BASE_INDEX_MIN = 6  # 副題を除いた AniList 側のキーはこれ以上の長さだけ索引する
# 作者で裏を取る: 一致すれば上げ、両方に作者がいて一致しない短い題名・副題除去・別名の一致は候補止まりにする
# （AniList の別名には英題や、アンソロジーが収める話の題名が入る: 「Secret Garden」/「片恋トライアングル」）
CONF_AUTHOR_MATCH = 0.95
CONF_AUTHOR_MISMATCH = 0.6
SHORT_TITLE_KEY = 10  # 「約束」「短編集」のような短い題名は偶然の一致が多い
# AniList の名前は「名 姓」の順のことがある（「とち うえやま」/「うえやまとち」）。2文字は「田中」/「中田」で別人
NAME_ROTATION_MIN = 3
# 近刊（JPRO）の本体: 副題・巻の題の前までの頭や、巻の後ろの語を落としたシリーズ名は作者が重なる時だけ結ぶ
CONF_HEAD = 0.9
HEAD_KEY_MIN = BASE_KEY_MIN  # 頭のキーはこれ以上の長さだけ使う
# 目録済みの本: 漫画化の印（「 : コミック」「@COMIC」）を外した本体・その頭、もう一方の種類（漫画化した漫画・
# 原作の小説）は作者が重なる時だけ結ぶ。これより短いキー（「銀の匙」「こころ」）は使わない
BODY_KEY_MIN = HEAD_KEY_MIN
# 本体で結ぶ先が複数ある時: 長いキー、AniList、目録済みの本、Web 小説の順
JOIN_SOURCE_RANK = {"anilist": 0, "ndl": 1, "narou": 2, "kakuyomu": 2}

SYNONYM_KEY_MIN = 2  # very short synonyms ("S2", "劇") collide across unrelated works

METHOD_TITLE_YEAR = "title-year"
METHOD_TITLE_EXACT = "title-exact"
METHOD_SYNONYM = "synonym"
METHOD_PREFIX = "title-prefix"
METHOD_SERIES = "series"
METHOD_BASE = "base-title"
METHOD_SEQUEL = "sequel"
METHOD_TITLE_DATE = "title-date"

KIND_ORDER = ("anime", "manga", "novel", "web-novel", "book")
# 何かの翻案ではない原作（漫画・小説の代表題名に優先する）
ORIGINAL_SOURCES = frozenset({None, "ORIGINAL", "WEB_NOVEL", "OTHER"})
ANIME_STATUS_RANK = {"RELEASING": 5, "NOT_YET_RELEASED": 4, "HIATUS": 3, "FINISHED": 2, "CANCELLED": 1}
SEASON_ORDER = {"WINTER": 0, "SPRING": 1, "SUMMER": 2, "FALL": 3}
PRECISION_RANK = {"day": 0, "month": 1, "year": 2}
# A novel adapted from one of these is a novelization, not the original work.
NOVELIZATION_SOURCES = frozenset(
    {"MANGA", "ANIME", "VISUAL_NOVEL", "VIDEO_GAME", "GAME", "LIVE_ACTION", "COMIC", "MULTIMEDIA_PROJECT", "PICTURE_BOOK"}
)
# A manga made from one of these is a comicalization, not the original work.
COMICALIZATION_SOURCES = NOVELIZATION_SOURCES - {"MANGA", "COMIC"}
# A manga adapted from one of these may be the comic of a Web novel (an ORIGINAL one is not, whatever its title).
_NOVEL_SOURCES = frozenset({"LIGHT_NOVEL", "NOVEL", "WEB_NOVEL"})
_COMIC_SOURCES = frozenset({"MANGA", "COMIC", "DOUJINSHI"})
_GAME_SOURCES = frozenset({"VISUAL_NOVEL", "VIDEO_GAME", "GAME"})
_PROJECT_SOURCES = frozenset({"MULTIMEDIA_PROJECT", "LIVE_ACTION", "PICTURE_BOOK"})
# The entry that stands for a medium is one of its main series: under a third of the best one's popularity it is a side
# book (呪術廻戦 0). An original this many times less popular than its anime does not name the work (バロン 猫の男爵 / 猫の恩返し)
MINOR_SHARE = 3
OBSCURE_SHARE = 20
SIDE_FORMATS = frozenset({"ONE_SHOT", "OVA", "SPECIAL", "MUSIC"})  # a pilot, a side episode: after the series
# One anime made from several authors' works ties none of them together: 範馬刃牙VSケンガンアシュラ, 6 LOVERS, ジャンプ+SHORTS
OMNIBUS = frozenset({"anilist:176287", "anilist:129046", "anilist:220597"})

_FAR = 10**9  # date distance when a date is missing

_ENTRY_SQL = (
    "SELECT id, source, kind, title, title_native, title_romaji, title_english, title_reading, "
    "synonyms, status, start_date, start_precision, season, season_year, popularity, cover, "
    "source_material, extra, creators, format FROM entries ORDER BY id"
)


# --------------------------------------------------------------------------- rows


class _Row:
    __slots__ = (
        "idx",
        "id",
        "source",
        "kind",
        "title",
        "native",
        "romaji",
        "english",
        "reading",
        "synonyms",
        "status",
        "start",
        "precision",
        "season",
        "season_year",
        "popularity",
        "cover",
        "source_material",
        "extra",
        "creators",
        "format",
        "book",
        "stored",
    )

    def __init__(self, idx: int, record: tuple[Any, ...]) -> None:
        (
            self.id,
            self.source,
            self.kind,
            self.title,
            self.native,
            self.romaji,
            self.english,
            self.reading,
            synonyms,
            self.status,
            start_date,
            start_precision,
            self.season,
            self.season_year,
            self.popularity,
            self.cover,
            self.source_material,
            extra,
            creators,
            self.format,
        ) = record
        self.idx = idx
        self.title = self.title or ""
        self.synonyms = _json_list(synonyms)
        self.start, self.precision = parse_partial_date(start_date, start_precision)
        self.extra = _extra(self.source, self.kind, extra)
        self.creators = _creator_keys(_json_list(creators))
        # a JPRO book: the title split again; `stored` is what the row holds (written back when it differs)
        self.book: Optional[VolumeTitle] = _upcoming_title(self.extra) if self.source == "ndl" else None
        self.stored: Optional[tuple[Any, Any]] = None
        if self.book is not None:
            self.stored = (self.extra.get("series"), self.extra.get("volume"))
            self.extra["series"], self.extra["volume"] = self.book.series, self.book.volume

    @property
    def pop(self) -> int:
        return self.popularity or 0

    @property
    def year(self) -> Optional[int]:
        if self.start is not None:
            return self.start.year
        return self.season_year


_AUTHOR_NOTE = re.compile(r"[@＠].*$")


def _creator_keys(names: list[str]) -> set[str]:
    """Normalized author names; なろうの「名前@告知」は告知を落とす。"""
    keys = {normalize_title(_AUTHOR_NOTE.sub("", name)) for name in names if name}
    return {k for k in keys if len(k) >= 2}


def _same_person(x: str, y: str) -> bool:
    """One name holds the other ("奏多" / "佐槻奏多"), or the same name in the other order ("信輔近藤" / "近藤信輔")."""
    return x in y or y in x or (len(x) == len(y) >= NAME_ROTATION_MIN and y in x + x)


def _same_author(a: set[str], b: set[str]) -> Optional[bool]:
    """True / False when both sides list authors, None when either side has none."""
    if not a or not b:
        return None
    return any(_same_person(x, y) for x in a for y in b)


def _shared_authors(a: set[str], b: set[str]) -> int:
    """How many authors of `a` are also in `b` (two adaptations of one original: the artist decides)."""
    return sum(1 for x in a if any(_same_person(x, y) for y in b))


def stated_book(title: str, extra: dict[str, Any]) -> VolumeTitle:
    """A book's series and volume: split from its JPRO title, else as catalogued."""
    return _upcoming_title(extra) or VolumeTitle(series=_series_text(title, extra), volume=extra.get("volume"), edition=None)


def _upcoming_title(extra: dict[str, Any]) -> Optional[VolumeTitle]:
    """The JPRO record's own title (`extra.jpro`) split as the harvester does; None for other rows."""
    raw = extra.get("jpro")
    if extra.get("via") != JPRO_VIA or not isinstance(raw, dict) or not raw.get("title"):
        return None
    volume = raw.get("volume")
    return split_volume_title(str(raw["title"]), str(volume) if volume else None)


def _json_list(value: Any) -> list[str]:
    if not value or value == "[]":
        return []
    try:
        data = json.loads(value)
    except (TypeError, ValueError):
        return []
    return [str(item) for item in data if item] if isinstance(data, list) else []


def _extra(source: str, kind: str, value: Any) -> dict[str, Any]:
    # Only the linker's keys are needed; skip decoding the (large) AniList extras otherwise.
    if not value or value == "{}":
        return {}
    if source == "anilist" and (kind != "anime" or "nextAiringEpisode" not in value):
        return {}
    if source not in ("anilist", "ndl"):
        return {}
    try:
        data = json.loads(value)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def parse_partial_date(value: Optional[str], precision: Optional[str]) -> tuple[Optional[date], Optional[str]]:
    """"YYYY[-MM[-DD]]" + precision -> (date with 01 fillers, precision). Bad dates give (None, None)."""
    if not value:
        return None, None
    parts = str(value).strip()[:10].split("-")
    try:
        year = int(parts[0])
        month = int(parts[1]) if len(parts) > 1 and parts[1] else None
        day = int(parts[2]) if len(parts) > 2 and parts[2] else None
    except ValueError:
        return None, None
    if precision not in PRECISION_RANK:
        precision = "day" if day else "month" if month else "year"
    if precision == "year":
        month = day = None
    elif precision == "month":
        day = None
    try:
        return date(year, month or 1, day or 1), precision
    except ValueError:
        return None, None


def period_end(start: date, precision: Optional[str]) -> date:
    """Last day covered by a partial date (the month / year it names)."""
    if precision == "year":
        return date(start.year, 12, 31)
    if precision == "month":
        return date(start.year, start.month, calendar.monthrange(start.year, start.month)[1])
    return start


def _distance(a: Optional[date], b: Optional[date]) -> int:
    if a is None or b is None:
        return _FAR
    return abs(a.toordinal() - b.toordinal())


# --------------------------------------------------------------------------- AniList index


class _Index:
    """Title keys of one AniList kind: primary (title / native / romaji / english) and synonyms."""

    __slots__ = ("primary", "synonym", "base", "_sorted")

    def __init__(self) -> None:
        self.primary: dict[str, list[int]] = {}
        self.synonym: dict[str, list[int]] = {}
        self.base: dict[str, list[int]] = {}
        self._sorted: Optional[list[str]] = None

    def add(self, idx: int, primary: Iterable[str], synonyms: Iterable[str]) -> None:
        for key in primary:
            self.primary.setdefault(key, []).append(idx)
        for key in synonyms:
            self.synonym.setdefault(key, []).append(idx)

    def add_base(self, idx: int, keys: Iterable[str]) -> None:
        for key in keys:
            self.base.setdefault(key, []).append(idx)

    def sorted_primary(self) -> list[str]:
        if self._sorted is None:
            self._sorted = sorted(self.primary)
        return self._sorted


class _Keys:
    """Memoized title_key (the same strings repeat across title / native / synonyms)."""

    def __init__(self) -> None:
        self._cache: dict[str, str] = {}

    def __call__(self, value: Optional[str]) -> str:
        if not value:
            return ""
        key = self._cache.get(value)
        if key is None:
            key = self._cache[value] = title_key(value)
        return key


def _primary_keys(row: _Row, keys: _Keys) -> set[str]:
    found = {keys(value) for value in (row.title, row.native, row.romaji, row.english)}
    found.discard("")
    return found


def _base_keys(row: _Row, keys: _Keys, exclude: set[str]) -> set[str]:
    """Keys of the title without its subtitle, and without the words of a comic ("… THE COMIC", "…@COMIC")."""
    names = [value for value in (row.title, row.native) if value]
    found = {keys(strip_subtitle(value)) for value in names} | {keys(strip_adaptation(value)) for value in names}
    return {k for k in found if len(k) >= BASE_INDEX_MIN and k not in exclude}


def _synonym_keys(row: _Row, keys: _Keys, exclude: set[str]) -> set[str]:
    return {k for k in map(keys, row.synonyms) if len(k) >= SYNONYM_KEY_MIN and k not in exclude}


# --------------------------------------------------------------------------- matching

# candidates: AniList idx -> (confidence, method, matched key length); the strongest match per AniList row wins.
_Candidates = dict[int, tuple[float, str, int]]


def _put(cands: _Candidates, idx: int, confidence: float, method: str, key_len: int = 99) -> None:
    confidence = round(confidence, 2)
    current = cands.get(idx)
    if current is None or confidence > current[0]:
        cands[idx] = (confidence, method, key_len)


def _check_authors(cands: _Candidates, row: _Row, rows: list[_Row], *, comics: bool = False) -> _Candidates:
    """`comics`: the candidates are AniList manga a Web novel may be the original of. Without its authors to vouch
    for it, one is only when it says it adapts a novel ("Southern Cross" is not ミキマキ's 2001 サザンクロス)."""
    checked: _Candidates = {}
    for idx, (confidence, method, key_len) in cands.items():
        other = rows[idx]
        same = _same_author(row.creators, other.creators)
        if same:
            confidence = max(confidence, CONF_AUTHOR_MATCH)
        elif same is False and (key_len < SHORT_TITLE_KEY or method in (METHOD_BASE, METHOD_SYNONYM)):
            confidence = min(confidence, CONF_AUTHOR_MISMATCH)
        elif comics and other.source_material not in _NOVEL_SOURCES:
            confidence = min(confidence, CONF_AUTHOR_MISMATCH)
        checked[idx] = (round(confidence, 2), method, key_len)
    return checked


def _choose(cands: _Candidates, row: _Row, rows: list[_Row]) -> Optional[tuple[int, float, str]]:
    """One AniList row per non-AniList row: best confidence, then more shared authors, popularity, nearest start."""
    best: Optional[tuple[int, float, str]] = None
    best_rank: Optional[tuple[Any, ...]] = None
    for idx, (confidence, method, _) in cands.items():
        other = rows[idx]
        shared = _shared_authors(row.creators, other.creators) if len(cands) > 1 else 0
        rank = (-confidence, -shared, -other.pop, _distance(row.start, other.start), other.id)
        if best_rank is None or rank < best_rank:
            best_rank, best = rank, (idx, confidence, method)
    return best


def _same_start(row: _Row, other: _Row) -> bool:
    return _distance(row.start, other.start) <= START_WINDOW


def _same_format(row: _Row, other: _Row) -> bool:
    return other.format not in OTHER_FORMATS.get(row.format or "", ())


def _one_in_the_other(a: str, b: str) -> bool:
    """One title is the other with something added at its end or put in its middle ("X2" / "X", "X~long~Y" / "XY")."""
    short, long = sorted((a, b), key=len)
    if len(short) < START_KEY_MIN:
        return False
    head = next((i for i, (x, y) in enumerate(zip(short, long)) if x != y), len(short))
    return head >= START_KEY_MIN and long.endswith(short[head:])


def _match_syoboi(
    row: _Row, anime: _Index, starts: dict[tuple[int, int], list[int]], rows: list[_Row], keys: _Keys
) -> Optional[tuple[int, float, str]]:
    """The AniList anime of a broadcast row: the season that started with it, else the work its title names."""
    queries: list[tuple[str, bool]] = []
    main = keys(row.title)
    if main:
        queries.append((main, False))
    for synonym in row.synonyms:
        key = keys(synonym)
        if len(key) >= SYNONYM_KEY_MIN and key != main:
            queries.append((key, True))
    cands: _Candidates = {}
    year = row.year
    for key, via_synonym in queries:
        for hits, synonym_hit in ((anime.primary.get(key, ()), False), (anime.synonym.get(key, ()), True)):
            for idx in hits:
                other_year = rows[idx].year
                if year is not None and other_year is not None and abs(year - other_year) <= YEAR_WINDOW:
                    confidence, method = CONF_TITLE_YEAR, METHOD_TITLE_YEAR
                else:
                    confidence, method = CONF_TITLE_ONLY, METHOD_TITLE_EXACT
                if via_synonym or synonym_hit:
                    confidence -= SYNONYM_PENALTY
                _put(cands, idx, confidence, method)
    # one title can hold several seasons: the one that started with this row, not the most popular
    best = min(
        ((-conf, _distance(row.start, rows[idx].start), -rows[idx].pop, rows[idx].id, idx, method) for idx, (conf, method, _) in cands.items()),
        default=None,
    )
    if best is not None and -best[0] >= MERGE_THRESHOLD:
        return best[4], -best[0], best[5]
    if row.start is not None and main:
        month = row.start.year * 12 + row.start.month - 1
        near = [
            idx for m in (month - 1, month, month + 1) for idx in starts.get(divmod(m, 12), ())
            if _same_start(row, rows[idx]) and any(_one_in_the_other(main, key) for key in _primary_keys(rows[idx], keys))
        ]
        if near:
            idx = min(near, key=lambda i: (not _same_format(row, rows[i]), -rows[i].pop, rows[i].id))
            return (idx, CONF_TITLE_DATE, METHOD_TITLE_DATE) if _same_format(row, rows[idx]) else (idx, CONF_SEQUEL, METHOD_SEQUEL)
    if best is None:
        return None
    if best[5] == METHOD_TITLE_EXACT and -best[0] == CONF_TITLE_ONLY and main != normalize_title(row.title):
        return best[4], CONF_SEQUEL, METHOD_SEQUEL
    return best[4], -best[0], best[5]


def _web_queries(row: _Row, keys: _Keys) -> list[str]:
    """Full title, title without 【notes】, and title without its subtitle."""
    queries: list[str] = []
    for value, minimum in ((row.title, 1), (strip_notes(row.title), 1), (strip_subtitle(row.title), BASE_KEY_MIN)):
        key = keys(value)
        if len(key) >= minimum and key not in queries:
            queries.append(key)
    return queries


def _web_candidates(queries: list[str], index: _Index) -> _Candidates:
    cands: _Candidates = {}
    for query in queries:
        for idx in index.primary.get(query, ()):
            _put(cands, idx, CONF_WEB_TITLE, METHOD_TITLE_EXACT, len(query))
        for idx in index.synonym.get(query, ()):
            _put(cands, idx, CONF_WEB_SYNONYM, METHOD_SYNONYM, len(query))
        for idx in index.base.get(query, ()):
            _put(cands, idx, CONF_BASE, METHOD_BASE, len(query))
    ordered = index.sorted_primary()
    for query in queries:
        # An AniList title that is a proper prefix of the web-novel title ...
        for length in range(PREFIX_MIN, len(query)):
            for idx in index.primary.get(query[:length], ()):
                _put(cands, idx, CONF_WEB_PREFIX, METHOD_PREFIX)
        # ... or the web-novel title is a proper prefix of an AniList title.
        if len(query) >= PREFIX_MIN:
            pos = bisect.bisect_right(ordered, query)
            while pos < len(ordered) and ordered[pos].startswith(query):
                for idx in index.primary[ordered[pos]]:
                    _put(cands, idx, CONF_WEB_PREFIX, METHOD_PREFIX)
                pos += 1
    return cands


def _match_web(
    row: _Row, novel: _Index, manga: _Index, rows: list[_Row], keys: _Keys
) -> Optional[tuple[int, float, str]]:
    queries = _web_queries(row, keys)
    if not queries:
        return None
    best_novel = _choose(_check_authors(_web_candidates(queries, novel), row, rows), row, rows)
    if best_novel is not None and best_novel[1] >= CONF_WEB_TITLE:
        return best_novel
    best_manga = _choose(_check_authors(_web_candidates(queries, manga), row, rows, comics=True), row, rows)
    # Novels first; a manga only wins with a strictly better match.
    if best_novel is not None and (best_manga is None or best_novel[1] >= best_manga[1]):
        return best_novel
    return best_manga


def _series_text(title: str, extra: dict[str, Any]) -> str:
    series = extra.get("series")
    return series if isinstance(series, str) and series.strip() else title


def _series_key(row: _Row, keys: _Keys) -> str:
    return keys(_series_text(row.title, row.extra))


# Where a subtitle, a volume title or " : " may start: the text before it is a head of the title.
_HEAD_END = re.compile(r"\s*[:：~〜～\-‐―]|\s+")


def _heads(title: str) -> list[str]:
    """Leading parts of `title` that end before a separator ("仏の辰捕物帳 老いた掏摸" -> ["仏の辰捕物帳"]).

    A space between two Latin words is not a break ("BREAK BACK", "Only Sense Online").
    """
    heads: list[str] = []
    for found in _HEAD_END.finditer(title):
        start, end = found.start(), found.end()
        if start == 0 or end >= len(title):
            continue
        if found.group(0).isspace() and title[start - 1].isascii() and title[end].isascii():
            continue
        head = title[:start].strip()
        if head and head not in heads:
            heads.append(head)
    return heads


# How far a key of a JPRO book is from its title as written (stricter checks the further it is)
FORM_OWN = 0  # the title without the volume, notes kept ("佐武と市捕物控〈完全版〉"): what catalogued shelves match
FORM_BARE = 1  # without its notes ("佐武と市捕物控")
FORM_CUT = 2  # the series cut before the text after its volume ("山、買いました")
FORM_HEAD = 3  # a head of the title ("仏の辰捕物帳")


def _noted(text: str, notes: str) -> str:
    return f"{text} {notes}" if notes else text


def _book_forms(row: _Row, keys: _Keys) -> list[tuple[str, int]]:
    """(key, FORM_*) of a book's title, each key once at its nearest form.

    A catalogued book: its series, the series without the words of a comic ("… : コミック",
    "…@COMIC") and the heads of that. A JPRO book: its title without the volume (and without its
    notes), its series (cut when the text after a volume in the middle was dropped) and its heads.
    """
    book = row.book
    if book is None:
        return _catalogued_forms(row, keys)
    forms: dict[str, int] = {}

    def add(text: str, form: int) -> None:
        key = keys(text)
        if key and form < forms.get(key, FORM_HEAD + 1):
            forms[key] = form

    cut, bare = FORM_CUT if book.rest else FORM_OWN, FORM_BARE if book.notes else FORM_OWN
    add(_noted(book.whole, book.notes), FORM_OWN)
    add(_noted(book.series, book.notes), cut)
    add(book.whole, bare)
    add(book.series, max(cut, bare))
    for head in _heads(book.whole):
        key = keys(head)
        # "萩尾望都 創作の泉": a head that is the author's own name is not a series
        if len(key) >= HEAD_KEY_MIN and key not in row.creators:
            add(head, FORM_HEAD)
    return list(forms.items())


def _catalogued_forms(row: _Row, keys: _Keys) -> list[tuple[str, int]]:
    """A catalogued book: its series, then the body without the words of a comic and the heads of it.

    The further forms are used only with the authors overlapping, so they skip short keys (BODY_KEY_MIN)
    and a key that is one of the book's authors ("萩尾望都 : 創作の泉").
    """
    series = _series_text(row.title, row.extra)
    own = keys(series)
    if not own:
        return []
    forms = {own: FORM_OWN}
    bare = strip_adaptation(series)
    for text, form in ((bare, FORM_BARE), *((head, FORM_HEAD) for head in _heads(bare))):
        key = keys(text)
        if len(key) >= BODY_KEY_MIN and key not in row.creators and key not in forms:
            forms[key] = form
    return list(forms.items())


def _shelf_allows(row: _Row, authors: set[str], form: int) -> bool:
    """A book may join a shelf by a key of this form: not when the authors differ, and a cut series
    or a head only when they overlap."""
    same = _same_author(row.creators, authors)
    return same is True if form >= FORM_CUT else same is not False


def _confirmed_head(
    heads: dict[int, tuple[int, str]],
    row: _Row,
    rows: list[_Row],
    kind: Optional[str] = None,
    authors: Optional[set[str]] = None,
) -> Optional[tuple[int, float, str]]:
    """The longest head match whose authors overlap with the book's (idx -> (key length, method)).

    At the same length an entry of `kind` (the book's own kind), then the one sharing more authors
    comes first. `authors` stands in for the book's own (a catalogued volume without any: its shelf's).
    """
    authors = row.creators if authors is None else authors
    best: Optional[tuple[int, float, str]] = None
    best_rank: Optional[tuple[Any, ...]] = None
    for idx, (key_len, method) in heads.items():
        other = rows[idx]
        if not _same_author(authors, other.creators):
            continue
        shared = _shared_authors(authors, other.creators)
        rank = (-key_len, other.kind != kind, -shared, -other.pop, _distance(row.start, other.start), other.id)
        if best_rank is None or rank < best_rank:
            best_rank, best = rank, (idx, CONF_HEAD, method)
    return best


def _book_candidates(
    index: _Index, queries: list[tuple[str, bool]], *, synonyms: bool = True
) -> tuple[_Candidates, dict[int, tuple[int, str]]]:
    """Matches of the (key, guarded) queries: plain candidates, and the ones that need the authors
    (idx -> (key length, method))."""
    cands: _Candidates = {}
    heads: dict[int, tuple[int, str]] = {}
    for key, guarded in queries:
        found = [(idx, METHOD_SERIES) for idx in index.primary.get(key, ())]
        found += [(idx, METHOD_SYNONYM) for idx in index.synonym.get(key, ())] if synonyms else []
        found += [(idx, METHOD_BASE) for idx in index.base.get(key, ())]
        for idx, method in found:
            if not guarded:
                _put(cands, idx, CONF_BASE if method == METHOD_BASE else CONF_SERIES, method, len(key))
            elif heads.get(idx, (0, ""))[0] < len(key):
                heads[idx] = (len(key), method)
    return cands, heads


def _match_book(
    row: _Row,
    novel: _Index,
    manga: _Index,
    rows: list[_Row],
    keys: _Keys,
    *,
    loose: bool = True,
    authors: Optional[set[str]] = None,
) -> Optional[tuple[int, float, str]]:
    """The AniList novel / manga of a book. Its own title as before; the further forms (`loose`) only
    with the authors (`authors`, else the book's own) overlapping, at CONF_HEAD. A catalogued book
    also matches the other kind (the comic of its novel, the novel of its comic) that way."""
    queries = [(key, form != FORM_OWN) for key, form in _book_forms(row, keys) if loose or form == FORM_OWN]
    if not queries:
        return None
    hint = row.extra.get("kindHint")
    indexes = [novel] if hint == "novel" else [manga] if hint == "manga" else [novel, manga]
    for index in indexes:
        cands, heads = _book_candidates(index, queries)
        best = _choose(_check_authors(cands, row, rows), row, rows)
        if best is None or best[1] < MERGE_THRESHOLD:
            if row.book is None and len(indexes) == 1:
                # not by a synonym: a collection lists the stories it holds ("捨てないで" / "小さな故意の物語")
                other = manga if index is novel else novel
                crossing = [(key, True) for key, _ in queries if len(key) >= BODY_KEY_MIN]
                heads.update(_book_candidates(other, crossing, synonyms=False)[1])
            best = _confirmed_head(heads, row, rows, hint, authors) or best
        if best is not None:
            return best
    return None


def _catalogued_authors(rows: Iterable[_Row], keys: _Keys) -> dict[tuple[str, str], set[str]]:
    """(series key, kindHint) of the catalogued books -> their authors."""
    shelves: dict[tuple[str, str], set[str]] = {}
    for row in rows:
        if row.source == "ndl" and row.kind == "book" and row.extra.get("via") != JPRO_VIA:
            key = _series_key(row, keys)
            if key:
                shelves.setdefault((key, str(row.extra.get("kindHint") or "")), set()).update(row.creators)
    return shelves


def _sibling_shelf(
    row: _Row, keys: _Keys, shelves: dict[tuple[str, str], set[str]]
) -> Optional[tuple[str, str]]:
    """The catalogued (series, kindHint) a JPRO book belongs to by its title, a head aside."""
    hint = str(row.extra.get("kindHint") or "")
    for key, form in _book_forms(row, keys):
        authors = shelves.get((key, hint))
        if form < FORM_HEAD and authors is not None and _shelf_allows(row, authors, form):
            return key, hint
    return None


def _match_all(rows: list[_Row], keys: _Keys) -> list[tuple[int, int, str, float]]:
    indexes = {"anime": _Index(), "manga": _Index(), "novel": _Index()}
    starts: dict[tuple[int, int], list[int]] = {}  # (year, month - 1) -> the anime that started then
    for row in rows:
        if row.source == "anilist" and row.kind == "anime" and row.start is not None and row.precision != "year":
            starts.setdefault((row.start.year, row.start.month - 1), []).append(row.idx)
        if row.source == "anilist" and row.kind in indexes:
            primary = _primary_keys(row, keys)
            indexes[row.kind].add(row.idx, primary, _synonym_keys(row, keys, primary))
            if row.kind in ("novel", "manga"):
                indexes[row.kind].add_base(row.idx, _base_keys(row, keys, primary))
    # A JPRO book with catalogued volumes of its series follows them: its further forms are not tried.
    shelves = _catalogued_authors(rows, keys)
    links: list[tuple[int, int, str, float]] = []
    for row in rows:
        if row.source == "syoboi" and row.kind == "anime":
            best = _match_syoboi(row, indexes["anime"], starts, rows, keys)
        elif row.source in ("narou", "kakuyomu"):
            best = _match_web(row, indexes["novel"], indexes["manga"], rows, keys)
        elif row.source == "ndl" and row.kind == "book":
            loose = row.book is None or _sibling_shelf(row, keys, shelves) is None
            # a catalogued volume without authors is vouched for by the other volumes of its shelf
            authors = None
            if row.book is None and not row.creators:
                authors = shelves.get((_series_key(row, keys), str(row.extra.get("kindHint") or "")))
            best = _match_book(row, indexes["novel"], indexes["manga"], rows, keys, loose=loose, authors=authors)
        else:
            continue
        if best is not None:
            idx, confidence, method = best
            links.append((row.idx, idx, method, confidence))
    return links


# --------------------------------------------------------------------------- works


class _UnionFind:
    def __init__(self, size: int) -> None:
        self.parent = list(range(size))

    def find(self, x: int) -> int:
        parent = self.parent
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra < rb:
                self.parent[rb] = ra
            else:
                self.parent[ra] = rb


# 同じ記号の字形違い（波ダッシュ「〜」/ 全角チルダ、各種ダッシュ）だけそろえる。NFKC の後なので「～」「－」は既に ~ / -。
# 長音「ー」と「！」はそろえない: 別の作品を分けることがある（「ピース！」/「ピ－ス！」、「ファミリー」/「ファミリー!」）
_MARK_FORMS = str.maketrans({"〜": "~", **{dash: "-" for dash in "‐‑‒–—―−─"}})


def _name_key(row: _Row) -> str:
    """The title without season markers, folded only for width / case / spaces and the forms of one mark ("ぬ～べ～" /
    "ぬ〜べ〜"): other marks stay ("呪術廻戦≡" is not "呪術廻戦")."""
    return fold_for_search(strip_season(row.title)).replace(" ", "").translate(_MARK_FORMS)


def _load_merge_edges(
    conn: sqlite3.Connection, rows: list[_Row], index_of: dict[str, int]
) -> tuple[list[tuple[int, int]], set[int]]:
    """The relations that make one work, and the manga / novels an anime names as its source."""
    cur = conn.cursor()
    cur.row_factory = None
    types = MERGE_RELATIONS + NAMED_RELATIONS
    marks = ", ".join("?" * len(types))
    edges: list[tuple[int, int]] = []
    adapted: set[int] = set()
    for from_id, to_id, relation in cur.execute(
        f"SELECT from_id, to_id, relation_type FROM relations WHERE relation_type IN ({marks})", types
    ):
        a, b = index_of.get(from_id), index_of.get(to_id)
        if a is None or b is None or from_id in OMNIBUS or to_id in OMNIBUS:
            continue
        if relation in NAMED_RELATIONS and (not _name_key(rows[a]) or _name_key(rows[a]) != _name_key(rows[b])):
            continue
        edges.append((a, b))
        if relation == "SOURCE" and rows[a].kind == "anime" and rows[b].kind != "anime":
            adapted.add(b)
    return edges, adapted


def _source_class(row: _Row) -> Optional[str]:
    for name, sources in (("novel", _NOVEL_SOURCES), ("manga", _COMIC_SOURCES), ("game", _GAME_SOURCES), ("project", _PROJECT_SOURCES)):
        if row.source_material in sources:
            return name
    return None


def _book_of(anime: _Row, book: _Row) -> bool:
    """Whether `book`, titled like `anime`, says it is of the same work: the medium the anime adapts, a book of the
    anime, or another adaptation of the same kind of original (虚構推理's anime and manga, both of a novel)."""
    if book.source_material == "ANIME":
        return True
    told = _source_class(anime)
    if told is None:
        return False
    return book.kind == told or _source_class(book) == told


def _named_edges(rows: list[_Row], edges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Edges AniList does not list: books of one name by the same author (a series and its pilot), then the books of an
    anime that has none, when every book work of its name is by one author."""
    uf = _UnionFind(len(rows))
    for a, b in edges:
        uf.union(a, b)
    named: dict[str, list[_Row]] = {}
    for row in rows:
        if row.source == "anilist":
            key = _name_key(row)
            if len(key) >= SYNONYM_KEY_MIN:
                named.setdefault(key, []).append(row)
    found: list[tuple[int, int]] = []

    def join(a: _Row, b: _Row) -> None:
        if uf.find(a.idx) != uf.find(b.idx):
            uf.union(a.idx, b.idx)
            found.append((a.idx, b.idx))

    groups = [group for group in named.values() if len(group) > 1]
    for group in groups:
        books = [r for r in group if r.kind != "anime"]
        for i, a in enumerate(books):
            for b in books[i + 1 :]:
                if _same_author(a.creators, b.creators):
                    join(a, b)
    with_books = {uf.find(r.idx) for r in rows if r.source == "anilist" and r.kind != "anime"}
    for group in groups:
        books = [r for r in group if r.kind != "anime"]
        for anime in (r for r in group if r.kind == "anime"):
            if uf.find(anime.idx) in with_books:
                continue
            fitting = [b for b in books if _book_of(anime, b)]
            if len({uf.find(b.idx) for b in fitting}) == 1:
                join(anime, fitting[0])
    return found


def _work_keys(row: _Row, keys: _Keys) -> set[str]:
    """Title keys a JPRO book may join `row` by: an AniList novel / manga, a Web novel, a catalogued book."""
    if row.source == "anilist":
        if row.kind not in ("novel", "manga"):
            return set()
        names = [row.title, row.native, row.romaji, row.english]
        found = {keys(name) for name in names} | {keys(strip_subtitle(name)) for name in names[:2] if name}
    elif row.source in ("narou", "kakuyomu"):
        found = {keys(row.title), keys(strip_notes(row.title)), keys(strip_subtitle(row.title))}
    elif row.source == "ndl" and row.kind == "book" and row.extra.get("via") != JPRO_VIA:
        series = row.extra.get("series")
        series = series if isinstance(series, str) and series.strip() else row.title
        found = {keys(series), keys(strip_subtitle(series)), keys(series.split(" : ")[0])}
    else:
        return set()
    found.discard("")
    return found


class _WorkIndex:
    """Rows by the title keys JPRO books ask for (only those keys are kept)."""

    def __init__(self, rows: list[_Row], keys: _Keys, wanted: set[str]) -> None:
        self.by_key: dict[str, list[int]] = {}
        for row in rows:
            for key in _work_keys(row, keys) & wanted:
                self.by_key.setdefault(key, []).append(row.idx)


def _join_target(row: _Row, index: _WorkIndex, rows: list[_Row], keys: _Keys) -> Optional[int]:
    """The row a JPRO book joins by its body: a key of the book is a key of that row and their authors overlap.

    Longer keys first (a spin-off's own title beats the head of the series it belongs to), then
    AniList, catalogued books and Web novels, then popularity.
    """
    best: Optional[int] = None
    best_rank: Optional[tuple[Any, ...]] = None
    for key, _ in _book_forms(row, keys):
        for idx in index.by_key.get(key, ()):
            other = rows[idx]
            if not _same_author(row.creators, other.creators):
                continue
            rank = (-len(key), JOIN_SOURCE_RANK.get(other.source, 3), -other.pop, other.id)
            if best_rank is None or rank < best_rank:
                best_rank, best = rank, idx
    return best


def _build_clusters(
    rows: list[_Row], edges: list[tuple[int, int]], merged: dict[int, int], keys: _Keys
) -> list[list[int]]:
    uf = _UnionFind(len(rows))
    for a, b in edges:
        uf.union(a, b)
    for a, b in merged.items():
        uf.union(a, b)
    # Books that joined no work: one work per (series, kindHint, line), not one per volume.
    shelves: dict[tuple[str, ...], int] = {}
    shelf_authors: dict[tuple[str, ...], set[str]] = {}
    catalogued: dict[tuple[str, str], Counter[str]] = {}  # (series, kindHint) -> catalogued line -> books
    catalogued_authors: dict[tuple[str, str], set[str]] = {}
    joined: dict[tuple[str, str], int] = {}  # (series, kindHint) of catalogued books that joined a work -> one
    joined_authors: dict[tuple[str, str], set[str]] = {}
    upcoming: list[tuple[_Row, tuple[str, str, str]]] = []
    for row in rows:
        if row.source != "ndl" or row.kind != "book":
            continue
        key = _series_key(row, keys)
        if not key:
            continue
        shelf = (key, str(row.extra.get("kindHint") or ""), str(row.extra.get("line") or ""))
        if row.idx in merged:
            if row.extra.get("via") != JPRO_VIA:
                joined.setdefault(shelf[:2], row.idx)
                joined_authors.setdefault(shelf[:2], set()).update(row.creators)
            continue
        if row.extra.get("via") == JPRO_VIA:
            upcoming.append((row, shelf))
            continue
        catalogued.setdefault(shelf[:2], Counter())[shelf[2]] += 1
        catalogued_authors.setdefault(shelf[:2], set()).update(row.creators)
        first = shelves.setdefault(shelf, row.idx)
        if first != row.idx:
            uf.union(first, row.idx)
    # A JPRO book (not catalogued yet) joins its series' catalogued shelf: JPRO often names the label
    # differently ("ヤンマガKCスペシャル" / "ヤンマガKC", "Letter Comics" / "No.9 COMICS").
    index: Optional[_WorkIndex] = None
    cut_shelves: set[tuple[str, ...]] = set()
    for row, shelf in upcoming:
        sibling = _sibling_shelf(row, keys, catalogued_authors)
        if sibling is not None:
            lines, line = catalogued[sibling], shelf[2]
            if line not in lines:
                aligned = align_line(line, lines) if line else line
                if aligned in lines:
                    line = aligned
                elif len(lines) == 1:  # one catalogued shelf: that is the series
                    line = next(iter(lines))
            uf.union(shelves.setdefault((*sibling, line), row.idx), row.idx)
            continue
        # Its catalogued volumes all joined a work ("… : コミック" -> the AniList novel): it follows them
        sibling = _sibling_shelf(row, keys, joined_authors)
        if sibling is not None:
            uf.union(joined[sibling], row.idx)
            continue
        # Else the work of a row titled with its body and written by the same authors
        if index is None:
            wanted = {key for book, _ in upcoming for key, _ in _book_forms(book, keys)}
            index = _WorkIndex(rows, keys, wanted)
        target = _join_target(row, index, rows, keys)
        if target is not None:
            uf.union(target, row.idx)
            continue
        # Else a shelf of JPRO books, apart from a catalogued shelf of the same name whose authors differ
        own: tuple[str, ...] = (*shelf, JPRO_VIA) if shelf[:2] in catalogued else shelf
        cut = row.book is not None and bool(row.book.rest)
        if own in shelves and (cut or own in cut_shelves) and not _shelf_allows(row, shelf_authors[own], FORM_CUT):
            own = (*own, row.id)
        first = shelves.setdefault(own, row.idx)
        shelf_authors.setdefault(own, set()).update(row.creators)
        if cut and first == row.idx:
            cut_shelves.add(own)
        if first != row.idx:
            uf.union(first, row.idx)
    groups: dict[int, list[int]] = {}
    for row in rows:
        groups.setdefault(uf.find(row.idx), []).append(row.idx)
    return list(groups.values())


# --------------------------------------------------------------------------- summaries


def _best(rows: Iterable[_Row]) -> Optional[_Row]:
    return min(rows, key=lambda r: (-r.pop, r.start or date.max, r.id), default=None)


def _lead_rank(rows: list[_Row]) -> Any:
    """Sort key of one medium's entries: its main series from the first on. A pilot, a prequel volume or a side story may
    have started earlier (呪術廻戦 0, ルリドラゴン's one-shot): side formats and far less popular entries come after."""
    top = max((r.pop for r in rows), default=0)
    return lambda r: (r.format in SIDE_FORMATS and r.pop < top, r.pop * MINOR_SHARE < top, r.start or date.max, -r.pop, r.id)


def _related(a: _Row, b: _Row, keys: _Keys) -> bool:
    """One of the names holds the other ("ドラゴンボール" / "ドラゴンボールZ")."""
    return any(len(min(x, y, key=len)) >= 2 and (x in y or y in x) for x in _primary_keys(a, keys) for y in _primary_keys(b, keys))


class _Leads:
    """The entry that stands for each medium of a work, and the medium the work comes from.

    `origin` is the medium whose art and title stand for the work: what its main anime says it adapts, one step
    further when that is the comic of a novel. A work from a game or a project goes by its anime.
    """

    def __init__(self, anilist: list[_Row], adapted: set[int], keys: _Keys) -> None:
        anime = _best(r for r in anilist if r.kind == "anime")

        def original(row: _Row) -> bool:
            made_from = NOVELIZATION_SOURCES if row.kind == "novel" else COMICALIZATION_SOURCES
            return row.idx in adapted or row.source_material not in made_from

        def series(rows: list[_Row]) -> list[_Row]:
            """The rows of the main anime's own series: named like it, else the ones an anime adapts, else all."""
            if anime is not None:
                rows = [r for r in rows if _related(r, anime, keys)] or [r for r in rows if r.idx in adapted] or rows
            return sorted(rows, key=_lead_rank(rows))

        self.anime = anime
        self.anilist = anilist
        self.by_kind = {kind: series([r for r in anilist if r.kind == kind]) for kind in ("novel", "manga", "anime")}
        originals = {kind: series([r for r in anilist if r.kind == kind and original(r)]) for kind in ("novel", "manga")}
        self.origin = self._origin(anilist, original)
        self.novel, self.manga = (next(iter(originals[kind] or self.by_kind[kind]), None) for kind in ("novel", "manga"))
        order = {"novel": ("novel", "manga", "anime"), "manga": ("manga", "anime", "novel"), "anime": ("anime", "manga", "novel")}
        kinds = order.get(self.origin or "", ())
        first = [group[0] for kind in kinds for group in [originals.get(kind) or (self.by_kind[kind] if kind == "anime" else [])] if group]
        self.ranked = first + [self.by_kind[kind][0] for kind in kinds if self.by_kind[kind] and self.by_kind[kind][0] not in first]

    def _origin(self, anilist: list[_Row], original: Any) -> Optional[str]:
        anime, manga = self.anime, _best(r for r in anilist if r.kind == "manga")
        told = _source_class(anime) if anime else None
        if told == "novel":
            return "novel"
        if told == "manga":
            return "novel" if manga and _source_class(manga) == "novel" else "manga"
        if anime and (told is not None or anime.source_material == "ORIGINAL"):
            return "anime"
        # no anime, or one that does not say: the main book, or the original that came before it
        books = [r for r in anilist if r.kind != "anime" and original(r)]
        main = _best(books)
        if main is None:
            return "anime" if anime else None
        if main.kind == "novel" or _source_class(main) == "novel":
            return "novel"
        first = min((r for r in books if r.source_material in ORIGINAL_SOURCES), key=lambda r: (r.start or date.max, -r.pop, r.id), default=main)
        return first.kind

    def series_title(self, lead: _Row) -> str:
        """The name of the series `lead` begins: without what only this part of it is called."""
        return shared_head(
            _entry_title(lead),
            [
                _entry_title(r)
                for r in self.anilist
                if r.kind == lead.kind and r.format not in SIDE_FORMATS and r.pop * MINOR_SHARE >= lead.pop
            ],
        )


def _entry_title(row: _Row) -> str:
    title = row.title
    if row.source == "ndl":
        series = row.extra.get("series")
        if isinstance(series, str) and series.strip():
            title = series.strip()
    return series_name(title) or title


def _work_title(members: list[_Row], leads: _Leads, keys: _Keys) -> str:
    """The original's title, or its anime's when the original has another name that few know (猫の恩返し, made from
    バロン 猫の男爵)."""
    if not leads.ranked:
        for kind in ("web-novel", "anime", "book"):
            best = _best(r for r in members if r.kind == kind)
            if best is not None:
                return _entry_title(best)
        return _entry_title(members[0])
    lead, anime = leads.ranked[0], leads.anime
    if anime is not None and lead.pop * OBSCURE_SHARE < anime.pop and not _related(lead, anime, keys):
        lead = leads.by_kind["anime"][0]
    return leads.series_title(lead)


def _book_label(row: _Row, work_title: str) -> Optional[str]:
    return book_label(row.title, row.book or stated_book(row.title, row.extra), work_title)


def _start_label(row: _Row, work_title: str) -> str:
    """The season that starts: what its title adds to the work's ("第3期"), or that it starts."""
    rest, name = after_title(row.title, work_title), series_name(row.title)
    if rest == row.title and after_title(work_title, name) != work_title:
        rest = after_title(row.title, name)  # the short form of a long title ("本好きの下剋上 第3期")
    if not rest:
        return "公開" if row.format in ("MOVIE", "映画") else "放送開始"
    return f"第{rest}期" if rest.isdecimal() else season_in_japanese(rest)


def _next_event(
    members: list[_Row], today: date, status_of: dict[int, Optional[str]], work_title: str, keys: _Keys, twins: set[int]
) -> Optional[tuple[date, str, Optional[str]]]:
    """Nearest upcoming (date, precision, label) on or after `today`. `twins`: broadcast rows whose season says when itself."""

    def volume(row: _Row) -> tuple[Any, ...]:
        # a novel and its comic count their own volumes; only the publisher's record says which one is the last
        return row.extra.get("kindHint"), _series_key(row, keys), (_book_label(row, work_title) or "").replace("（完結）", "")

    # "18巻" of which? said when the work has both novels and comics
    sides = {"漫画" if r.kind == "manga" or r.extra.get("kindHint") == "manga" else "小説" for r in members if r.kind != "anime"}

    def with_side(row: _Row) -> Optional[str]:
        label = _book_label(row, work_title)
        side = "漫画" if row.extra.get("kindHint") == "manga" else "小説"
        return f"{side} {label}" if label and len(sides) > 1 else label

    # the library's record of a volume gives the month, the publisher's gave the day: the day tells whether it is out
    dated = {volume(r) for r in members if r.kind == "book" and r.precision == "day"}
    candidates: list[tuple[date, int, int, Optional[str], date, str]] = []

    def add(when: Optional[date], precision: Optional[str], order: int, label: Optional[str]) -> None:
        if when is None or precision is None:
            return
        end = period_end(when, precision)
        if end >= today:
            candidates.append((end, PRECISION_RANK[precision], order, label, when, precision))

    for row in members:
        if row.kind == "anime" and row.idx not in twins:
            if status_of.get(row.idx) in (None, "NOT_YET_RELEASED"):
                add(row.start, row.precision, 0, _start_label(row, work_title))
            upcoming = row.extra.get("nextAiringEpisode")
            if isinstance(upcoming, dict):
                when, precision = parse_partial_date(upcoming.get("date"), "day")
                episode = upcoming.get("episode")
                add(when, precision, 1, f"第{episode}話" if episode is not None else "次回放送")
        elif row.kind == "book" and (row.precision == "day" or volume(row) not in dated):
            add(row.start, row.precision, 2, with_side(row))
    if not candidates:
        return None
    # a known day comes before the month or the year it falls in ("2027年 劇場版"). Ties: the label (9巻 before 10巻), a missing one last
    *_, label, when, precision = min(candidates, key=lambda c: (*c[:3], c[3] is None, re.sub(r"\d+", lambda n: n[0].zfill(5), c[3] or "")))
    return when, precision, label


def _summary_row(
    cluster_id: str,
    members: list[_Row],
    today: date,
    status_of: dict[int, Optional[str]],
    adapted: set[int],
    keys: _Keys,
    twins: set[int],
    anilist_ranks: bool,
) -> tuple[Any, ...]:
    anilist = [r for r in members if r.source == "anilist"]
    leads = _Leads(anilist, adapted, keys)
    title = _work_title(members, leads, keys)
    kinds_present = {r.kind for r in members}
    kinds = [k for k in KIND_ORDER if k in kinds_present]

    statuses = [status_of.get(r.idx) for r in members if r.kind == "anime"]
    ranked = [s for s in statuses if s in ANIME_STATUS_RANK]
    anime_status = max(ranked, key=ANIME_STATUS_RANK.__getitem__) if ranked else None

    years = [r.start.year for r in members if r.start is not None]
    seasons = sorted(
        {(r.season_year, r.season) for r in members if r.season_year and r.season in SEASON_ORDER},
        key=lambda s: (s[0], SEASON_ORDER[s[1]]),
    )
    upcoming = _next_event(members, today, status_of, title, keys, twins)

    # shortcut: なろう and カクヨム count points differently, so なろう leads the public copy's list; rank per source if that matters
    popularity = max((r.pop for r in (anilist if anilist_ranks else members)), default=0)

    return (
        cluster_id,
        title,
        normalize_title(title),
        json.dumps(kinds),
        int("anime" in kinds_present),
        int("manga" in kinds_present),
        int("novel" in kinds_present),
        int("web-novel" in kinds_present),
        int("book" in kinds_present),
        len(members),
        anime_status,
        min(years) if years else None,
        max(years) if years else None,
        json.dumps([f"{year:04d}-{season}" for year, season in seasons]),
        upcoming[0].isoformat() if upcoming else None,
        upcoming[1] if upcoming else None,
        upcoming[2] if upcoming else None,
        popularity,
        next((r.cover for r in leads.ranked if r.cover), None),
        leads.origin,
        leads.novel.cover if leads.novel else None,
        leads.manga.cover if leads.manga else None,
    )


def _own_seasons(rows: list[_Row], links: list[tuple[int, int, str, float]], groups: list[list[int]]) -> dict[int, tuple[int, str, float]]:
    """Broadcast rows whose title led to a season far from their own start -> the link they get instead.

    "X(第2期)" tied to the first season of X, when AniList calls the second one "X 名古屋編": the season of the same work
    that started with the row and has no broadcast row yet. Without one, a season that another row started with is not
    this row's either: it is only of the work ("神之塔 工房戦", the second part of a season AniList does not split).
    """
    same_season = (METHOD_TITLE_YEAR, METHOD_TITLE_DATE)
    taken = {b for _, b, method, _ in links if method in same_season}
    begun = {b for a, b, method, _ in links if method in same_season and _same_start(rows[a], rows[b])}
    astray = {
        a: b for a, b, method, _ in links
        if rows[a].precision != "year" and (method == METHOD_SEQUEL or (method in same_season and not _same_start(rows[a], rows[b])))
    }
    mended: dict[int, tuple[int, str, float]] = {}
    for group in groups:
        for a in sorted(astray.keys() & set(group)):
            near = [
                rows[i] for i in group
                if i not in taken and rows[i].source == "anilist" and rows[i].kind == "anime" and rows[i].precision != "year"
                and _same_start(rows[a], rows[i]) and _same_format(rows[a], rows[i])
            ]
            if near:
                season = min(near, key=lambda r: (-r.pop, r.id)).idx
                taken.add(season)
                mended[a] = (season, METHOD_TITLE_DATE, CONF_TITLE_DATE)
            elif astray[a] in begun:
                mended[a] = (astray[a], METHOD_SEQUEL, CONF_SEQUEL)
    return mended


def _fts_text(row: _Row) -> str:
    """All names of the entry plus their width-folded forms (see `search_text`)."""
    return search_text((row.title, row.native, row.romaji, row.english, row.reading, *row.synonyms))


# --------------------------------------------------------------------------- entry point


def run_link(conn: sqlite3.Connection, *, today: date) -> dict[str, Any]:
    """Rebuilds links / clusters / cluster_summary / entries_fts and mends the series / volume of JPRO rows.

    Returns a JSON-able summary.
    """
    started = time.perf_counter()
    if isinstance(today, datetime):
        today = today.date()

    turned = mend_names(conn)
    cur = conn.cursor()
    cur.row_factory = None
    rows = [_Row(idx, record) for idx, record in enumerate(cur.execute(_ENTRY_SQL))]
    index_of = {row.id: row.idx for row in rows}
    edges, adapted = _load_merge_edges(conn, rows, index_of)
    edges += _named_edges(rows, edges)

    keys = _Keys()  # shared: the work index of JPRO books reuses the keys the matching made
    links = _match_all(rows, keys)
    merged = {a: b for a, b, _, confidence in links if confidence >= MERGE_THRESHOLD}
    groups = _build_clusters(rows, edges, merged, keys)
    mended = _own_seasons(rows, links, groups)
    links = [(a, *mended.get(a, rest)) for a, *rest in links]
    merged.update({a: season for a, (season, *_) in mended.items()})

    status_of: dict[int, Optional[str]] = {}
    for row in rows:
        if row.kind != "anime":
            continue
        if row.source == "anilist":
            status_of[row.idx] = row.status
        else:
            # syoboi has no status: borrow it from the AniList anime it joined.
            target = merged.get(row.idx)
            status_of[row.idx] = rows[target].status if target is not None and rows[target].kind == "anime" else None

    twins = {
        a for a, b, method, _ in links
        if method in (METHOD_TITLE_YEAR, METHOD_TITLE_DATE) and rows[b].start is not None and rows[b].precision != "year"
    }

    # a catalog without AniList (the public copy) has only the web novels' own points to rank by
    anilist_ranks = any(row.source == "anilist" for row in rows)
    cluster_rows: list[tuple[str, str]] = []
    summary_rows: list[tuple[Any, ...]] = []
    cluster_of: dict[int, str] = {}
    largest: Optional[tuple[int, str, str]] = None
    for group in groups:
        members = [rows[i] for i in group]
        cluster_id = min(r.id for r in members)
        for row in members:
            cluster_of[row.idx] = cluster_id
            cluster_rows.append((row.id, cluster_id))
        summary = _summary_row(cluster_id, members, today, status_of, adapted, keys, twins, anilist_ranks)
        summary_rows.append(summary)
        if largest is None or len(members) > largest[0] or (len(members) == largest[0] and cluster_id < largest[1]):
            largest = (len(members), cluster_id, summary[1])

    link_rows = [(rows[a].id, rows[b].id, method, confidence) for a, b, method, confidence in links]
    fts_rows = [(row.id, cluster_of[row.idx], _fts_text(row)) for row in rows]
    # JPRO rows whose stored series / volume differ from the ones split from their title again
    resplit = [
        (row.extra["series"], row.extra["volume"], row.id)
        for row in rows
        if row.book is not None and row.stored != (row.extra["series"], row.extra["volume"])
    ]

    if conn.in_transaction:
        conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DELETE FROM links")
        conn.execute("DELETE FROM clusters")
        conn.execute("DELETE FROM cluster_summary")
        conn.execute("DELETE FROM entries_fts")
        conn.executemany("INSERT INTO links (a_id, b_id, method, confidence) VALUES (?, ?, ?, ?)", link_rows)
        conn.executemany("INSERT INTO clusters (entry_id, cluster_id) VALUES (?, ?)", cluster_rows)
        conn.executemany(
            "INSERT INTO cluster_summary (cluster_id, title, title_norm, kinds, has_anime, has_manga, "
            "has_novel, has_web_novel, has_book, entry_count, anime_status, first_year, last_year, "
            "seasons, next_date, next_precision, next_label, popularity, cover, origin, novel_cover, manga_cover) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            summary_rows,
        )
        conn.executemany("INSERT INTO entries_fts (entry_id, cluster_id, text) VALUES (?, ?, ?)", fts_rows)
        conn.executemany(
            "UPDATE entries SET extra = json_set(extra, '$.series', ?, '$.volume', ?) WHERE id = ?", resplit
        )
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise

    by_method = Counter(method for _, _, method, _ in links)
    return {
        "entries": len(rows),
        "namesTurned": turned,
        "links": len(links),
        "linksByMethod": dict(sorted(by_method.items())),
        "clusters": len(summary_rows),
        "largestCluster": (
            {"id": largest[1], "title": largest[2], "size": largest[0]}
            if largest
            else {"id": None, "title": None, "size": 0}
        ),
        "seconds": round(time.perf_counter() - started, 2),
    }

