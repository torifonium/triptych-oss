"""`/api/catalog/*` — browse and export the catalog (backend/catalog.db).

Read-only: every request opens the catalog DB on its own with `mode=ro`, so
the batch commands (`python -m backend.catalog build / link`) can keep writing
to it. When the file does not exist yet, `/stats` answers `ready: false` and
the other endpoints answer 404 `{"detail": "catalog not built"}`.
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
import unicodedata
from contextlib import contextmanager
from datetime import date, timedelta
from typing import Any, Iterable, Iterator, Optional, Sequence
from urllib.parse import quote, urlparse

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse

from .. import features, timeutil
from ..catalog import db, export, programmes, tickets
from ..catalog.dto import (
    CatalogEntry,
    CatalogEvent,
    CatalogEventPage,
    CatalogSort,
    CatalogSourceCount,
    CatalogStats,
    CatalogWorkDetail,
    CatalogWorkPage,
    CatalogWorkSummary,
    FilmPage,
    RelatedWork,
    SeasonItem,
    SeasonPage,
    SeasonSite,
    SeasonVideo,
    WorkIntro,
)
from ..catalog.link import stated_book
from ..catalog.studios import STUDIO_NAMES
from ..catalog.text import book_label, fold_for_search, letters, season_in_japanese, volume_label
from ..watch import reminders, store

router = APIRouter(prefix="/api/catalog", tags=["catalog"])

NOT_BUILT = "catalog not built"
WORK_NOT_FOUND = "work not found"  # the front end tells these two 404s apart by their detail
DEFAULT_PER = 50
MAX_PER = 100
MAX_QUERY_LENGTH = 200
FTS_MIN_CHARS = 3  # the trigram index needs 3+ characters; shorter queries scan the search text
LINK_THRESHOLD = 0.8  # links below this are only "candidates" (see link.py)
MAX_CANDIDATES = 100

SOURCE_ORDER = ("anilist", "syoboi", "narou", "kakuyomu", "ndl", "jpro", "pv", "ticket", "special", "nicolive", "wikipedia")  # jpro: harvester of the 近刊 ndl rows
_KIND_COLUMN = {
    "anime": "has_anime",
    "manga": "has_manga",
    "novel": "has_novel",
    "web-novel": "has_web_novel",
    "book": "has_book",
}
_SEASONS = ("WINTER", "SPRING", "SUMMER", "FALL")
# Order of a work's faces in the detail view (the original comes first).
_KIND_RANK = {"novel": 0, "manga": 1, "anime": 2, "web-novel": 3, "book": 4}


# -- database -----------------------------------------------------------------


def _connect(*, check_same_thread: bool = True) -> sqlite3.Connection:
    """Opens the catalog read-only. Raises HTTP 404 if it has not been built."""
    path = db.db_path()
    if not path.is_file():
        raise HTTPException(status_code=404, detail=NOT_BUILT)
    # URI paths are percent-encoded so '?', '#' and '%' in a path stay literal.
    uri = f"file:{quote(str(path.resolve()))}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True, check_same_thread=check_same_thread)
    except sqlite3.Error as exc:
        raise HTTPException(status_code=404, detail=NOT_BUILT) from exc
    conn.row_factory = sqlite3.Row
    return conn


def _schema_ready(conn: sqlite3.Connection) -> bool:
    try:
        names = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name IN ('entries', 'cluster_summary', 'clusters')"
            )
        }
    except sqlite3.DatabaseError:
        return False
    return names == {"entries", "cluster_summary", "clusters"}


@contextmanager
def _open(*, check_same_thread: bool = True) -> Iterator[sqlite3.Connection]:
    """A read-only connection, closed afterwards. 404 unless the catalog has been built."""
    conn = _connect(check_same_thread=check_same_thread)
    try:
        if not _schema_ready(conn):
            raise HTTPException(status_code=404, detail=NOT_BUILT)
        yield conn
    finally:
        conn.close()


# -- /stats -------------------------------------------------------------------


def _source_rank(source: str) -> tuple[int, str]:
    return (SOURCE_ORDER.index(source) if source in SOURCE_ORDER else len(SOURCE_ORDER), source)


@router.get("/stats", response_model=CatalogStats)
def get_stats() -> CatalogStats:
    try:
        conn = _connect()
    except HTTPException:
        return CatalogStats(ready=False)
    try:
        if not _schema_ready(conn):
            return CatalogStats(ready=False)
        entry_counts = {
            row["source"]: row["n"]
            for row in conn.execute("SELECT source, COUNT(*) AS n FROM entries GROUP BY source")
        }
        total_entries = sum(entry_counts.values())
        # JPRO の近刊は ndl の行として持つので、ndl の内数として数える（全体の件数には二重に足さない）
        jpro_rows = conn.execute(
            "SELECT COUNT(*) FROM entries WHERE source = 'ndl' AND json_extract(extra, '$.via') = 'jpro'"
        ).fetchone()[0]
        if jpro_rows:
            entry_counts["jpro"] = jpro_rows
        # kept in tables of their own, beside the entries: videos, tickets, articles (not in the total either)
        for source, table, column in (("pv", "pv_videos", "video_id"), ("ticket", "film_tickets", "id"), ("wikipedia", "wiki", "lead")):
            if db.has_column(conn, table, column):
                held = conn.execute(f"SELECT COUNT({column}) FROM {table}").fetchone()[0]
                if held:
                    entry_counts[source] = held
        error_counts = {
            row["source"]: row["n"]
            for row in conn.execute(
                "SELECT source, COUNT(*) AS n FROM harvest_state WHERE status = 'error' GROUP BY source"
            )
        }
        harvested = {
            row["key"].split(":")[1]: db.get_meta(conn, row["key"])
            for row in conn.execute("SELECT key FROM meta WHERE key LIKE 'harvest:%:at'")
        }
        # these only look up the AniList rows: without any (the public copy) they have nothing to show
        idle = set() if entry_counts.get("anilist") else {"pv", "ticket", "wikipedia"}
        sources = sorted((set(entry_counts) | set(error_counts) | set(harvested)) - idle, key=_source_rank)

        face_sums = conn.execute(
            "SELECT COUNT(*) AS works, "
            + ", ".join(f"COALESCE(SUM({column}), 0) AS {column}" for column in _KIND_COLUMN.values())
            + " FROM cluster_summary"
        ).fetchone()
        return CatalogStats(
            ready=True,
            works=face_sums["works"],
            entries=total_entries,
            links=conn.execute("SELECT COUNT(*) FROM links").fetchone()[0],
            sources=[
                CatalogSourceCount(
                    source=source,
                    entries=entry_counts.get(source, 0),
                    lastHarvestAt=harvested.get(source),
                    errorSlices=error_counts.get(source, 0),
                )
                for source in sources
            ],
            kinds={kind: face_sums[column] for kind, column in _KIND_COLUMN.items()},
            lastLinkAt=db.get_meta(conn, "link:at"),
        )
    finally:
        conn.close()


# -- /works -------------------------------------------------------------------


def _fts_phrase(text: str) -> str:
    """The input as one FTS5 phrase, so operators and punctuation in it stay literal."""
    return '"' + text.replace('"', '""') + '"'


def _search_clause(conn: sqlite3.Connection, key: str, params: dict[str, Any]) -> str:
    """WHERE fragment for a title search over `entries_fts.text` (see `search_text` in catalog/text.py).

    `key` is the user's input after `fold_for_search`, the same folding the stored text got.
    3+ characters use the trigram index. 1-2 characters cannot, so they scan the search text
    itself (about 25 MB for 190k entries) - once, into a temp table, because the count and the
    page would otherwise scan it twice. That scan used to read every title column of `entries`
    (100 MB) instead.
    """
    if len(key) >= FTS_MIN_CHARS:
        params["fts"] = _fts_phrase(key)
        return "cs.cluster_id IN (SELECT cluster_id FROM entries_fts WHERE entries_fts MATCH :fts)"
    # The temp table lives in this request's connection only (a read-only catalog still allows it).
    conn.execute("CREATE TEMP TABLE short_hits (cluster_id TEXT PRIMARY KEY) WITHOUT ROWID")
    # lower() only folds A-Z, which is exactly the case difference search_text() leaves to it.
    conn.execute(
        "INSERT OR IGNORE INTO short_hits SELECT cluster_id FROM entries_fts WHERE instr(lower(text), ?) > 0",
        (key,),
    )
    return "cs.cluster_id IN (SELECT cluster_id FROM short_hits)"


def _unprocessable(message: str) -> HTTPException:
    return HTTPException(status_code=422, detail=message)


def _parse_faces(kind: Optional[str], has: Optional[str]) -> list[str]:
    """`kind` and the comma separated `has` as has_* columns (a work must have all of them)."""
    names: list[str] = []
    if kind:
        names.append(kind)
    if has:
        names.extend(part.strip() for part in has.split(",") if part.strip())
    columns: list[str] = []
    for name in names:
        column = _KIND_COLUMN.get(name)
        if column is None:
            raise _unprocessable(f"unknown kind: {name}")
        if column not in columns:
            columns.append(column)
    return columns


# Last day covered by next_date, given next_precision (day when unknown).
_PERIOD_END = (
    "CASE cs.next_precision "
    "WHEN 'month' THEN date(cs.next_date, 'start of month', '+1 month', '-1 day') "
    "WHEN 'year' THEN date(cs.next_date, 'start of year', '+1 year', '-1 day') "
    "ELSE cs.next_date END"
)

# 本で絞った「近日」: 作品ごとに次に出る本（期間の終わりが今日以降で最も近い巻）。アニメの次の話ではなく本の発売で並べる。
_BOOK_END = (
    "CASE e.start_precision "
    "WHEN 'month' THEN date(e.start_date, 'start of month', '+1 month', '-1 day') "
    "WHEN 'year' THEN date(e.start_date, 'start of year', '+1 year', '-1 day') "
    "ELSE e.start_date END"
)
_NEXT_BOOK_CTE = (
    "WITH nb AS (SELECT cid, d, p, t, x, d_end FROM ("
    "SELECT c.cluster_id AS cid, e.start_date AS d, e.start_precision AS p, e.title AS t, e.extra AS x, "
    f"{_BOOK_END} AS d_end, "
    f"ROW_NUMBER() OVER (PARTITION BY c.cluster_id ORDER BY {_BOOK_END}, e.start_date, e.id) AS rn "
    "FROM entries e JOIN clusters c ON c.entry_id = e.id "
    f"WHERE e.kind = 'book' AND e.start_date >= :year_start AND {_BOOK_END} >= :today"
    ") WHERE rn = 1) "
)


def _book_next_label(work_title: str, book_title: str, extra: Optional[str]) -> str:
    """The book as the work's next event names it ("5巻", "冬の編 6巻"); "" when it only has the work's own title."""
    return book_label(book_title, stated_book(book_title, json.loads(extra or "{}")), work_title) or ""


_ORDER_BY: dict[str, str] = {
    "popularity": "cs.popularity DESC, cs.title, cs.cluster_id",
    "recent": "cs.last_year DESC, cs.popularity DESC, cs.title, cs.cluster_id",
    # 期間の終わりで並べる（確定日 → その月中 → その年中）。月初・年初で並べると「2026年中」が先頭に来る
    "upcoming": f"{_PERIOD_END} ASC, cs.next_date ASC, cs.popularity DESC, cs.title, cs.cluster_id",
    "title": "cs.title_norm, cs.title, cs.cluster_id",
}

_SUMMARY_COLUMNS = (
    "cs.cluster_id, cs.title, cs.kinds, cs.entry_count, cs.anime_status, cs.first_year, cs.last_year, "
    "cs.next_date, cs.next_precision, cs.next_label, cs.popularity, cs.cover"
)


_ORIGIN_COLUMNS = ("origin", "novel_cover", "manga_cover")
_ORIGINS = ("novel", "manga", "anime")
_NOVEL_BOOK_FORMATS = ("小説", "文庫")
_MANGA_BOOK_FORMATS = ("漫画", "コミック")


def _origin_columns(conn: sqlite3.Connection, alias: str = "cs") -> str:
    """The original medium's columns, or NULLs on a catalog linked before they existed (the API never alters the DB)."""
    present = {row[1] for row in conn.execute("PRAGMA table_info(cluster_summary)")}
    return ", ".join(f"{alias}.{name}" if name in present else f"NULL AS {name}" for name in _ORIGIN_COLUMNS)


