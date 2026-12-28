"""When to reserve and when to clear: pure date / state functions (specs/watch-reminders/design.md).

Broadcast dates are in broadcast-day notation (a day runs to 05:00 the next morning, "24:30" is 00:30 the next day);
`moment()` turns one into the real JST clock for comparisons.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, time, timedelta
from typing import Any, Iterable, Mapping, Optional, Sequence

from ..catalog.dto import FilmTicket, SpecialProgramme, StationAiring
from ..timeutil import JST, jst_date_from_iso, today_jst
from .dto import FinalEpisode, Moment, NextEpisode, RelatedFilm, Theater, WatchItem, WatchReminder, WatchTicket

RESERVE_LEAD_DAYS = 7  # the recorder opens reservations a week before the broadcast
NOTIFY_HOUR = 20  # JST, when the Mac notices go out
MORNING_HOUR = 8  # a ticket on sale at an unwritten hour, and news the collector found at night
SALE_LEAD = timedelta(minutes=10)  # a limited bonus is gone soon after the sale opens
# With no theater registered: everyone's rule at TOHO (help.tohotheater.jp/faq/show/94), 109 (109cinemas.net/faq) and
# イオンシネマ (aeoncinema.com/service/onlineticket). Members' earlier times differ by chain.
USUAL_SEATS = Theater(name="-", daysBefore=2, opensAt="00:00")


def _day(value: Any, precision: Any = "day") -> Optional[date]:
    if not isinstance(value, str) or len(value) != 10 or precision not in ("day", None):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def is_film(row: dict[str, Any]) -> bool:
    return row.get("format") == "MOVIE"


def first_broadcast(row: dict[str, Any], stations: Sequence[StationAiring] = ()) -> Optional[Moment]:
    """The first episode's airing in the user's area. Before the programme table has it (three weeks ahead): AniList's
    next airing while it is still episode 1, else the start day. AniList's may be a stream's, or another region's.
    None for a film: it opens in theaters, there is nothing to record."""
    if is_film(row):
        return None
    if stations:
        return Moment(date=stations[0].date, time=stations[0].time)
    upcoming = (row.get("extra") or {}).get("nextAiringEpisode")
    if isinstance(upcoming, dict) and _day(upcoming.get("date")):
        episode = upcoming.get("episode")
        if row.get("status") == "NOT_YET_RELEASED" or (isinstance(episode, int) and episode <= 1):
            return Moment(date=upcoming["date"], time=upcoming.get("time"))
    if _day(row.get("start_date"), row.get("start_precision")):
        return Moment(date=row["start_date"])
    return None


def reserve_from(first: Optional[Moment]) -> Optional[str]:
    """The first day the recorder takes the reservation: a week before the first broadcast's day."""
    day = _day(first.date) if first else None
    return (day - timedelta(days=RESERVE_LEAD_DAYS)).isoformat() if day else None


def final_episode(row: dict[str, Any]) -> Optional[FinalEpisode]:
    """The last episode's day: the end date of a finished show, else projected weekly from the next airing."""
    if is_film(row):
        return None
    total = row.get("episodes")
    total = total if isinstance(total, int) and not isinstance(total, bool) and total > 0 else None
    if row.get("status") == "FINISHED" and _day(row.get("end_date"), row.get("end_precision")):
        return FinalEpisode(date=row["end_date"], episode=total)
    upcoming = (row.get("extra") or {}).get("nextAiringEpisode")
    if total and isinstance(upcoming, dict):
        episode, start = upcoming.get("episode"), _day(upcoming.get("date"))
        if isinstance(episode, int) and not isinstance(episode, bool) and start and episode <= total:
            return FinalEpisode(date=(start + timedelta(weeks=total - episode)).isoformat(), episode=total, estimated=True)
    return None


def next_episode(row: dict[str, Any]) -> Optional[NextEpisode]:
    upcoming = (row.get("extra") or {}).get("nextAiringEpisode")
    if is_film(row) or row.get("status") == "FINISHED" or not isinstance(upcoming, dict):
        return None
    episode = upcoming.get("episode")
    if not _day(upcoming.get("date")) or not isinstance(episode, int) or isinstance(episode, bool):
        return None
    return NextEpisode(date=upcoming["date"], time=upcoming.get("time"), episode=episode)


def moment(day: str, clock: Optional[str]) -> datetime:
    """Broadcast day + 'HH:MM' (24:30 allowed) as the real JST time. No clock: the end of that day."""
    hours, minutes = 24, 0
    if clock and len(clock.split(":")) == 2:
        try:
            hours, minutes = (int(part) for part in clock.split(":"))
        except ValueError:
            pass
    return datetime.combine(date.fromisoformat(day), time(0), tzinfo=JST) + timedelta(hours=hours, minutes=minutes)


def _at_notify_hour(day: date) -> datetime:
    return datetime.combine(day, time(NOTIFY_HOUR), tzinfo=JST)


def _state(done: bool, start: str, today: str) -> str:
    return "done" if done else "due" if today >= start else "upcoming"


