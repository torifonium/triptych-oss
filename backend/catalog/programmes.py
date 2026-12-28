"""What `tv_specials` says to someone in one prefecture: the stations of a programme that can be seen there."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Iterable, Mapping, Optional, Sequence

from . import stations
from .db import has_column
from .dto import SpecialProgramme, StationAiring

SAME_SEASON = ("title-year", "title-date")  # links between a しょぼいカレンダー row and the AniList season it is
SPECIAL_BEFORE_DAYS = 30  # a special shown this long before the first episode is about the coming season
_OLD_CHANNELS = re.compile(r" (?:\d\d:\d\d|ほか)")  # "TOKYO MX・BS11 19:00 ほか", before `airings` was kept


@dataclass(frozen=True)
class On:
    """A programme on one station, at the real JST time."""

    name: str
    start: datetime
    number: Optional[str] = None

    @property
    def day(self) -> str:
        """The broadcast day (it runs to 05:00 the next morning)."""
        return (self.start - timedelta(hours=5)).date().isoformat()

    @property
    def clock(self) -> str:
        """'24:30' for 00:30 the next day."""
        return f"{self.start.hour + (24 if self.start.hour < 5 else 0):02d}:{self.start:%M}"

    @property
    def text(self) -> str:
        return f"{self.name} {self.number}" if self.number else self.name

    def dto(self) -> StationAiring:
        return StationAiring(name=self.name, number=self.number, date=self.day, time=self.clock)


def airings(row: sqlite3.Row) -> Optional[list[On]]:
    """Every station of the programme. None for a run on the net and for a row written before they were kept."""
    if row["kind"] == "stream":
        return None
    stored = row["airings"] if "airings" in row.keys() else None
    if stored:
        return [On(name, datetime.fromisoformat(start)) for name, start in json.loads(stored)]
    if _OLD_CHANNELS.search(row["channels"]):
        return None
    start = datetime.fromisoformat(f"{row['date']} {row['time']}")  # put in by hand
    return [On(name, start) for name in row["channels"].split("・")]


def nearby(found: Iterable[On], area: str) -> list[On]:
    """The ones that can be seen in the area: what needs no contract first, then by time, then the terrestrial ones."""
    seen = [On(o.name, o.start, stations.number(o.name, area)) for o in found if stations.receives(o.name, area)]
    return sorted(seen, key=lambda o: (stations.is_pay(o.name), o.start, not (o.number or "").endswith("ch")))


def stations_text(on: Sequence[On], limit: int = 3) -> str:
    """'TOKYO MX 9ch・BS11 BS211 1/8 23:30': the day and the clock where they are not the first one's."""
    lead, parts = on[0], []
    for o in on[:limit]:
        day = f" {int(o.day[5:7])}/{int(o.day[8:])}" if o.day != lead.day else ""
        parts.append(o.text + day + (f" {o.clock}" if o.start != lead.start else ""))
    return "・".join(parts) + (" ほか" if len(on) > limit else "")


def _ready(conn: sqlite3.Connection) -> bool:
    return has_column(conn, "tv_specials", "paid")  # a catalog built before the table, or before the column


def first_airings(conn: sqlite3.Connection, entry_ids: Iterable[str], area: str) -> dict[str, list[StationAiring]]:
    """AniList entry -> the stations of the area that start the show. Known three weeks ahead at most."""
    if not _ready(conn):
        return {}
    ids = json.dumps(list(entry_ids))
    out: dict[str, list[StationAiring]] = {}
    for row in conn.execute(
        "SELECT mine.value AS anime, t.* FROM json_each(?) mine "
        f"JOIN tv_specials t ON t.kind = 'first' AND (t.entry_id = mine.value OR t.entry_id IN "
        f"(SELECT a_id FROM links WHERE b_id = mine.value AND method IN ({', '.join('?' * len(SAME_SEASON))}))) ORDER BY t.date DESC, t.time DESC",
        (ids, *SAME_SEASON),
    ):
        on = nearby(airings(row) or (), area)
        if on:
            out[row["anime"]] = [o.dto() for o in on]
    return out


def specials_before(conn: sqlite3.Connection, firsts: Mapping[str, Any], area: str, today: str) -> dict[str, list[SpecialProgramme]]:
    """AniList entry -> the specials of its work still to come before the first episode. `firsts`: entry -> its first broadcast."""
    if not _ready(conn):
        return {}
    dated = {entry_id: first for entry_id, first in firsts.items() if first and first.date >= today}
    out: dict[str, list[SpecialProgramme]] = {}
    for row in conn.execute(
        "SELECT mine.value AS anime, t.* FROM json_each(?) mine JOIN clusters m ON m.entry_id = mine.value "
        "JOIN clusters c ON c.cluster_id = m.cluster_id JOIN tv_specials t ON t.entry_id = c.entry_id AND t.kind = 'special' "
        "WHERE t.date >= ? ORDER BY t.date, t.time",
        (json.dumps(list(dated)), today),
    ):
        first, on = dated[row["anime"]], nearby(airings(row) or (), area)
        if not on:
            continue
        lead = on[0]
        ahead = (date.fromisoformat(first.date) - date.fromisoformat(lead.day)).days
        if (lead.day, lead.clock) < (first.date, first.time or "99") and ahead <= SPECIAL_BEFORE_DAYS and lead.day >= today:
            out.setdefault(row["anime"], []).append(SpecialProgramme(label=row["label"], stations=[o.dto() for o in on]))
    return out
