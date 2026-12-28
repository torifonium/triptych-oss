"""What the harvesters of `tv_specials` share (`special`, `nicolive`)."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any

from ...timeutil import JST
from .. import db

MIN_RUN = 4  # episodes back to back; two or three is an ordinary slot


def replace_coming(conn: sqlite3.Connection, origin: str, now: datetime, rows: list[dict[str, Any]]) -> None:
    """Puts `rows` in the place of the coming rows of `origin`; the past ones stay."""
    found_at = db.utc_now()
    with conn:
        conn.execute("DELETE FROM tv_specials WHERE origin = ? AND date || ' ' || time >= ?", (origin, f"{now.astimezone(JST):%Y-%m-%d %H:%M}"))
        conn.executemany(
            "INSERT OR REPLACE INTO tv_specials (id, entry_id, kind, title, label, date, time, channels, airings, url, paid, origin, found_at) "
            "VALUES (:id, :entry_id, :kind, :title, :label, :date, :time, :channels, :airings, :url, :paid, :origin, :found_at)",
            [{"paid": 0, "airings": None, **row, "origin": origin, "found_at": found_at} for row in rows],
        )