def _origin(value: Any) -> Optional[str]:
    return value if value in _ORIGINS else None


def _book_cover(book_format: Any, novel_cover: Any, manga_cover: Any) -> Optional[str]:
    """A book shows its work's novel or manga cover by its format; never another medium's art (an anime visual)."""
    if book_format in _NOVEL_BOOK_FORMATS:
        return novel_cover or None
    if book_format in _MANGA_BOOK_FORMATS:
        return manga_cover or None
    return None


def _kinds(raw: Optional[str]) -> list[str]:
    try:
        values = json.loads(raw or "[]")
    except ValueError:
        return []
    present = {value for value in values if value in _KIND_RANK} if isinstance(values, list) else set()
    return sorted(present, key=_KIND_RANK.__getitem__)


def _focused_covers(
    conn: sqlite3.Connection,
    cluster_ids: Sequence[str],
    *,
    status: Optional[str],
    year: Optional[int],
    season: Optional[str],
) -> dict[str, str]:
    """Covers of the AniList anime entries that match the status / season filter, per cluster.

    The work's own cover is usually its most popular (first) season; when the list is
    narrowed to what airs now or in one season, the matching season's cover is what the
    viewer expects to see.
    """
    if not cluster_ids or (status is None and season is None):
        return {}
    marks = ", ".join(f":c{i}" for i in range(len(cluster_ids)))
    params: dict[str, Any] = {f"c{i}": cid for i, cid in enumerate(cluster_ids)}
    where = [
        f"c.cluster_id IN ({marks})",
        "e.kind = 'anime'",
        "e.source = 'anilist'",
        "e.cover IS NOT NULL AND e.cover <> ''",
    ]
    if status is not None:
        where.append("e.status = :status")
        params["status"] = status
    if season is not None and year is not None:
        where.append("e.season_year = :year AND e.season = :season")
        params["year"] = year
        params["season"] = season
    rows = conn.execute(
        "SELECT c.cluster_id, e.cover FROM clusters c JOIN entries e ON e.id = c.entry_id "
        f"WHERE {' AND '.join(where)} "
        "ORDER BY CASE WHEN e.format = 'TV' THEN 0 ELSE 1 END, COALESCE(e.popularity, -1) DESC, e.id",
        params,
    ).fetchall()
    covers: dict[str, str] = {}
    for row in rows:
        covers.setdefault(row[0], row[1])
    return covers


