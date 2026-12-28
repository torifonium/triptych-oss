"""`local/watch.db`: the must-watch list, what was reserved / cleared, which Mac notices went out.

A separate file from the catalog (the weekly catalog build writes that one). The directory is read at call time
so tests can point LOCAL_DIR elsewhere.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Optional

from ..catalog.db import utc_now
from ..catalog.stations import AREAS, DEFAULT_AREA
from .dto import DiscountUse, Theater

LOCAL_DIR = Path(__file__).resolve().parents[2] / "local"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS watch (
  entry_id    TEXT PRIMARY KEY,
  added_at    TEXT NOT NULL,
  reserved_at TEXT,
  cleared_at  TEXT
);
CREATE TABLE IF NOT EXISTS notices (
  entry_id TEXT NOT NULL,
  kind     TEXT NOT NULL,
  sent_at  TEXT NOT NULL,
  PRIMARY KEY (entry_id, kind)
);
CREATE TABLE IF NOT EXISTS ticket_marks (
  ticket_id TEXT PRIMARY KEY,
  entry_id  TEXT NOT NULL,
  mark      TEXT NOT NULL,
  marked_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def connect() -> sqlite3.Connection:
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(LOCAL_DIR / "watch.db")
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    return conn


def all_watch() -> dict[str, sqlite3.Row]:
    conn = connect()
    try:
        return {r["entry_id"]: r for r in conn.execute("SELECT * FROM watch")}
    finally:
        conn.close()


def get(entry_id: str) -> Optional[sqlite3.Row]:
    return all_watch().get(entry_id)


def add(entry_id: str) -> None:
    conn = connect()
    with conn:
        conn.execute("INSERT OR IGNORE INTO watch (entry_id, added_at) VALUES (?, ?)", (entry_id, utc_now()))
    conn.close()


def remove(entry_id: str) -> None:
    conn = connect()
    with conn:
        conn.execute("DELETE FROM watch WHERE entry_id = ?", (entry_id,))
        conn.execute("DELETE FROM notices WHERE entry_id = ?", (entry_id,))
        conn.execute("DELETE FROM ticket_marks WHERE entry_id = ?", (entry_id,))
    conn.close()


def set_flag(entry_id: str, column: str, on: bool) -> None:
    assert column in ("reserved_at", "cleared_at")
    conn = connect()
    with conn:
        conn.execute(f"UPDATE watch SET {column} = ? WHERE entry_id = ?", (utc_now() if on else None, entry_id))
    conn.close()


def ticket_marks() -> dict[str, str]:
    """ticket id -> bought | skipped."""
    conn = connect()
    try:
        return {r["ticket_id"]: r["mark"] for r in conn.execute("SELECT ticket_id, mark FROM ticket_marks")}
    finally:
        conn.close()


def mark_ticket(entry_id: str, ticket_id: str, mark: Optional[str]) -> None:
    conn = connect()
    with conn:
        if mark is None:
            conn.execute("DELETE FROM ticket_marks WHERE ticket_id = ?", (ticket_id,))
        else:
            conn.execute("INSERT OR REPLACE INTO ticket_marks VALUES (?, ?, ?, ?)", (ticket_id, entry_id, mark, utc_now()))
    conn.close()


def sent_notices() -> set[tuple[str, str]]:
    conn = connect()
    try:
        return {(r["entry_id"], r["kind"]) for r in conn.execute("SELECT entry_id, kind FROM notices")}
    finally:
        conn.close()


def record_notice(entry_id: str, kind: str) -> None:
    conn = connect()
    with conn:
        conn.execute("INSERT OR IGNORE INTO notices VALUES (?, ?, ?)", (entry_id, kind, utc_now()))
    conn.close()


def setting(key: str) -> Optional[str]:
    conn = connect()
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    finally:
        conn.close()
    return row["value"] if row else None


def set_setting(key: str, value: str) -> None:
    conn = connect()
    with conn:
        conn.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, value))
    conn.close()


def mac_notify() -> bool:
    return setting("mac_notify") != "0"


def set_mac_notify(on: bool) -> None:
    set_setting("mac_notify", "1" if on else "0")


def area() -> str:
    """The prefecture whose stations are shown."""
    saved = setting("area")
    return saved if saved in AREAS else DEFAULT_AREA


def set_area(name: str) -> None:
    set_setting("area", name)


def theaters() -> list[Theater]:
    return [Theater(**t) for t in json.loads(setting("theaters") or "[]")]


def set_theaters(theaters: list[Theater]) -> None:
    set_setting("theaters", json.dumps([t.model_dump() for t in theaters], ensure_ascii=False))


def discounts() -> list[str]:
    return json.loads(setting("discounts") or "[]")


def set_discounts(ids: list[str]) -> None:
    set_setting("discounts", json.dumps(ids))


def discount_uses() -> list[DiscountUse]:
    return [DiscountUse(**u) for u in json.loads(setting("discount_uses") or "[]")]


def set_discount_uses(uses: list[DiscountUse]) -> None:
    set_setting("discount_uses", json.dumps([u.model_dump() for u in uses]))
