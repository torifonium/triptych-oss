"""Wikipedia harvester: the opening of the works' Japanese articles (CC BY-SA: the app names and links the article).

It says whose work it is, where it ran and since when. The plot section is never read: it gives the ending away.

- Wikidata ties AniList / MyAnimeList ids to ja.wikipedia articles: four SPARQL queries (~25 s) list them all.
- The openings come from the MediaWiki API, `prop=extracts&exintro`, BATCH articles per request, one request a second.
- A known work Wikidata does not tie (ワンパンマン, よう実) is looked up by its title; the article counts only when its
  opening names an author of the work, or the medium and the year it started.

Rows go to `wiki` (one per AniList entry; `lead` NULL = looked for, none). They are asked again after REFRESH.
`recent=True` stops after RECENT_REQUESTS requests of openings, the most popular works first.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime
from typing import Any, Callable, Iterable, Optional

import httpx

from .. import db
from ..runtime import Clock, HarvestResult, Pacer, request_with_retry
from ..text import normalize_title, series_name
from ...timeutil import upcoming_seasons, JST

SOURCE = "wikipedia"
SPARQL_URL = "https://query.wikidata.org/sparql"
API_URL = "https://ja.wikipedia.org/w/api.php"
# (Wikidata property, the AniList type it is about, whose id)
ID_PROPERTIES = (("P8729", "ANIME", "anilist"), ("P4086", "ANIME", "mal"), ("P8731", "MANGA", "anilist"), ("P4087", "MANGA", "mal"))
BATCH = 20  # articles per request: the API's limit for openings
REFRESH_DAYS = 90
RECENT_REQUESTS = 100
KNOWN_POPULARITY = 2000  # AniList popularity from which a work without a tied article is looked up by its title
MAX_LEAD = 700
_MEDIUM = re.compile(r"アニメ|漫画|小説|ライトノベル|ゲーム")


class WikipediaError(Exception):
    """An answer that cannot be used."""


class _Api:
    def __init__(self, client: httpx.AsyncClient, clock: Clock, log: Callable[[str], None]) -> None:
        self.client, self.clock, self.log = client, clock, log
        self.pacer = Pacer(1.0, clock)
        self.requests = 0

    async def _post(self, url: str, data: dict[str, str]) -> dict[str, Any]:
        response = await request_with_retry(
            self.client, "POST", url, clock=self.clock, pacer=self.pacer, log=self.log, data=data,
            headers={"Accept": "application/sparql-results+json, application/json"}, timeout=90.0,
        )
        try:
            payload = response.json()
        except ValueError as exc:
            raise WikipediaError(f"HTTP {response.status_code}: not JSON") from exc
        if response.status_code != 200 or not isinstance(payload, dict) or "error" in payload:
            raise WikipediaError(f"HTTP {response.status_code}: {json.dumps(payload, ensure_ascii=False)[:120]}")
        return payload

    async def articles(self, prop: str) -> dict[str, str]:
        """id -> article title, for one id property."""
        query = (
            f"SELECT ?id ?name WHERE {{ ?item wdt:{prop} ?id . ?page schema:about ?item ; "
            "schema:isPartOf <https://ja.wikipedia.org/> ; schema:name ?name . }"
        )
        rows = (await self._post(SPARQL_URL, {"query": query}))["results"]["bindings"]
        return {row["id"]["value"]: row["name"]["value"] for row in rows}

    async def openings(self, titles: list[str]) -> dict[str, tuple[str, str]]:
        """asked title -> (article title, opening); titles without an article, and lists of namesakes, are left out."""
        self.requests += 1
        query = (await self._post(API_URL, {
            "action": "query", "format": "json", "formatversion": "2", "redirects": "1", "titles": "|".join(titles),
            "prop": "extracts|pageprops", "exintro": "1", "explaintext": "1", "exlimit": "max", "ppprop": "disambiguation",
        })).get("query") or {}
        moved = {step["from"]: step["to"] for key in ("normalized", "redirects") for step in query.get(key) or []}
        pages = {
            page["title"]: _opening(page["extract"])
            for page in query.get("pages") or []
            if page.get("extract") and "disambiguation" not in (page.get("pageprops") or {})
        }
        found: dict[str, tuple[str, str]] = {}
        for asked in titles:
            title = asked
            for _ in range(3):  # normalized, then redirected
                title = moved.get(title, title)
            if pages.get(title):
                found[asked] = (title, pages[title])
        return found


def _opening(extract: str) -> str:
    """The first paragraphs, up to MAX_LEAD characters (the first one is kept whole up to there)."""
    text = ""
    for paragraph in filter(None, map(str.strip, extract.split("\n"))):
        if text and len(text) + len(paragraph) > MAX_LEAD:
            break
        text += ("\n" if text else "") + paragraph
    return text[:MAX_LEAD]


def _names_work(opening: str, authors: Iterable[str], year: Optional[int]) -> bool:
    text = normalize_title(opening)
    if any(len(key) >= 2 and key in text for key in map(normalize_title, authors)):
        return True
    return year is not None and f"{year}年" in opening and bool(_MEDIUM.search(opening))


def _untied_works(conn: sqlite3.Connection, now: datetime, tied: set[str]) -> list[tuple[str, list[str], set[str], Optional[int]]]:
    """(entry id, titles to ask, authors, start year) of the known and the coming works none of whose entries is tied."""
    rows = conn.execute(
        "SELECT c.cluster_id, cs.title AS work, cs.popularity AS known, e.id, e.kind, e.title, e.popularity, e.creators, "
        "e.season, e.season_year, e.start_date FROM clusters c JOIN entries e ON e.id = c.entry_id "
        "JOIN cluster_summary cs ON cs.cluster_id = c.cluster_id WHERE e.source = 'anilist' ORDER BY cs.popularity DESC, c.cluster_id"
    ).fetchall()
    coming = {(season, year) for year, season in upcoming_seasons(now.astimezone(JST).date())}
    works: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        works.setdefault(row["cluster_id"], []).append(row)
    out = []
    for members in works.values():
        if any(m["id"] in tied for m in members):
            continue
        if members[0]["known"] < KNOWN_POPULARITY and not any((m["season"], m["season_year"]) in coming for m in members):
            continue
        best = max(members, key=lambda m: m["popularity"] or 0)
        authors = {name for m in members for name in json.loads(m["creators"])}
        titles = list(dict.fromkeys(t for t in (members[0]["work"], series_name(best["title"])) if t and "|" not in t))
        year = int(best["start_date"][:4]) if best["start_date"] else best["season_year"]
        out.append((best["id"], titles, authors, year))
    return out


async def harvest(
    conn: sqlite3.Connection,
    client: httpx.AsyncClient,
    *,
    clock: Clock,
    limit: Optional[int] = None,
    log: Callable[[str], None] = print,
    recent: bool = False,
) -> HarvestResult:
    """`limit` caps the articles asked for in this run."""
    result = HarvestResult(source=SOURCE)
    entries = conn.execute(
        "SELECT id, external_id, CASE kind WHEN 'anime' THEN 'ANIME' ELSE 'MANGA' END AS type, "
        "json_extract(extra, '$.idMal') AS mal, creators FROM entries WHERE source = 'anilist' ORDER BY popularity DESC, id"
    ).fetchall()
    if not entries:
        return result  # nothing to tie (the public copy has no AniList)
    fresh = {
        row[0] for row in conn.execute(
            "SELECT entry_id FROM wiki WHERE julianday(fetched_at) > julianday(?) - ?", (clock.now().isoformat(), REFRESH_DAYS)
        )
    }
    api = _Api(client, clock, log)
    tied: dict[str, str] = {}  # entry id -> article title
    for prop, media_type, whose in ID_PROPERTIES:
        articles = await api.articles(prop)
        for row in entries:
            title = articles.get(row["external_id"] if whose == "anilist" else str(row["mal"])) if row["type"] == media_type else None
            if title:
                tied.setdefault(row["id"], title)
    log(f"  {len(tied)} entries have an article")

    authors_of = {row["id"]: {normalize_title(name) for name in json.loads(row["creators"])} for row in entries}
    asked = 0

    def may_ask() -> bool:
        return (not recent or api.requests < RECENT_REQUESTS) and (limit is None or asked < limit)

    def save(entry_id: str, found: Optional[tuple[str, str]]) -> None:
        # A title without an article of its own leads to its author's (三日間の幸福 -> 三秋縋); AniList may turn the name round
        page = normalize_title(found[0]) if found else ""
        if any(len(name) == len(page) and page in name + name for name in authors_of[entry_id]):
            found = None
        conn.execute(
            "INSERT OR REPLACE INTO wiki (entry_id, title, lead, fetched_at) VALUES (?, ?, ?, ?)",
            (entry_id, *(found or (None, None)), clock.now().isoformat()),
        )
        result.fetched += found is not None

    async def ask(titles: list[str]) -> Optional[dict[str, tuple[str, str]]]:
        nonlocal asked
        asked += len(titles)
        try:
            return await api.openings(titles)
        except (httpx.HTTPError, WikipediaError) as exc:  # asked again next time
            result.slices_error += 1
            result.errors.append(f"{titles[0]} ...: {exc}")
            return None

    wanted: dict[str, list[str]] = {}
    for entry_id, title in tied.items():
        if entry_id not in fresh:
            wanted.setdefault(title, []).append(entry_id)
    titles = list(wanted)
    for start in range(0, len(titles), BATCH):
        if not may_ask():
            break
        batch = titles[start : start + BATCH]
        found = await ask(batch)
        if found is None:
            continue
        for title in batch:
            for entry_id in wanted[title]:
                save(entry_id, found.get(title))
        conn.commit()
        result.slices_done += 1

    untied = [work for work in _untied_works(conn, clock.now(), set(tied)) if work[0] not in fresh]
    while untied and may_ask():
        batch_works, untied = untied[: BATCH // 2], untied[BATCH // 2 :]  # up to two titles each
        found = await ask(list(dict.fromkeys(t for _, names, _, _ in batch_works for t in names)))
        if found is None:
            continue
        for entry_id, names, authors, year in batch_works:
            save(entry_id, next((found[t] for t in names if t in found and _names_work(found[t][1], authors, year)), None))
        conn.commit()
        result.slices_done += 1
    log(f"  {SOURCE}: {result.fetched} openings in {api.requests} requests")
    return result
