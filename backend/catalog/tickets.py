"""Reads `film_tickets` for the API and the watch list."""

from __future__ import annotations

import sqlite3
from typing import Optional

from .dto import FilmTicket

_SQL = (
    "SELECT * FROM film_tickets WHERE (sale_until IS NULL OR sale_until >= ?) "
    "ORDER BY has_bonus DESC, sale_from IS NULL, sale_from, price, id"
)


def load(conn: sqlite3.Connection, today: str) -> dict[str, list[FilmTicket]]:
    """entry id -> its tickets not past their last day, the ones with a bonus first. Empty for an older catalog."""
    try:
        rows = conn.execute(_SQL, (today,)).fetchall()
    except sqlite3.OperationalError:  # built before the table existed
        return {}
    out: dict[str, list[FilmTicket]] = {}
    for row in rows:
        out.setdefault(row["entry_id"], []).append(
            FilmTicket(
                id=row["id"], name=row["name"], price=row["price"], saleFrom=row["sale_from"], saleFromTime=row["sale_from_time"],
                saleUntil=row["sale_until"], saleUntilTime=row["sale_until_time"], hasBonus=bool(row["has_bonus"]),
                bonus=row["bonus"], limited=bool(row["limited"]), page=_http(row["page"]), foundAt=row["found_at"],
            )
        )
    return out


def _http(url: Optional[str]) -> Optional[str]:
    return url if url and url.startswith(("http://", "https://")) else None