def _last_day(ticket: FilmTicket, opens: Optional[str]) -> Optional[Moment]:
    """The last day the ticket can be bought: as written, and never after the eve of the opening."""
    eve = (date.fromisoformat(opens) - timedelta(days=1)).isoformat() if opens else None
    if ticket.saleUntil and (eve is None or ticket.saleUntil <= eve):
        return Moment(date=ticket.saleUntil, time=ticket.saleUntilTime)
    return Moment(date=eve) if eve else None


def film_reminders(
    tickets: Iterable[WatchTicket], opens: Optional[str], seat_done: bool, theaters: Sequence[Theater], today: str
) -> list[WatchReminder]:
    """Advance tickets (one reminder per kind of ticket) and the day seats can be reserved."""
    tickets = list(tickets)
    out: list[WatchReminder] = []
    bought = any(t.mark == "bought" for t in tickets)
    for ticket in tickets:
        last = _last_day(ticket, opens)
        if last and last.date < today:
            continue
        # one ticket is enough to see the film: after it, only the ones with a bonus are worth telling
        done = ticket.mark is not None or (bought and not ticket.hasBonus)
        start = ticket.saleFrom or jst_date_from_iso(ticket.foundAt) or today
        out.append(
            WatchReminder(kind="ticket", state=_state(done, start, today), **{"from": start}, fromTime=ticket.saleFromTime,
                          until=last, ticketId=ticket.id, quiet=not ticket.hasBonus)
        )
    if opens and today <= opens:
        for theater in theaters or (USUAL_SEATS,):
            day = (date.fromisoformat(opens) - timedelta(days=theater.daysBefore)).isoformat()
            out.append(
                WatchReminder(kind="seat", state=_state(seat_done, day, today), **{"from": day}, fromTime=theater.opensAt,
                              until=Moment(date=opens), theater=theater.name if theaters else None)
            )
    return out


def build_item(
    row: dict[str, Any],
    watch: sqlite3.Row,
    today: Optional[str] = None,
    *,
    tickets: Iterable[FilmTicket] = (),
    marks: Mapping[str, str] = {},
    theaters: Sequence[Theater] = (),
    stations: Sequence[StationAiring] = (),
    specials: Sequence[SpecialProgramme] = (),
) -> WatchItem:
    """A watch-list entry from its catalog row (row_to_dict), its `watch` row and, for a film, its advance tickets."""
    today = today or today_jst()
    opens = row["start_date"] if is_film(row) and _day(row.get("start_date"), row.get("start_precision")) else None
    marked = [WatchTicket(**t.model_dump(), mark=marks.get(t.id)) for t in tickets]
    first, final = first_broadcast(row, stations), final_episode(row)
    start = reserve_from(first)
    reminders: list[WatchReminder] = []
    if first and start:
        reminders.append(
            WatchReminder(kind="reserve", state=_state(bool(watch["reserved_at"]), start, today), **{"from": start}, until=first)
        )
    if final:
        after = (date.fromisoformat(final.date) + timedelta(days=1)).isoformat()
        reminders.append(WatchReminder(kind="clear", state=_state(bool(watch["cleared_at"]), after, today), **{"from": after}))
    if is_film(row):
        reminders = film_reminders(marked, opens, bool(watch["reserved_at"]), theaters, today)
    return WatchItem(
        entryId=row["id"],
        clusterId=row.get("cluster_id"),
        title=row["title"],
        cover=row.get("cover"),
        firstBroadcast=first,
        stations=[] if is_film(row) else list(stations),
        specials=list(specials),
        reserveFrom=start,
        finalEpisode=final,
        episodes=row.get("episodes"),
        film=is_film(row),
        releaseDate=opens,
        nextEpisode=next_episode(row),
        reservedAt=watch["reserved_at"],
        clearedAt=watch["cleared_at"],
        tickets=marked,
        reminders=reminders,
    )


def _ticket_notice(reminder: WatchReminder, written: bool, now: datetime) -> Optional[str]:
    """`written`: the site gives the sale day (else `from` is the day the ticket was found)."""
    start = date.fromisoformat(reminder.from_)
    if written and reminder.fromTime:
        sale = moment(reminder.from_, reminder.fromTime)
        told = sale - SALE_LEAD
    else:
        sale = told = datetime.combine(start, time(MORNING_HOUR), tzinfo=JST)
    if not written:
        # its own kind: the sale itself is still to be told when the site gives the day
        return "ticket-found" if now >= told and now.hour >= MORNING_HOUR else None
    if now < told:
        return "ticket-eve" if written and now >= _at_notify_hour(start - timedelta(days=1)) else None
    if reminder.until:
        if now >= moment(reminder.until.date, reminder.until.time):
            return None
        last = _at_notify_hour(date.fromisoformat(reminder.until.date) - timedelta(days=1))
        if now >= last and told < last:  # a one-day sale is told as it opens
            return "ticket-last"
    awake = now.hour >= MORNING_HOUR or now < sale + timedelta(hours=1)  # a sale may open at 0:00
    return "ticket-open" if awake else None


