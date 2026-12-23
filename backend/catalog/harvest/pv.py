"""PV harvester: YouTube videos linked from the official sites of the next two seasons' anime.

Targets are the AniList anime rows of the next and the after-next season (`timeutil.upcoming_seasons`,
JST). The site is `extra.officialSite`, else `pv_sites.site` (a hand-collected one). Per site: robots.txt,
the top page, then up to MAX_SUBPAGES same-host links that look like a video page, never one above the site's
own path (a site such as `kadokawa-animation.jp/lineup/<work>` sits in a company portal whose top and lists show
other works' videos; a top page redirected up there is treated as having none). One request per second
per host, at most MAX_HOSTS hosts at once (a host's sites are visited one after the other).

New video ids get their title and channel from YouTube's oEmbed; the kind comes from the title. Rows are
written with `origin='auto'` and a row with `origin='manual'` is never touched, except that a row of either
origin still without a title is asked again at the end of each run (title, channel, kind). `pv_sites` records how
each site went: ok (videos found) | none | robots (the top page is disallowed) | error (top page failed),
and `intro`: what the site says the story is (`intro_text`), from the top page or up to MAX_INTRO_PAGES story pages.

`limit` caps the number of sites; `recent` and `upcoming` change nothing (the targets are always the next two seasons).
"""

from __future__ import annotations

import asyncio
import codecs
import html
import json
import re
import sqlite3
from datetime import datetime
from typing import Callable, Optional
from urllib.parse import quote, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from ...timeutil import JST, upcoming_seasons
from .. import db
from ..intro_text import description, introduction
from ..runtime import USER_AGENT, Clock, HarvestResult, Pacer, request_with_retry

SOURCE = "pv"
MAX_HOSTS = 8
MAX_SUBPAGES = 3
MAX_INTRO_PAGES = 2
MAX_REDIRECTS = 3
OEMBED_URL = "https://www.youtube.com/oembed?format=json&url="