def _summary(row: sqlite3.Row, cover: Optional[str] = None) -> CatalogWorkSummary:
    return CatalogWorkSummary(
        id=row["cluster_id"],
        title=row["title"],
        kinds=_kinds(row["kinds"]),
        entryCount=row["entry_count"],
        animeStatus=row["anime_status"],
        firstYear=row["first_year"],
        lastYear=row["last_year"],
        nextDate=row["next_date"],
        nextPrecision=row["next_precision"],
        nextLabel=row["next_label"],
        popularity=row["popularity"] or 0,
        cover=cover or row["cover"],
        origin=_origin(row["origin"]) if "origin" in row.keys() else None,
    )


@router.get("/works", response_model=CatalogWorkPage)
def list_works(
    q: str = Query("", description="title search, ignoring width and case: trigram index for 3+ characters, scan for 1-2"),
    kind: Optional[str] = Query(None, description="works that have this face"),
    has: Optional[str] = Query(None, description="comma separated faces, all required"),
    status: Optional[str] = Query(None, description="anime status (RELEASING / NOT_YET_RELEASED / FINISHED)"),
    year: Optional[int] = Query(None),
    season: Optional[str] = Query(None, description="WINTER / SPRING / SUMMER / FALL (needs year)"),
    sort: CatalogSort = Query("popularity"),
    page: int = Query(1),
    per: int = Query(DEFAULT_PER),
) -> CatalogWorkPage:
    faces = _parse_faces(kind, has)
    season_key = (season or "").strip().upper() or None
    if season_key is not None:
        if season_key not in _SEASONS:
            raise _unprocessable(f"unknown season: {season}")
        if year is None:
            raise _unprocessable("season needs year")
    page = max(page, 1)
    per = min(max(per, 1), MAX_PER)

    where: list[str] = []
    params: dict[str, Any] = {}
    where.extend(f"cs.{column} = 1" for column in faces)
    if status:
        where.append("cs.anime_status = :status")
        params["status"] = status
    if year is not None:
        where.append("cs.first_year <= :year AND cs.last_year >= :year")
        params["year"] = year
        if season_key is not None:
            where.append("instr(cs.seasons, :season) > 0")
            params["season"] = f'"{year:04d}-{season_key}"'
    book_focus = sort == "upcoming" and kind == "book"
    if book_focus:
        today = timeutil.today_jst()
        params["today"] = today
        params["year_start"] = f"{today[:4]}-01-01"
    elif sort == "upcoming":
        today = timeutil.today_jst()
        # next_date of a month / year precision date is the first day of that month / year, but it
        # still lies ahead until the period ends. The year-start bound keeps summary_next usable.
        where.append(f"cs.next_date >= :year_start AND {_PERIOD_END} >= :today")
        params["today"] = today
        params["year_start"] = f"{today[:4]}-01-01"
    key = fold_for_search(q)[:MAX_QUERY_LENGTH]

    with _open() as conn:
        if key:
            where.append(_search_clause(conn, key, params))
        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        if book_focus:
            source = f"{_NEXT_BOOK_CTE}SELECT {{cols}} FROM cluster_summary cs JOIN nb ON nb.cid = cs.cluster_id {where_sql}"
            total = conn.execute(source.format(cols="COUNT(*)"), params).fetchone()[0]
            rows = conn.execute(
                source.format(cols=f"{_SUMMARY_COLUMNS}, {_origin_columns(conn)}, nb.d AS book_date, nb.p AS book_precision, nb.t AS book_title, nb.x AS book_extra")
                + " ORDER BY nb.d_end, nb.d, cs.popularity DESC, cs.title, cs.cluster_id LIMIT :limit OFFSET :offset",
                {**params, "limit": per, "offset": (page - 1) * per},
            ).fetchall()
        else:
            total = conn.execute(f"SELECT COUNT(*) FROM cluster_summary cs {where_sql}", params).fetchone()[0]
            rows = conn.execute(
                f"SELECT {_SUMMARY_COLUMNS}, {_origin_columns(conn)} FROM cluster_summary cs {where_sql} "
                f"ORDER BY {_ORDER_BY[sort]} LIMIT :limit OFFSET :offset",
                {**params, "limit": per, "offset": (page - 1) * per},
            ).fetchall()
        covers = _focused_covers(
            conn, [row["cluster_id"] for row in rows], status=status or None, year=year, season=season_key
        )
    items = [_summary(row, covers.get(row["cluster_id"])) for row in rows]
    if book_focus:
        items = [
            item.model_copy(
                update={
                    "nextDate": row["book_date"],
                    "nextPrecision": row["book_precision"] or "day",
                    "nextLabel": _book_next_label(row["title"], row["book_title"], row["book_extra"]) or None,
                }
            )
            for item, row in zip(items, rows)
        ]
    return CatalogWorkPage(total=total, page=page, per=per, items=items)


# -- /works/{cluster_id} --------------------------------------------------------


def _studios(names: Sequence[str]) -> list[str]:
    return [STUDIO_NAMES.get(name, name) for name in names]


def _entry(row: sqlite3.Row, link: Optional[tuple[str, float, str]] = None) -> CatalogEntry:
    data = db.row_to_dict(row)
    return CatalogEntry(
        id=data["id"],
        source=data["source"],
        externalId=data["external_id"],
        kind=data["kind"],
        format=data["format"],
        title=data["title"],
        titleNative=data["title_native"],
        titleRomaji=data["title_romaji"],
        titleEnglish=data["title_english"],
        synonyms=data["synonyms"],
        status=data["status"],
        startDate=data["start_date"],
        startPrecision=data["start_precision"],
        endDate=data["end_date"],
        endPrecision=data["end_precision"],
        season=data["season"],
        seasonYear=data["season_year"],
        episodes=data["episodes"],
        chapters=data["chapters"],
        volumes=data["volumes"],
        genres=data["genres"],
        tags=data["tags"],
        studios=_studios(data["studios"]),
        creators=data["creators"],
        popularity=data["popularity"],
        score=data["score"],
        url=data["url"],
        cover=data["cover"],
        sourceMaterial=data.get("source_material"),
        extra=data["extra"],
        linkMethod=link[0] if link else None,
        linkConfidence=link[1] if link else None,
    )


def _member_order(row: sqlite3.Row) -> tuple[Any, ...]:
    """AniList first, then novel -> manga -> anime -> web-novel -> book, then oldest start date."""
    start = row["start_date"]
    return (
        row["source"] != "anilist",
        _KIND_RANK.get(row["kind"], len(_KIND_RANK)),
        start is None,
        start or "",
        row["id"],
    )


def _best_links(rows: Iterable[sqlite3.Row]) -> dict[str, tuple[str, float, str]]:
    """entry id -> (method, confidence, AniList entry) of its strongest link; `rows` come strongest first."""
    best: dict[str, tuple[str, float, str]] = {}
    for row in rows:
        best.setdefault(row["a_id"], (row["method"], row["confidence"], row["b_id"]))
    return best


# Links that tie a broadcast row to one season; the other methods only say the work.
_BROADCAST_FACTS = ("staff", "cast", "songs", "subtitles")  # しょぼいカレンダー lists them in full: before AniList's
_X_HOSTS = ("x.com", "twitter.com")
_RELATIONS = ("PARENT", "SIDE_STORY", "SPIN_OFF", "SUMMARY", "ALTERNATIVE")  # a work related in two ways: the first of these
MAX_RELATED = 30


