"""AniList writes some Japanese names given name first (「正太郎池波」, 「幸太郎 伊坂」). The books and the broadcast notes print
them as they are read: a name that is one of theirs in the other order is turned round. One they do print stays (「博史池畠」)."""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from typing import Any

from .text import normalize_title

_JAPANESE = re.compile(r"[ぁ-んァ-ヶ一-龠]")
_BETWEEN_NAMES = re.compile(r"、(?![^（(]*[）)])")  # not the comma of a note: 「A(幼少期、少年期)、B」
MIN_LENGTH = 3  # 「田中」 turned round is another name


def _printed(conn: sqlite3.Connection) -> dict[str, tuple[int, str]]:
    """normalized name -> (how often, as printed), of the broadcast notes and the books."""
    counts: Counter[str] = Counter()
    for (extra,) in conn.execute("SELECT extra FROM entries WHERE source = 'syoboi'"):
        notes = json.loads(extra)
        for _, names in (notes.get("staff") or []) + (notes.get("cast") or []):
            counts.update(re.sub(r"[（(].*$", "", name).strip() for name in _BETWEEN_NAMES.split(names))
    for (creators,) in conn.execute("SELECT creators FROM entries WHERE source = 'ndl'"):
        counts.update(json.loads(creators))
    printed: dict[str, tuple[int, str]] = {}
    for name, count in counts.items():
        key = normalize_title(name)
        printed[key] = max(printed.get(key, (0, "")), (count, name))
    return printed


def mend_names(conn: sqlite3.Connection) -> int:
    """Turns the names of the AniList rows round where the books or the broadcasts say so. Returns how many rows changed."""
    printed = _printed(conn)
    seen: dict[str, str] = {}

    def proper(name: str) -> str:
        if name not in seen:
            key = normalize_title(name)
            turned: list[tuple[int, str]] = []
            if len(key) >= MIN_LENGTH and key not in printed and _JAPANESE.search(key):
                turned = [printed[other] for at in range(1, len(key)) if (other := key[at:] + key[:at]) in printed]
            seen[name] = max(turned)[1] if turned else name
        return seen[name]

    changed: list[tuple[str, str, str]] = []
    for entry_id, creators, extra in conn.execute("SELECT id, creators, extra FROM entries WHERE source = 'anilist'"):
        authors = json.loads(creators)
        mended = [proper(name) for name in authors]
        facts: dict[str, Any] = json.loads(extra)
        people = {
            key: [[role, "、".join(proper(name) for name in names.split("、"))] for role, names in facts[key]]
            for key in ("staff", "cast") if facts.get(key)
        }
        if mended != authors or any(facts[key] != value for key, value in people.items()):
            changed.append((json.dumps(mended, ensure_ascii=False), json.dumps({**facts, **people}, ensure_ascii=False), entry_id))
    conn.executemany("UPDATE entries SET creators = ?, extra = ? WHERE id = ?", changed)
    conn.commit()
    return len(changed)
