"""Advance-ticket harvester: 前売券・ムビチケ on the official sites of the films that have not opened yet.

Targets are the AniList films still to open (undated ones too: advance tickets often start before the day is set)
with an official site. Per site, with `pv`'s manners (robots.txt, one request per second per host, never above the
site's own path): the top page, then up to MAX_PAGES pages that look like the ticket page, the theater page or the
news, and the news articles whose link says 前売 / ムビチケ. `ticket_text` reads the pages; a ticket of another film on
the same site is dropped. Films that share a site share its one visit.

`limit` caps the number of sites, `only` the films (the collector's daily look at the must-watch ones);
`recent` and `upcoming` change nothing. How each film went is in `harvest_state` (source `ticket`).
"""

from __future__ import annotations

import asyncio
import hashlib
import html
import json
import re
import sqlite3
from dataclasses import dataclass, replace
from datetime import date
from typing import Callable, Collection, Optional
from urllib.parse import urljoin, urlparse

import httpx

from ...timeutil import JST
from .. import db
from ..runtime import USER_AGENT, Clock, HarvestResult
from ..ticket_text import TICKET_RE, Ticket, merge, of_film, read_page, same_ticket
from . import pv

SOURCE = "ticket"
MAX_PAGES = 7  # per site, the top page included

_TICKET_LINK_RE = re.compile(r"mvtk|ticket|チケット", re.IGNORECASE)
_THEATER_LINK_RE = re.compile(r"theater|劇場情報|上映劇場", re.IGNORECASE)
_NEWS_LINK_RE = re.compile(r"news|topics|information|ニュース|お知らせ|最新情報", re.IGNORECASE)


@dataclass(frozen=True)
class Film:
    id: str
    title: str
    opens: Optional[date]
    siblings: list[tuple[str, Optional[date]]]  # the other films on the same site or of the same work


def _host(url: Optional[str]) -> str:
    return urlparse(url or "").netloc.removeprefix("www.")


def _day(value: Optional[str], precision: Optional[str]) -> Optional[date]:
    return date.fromisoformat(value) if value and precision == "day" else None


def _targets(conn: sqlite3.Connection, today: date, only: Optional[Collection[str]] = None) -> dict[str, list[Film]]:
    """official site -> the coming films on it."""
    rows = conn.execute(
        "SELECT e.id, e.title, e.status, e.start_date, e.start_precision, e.extra, s.site, c.cluster_id FROM entries e "
        "LEFT JOIN pv_sites s ON s.entry_id = e.id LEFT JOIN clusters c ON c.entry_id = e.id "
        "WHERE e.source = 'anilist' AND e.kind = 'anime' AND e.format = 'MOVIE' ORDER BY e.popularity DESC, e.id"
    ).fetchall()
    sites = {r["id"]: json.loads(r["extra"] or "{}").get("officialSite") or r["site"] for r in rows}
    out: dict[str, list[Film]] = {}
    for row in rows:
        site, opens = sites[row["id"]], _day(row["start_date"], row["start_precision"])
        if row["status"] != "NOT_YET_RELEASED" or (opens and opens <= today) or (only is not None and row["id"] not in only):
            continue
        if not site or urlparse(site).scheme not in ("http", "https"):
            continue
        siblings = [
            (r["title"], _day(r["start_date"], r["start_precision"]))
            for r in rows
            if r["id"] != row["id"]
            and (_host(sites[r["id"]]) == _host(site) or (r["cluster_id"] and r["cluster_id"] == row["cluster_id"]))
        ]
        out.setdefault(site, []).append(Film(row["id"], row["title"], opens, siblings))
    return out


def _rank(path: str, text: str) -> Optional[int]:
    """How much a link looks like it leads to the tickets (0 first); None = not worth a visit."""
    if TICKET_RE.search(text):
        return 0
    for rank, pattern in enumerate((_TICKET_LINK_RE, _THEATER_LINK_RE, _NEWS_LINK_RE), start=1):
        if pattern.search(path) or pattern.search(text):
            return rank
    return None