def due_notices(item: WatchItem, now: datetime) -> list[str]:
    """Mac notices whose time has come and still apply; the caller drops the ones already sent.

    20:00 JST for the recordings. An advance ticket with a bonus: 20:00 the evening before, again as the sale opens,
    and the evening before its last day ("ticket-open:<ticket id>"). Seats: just before they can be reserved."""
    now = now.astimezone(JST)
    out: list[str] = []
    if item.firstBroadcast and item.reserveFrom and not item.reservedAt:
        deadline = moment(item.firstBroadcast.date, item.firstBroadcast.time)
        day = date.fromisoformat(item.firstBroadcast.date)
        if now < deadline:
            if now >= _at_notify_hour(day - timedelta(days=1)):
                out.append("reserve-last")  # also covers a list that was joined late: no point in "opened" then
            elif now >= _at_notify_hour(date.fromisoformat(item.reserveFrom)):
                out.append("reserve-open")
    if item.finalEpisode and not item.clearedAt:
        if now >= _at_notify_hour(date.fromisoformat(item.finalEpisode.date) + timedelta(days=1)):
            out.append("clear")
    written = {t.id for t in item.tickets if t.saleFrom}
    for reminder in item.reminders:
        if reminder.state == "done" or reminder.quiet:
            continue
        if reminder.kind == "ticket":
            kind = _ticket_notice(reminder, reminder.ticketId in written, now)
            if kind:
                out.append(f"{kind}:{reminder.ticketId}")
        elif reminder.kind == "seat" and reminder.until:
            opens = moment(reminder.from_, reminder.fromTime)
            tell = opens - SALE_LEAD if reminder.fromTime != "00:00" else _at_notify_hour(opens.date() - timedelta(days=1))
            if tell <= now < moment(reminder.until.date, None):
                out.append(f"seat-open:{reminder.theater}" if reminder.theater else "seat-open")
    return out


def load_items(today: Optional[str] = None) -> list[WatchItem]:
    """The watch list joined with the catalog (entries that left the catalog are skipped), due ones first."""
    from . import store
    from ..api.catalog import _open
    from ..catalog import db, programmes
    from ..catalog import tickets as film_tickets

    watched = store.all_watch()
    if not watched:
        return []
    today = today or today_jst()
    ticket_marks, theaters = store.ticket_marks(), store.theaters()
    with _open() as conn:
        marks = ", ".join("?" * len(watched))
        rows = conn.execute(
            f"SELECT e.*, c.cluster_id FROM entries e LEFT JOIN clusters c ON c.entry_id = e.id WHERE e.id IN ({marks})",
            list(watched),
        ).fetchall()
        tickets = film_tickets.load(conn, today)
        area = store.area()
        on_air = programmes.first_airings(conn, watched, area)
        firsts = {r["id"]: first_broadcast(db.row_to_dict(r), on_air.get(r["id"], ())) for r in rows}
        specials = programmes.specials_before(conn, firsts, area, today)
    items = [
        build_item(
            db.row_to_dict(r), watched[r["id"]], today, tickets=tickets.get(r["id"], ()), marks=ticket_marks, theaters=theaters,
            stations=on_air.get(r["id"], ()), specials=specials.get(r["id"], ()),
        )
        for r in rows
    ]
    items.sort(key=lambda i: (not any(r.state == "due" and not r.quiet for r in i.reminders), min((r.from_ for r in i.reminders), default="9999"), i.entryId))
    return items


def related_films(entry_ids: Iterable[str], today: Optional[str] = None) -> list[RelatedFilm]:
    """The films still to open of the works these entries belong to (same work, or an AniList relation), not watched yet."""
    from . import store
    from ..api.catalog import _open
    from ..catalog import db
    from ..catalog import tickets as film_tickets

    today, watched = today or today_jst(), set(store.all_watch())
    ids = json.dumps(sorted(watched | set(entry_ids)))
    with _open() as conn:
        rows = conn.execute(
            "WITH mine AS (SELECT value AS id FROM json_each(?)) "
            "SELECT e.*, c.cluster_id FROM entries e LEFT JOIN clusters c ON c.entry_id = e.id "
            "WHERE e.source = 'anilist' AND e.kind = 'anime' AND e.format = 'MOVIE' AND e.status = 'NOT_YET_RELEASED' AND ("
            "c.cluster_id IN (SELECT cluster_id FROM clusters WHERE entry_id IN (SELECT id FROM mine)) "
            "OR e.id IN (SELECT to_id FROM relations WHERE from_id IN (SELECT id FROM mine)) "
            "OR e.id IN (SELECT from_id FROM relations WHERE to_id IN (SELECT id FROM mine))) "
            "ORDER BY e.start_date IS NULL, e.start_date, e.popularity DESC, e.id",
            (ids,),
        ).fetchall()
        tickets = film_tickets.load(conn, today)
    out: list[RelatedFilm] = []
    for row in map(db.row_to_dict, rows):
        opens = _day(row["start_date"], row["start_precision"])
        if row["id"] in watched or (opens and opens.isoformat() < today):
            continue
        out.append(
            RelatedFilm(entryId=row["id"], clusterId=row["cluster_id"], title=row["title"], cover=row["cover"],
                        releaseDate=row["start_date"], releasePrecision=row["start_precision"], tickets=tickets.get(row["id"], []))
        )
    return out