_VIDEO_ID_RES = (
    re.compile(
        r"(?:youtube(?:-nocookie)?\.com/(?:embed/|watch\?(?:[^\"'<>\s]*?&(?:amp;)?)?v=|shorts/|v/|live/)|youtu\.be/)"
        r"([A-Za-z0-9_-]{11})"
    ),
    re.compile(r"data-[a-z-]*(?:youtube|yt|movie|video)[a-z-]*\s*=\s*[\"']([A-Za-z0-9_-]{11})[\"']", re.IGNORECASE),
    re.compile(
        r"[\"']?(?:videoId|youtubeId|youtube_id|ytId|ytid|movieId|movie_id)[\"']?\s*[:=]\s*[\"']([A-Za-z0-9_-]{11})[\"']",
        re.IGNORECASE,
    ),
)
_VIDEO_LINK_RE = re.compile(r"movie|video|trailer|pv|special|ムービー|映像", re.IGNORECASE)
_INTRO_LINK_RE = re.compile(r"intro|story|about|outline|イントロ|ストーリー|あらすじ|作品紹介", re.IGNORECASE)
_ANCHOR_RE = re.compile(r"<a\b[^>]*?\bhref\s*=\s*[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
_META_CHARSET_RE = re.compile(rb"charset\s*=\s*[\"']?([A-Za-z0-9_-]+)", re.IGNORECASE)
_NOT_A_PAGE_RE = re.compile(r"\.(?:jpe?g|png|gif|webp|svg|pdf|zip|mp4|mp3)$", re.IGNORECASE)
_PV_RE = re.compile(r"PV|ＰＶ|ティザー|ティーザー|teaser|trailer|トレーラー|予告|特報|告知映像|プロモーション", re.IGNORECASE)
_CM_RE = re.compile(r"CM|ＣＭ", re.IGNORECASE)  # no word boundaries: 「TVシリーズCM」 counts
_OPED_RE = re.compile(r"ノンクレジット|ノンテロップ|オープニング|エンディング|(?<![A-Za-z])(?:OP|ED)(?![A-Za-z])", re.IGNORECASE)  # \b fails next to Japanese text


def video_kind(title: Optional[str]) -> str:
    if not title:
        return "other"
    if _PV_RE.search(title):
        return "PV"
    if _CM_RE.search(title):
        return "CM"
    if _OPED_RE.search(title):
        return "OP/ED"
    return "other"


def video_ids(text: str) -> list[str]:
    """YouTube ids in a page, first seen first."""
    text = html.unescape(text)
    found: dict[str, None] = {}
    for pattern in _VIDEO_ID_RES:
        for match in pattern.finditer(text):
            found.setdefault(match.group(1))
    return list(found)


def page_links(page: str, base: str, wanted: re.Pattern[str]) -> list[str]:
    """Same-host links of a page whose href or text matches `wanted`, in page order."""
    host = urlparse(base).netloc
    links: dict[str, None] = {}
    for href, inner in _ANCHOR_RE.findall(page):
        href = html.unescape(href).strip()
        text = html.unescape(_TAG_RE.sub("", inner))
        if not (wanted.search(href) or wanted.search(text)):
            continue
        url = urljoin(base, href).split("#")[0]
        parts = urlparse(url)
        if parts.scheme in ("http", "https") and parts.netloc == host and not _NOT_A_PAGE_RE.search(parts.path):
            links.setdefault(url)
    links.pop(base.split("#")[0], None)
    return list(links)


def _above(url: str, site: str) -> bool:
    """True when `url` is the host's root or a directory above `site`'s path (a portal's top or list page)."""
    # shortcut: a site path ending in a file name (index.html) would count its own root as above; none seen (2026-12)
    return urlparse(site).path.rstrip("/").startswith(urlparse(url).path.rstrip("/") + "/")


def _decode(response: httpx.Response) -> str:
    charset = response.charset_encoding
    if not charset:
        meta = _META_CHARSET_RE.search(response.content[:2048])
        charset = meta.group(1).decode("ascii") if meta else None
    try:
        codec = codecs.lookup(charset).name if charset else "utf-8"
    except LookupError:  # e.g. "none"
        codec = "utf-8"
    return response.content.decode(codec, errors="replace")


def _targets(conn: sqlite3.Connection, now: datetime) -> list[tuple[str, str]]:
    """(entry id, official site) of the next two seasons' anime that have a site."""
    out: list[tuple[str, str]] = []
    for year, season in upcoming_seasons(now.astimezone(JST).date()):
        rows = conn.execute(
            "SELECT e.id, e.extra, s.site FROM entries e LEFT JOIN pv_sites s ON s.entry_id = e.id "
            "WHERE e.source = 'anilist' AND e.kind = 'anime' AND e.season = ? AND e.season_year = ? "
            "ORDER BY e.popularity DESC, e.id",
            (season, year),
        ).fetchall()
        for row in rows:
            site = json.loads(row["extra"] or "{}").get("officialSite") or row["site"]
            if site and urlparse(site).scheme in ("http", "https"):
                out.append((row["id"], site))
    return out


class Refused(Exception):
    """robots.txt does not let us read the site."""


class _Run:
    source = SOURCE

    def __init__(self, conn: sqlite3.Connection, client: httpx.AsyncClient, clock: Clock, log: Callable[[str], None]):
        self.conn, self.client, self.clock, self.log = conn, client, clock, log
        self.result = HarvestResult(source=self.source)
        self.pacers: dict[str, Pacer] = {}
        self.oembed_pacer = Pacer(1.0, clock)
        self.oembed_lock = asyncio.Lock()
        self.titles: dict[str, tuple[Optional[str], Optional[str]]] = {}

    def pacer(self, host: str) -> Pacer:
        return self.pacers.setdefault(host, Pacer(1.0, self.clock))

    async def get(self, url: str, follow_redirects: bool = True) -> httpx.Response:
        return await request_with_retry(
            self.client, "GET", url, clock=self.clock, pacer=self.pacer(urlparse(url).netloc),
            retries=1, log=self.log, follow_redirects=follow_redirects,
        )

    async def robots(self, site: str) -> RobotFileParser:
        parts = urlparse(site)
        parser = RobotFileParser()
        try:
            response = await self.get(f"{parts.scheme}://{parts.netloc}/robots.txt")
            # RFC 9309: a 4xx robots.txt (403 included; S3/CloudFront answer 403 for a missing file) means no rules
            lines = _decode(response).splitlines() if response.status_code == 200 else []
            unreadable = response.status_code >= 500  # 5xx: assume complete disallow
        except httpx.HTTPError:
            lines, unreadable = [], True  # unreachable: assume complete disallow
        parser.parse(lines)
        if unreadable:
            parser.disallow_all = True
        parser.unreadable = unreadable  # type: ignore[attr-defined]
        return parser

    async def title_of(self, video_id: str) -> tuple[Optional[str], Optional[str]]:
        if video_id in self.titles:
            return self.titles[video_id]
        row = self.conn.execute(
            "SELECT title, channel FROM pv_videos WHERE video_id = ? AND title IS NOT NULL LIMIT 1", (video_id,)
        ).fetchone()
        found: tuple[Optional[str], Optional[str]] = (row["title"], row["channel"]) if row else (None, None)
        if not row:
            watch = quote(f"https://www.youtube.com/watch?v={video_id}", safe="")
            try:
                async with self.oembed_lock:  # one oEmbed request per second across hosts
                    response = await request_with_retry(
                        self.client, "GET", OEMBED_URL + watch, clock=self.clock, pacer=self.oembed_pacer,
                        retries=1, log=self.log,
                    )
                if response.status_code == 200:
                    data = response.json()
                    found = (data.get("title"), data.get("author_name"))
            except (httpx.HTTPError, ValueError):
                pass  # the title stays null; the next run asks again
        self.titles[video_id] = found
        return found

    def save_video(self, entry_id: str, video_id: str, page: str, title: Optional[str], channel: Optional[str]) -> None:
        old = self.conn.execute(
            "SELECT origin, found_at FROM pv_videos WHERE entry_id = ? AND video_id = ?", (entry_id, video_id)
        ).fetchone()
        if old and old["origin"] == "manual":
            return
        self.conn.execute(
            "INSERT OR REPLACE INTO pv_videos (entry_id, video_id, title, channel, kind, page, origin, found_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'auto', ?)",
            (entry_id, video_id, title, channel, video_kind(title), page, old["found_at"] if old else db.utc_now()),
        )

    @staticmethod
    def _robots_message(robots: RobotFileParser) -> str:
        return "robots.txt could not be read" if getattr(robots, "unreadable", False) else "disallowed by robots.txt"

    def save_site(self, entry_id: str, site: str, status: str, message: Optional[str] = None, intro: str = "") -> None:
        # an upsert keeps manual_at (import-pv's marker), and the introduction read before when this visit found none
        self.conn.execute(
            "INSERT INTO pv_sites (entry_id, site, status, checked_at, message, intro) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(entry_id) DO UPDATE SET site = excluded.site, status = excluded.status, "
            "checked_at = excluded.checked_at, message = excluded.message, intro = COALESCE(excluded.intro, pv_sites.intro)",
            (entry_id, site, status, db.utc_now(), message, intro or None),
        )
        self.conn.commit()

    async def top(self, site: str) -> tuple[httpx.Response, RobotFileParser]:
        """The site's top page, its robots.txt (and that of every host it redirects to) obeyed."""
        robots = await self.robots(site)
        if not robots.can_fetch(USER_AGENT, site):
            raise Refused(self._robots_message(robots))
        top = await self.get(site, follow_redirects=False)
        for _ in range(MAX_REDIRECTS):
            location = top.headers.get("location")
            if not (top.is_redirect and location):
                break
            nxt = urljoin(str(top.url), location)
            if urlparse(nxt).scheme not in ("http", "https"):
                raise httpx.HTTPError(f"redirect to {nxt}")
            if urlparse(nxt).netloc != urlparse(str(top.url)).netloc:
                robots = await self.robots(nxt)
                if not robots.can_fetch(USER_AGENT, nxt):
                    raise Refused(self._robots_message(robots))
            top = await self.get(nxt, follow_redirects=False)
        if top.is_redirect:
            raise httpx.HTTPError("too many redirects")
        if top.status_code >= 400:
            raise httpx.HTTPError(f"HTTP {top.status_code}")
        return top, robots

    async def visit(self, entry_id: str, site: str) -> None:
        try:
            top, robots = await self.top(site)
            if _above(str(top.url), site):
                return self.save_site(entry_id, site, "none", f"redirected to {top.url}")
        except Refused as exc:
            return self.save_site(entry_id, site, "robots", str(exc))
        except httpx.HTTPError as exc:
            self.result.slices_error += 1
            self.result.errors.append(f"{entry_id}: {exc}")
            return self.save_site(entry_id, site, "error", str(exc))
        top_text = _decode(top)
        found: dict[str, str] = {vid: site for vid in video_ids(top_text)}

        def allowed(wanted: re.Pattern[str]) -> list[str]:
            return [u for u in page_links(top_text, str(top.url), wanted) if robots.can_fetch(USER_AGENT, u) and not _above(u, site)]

        intro = introduction(top_text)
        videos = allowed(_VIDEO_LINK_RE)[:MAX_SUBPAGES]
        # the story's own page only when the top does not tell it
        for link in dict.fromkeys(videos + ([] if intro else allowed(_INTRO_LINK_RE)[:MAX_INTRO_PAGES])):
            try:
                sub = await self.get(link)
            except httpx.HTTPError:
                continue
            if sub.status_code < 400:
                text = _decode(sub)
                intro = intro or introduction(text)
                for vid in video_ids(text):
                    found.setdefault(vid, link)
        for vid, page in found.items():
            title, channel = await self.title_of(vid)
            self.save_video(entry_id, vid, page, title, channel)
        self.result.fetched += len(found)
        self.save_site(entry_id, site, "ok" if found else "none", intro=intro or description(top_text))

    async def fill_titles(self, now: datetime) -> None:
        """Asks oEmbed again for the next two seasons' rows still without a title: an earlier oEmbed failed,
        or a hand-collected row (never rewritten by `visit`) came without one. Only title, channel and kind change."""
        filled = 0
        for year, season in upcoming_seasons(now.astimezone(JST).date()):
            rows = self.conn.execute(
                "SELECT v.entry_id, v.video_id FROM pv_videos v JOIN entries e ON e.id = v.entry_id "
                "WHERE v.title IS NULL AND e.season = ? AND e.season_year = ?",
                (season, year),
            ).fetchall()
            for row in rows:
                title, channel = await self.title_of(row["video_id"])  # cached: no second ask within a run
                if title:
                    self.conn.execute(
                        "UPDATE pv_videos SET title = ?, channel = ?, kind = ? WHERE entry_id = ? AND video_id = ?",
                        (title, channel, video_kind(title), row["entry_id"], row["video_id"]),
                    )
                    filled += 1
        self.conn.commit()
        if filled:
            self.log(f"pv: {filled} missing titles filled")

    async def host_group(self, sem: asyncio.Semaphore, sites: list[tuple[str, str]]) -> None:
        async with sem:
            for entry_id, site in sites:
                try:
                    await self.visit(entry_id, site)
                except Exception as exc:  # one site must not stop the others
                    self.result.slices_error += 1
                    self.result.errors.append(f"{entry_id}: {type(exc).__name__}: {exc}")
                    self.save_site(entry_id, site, "error", f"{type(exc).__name__}: {exc}")
                self.result.slices_done += 1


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
    targets = _targets(conn, clock.now())
    if limit is not None:
        targets = targets[:limit]
    by_host: dict[str, list[tuple[str, str]]] = {}
    for entry_id, site in targets:
        by_host.setdefault(urlparse(site).netloc, []).append((entry_id, site))
    run = _Run(conn, client, clock, log)
    log(f"pv: {len(targets)} sites on {len(by_host)} hosts")
    sem = asyncio.Semaphore(MAX_HOSTS)
    await asyncio.gather(*(run.host_group(sem, sites) for sites in by_host.values()))
    await run.fill_titles(clock.now())
    conn.commit()
    return run.result