class _Run(pv._Run):
    source = SOURCE

    async def pages(self, site: str) -> list[tuple[str, str]]:
        """(url, html) of the pages that may tell about tickets, the ticket and theater pages before the news."""
        top, robots = await self.top(site)
        if pv._above(str(top.url), site):
            return []
        queue: list[tuple[int, int, str]] = []
        seen = {site, str(top.url)}
        out: list[tuple[int, str, str]] = []

        def keep(rank: int, url: str, body: str) -> None:
            out.append((rank, url, body))
            for href, inner in pv._ANCHOR_RE.findall(body):
                link = urljoin(url, html.unescape(href).strip()).split("#")[0]
                parts = urlparse(link)
                if parts.netloc != urlparse(url).netloc or parts.scheme not in ("http", "https") or link in seen:
                    continue
                if pv._NOT_A_PAGE_RE.search(parts.path) or pv._above(link, site):
                    continue
                found = _rank(parts.path, html.unescape(pv._TAG_RE.sub("", inner)))
                # below the top page only a link naming the tickets is followed
                if found is None or (len(out) > 1 and found > 0) or not robots.can_fetch(USER_AGENT, link):
                    continue
                seen.add(link)
                queue.append((found, len(seen), link))

        keep(1, str(top.url), pv._decode(top))
        while queue and len(out) < MAX_PAGES:
            queue.sort()
            rank, _, url = queue.pop(0)
            try:
                response = await self.get(url)
            except httpx.HTTPError:
                continue
            if response.status_code < 400 and "html" in response.headers.get("content-type", "html"):
                # an article is told about once; the ticket page is kept up to date, so it names the ticket
                news = _NEWS_LINK_RE.search(urlparse(url).path)
                keep(9 if news else rank, str(response.url), pv._decode(response))
        return [(url, body) for _, url, body in sorted(out, key=lambda p: p[0])]

    async def visit_films(self, site: str, films: list[Film]) -> None:
        today = self.clock.now().astimezone(JST).date()
        try:
            pages = await self.pages(site)
        except (pv.Refused, httpx.HTTPError) as exc:
            if not isinstance(exc, pv.Refused):
                self.result.slices_error += 1
                self.result.errors.append(f"{films[0].id}: {exc}")
            for film in films:  # the tickets known so far stay
                db.mark_slice(self.conn, SOURCE, film.id, "error", message=str(exc))
            return
        found = merge([replace(t, page=url) for url, body in pages for t in read_page(body, today)])
        for film in films:
            count = self.save(film, found, {url for url, _ in pages}, today)
            self.result.fetched += count
            db.mark_slice(self.conn, SOURCE, film.id, "done", fetched=count)

    def save(self, film: Film, found: list[Ticket], pages: set[str], today: date) -> int:
        """Writes the film's tickets still to come or on sale. A row keeps its id when the same ticket is read again;
        one whose page was read again without it (moved, withdrawn, sold out) goes."""
        old = {
            row["id"]: row
            for row in self.conn.execute("SELECT * FROM film_tickets WHERE entry_id = ? ORDER BY found_at, id", (film.id,))
        }
        left = {key: _as_ticket(row) for key, row in old.items()}
        matches: dict[int, str] = {}
        for same in (same_ticket, _moved):  # every sure match first, so 第2弾 cannot take 第1弾's row and its mark
            for index, ticket in enumerate(found):
                key = next((k for k, t in left.items() if same(t, ticket)), None) if index not in matches else None
                if key:
                    matches[index] = key
                    del left[key]
        kept = 0
        for index, ticket in enumerate(found):
            match = matches.get(index)
            undated = not ticket.sale_from and not ticket.sale_until
            if (
                ticket.ended
                or (ticket.sale_until and ticket.sale_until < today.isoformat())
                or (undated and _NEWS_LINK_RE.search(urlparse(ticket.page).path))  # an event's stall, told once
                or not of_film(ticket, film.title, film.opens, film.siblings, today)
            ):
                if match:
                    self.conn.execute("DELETE FROM film_tickets WHERE id = ?", (match,))
                continue
            key = match or hashlib.sha1(
                "|".join(str(v) for v in (film.id, ticket.name, ticket.price, ticket.sale_from, ticket.bonus)).encode()
            ).hexdigest()[:12]
            self.conn.execute(
                "INSERT OR REPLACE INTO film_tickets (id, entry_id, name, price, sale_from, sale_from_time, sale_until, "
                "sale_until_time, has_bonus, bonus, limited, page, excerpt, found_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (key, film.id, ticket.name, ticket.price, ticket.sale_from, ticket.sale_from_time, ticket.sale_until,
                 ticket.sale_until_time, int(ticket.has_bonus), ticket.bonus, int(ticket.limited), ticket.page, ticket.excerpt,
                 old[match]["found_at"] if match else db.utc_now()),
            )
            kept += 1
        for key, ticket in left.items():
            if ticket.page in pages:
                self.conn.execute("DELETE FROM film_tickets WHERE id = ?", (key,))
        self.conn.commit()
        return kept

    async def hosts(self, sem: asyncio.Semaphore, sites: list[tuple[str, list[Film]]]) -> None:
        async with sem:
            for site, films in sites:
                try:
                    await self.visit_films(site, films)
                except Exception as exc:  # one site must not stop the others
                    self.conn.rollback()
                    self.result.slices_error += 1
                    self.result.errors.append(f"{films[0].id}: {type(exc).__name__}: {exc}")
                self.result.slices_done += 1


def _moved(old: Ticket, new: Ticket) -> bool:
    """The same heading on the same page with another date or price: the ticket changed, unless its bonus did too."""
    if (old.name, old.page, old.has_bonus) != (new.name, new.page, new.has_bonus):
        return False
    return not new.has_bonus or (new.bonus is not None and old.bonus == new.bonus) or (new.sale_from is not None and old.sale_from == new.sale_from)


def _as_ticket(row: sqlite3.Row) -> Ticket:
    return Ticket(
        name=row["name"], price=row["price"], sale_from=row["sale_from"], sale_from_time=row["sale_from_time"],
        sale_until=row["sale_until"], sale_until_time=row["sale_until_time"], has_bonus=bool(row["has_bonus"]),
        bonus=row["bonus"], limited=bool(row["limited"]), page=row["page"], excerpt=row["excerpt"],
    )


async def harvest(
    conn: sqlite3.Connection,
    client: httpx.AsyncClient,
    *,
    clock: Clock,
    limit: Optional[int] = None,
    log: Callable[[str], None] = print,
    recent: bool = False,
    upcoming: bool = False,
    only: Optional[Collection[str]] = None,
) -> HarvestResult:
    targets = list(_targets(conn, clock.now().astimezone(JST).date(), only).items())
    if limit is not None:
        targets = targets[:limit]
    by_host: dict[str, list[tuple[str, list[Film]]]] = {}
    for site, films in targets:
        by_host.setdefault(urlparse(site).netloc, []).append((site, films))
    run = _Run(conn, client, clock, log)
    log(f"ticket: {len(targets)} sites on {len(by_host)} hosts")
    sem = asyncio.Semaphore(pv.MAX_HOSTS)
    await asyncio.gather(*(run.hosts(sem, sites) for sites in by_host.values()))
    return run.result