def _host(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def _page(url: str) -> tuple[str, str, str]:
    """What tells two links apart: not http / https, not a final slash."""
    parts = urlparse(url)
    return _host(url), parts.path.rstrip("/"), parts.query


def _with_broadcast(extra: dict[str, Any], broadcasts: Sequence[dict[str, Any]] = ()) -> dict[str, Any]:
    """An anime's `extra` with what its broadcast rows know. The official site and the X account of the show get
    fields of their own (left out when unknown); `links` holds the other pages, each once."""
    merged = {key: value for key, value in extra.items() if key not in ("officialSite", "links")}
    for broadcast in reversed(broadcasts):
        merged.update({key: broadcast[key] for key in _BROADCAST_FACTS if broadcast.get(key)})
    links = [(name, url) for known in (extra, *broadcasts) for name, url in known.get("links") or [] if _http_url(url)]
    official = _http_url(extra.get("officialSite")) or next(
        (url for name, url in links if name.startswith("公式") and _host(url) not in (*_X_HOSTS, "youtube.com")), None  # not 「公式X」
    )
    x = next((url for _, url in links if _host(url) in _X_HOSTS), None)
    seen = {_page(official)} if official else set()
    others: list[list[str]] = []
    for name, url in links:
        if _host(url) not in _X_HOSTS and _page(url) not in seen:
            seen.add(_page(url))
            others.append([name, url])
    merged.update({key: value for key, value in (("officialSite", official), ("x", x), ("links", others)) if value})
    return merged


def _intros(conn: sqlite3.Connection, cluster_id: str, origin: Optional[str], entries: Sequence[CatalogEntry]) -> list[WorkIntro]:
    """What the work is about: its author's words, its official site's, the opening of its Wikipedia article.

    The site speaks for the work only by its first anime: a later season's introduction gives the earlier ones away."""
    intros: list[WorkIntro] = []
    told = [e for e in entries if e.kind == "web-novel" and e.extra.get("story")]
    if told:
        web = min(told, key=lambda e: (e.source != "narou", -(e.popularity or 0), e.id))
        intros.append(WorkIntro(source="author", text=web.extra["story"], entryId=web.id, title=web.title, url=_http_url(web.url)))
    first = min((e for e in entries if e.kind == "anime" and e.source == "anilist" and e.startDate), key=lambda e: (e.startDate, e.id), default=None)
    if first and first.extra.get("intro"):
        intros.append(WorkIntro(source="official", text=first.extra["intro"], entryId=first.id, url=first.extra.get("officialSite")))
    article = conn.execute(
        "SELECT w.entry_id, w.title, w.lead FROM clusters c JOIN wiki w ON w.entry_id = c.entry_id JOIN entries e ON e.id = c.entry_id "
        "WHERE c.cluster_id = ? AND w.lead IS NOT NULL ORDER BY e.kind = ? DESC, e.popularity DESC, e.id LIMIT 1",
        (cluster_id, origin or ""),
    ).fetchone() if db.has_column(conn, "wiki", "lead") else None
    if article:
        url = "https://ja.wikipedia.org/wiki/" + quote(article["title"].replace(" ", "_"), safe="()")
        intros.append(WorkIntro(source="wikipedia", text=article["lead"], entryId=article["entry_id"], title=article["title"], url=url))
    return intros


def _related(conn: sqlite3.Connection, cluster_id: str) -> list[RelatedWork]:
    """The side stories, spin-offs ... of the work that are works of their own, the more popular first."""
    marks = ", ".join("?" * len(_RELATIONS))
    rows = conn.execute(
        f"SELECT r.relation_type, {_SUMMARY_COLUMNS}, {_origin_columns(conn)} FROM clusters a "
        "JOIN relations r ON r.from_id = a.entry_id JOIN clusters b ON b.entry_id = r.to_id "
        "JOIN cluster_summary cs ON cs.cluster_id = b.cluster_id "
        f"WHERE a.cluster_id = ? AND b.cluster_id <> ? AND r.relation_type IN ({marks})",
        (cluster_id, cluster_id, *_RELATIONS),
    ).fetchall()
    works: dict[str, sqlite3.Row] = {}
    for row in sorted(rows, key=lambda r: _RELATIONS.index(r["relation_type"])):
        works.setdefault(row["cluster_id"], row)
    ranked = sorted(works.values(), key=lambda r: (-(r["popularity"] or 0), r["cluster_id"]))[:MAX_RELATED]
    return [RelatedWork(**_summary(row).model_dump(), relation=row["relation_type"]) for row in ranked]


@router.get("/works/{cluster_id:path}", response_model=CatalogWorkDetail)
def get_work(cluster_id: str) -> CatalogWorkDetail:
    with _open() as conn:
        # A work's id is its smallest entry's. One that has joined another work since is still in people's libraries.
        now = conn.execute("SELECT cluster_id FROM clusters WHERE entry_id = ?", (cluster_id,)).fetchone()
        cluster_id = now["cluster_id"] if now else cluster_id
        summary = conn.execute(
            f"SELECT cs.cluster_id, cs.title, cs.kinds, cs.cover, cs.next_date, cs.next_precision, cs.next_label, {_PERIOD_END} >= ? AS ahead, "
            f"{_origin_columns(conn)} FROM cluster_summary cs WHERE cs.cluster_id = ?",
            (timeutil.today_jst(), cluster_id),
        ).fetchone()
        if summary is None:
            raise HTTPException(status_code=404, detail=WORK_NOT_FOUND)

        members = sorted(
            conn.execute(
                "SELECT e.* FROM clusters c JOIN entries e ON e.id = c.entry_id WHERE c.cluster_id = ?",
                (cluster_id,),
            ),
            key=_member_order,
        )
        # How each non-AniList member joined: its strongest link into this work.
        joined = _best_links(
            conn.execute(
                "SELECT l.a_id, l.b_id, l.method, l.confidence FROM links l "
                "JOIN clusters ca ON ca.entry_id = l.a_id AND ca.cluster_id = :cid "
                "JOIN clusters cb ON cb.entry_id = l.b_id AND cb.cluster_id = :cid "
                "ORDER BY l.confidence DESC, l.b_id",
                {"cid": cluster_id},
            ).fetchall()
        )
        # Candidates: low-confidence links from outside rows to an AniList member of this work.
        candidate_links = _best_links(
            conn.execute(
                "SELECT l.a_id, l.b_id, l.method, l.confidence FROM links l "
                "JOIN clusters cb ON cb.entry_id = l.b_id AND cb.cluster_id = :cid "
                "LEFT JOIN clusters ca ON ca.entry_id = l.a_id "
                "WHERE l.confidence < :threshold AND (ca.cluster_id IS NULL OR ca.cluster_id <> :cid) "
                "ORDER BY l.confidence DESC, l.b_id",
                {"cid": cluster_id, "threshold": LINK_THRESHOLD},
            ).fetchall()
        )
        candidate_ids = sorted(candidate_links, key=lambda a_id: (-candidate_links[a_id][1], a_id))[:MAX_CANDIDATES]
        candidate_rows: dict[str, sqlite3.Row] = {}
        if candidate_ids:
            marks = ", ".join("?" * len(candidate_ids))
            for row in conn.execute(f"SELECT * FROM entries WHERE id IN ({marks})", candidate_ids):
                candidate_rows[row["id"]] = row

        entries = [_entry(row, None if row["source"] == "anilist" else joined.get(row["id"])) for row in members]
        sites = dict(conn.execute(
            "SELECT s.entry_id, s.intro FROM pv_sites s JOIN clusters c ON c.entry_id = s.entry_id WHERE c.cluster_id = ?", (cluster_id,)
        ).fetchall()) if db.has_column(conn, "pv_sites", "intro") else {}
        broadcasts: dict[str, list[dict[str, Any]]] = {}
        for entry in entries:
            if entry.source == "syoboi" and entry.linkMethod in programmes.SAME_SEASON:
                entry.twinOf = joined[entry.id][2]
                broadcasts.setdefault(entry.twinOf, []).append(entry.extra)
                entry.extra = {}
        for entry in entries:
            if entry.kind == "book":
                entry.extra["volumeLabel"] = volume_label(entry.extra.get("volume"))
            elif entry.kind == "anime" and entry.twinOf is None:
                entry.extra = _with_broadcast(entry.extra, broadcasts.get(entry.id, ()))
                if sites.get(entry.id):
                    entry.extra["intro"] = sites[entry.id]
        intros = _intros(conn, cluster_id, _origin(summary["origin"]), entries)
        related = _related(conn, cluster_id)

    return CatalogWorkDetail(
        id=summary["cluster_id"],
        title=summary["title"],
        kinds=_kinds(summary["kinds"]),
        nextDate=summary["next_date"] if summary["ahead"] else None,
        nextPrecision=summary["next_precision"] if summary["ahead"] else None,
        nextLabel=summary["next_label"] if summary["ahead"] else None,
        entries=entries,
        candidates=[
            _entry(candidate_rows[a_id], candidate_links[a_id]) for a_id in candidate_ids if a_id in candidate_rows
        ],
        cover=summary["cover"],
        origin=_origin(summary["origin"]),
        novelCover=summary["novel_cover"],
        mangaCover=summary["manga_cover"],
        intros=intros,
        related=related,
    )


# -- /season --------------------------------------------------------------------

_OLD_YEAR_RE = re.compile(r"(?<![0-9])(20[0-9]{2})(?![0-9万億])")  # a year however written: 「2026年」「2026.10.2」「2024 ONAIR」「2021.1」 (not 「2000万回」)
_THEATRICAL_RE = re.compile(r"劇場版|劇場上映|全国公開|劇場公開")  # on a TV work these are another work (its film)
_VIDEO_RANK = {"PV": 0, "CM": 1, "OP/ED": 2}
_KANJI_DIGITS = {c: str(n) for n, c in enumerate("一二三四五六七八九十", 1)}
_KANJI_SEASON_RE = re.compile(r"第\s*([一二三四五六七八九十])\s*(?=期|シーズン)")
_SEASON_NO_RES = (  # on NFKC text: 「第3期」「2期」「第二期」「第2シーズン」「SEASON４」「Season 2」「2nd season」 (not 「第2クール」「第2弾」「1期生」)
    re.compile(r"(?<![0-9])(\d+)\s*(?:期(?!生)|シーズン)"),
    re.compile(r"season\s*(\d+)", re.IGNORECASE),
    re.compile(r"(\d+)\s*(?:st|nd|rd|th)\s*season", re.IGNORECASE),
)


def _season_no(text: Optional[str]) -> Optional[int]:
    """The season number a title names (the largest one), or None."""
    normalized = unicodedata.normalize("NFKC", text or "")
    normalized = _KANJI_SEASON_RE.sub(lambda m: _KANJI_DIGITS[m.group(1)], normalized)
    found = [int(n) for pattern in _SEASON_NO_RES for n in pattern.findall(normalized)]
    return max(found) if found else None


def _video_current(title: Optional[str], year: int, fmt: Optional[str] = None, work_title: Optional[str] = None) -> bool:
    """False for a video of an earlier season (「2026年…」 in a 2027 season) or of a film's release.

    A MOVIE work's own trailer says 「全国公開」, so the theatrical rule does not apply to it. On a work
    whose title names its season (2 or later), a video naming an earlier season is old, and so is one
    naming neither a season nor this season's year or later (the first season's PVs and OP/ED, an
    anniversary PV): the official site of a sequel keeps the earlier seasons' videos."""
    if not title:
        return True
    if fmt != "MOVIE" and _THEATRICAL_RE.search(title):
        return False
    years = [int(y) for y in _OLD_YEAR_RE.findall(title)]
    if any(y < year for y in years):
        return False
    season = _season_no(work_title)
    if season is None or season < 2:
        return True
    named = _season_no(title)
    return named >= season if named is not None else any(y >= year for y in years)


def _http_url(url: Optional[str]) -> Optional[str]:
    """The URL only when it is http(s): it ends up in an href."""
    return url if isinstance(url, str) and urlparse(url).scheme in ("http", "https") else None


@router.get("/season", response_model=SeasonPage)
def get_season(
    year: Optional[int] = Query(None, ge=1900, le=2200),
    season: Optional[str] = Query(None, description="WINTER / SPRING / SUMMER / FALL"),
) -> SeasonPage:
    """The anime of a season (the next one by default) with the PVs of their official sites."""
    if (year is None) != (season is None):
        raise _unprocessable("year and season go together")
    if season is not None:
        season = season.upper()
        if season not in _SEASONS:
            raise _unprocessable("season must be one of " + ", ".join(_SEASONS))
    else:
        year, season = timeutil.upcoming_seasons(date.fromisoformat(timeutil.today_jst()))[0]
    assert year is not None
    with _open() as conn:
        items = _season_items(
            conn, "e.season = ? AND e.season_year = ? ORDER BY e.start_date IS NULL, e.start_date, e.popularity DESC, e.id",
            (season, year), year,
        )
        collected_at = db.get_meta(conn, "harvest:pv:at")
    return SeasonPage(
        year=year,
        season=season,
        collectedAt=collected_at,
        notAuto=sum(1 for item in items if item.site and item.site.status != "ok"),  # works without an official site are not counted
        items=items,
    )


@router.get("/films", response_model=FilmPage)
def get_films() -> FilmPage:
    """The anime films still to open, with their advance tickets."""
    today = timeutil.today_jst()
    with _open() as conn:
        items = _season_items(
            conn,
            "e.format = 'MOVIE' AND e.status = 'NOT_YET_RELEASED' AND (e.start_date IS NULL OR e.start_precision IS NOT 'day' OR e.start_date >= ?) "
            "ORDER BY e.start_date IS NULL, e.start_date, e.popularity DESC, e.id",
            (today,), int(today[:4]),
        )
        return FilmPage(ticketsAt=db.get_meta(conn, "harvest:ticket:at"), items=items)


def _season_items(conn: sqlite3.Connection, where: str, params: tuple[Any, ...], year: int) -> list[SeasonItem]:
    """The AniList anime matching `where`, with their videos (an earlier year's are marked old) and tickets."""
    has_pv = {
        row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE name IN ('pv_videos', 'pv_sites')")
    } == {"pv_videos", "pv_sites"}
    has_manual_at = has_pv and db.has_column(conn, "pv_sites", "manual_at")
    has_intro = has_pv and db.has_column(conn, "pv_sites", "intro")
    rows = conn.execute(
        "SELECT e.*, c.cluster_id" + (", s.site AS pv_site, s.status AS pv_status, s.checked_at AS pv_checked, "
        "s.message AS pv_message" if has_pv else "") + (", s.manual_at AS pv_manual_at" if has_manual_at else "")
        + (", s.intro AS pv_intro" if has_intro else "")
        + " FROM entries e LEFT JOIN clusters c ON c.entry_id = e.id"
        + (" LEFT JOIN pv_sites s ON s.entry_id = e.id" if has_pv else "")
        + " WHERE e.source = 'anilist' AND e.kind = 'anime' AND " + where,
        params,
    ).fetchall()
    videos: dict[str, list[sqlite3.Row]] = {}
    if has_pv:
        for video in conn.execute(
            "SELECT * FROM pv_videos WHERE kind IN ('PV', 'CM', 'OP/ED') ORDER BY found_at, video_id"
        ):
            videos.setdefault(video["entry_id"], []).append(video)
    today, area = timeutil.today_jst(), store.area()
    film_tickets = tickets.load(conn, today)
    on_air = programmes.first_airings(conn, [row["id"] for row in rows], area)
    firsts = {row["id"]: reminders.first_broadcast(db.row_to_dict(row), on_air.get(row["id"], ())) for row in rows}
    specials = programmes.specials_before(conn, firsts, area, today)
    broadcasts: dict[str, list[dict[str, Any]]] = {}
    for row in conn.execute(
        f"SELECT l.b_id, s.extra FROM links l JOIN entries s ON s.id = l.a_id WHERE s.source = 'syoboi' AND l.method IN ({', '.join('?' * len(programmes.SAME_SEASON))}) "
        f"AND l.b_id IN ({', '.join('?' * len(rows))}) ORDER BY s.start_date, s.id",
        (*programmes.SAME_SEASON, *(row["id"] for row in rows)),
    ):
        broadcasts.setdefault(row["b_id"], []).append(json.loads(row["extra"]))

    items: list[SeasonItem] = []
    for row in rows:
        data = db.row_to_dict(row)
        extra = _with_broadcast(data["extra"], broadcasts.get(row["id"], ()))
        found = sorted(videos.get(row["id"], []), key=lambda v: _VIDEO_RANK[v["kind"]])  # stable: found order within a kind
        manual = [v["found_at"] for v in found if v["origin"] == "manual"]
        shown = [
            SeasonVideo(
                id=v["video_id"], title=v["title"], channel=v["channel"], kind=v["kind"], origin=v["origin"],
                current=_video_current(v["title"], year, row["format"], row["title"]),
            )
            for v in found
        ]
        if not shown and extra.get("trailer"):
            shown = [SeasonVideo(id=extra["trailer"], kind="PV", origin="anilist", current=True)]
        site = None
        if has_pv and row["pv_status"]:
            # rows written before manual_at existed carry only message == 'manual'
            manual_at = max(manual) if manual else (
                row["pv_manual_at"] if has_manual_at and row["pv_manual_at"]
                else row["pv_checked"] if row["pv_message"] == "manual" else None
            )
            site = SeasonSite(status=row["pv_status"], checkedAt=row["pv_checked"], manualAt=manual_at)
        # a film's "airing" is midnight of its opening day, which reads as the evening before in broadcast-day notation
        upcoming = None if reminders.is_film(data) else extra.get("nextAiringEpisode")
        stations = [] if reminders.is_film(data) else on_air.get(row["id"], [])
        if stations and stations[0].date >= today:  # AniList's day may be a stream's, or another region's
            upcoming = stations[0].model_dump()
        items.append(
            SeasonItem(
                entryId=row["id"],
                clusterId=row["cluster_id"],
                title=row["title"],
                cover=row["cover"],
                format=row["format"],
                startDate=row["start_date"],
                startPrecision=row["start_precision"],
                broadcast={"date": upcoming["date"], "time": upcoming.get("time")} if upcoming else None,
                studios=_studios(data["studios"]),
                genres=data["genres"],
                tags=data["tags"],
                intro=row["pv_intro"] if has_intro else None,
                staff=extra.get("staff") or [],
                cast=extra.get("cast") or [],
                sourceMaterial=row["source_material"],
                popularity=row["popularity"],
                officialSite=_http_url(extra.get("officialSite") or (row["pv_site"] if has_pv else None)),
                x=extra.get("x"),
                streaming=extra.get("streaming") or [],
                videos=shown,
                site=site,
                episodes=row["episodes"],
                reserveFrom=reminders.reserve_from(firsts[row["id"]]),
                tickets=film_tickets.get(row["id"], []),
                stations=stations,
                specials=specials.get(row["id"], []),
            )
        )
    return items


# -- /events --------------------------------------------------------------------

MAX_EVENT_DAYS = 62  # both ends included
TV_SPREAD_DAYS = 21  # how far apart the stations of one row of tv_specials can be: the weeks asked in one harvest
MAX_EVENTS = 600
_EVENT_KINDS = ("anime", "book")
_START_FORMATS = ("TV", "TV_SHORT", "ONA", "MOVIE", "SPECIAL")  # the formats of an anime that has a start day to show
_DAY_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_CLOCK_RE = re.compile(r"([0-9]{1,2}):([0-5][0-9])")
_SEASON_LABEL = re.compile(r"第(?:[0-9]+|[一二三四五六七八九十]+)期(?!生)")  # a cour or a bare '3期生' is not a season
_VOLUME_LABEL_RE = re.compile(r"([0-9]+)巻")
_ANIME_EVENT_COLUMNS = (
    "e.id AS entry_id, e.title AS entry_title, e.cover AS entry_cover, c.cluster_id, "
    "cs.title AS work_title, cs.cover AS work_cover, cs.popularity"
)
# Unary '+' on kind / source keeps SQLite on the start_date index: a month holds a few thousand rows, while
# the kind / source indexes it would pick instead cover 100k books (about 10x slower on the 196k-row catalog).
_EVENT_JOINS = "FROM entries e JOIN clusters c ON c.entry_id = e.id JOIN cluster_summary cs ON cs.cluster_id = c.cluster_id "
_EVENT_DAY = "(e.start_precision = 'day' OR (e.start_precision IS NULL AND length(e.start_date) = 10))"


def _season_label(title: Optional[str]) -> Optional[str]:
    """'薬屋のひとりごと 第3期' / 'アオのハコ Season２' -> '第3期'. None when the title names no season."""
    found = _SEASON_LABEL.search(season_in_japanese(unicodedata.normalize("NFKC", title or "")))
    return found.group(0) if found else None


def _event_period(first: str, last: str) -> tuple[str, str]:
    """`from` / `to` as given when both are YYYY-MM-DD days, `to` is not before `from` and the span is at most 62 days."""
    days: list[date] = []
    for name, value in (("from", first), ("to", last)):
        try:
            if not _DAY_RE.fullmatch(value):
                raise ValueError(value)
            days.append(date.fromisoformat(value))
        except ValueError:
            raise _unprocessable(f"{name} must be a date (YYYY-MM-DD): {value}") from None
    if days[1] < days[0]:
        raise _unprocessable("to is before from")
    if (days[1] - days[0]).days + 1 > MAX_EVENT_DAYS:
        raise _unprocessable(f"the period is at most {MAX_EVENT_DAYS} days")
    return first, last


def _event_kinds(kind: Optional[str]) -> list[str]:
    names = [part.strip() for part in (kind or "").split(",") if part.strip()]
    for name in names:
        if name not in _EVENT_KINDS:
            raise _unprocessable(f"unknown kind: {name}")
    return [name for name in _EVENT_KINDS if name in names] or list(_EVENT_KINDS)


def _anime_start_events(conn: sqlite3.Connection, first: str, last: str) -> list[CatalogEvent]:
    """A TV / ONA season starting, a special or a film opening on a day of the period (AniList rows with a day-precision date).

    A row without a format counts as a special: AniList leaves it empty until the maker says what it is.
    """
    rows = conn.execute(
        f"SELECT {_ANIME_EVENT_COLUMNS}, e.title_native, e.format, e.start_date {_EVENT_JOINS}"
        "WHERE +e.kind = 'anime' AND +e.source = 'anilist' AND e.start_date BETWEEN ? AND ? "
        f"AND {_EVENT_DAY} AND (e.format IS NULL OR e.format IN ({', '.join('?' * len(_START_FORMATS))}))",
        (first, last, *_START_FORMATS),
    ).fetchall()
    events: list[CatalogEvent] = []
    for row in rows:
        movie = row["format"] == "MOVIE"
        special = row["format"] in (None, "SPECIAL")
        season = None if movie else _season_label(row["entry_title"]) or _season_label(row["title_native"])
        events.append(
            CatalogEvent(
                clusterId=row["cluster_id"],
                entryId=row["entry_id"],
                title=row["work_title"],
                kind="anime",
                event="movie" if movie else "special" if special else "season-start",
                date=row["start_date"],
                label="公開" if movie else row["title_native"] or row["entry_title"] if special else f"{season} 放送開始" if season else "放送開始",
                cover=row["entry_cover"] or None,  # the season's own art only (the work cover is the original's: novel / manga)
                popularity=row["popularity"] or 0,
            )
        )
    return events


def _tv_events(conn: sqlite3.Connection, first: str, last: str, starts: list[CatalogEvent]) -> list[CatalogEvent]:
    """`tv_specials` of the period: specials, runs of episodes, films on TV and first TV airings (harvest/special.py).

    A programme that is the start of a work already in `starts` (the same work, a day apart at most) gives that event
    its clock and stations instead of a second line. A show that streamed first keeps both days.
    The day, the clock and the stations are those of the user's area; what is only shown elsewhere is left out, but
    for the start of a show.
    """
    if not db.has_column(conn, "tv_specials", "paid"):  # a catalog built before the table, or before the column
        return []
    area = store.area()
    around = timedelta(days=TV_SPREAD_DAYS)
    rows = conn.execute(
        "SELECT t.*, c.cluster_id, cs.title AS work_title, cs.popularity, "
        "own.cover FROM tv_specials t LEFT JOIN clusters c ON c.entry_id = t.entry_id LEFT JOIN entries own ON own.id = t.entry_id "
        "LEFT JOIN cluster_summary cs ON cs.cluster_id = c.cluster_id WHERE t.date BETWEEN ? AND ? ORDER BY t.date, t.time, t.id",
        ((date.fromisoformat(first) - around).isoformat(), (date.fromisoformat(last) + around).isoformat()),
    ).fetchall()
    # しょぼいカレンダー has no art: the AniList anime it is linked to, by either end of the link
    ids = [row["entry_id"] for row in rows if row["entry_id"]]
    marks = ", ".join("?" * len(ids))
    covers = {
        row["entry_id"]: row["cover"]
        for end, other in (("a_id", "b_id"), ("b_id", "a_id"))
        for row in conn.execute(
            f"SELECT l.{end} AS entry_id, a.cover FROM links l JOIN entries a ON a.id = l.{other} "
            f"WHERE l.{end} IN ({marks}) AND +a.source = 'anilist' AND +a.kind = 'anime' AND a.cover IS NOT NULL ORDER BY l.confidence",
            ids,
        )
    }
    events: list[CatalogEvent] = []
    for row in rows:
        found = programmes.airings(row)
        on = programmes.nearby(found, area) if found else []
        day, clock, where = row["date"], row["time"], row["channels"]
        if on:
            day, clock, where = f"{on[0].start:%Y-%m-%d}", f"{on[0].start:%H:%M}", programmes.stations_text(on)
        elif found:
            if row["kind"] != "first":
                continue
            where = "ほかの地域：" + "・".join(o.name for o in found[:3])
        if not first <= day <= last:
            continue
        label = f"{row['label']}（{where}）"
        joins = "special" if row["kind"] == "special" else "season-start"  # a programme about a show is not the show's start
        name = letters(row["title"])
        start = None if row["kind"] in ("film", "stream") else next(
            (
                s for s in starts
                if s.event == joins and s.time is None
                # a special is often listed under its own name there and under the series' here
                and (s.clusterId == row["cluster_id"] or joins == "special" and len(name) >= 4 and name in letters(s.label))
                and abs((date.fromisoformat(s.date) - date.fromisoformat(day)).days) <= 1
            ),
            None,
        )
        if start is not None:
            start.date, start.time = day, clock
            if row["kind"] == "first":
                start.label = f"{start.label}（{where}）"
                continue
            # the TV row's id: the calendar leaves out the starts of the works in the library, but not the specials
            start.entryId = row["entry_id"]
            if start.event == "season-start":  # the first episodes in one evening
                start.event, start.label = "special", f"{start.label}・{label}"
            else:
                start.label = f"{start.label}（{where}）"
            continue
        events.append(
            CatalogEvent(
                clusterId=row["cluster_id"] or f"tv:{row['id']}",
                # by its own id: the calendar leaves out what the library has by the work's id, which is right only for a start
                entryId=(row["entry_id"] if row["kind"] == "first" else None) or row["id"],
                # a film or a season's run by its own title (the work is the whole series); a special has its name in the label
                title=row["title"] if row["kind"] in ("film", "run", "stream") else row["work_title"] or row["title"],
                kind="anime",
                event={"film": "tv-film", "first": "season-start", "stream": "stream-run"}.get(row["kind"], "special"),
                date=day,
                time=clock,
                label=label,
                cover=row["cover"] or covers.get(row["entry_id"]),
                popularity=row["popularity"] or 0,
                url=row["url"] if row["kind"] == "stream" or not row["cluster_id"] else None,
                paid=bool(row["paid"]),
            )
        )
    return events


def _airing_moment(day: Any, clock: Any) -> Optional[tuple[str, Optional[str]]]:
    """AniList's next airing (broadcast day, 'HH:MM' that reads 24:30 for 00:30 the next day) as the real JST (day, 'HH:MM').

    The clock is None when it is missing or unreadable; None altogether when the day is not a date.
    """
    if not isinstance(day, str) or not _DAY_RE.fullmatch(day):
        return None
    try:
        when = date.fromisoformat(day)
    except ValueError:
        return None
    match = _CLOCK_RE.fullmatch(clock) if isinstance(clock, str) else None
    if match is None or int(match.group(1)) >= 48:
        return day, None
    hour = int(match.group(1))
    if hour >= 24:
        when, hour = when + timedelta(days=1), hour - 24
    return when.isoformat(), f"{hour:02d}:{match.group(2)}"


MAX_PROJECTED_WEEKS = 12  # one cour after the harvested next episode when the show's length is unknown


def _weekly_airings(day: str, clock: Any, episode: Any, total: Any) -> list[tuple[str, Any, Any, bool]]:
    """The harvested next airing (broadcast day) and the same slot every week after it, as (day, clock, episode, estimated).

    Projected only while the episode number is known: up to the show's last episode, or MAX_PROJECTED_WEEKS weeks.
    """
    airings: list[tuple[str, Any, Any, bool]] = [(day, clock, episode, False)]
    if not isinstance(episode, int) or isinstance(episode, bool) or not _DAY_RE.fullmatch(day):
        return airings
    weeks = MAX_PROJECTED_WEEKS
    if isinstance(total, int) and not isinstance(total, bool) and total > 0:
        weeks = min(weeks, total - episode)
    start = date.fromisoformat(day)
    for week in range(1, weeks + 1):
        airings.append(((start + timedelta(weeks=week)).isoformat(), clock, episode + week, True))
    return airings


def _episode_events(
    conn: sqlite3.Connection, first: str, last: str, starts: set[tuple[str, str]]
) -> list[CatalogEvent]:
    """The airing anime's episodes in the period (AniList RELEASING rows that carry `extra.nextAiringEpisode`).

    The next airing is a snapshot from the last harvest; the weeks after it are projected on the same slot
    (`estimated`) so the calendar does not empty out past the harvest week. One episode per work and day.
    `starts` holds (entry, day) of the start events already listed: an entry's first episode is not
    listed again next to them.
    """
    # The stored day is the broadcast day, which is the day before the real one for 24:00 and later; a projection
    # may start from a next airing up to MAX_PROJECTED_WEEKS weeks before the period.
    earliest = (date.fromisoformat(first) - timedelta(weeks=MAX_PROJECTED_WEEKS, days=1)).isoformat()
    rows = conn.execute(
        f"SELECT {_ANIME_EVENT_COLUMNS}, e.episodes AS total, "
        "json_extract(e.extra, '$.nextAiringEpisode.date') AS day, "
        "json_extract(e.extra, '$.nextAiringEpisode.time') AS clock, "
        "json_extract(e.extra, '$.nextAiringEpisode.episode') AS episode "
        f"{_EVENT_JOINS}"
        "WHERE e.kind = 'anime' AND e.source = 'anilist' AND e.status = 'RELEASING' "
        "AND json_extract(e.extra, '$.nextAiringEpisode.date') BETWEEN ? AND ?",
        (earliest, last),
    ).fetchall()
    chosen: dict[tuple[str, str], tuple[tuple[bool, str, str], CatalogEvent]] = {}
    for row in rows:
        if not isinstance(row["day"], str):
            continue
        for broadcast, clock_text, episode, estimated in _weekly_airings(row["day"], row["clock"], row["episode"], row["total"]):
            moment = _airing_moment(broadcast, clock_text)
            if moment is None:
                continue
            day, clock = moment
            if not first <= day <= last or (row["entry_id"], day) in starts:
                continue
            event = CatalogEvent(
                clusterId=row["cluster_id"],
                entryId=row["entry_id"],
                title=row["work_title"],
                kind="anime",
                event="episode",
                date=day,
                time=clock,
                label=f"第{episode}話" if isinstance(episode, int) and not isinstance(episode, bool) else "次回放送",
                cover=row["entry_cover"] or None,  # the season's own art only (the work cover is the original's: novel / manga)
                popularity=row["popularity"] or 0,
                episode=episode if isinstance(episode, int) and not isinstance(episode, bool) else None,
                total=row["total"],
                estimated=estimated,
            )
            # a listed airing beats a projection; then the earlier clock, then the entry
            order = (estimated, clock is None, clock or "", row["entry_id"])
            key = (row["cluster_id"], day)
            if key not in chosen or order < chosen[key][0]:
                chosen[key] = (order, event)
    return [event for _, event in chosen.values()]


def _volume_rank(label: str) -> int:
    match = _VOLUME_LABEL_RE.search(label)
    return int(match.group(1)) if match else sys.maxsize


def _book_events(conn: sqlite3.Connection, first: str, last: str) -> list[CatalogEvent]:
    """Books on sale on a day of the period, of works that have an AniList row (cluster_summary.popularity > 0).

    Without AniList it is only the web novels' points, so every book counts.

    A work's books of one day are one event: the smaller volume.
    """
    popular = " AND cs.popularity > 0" if features.anilist_enabled() else ""
    rows = conn.execute(
        "SELECT e.id AS entry_id, e.title AS entry_title, e.extra, e.start_date, e.format, c.cluster_id, "
        f"cs.title AS work_title, cs.popularity, {_origin_columns(conn)} "
        f"{_EVENT_JOINS}"
        f"WHERE +e.kind = 'book' AND e.start_date BETWEEN ? AND ? AND e.start_precision = 'day'{popular}",
        (first, last),
    ).fetchall()
    chosen: dict[tuple[str, str], tuple[tuple[int, str], CatalogEvent]] = {}
    for row in rows:
        label = _book_next_label(row["work_title"], row["entry_title"], row["extra"])
        key = (row["cluster_id"], row["start_date"])
        order = (_volume_rank(label), row["entry_id"])
        if key in chosen and chosen[key][0] <= order:
            continue
        chosen[key] = (
            order,
            CatalogEvent(
                clusterId=row["cluster_id"],
                entryId=row["entry_id"],
                title=row["work_title"],
                kind="book",
                event="release",
                date=row["start_date"],
                label=label,
                cover=_book_cover(row["format"], row["novel_cover"], row["manga_cover"]),
                popularity=row["popularity"] or 0,
            ),
        )
    return [event for _, event in chosen.values()]


def _event_order(event: CatalogEvent) -> tuple[Any, ...]:
    """Day, then the time of day (events without one last), the more popular work, then a fixed tie-break."""
    return (
        event.date,
        event.time is None,
        event.time or "",
        -event.popularity,
        event.clusterId,
        _EVENT_KINDS.index(event.kind),
        event.entryId,
    )


@router.get("/events", response_model=CatalogEventPage)
def list_events(
    from_: str = Query(..., alias="from", description="first day, YYYY-MM-DD"),
    to: str = Query(..., description="last day (included), YYYY-MM-DD; at most 62 days from `from`"),
    kind: Optional[str] = Query(None, description="comma separated: anime, book (both when omitted)"),
) -> CatalogEventPage:
    first, last = _event_period(from_, to)
    kinds = _event_kinds(kind)
    events: list[CatalogEvent] = []
    with _open() as conn:
        if "anime" in kinds:
            events = _anime_start_events(conn, first, last)
            begun = {(event.entryId, event.date) for event in events}
            events += _tv_events(conn, first, last, events)
            events += _episode_events(conn, first, last, begun)
        if "book" in kinds:
            events += _book_events(conn, first, last)
    events.sort(key=_event_order)
    return CatalogEventPage(items=events[:MAX_EVENTS], truncated=len(events) > MAX_EVENTS)


# -- /export --------------------------------------------------------------------

_EXPORT_TYPES = {
    "csv": "text/csv; charset=utf-8",
    "json": "application/json",
}


def _stream(fmt: str) -> Iterator[bytes]:
    """Encoded chunks of the export. The connection lives (and closes) inside the generator."""
    # Starlette pulls a sync iterator from worker threads, one next() at a time, which may differ.
    with _open(check_same_thread=False) as conn:
        chunks = export.csv_chunks(conn) if fmt == "csv" else export.json_chunks(conn)
        try:
            for chunk in chunks:
                yield chunk.encode("utf-8")
        finally:
            chunks.close()  # release the cursor before the connection goes (a download may be cancelled)


@router.get("/export")
def export_catalog(format: str = Query("csv", description="csv or json")) -> StreamingResponse:
    if format not in export.FORMATS:
        raise _unprocessable(f"unknown format: {format}")
    # Fail with 404 now (not mid-stream) when there is nothing to export.
    with _open():
        pass
    return StreamingResponse(
        _stream(format),
        media_type=_EXPORT_TYPES[format],
        headers={"Content-Disposition": f"attachment; filename={export.export_filename(format)}"},
    )
