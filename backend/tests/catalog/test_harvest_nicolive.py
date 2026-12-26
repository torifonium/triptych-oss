"""Tests for the ニコニコ生放送 harvester (backend/catalog/harvest/nicolive.py). No live requests; made-up shows."""

from __future__ import annotations

import asyncio
import html
import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from backend.catalog import db
from backend.catalog.harvest import nicolive
from backend.tests.catalog.clock import FakeClock

NOW = datetime(2026, 12, 26, 3, 0, tzinfo=timezone.utc)  # 12:00 JST


def announced(ident: str, title: str, hours: float, *, channel: str = "", payment: bool = False) -> dict:
    return {"nicoliveProgramId": ident, "title": title, "beginTime": int(NOW.timestamp() + hours * 3600), "payment": payment, "socialGroup": {"name": channel}}


FOUND = {
    "話一挙放送": [
        announced("lv1", "「海の宿」全12話一挙放送", 6),
        announced("lv2", "空の宿 14～23話一挙放送", 30, payment=True),
        announced("lv3", "野球チーム 勝利試合 一挙放送", 7),
        announced("lv4", "山の宿 1～3話一挙放送", 8),
    ],
    "振り返り上映会": [
        announced("lv5", "#川の宿 1～11話振り返り上映会", 13, channel="川の宿"),  # 01:00, the next day
        announced("lv1", "「海の宿」全12話一挙放送", 6),
    ],
}


@pytest.fixture
def run(tmp_path: Path):
    conn = db.connect(tmp_path / "catalog.db")
    db.upsert_entries(conn, [
        db.Entry(source="ndl", external_id="1", kind="book", title="海の宿"),
        db.Entry(source="anilist", external_id="2", kind="anime", title="Umi no Yado", title_native="海の宿"),
        db.Entry(source="narou", external_id="3", kind="web-novel", title="川の宿"),
    ])
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=answer.robots)
        query = request.url.params["keyword"]
        asked.append(query)
        props = {"searchResult": {"statusData": {"reserved": {"programs": FOUND[query], "totalCount": len(FOUND[query])}}}}
        return httpx.Response(200, text=answer.page or f'<div data-props="{html.escape(json.dumps(props))}"></div>')

    answer.robots, answer.page = "User-Agent: *\nAllow: /\n", ""

    def go():
        async def main():
            async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
                return await nicolive.harvest(conn, client, clock=FakeClock(NOW), log=lambda _: None)
        return asyncio.run(main())

    go.conn, go.asked, go.answer = conn, asked, answer
    yield go
    conn.close()


def shown(conn):
    return [tuple(r) for r in conn.execute("SELECT id, date, time, title, label, entry_id, paid, url FROM tv_specials ORDER BY date, time")]


ROWS = [
    ("nicolive:lv1", "2026-12-26", "18:00", "海の宿", "第1〜12話 一挙放送", "anilist:2", 0, "https://live.nicovideo.jp/watch/lv1"),
    ("nicolive:lv5", "2026-12-27", "01:00", "#川の宿", "第1〜11話 一挙放送", "narou:3", 0, "https://live.nicovideo.jp/watch/lv5"),
    ("nicolive:lv2", "2026-12-27", "18:00", "空の宿", "第14〜23話 一挙放送", None, 1, "https://live.nicovideo.jp/watch/lv2"),
]


def test_runs_of_episodes_are_kept_with_their_work_and_whether_they_cost(run):
    result = run()
    assert (result.errors, result.fetched) == ([], 3)
    assert run.asked == ["話一挙放送", "振り返り上映会"]
    assert shown(run.conn) == ROWS


def test_the_rows_of_the_other_harvester_stay(run):
    with run.conn:
        run.conn.execute(
            "INSERT INTO tv_specials (id, kind, title, label, date, time, channels, found_at) VALUES ('syoboi:1', 'special', '町の宿', '特番', '2026-12-31', '08:00', 'TBS', '')"
        )
    run()
    run()
    assert [r[0] for r in shown(run.conn)] == [*(r[0] for r in ROWS), "syoboi:1"]


@pytest.mark.parametrize("change", [{"robots": "User-Agent: *\nDisallow: /search\n"}, {"page": "<html>メンテナンス中</html>"}])
def test_a_refusal_or_another_page_leaves_the_table_as_it_was(run, change):
    run()
    for name, value in change.items():
        setattr(run.answer, name, value)
    result = run()
    assert result.slices_error == 1 and result.errors
    assert shown(run.conn) == ROWS
