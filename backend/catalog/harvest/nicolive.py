"""Runs of anime episodes announced on ニコニコ生放送 -> `tv_specials` (kind `stream`).

The search page (robots.txt of live.nicovideo.jp: `Allow: /`) carries its result as JSON in `data-props`.
Facts read off the live data (2026-12-26):

- `status=reserved` lists what is announced, about two weeks ahead, the next one first, 40 to a page. The page
  number in the address has no effect, so each query is one that fits a page: "話一挙放送" (16) and "振り返り上映会" (9,
  a season again before its last episode). The bare "一挙放送" also matches descriptions (168, mostly weekly episodes).
- `payment` is true for a programme that needs a ticket or the channel's membership.
"""

from __future__ import annotations

import html
import json
import re
import sqlite3
from datetime import datetime
from typing import Any, Callable, Optional
from urllib.robotparser import RobotFileParser

import httpx

from ...timeutil import JST
from ..runtime import USER_AGENT, Clock, HarvestResult, Pacer, request_with_retry
from ..text import letters, tidy_title
from .special_rows import MIN_RUN, replace_coming

SOURCE = "nicolive"
SITE = "https://live.nicovideo.jp"
QUERIES = ("話一挙放送", "振り返り上映会")
REQUEST_INTERVAL = 3.0  # seconds

_PROPS = re.compile(r'data-props="([^"]+)"')
_RANGE = re.compile(r"(?:#|第)?(\d+)\s*[～〜~\-－]\s*(?:#|第)?(\d+)\s*話")
_ALL = re.compile(r"全\s*(\d+)\s*話")
_WRAP = re.compile(r"^(?:TVアニメ|アニメ)?\s*[「『](.+)[」』]$")


def parse_programs(page: str) -> tuple[list[dict[str, Any]], int]:
    """(announced programmes, how many the search found). ValueError when the page has another shape."""
    found = _PROPS.search(page)
    if not found:
        raise ValueError("no data-props in the search page")
    try:
        reserved = json.loads(html.unescape(found[1]))["searchResult"]["statusData"]["reserved"]
        return list(reserved["programs"]), int(reserved["totalCount"])
    except (KeyError, TypeError) as exc:
        raise ValueError(f"unexpected search result: {exc!r}") from exc


def to_row(program: dict[str, Any], works: dict[str, str]) -> Optional[dict[str, Any]]:
    """The `tv_specials` row of a run of MIN_RUN or more episodes, else None. `works`: letters of a title -> entry id."""
    title = str(program["title"])
    part, whole = _RANGE.search(title), _ALL.search(title)
    if part:
        first, last, cut = int(part[1]), int(part[2]), part.start()
    elif whole:
        first, last, cut = 1, int(whole[1]), whole.start()
    else:
        return None
    if last - first + 1 < MIN_RUN:
        return None
    name = title[:cut].strip()
    wrapped = _WRAP.match(name)
    name = tidy_title(wrapped[1] if wrapped else name) or title
    channel = str((program.get("socialGroup") or {}).get("name") or "")
    start = datetime.fromtimestamp(int(program["beginTime"]), JST)
    return {
        "id": f"nicolive:{program['nicoliveProgramId']}",
        "entry_id": works.get(letters(name)) or works.get(letters(channel)),
        "kind": "stream",
        "title": name,
        "label": f"第{first}〜{last}話 一挙放送",
        "date": start.date().isoformat(),
        "time": f"{start:%H:%M}",
        "channels": "ニコニコ生放送",
        "url": f"{SITE}/watch/{program['nicoliveProgramId']}",
        "paid": int(bool(program.get("payment"))),
    }


def _works(conn: sqlite3.Connection) -> dict[str, str]:
    """Letters of every title -> its entry, an anime before the book it is made from."""
    order = "CASE kind WHEN 'anime' THEN 0 WHEN 'book' THEN 2 ELSE 1 END, source <> 'anilist', popularity DESC, id"
    works: dict[str, str] = {}
    for row in conn.execute(f"SELECT id, title, title_native FROM entries ORDER BY {order}"):
        for title in (row["title"], row["title_native"]):
            if title and letters(title):
                works.setdefault(letters(title), row["id"])
    return works


async def harvest(
    conn: sqlite3.Connection,
    client: httpx.AsyncClient,
    *,
    clock: Clock,
    limit: Optional[int] = None,
    log: Callable[[str], None] = print,
    recent: bool = False,
    upcoming: bool = False,
) -> HarvestResult:
    """Replaces the coming rows. Every mode does the same; a failed request leaves the table as it was."""
    result = HarvestResult(source=SOURCE)
    pacer = Pacer(REQUEST_INTERVAL, clock)
    programs: dict[str, dict[str, Any]] = {}
    try:
        answer = await request_with_retry(client, "GET", f"{SITE}/robots.txt", clock=clock, pacer=pacer, log=log)
        robots = RobotFileParser()
        robots.parse(answer.text.splitlines() if answer.status_code == 200 else [])
        if not robots.can_fetch(USER_AGENT, f"{SITE}/search"):
            raise ValueError("robots.txt disallows /search")
        for query in QUERIES:
            answer = await request_with_retry(
                client, "GET", f"{SITE}/search", clock=clock, pacer=pacer, log=log, params={"keyword": query, "status": "reserved"}
            )
            if answer.status_code != 200:
                raise ValueError(f"HTTP {answer.status_code}")
            listed, total = parse_programs(answer.text)
            if total > len(listed):
                log(f"  {query}: only the next {len(listed)} of {total}")
            programs.update({str(p["nicoliveProgramId"]): p for p in listed})
        works = _works(conn)
        rows = [row for row in (to_row(p, works) for p in programs.values()) if row]
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        result.slices_error = 1
        result.errors.append(f"{type(exc).__name__}: {exc}")
        return result
    replace_coming(conn, SOURCE, clock.now(), rows[:limit])
    result.fetched = len(rows[:limit])
    result.slices_done = 1
    log(f"  {len(programs)} announced programmes, {result.fetched} runs")
    return result
