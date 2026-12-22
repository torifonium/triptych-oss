"""Advance-ticket harvester. No network: the fake site and clock of the PV tests (today is 2026-12-07 JST)."""

from __future__ import annotations

import httpx
import pytest

from backend.catalog import db
from backend.catalog.harvest import ticket as H

from .test_harvest_pv import Clock, Web, conn  # noqa: F401  (fixture re-used)

SITE = "https://film.example/"
TICKET = "https://film.example/ticket/"
CARD = "<h2>ムビチケカード</h2><p>価格：1,600円</p><p>発売日：12月11日(金)</p><p>特典：クリアファイル</p>"


def add_film(conn, i=1, site=SITE, opens="2027-03-05", status="NOT_YET_RELEASED", title="劇場版 作品"):
    db.upsert_entry(conn, db.Entry(source="anilist", external_id=str(i), kind="anime", format="MOVIE", title=title, status=status,
                                   start_date=opens, start_precision="day" if opens else None, extra={"officialSite": site} if site else {}))
    conn.commit()


async def run(conn, web, **kw):
    async with httpx.AsyncClient(transport=httpx.MockTransport(web)) as client:
        return await H.harvest(conn, client, clock=Clock(), log=lambda m: None, **kw)


def rows(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM film_tickets ORDER BY entry_id, sale_from, price")]


async def test_the_ticket_page_of_a_coming_film(conn):
    add_film(conn)
    add_film(conn, 2, "https://open.example/", opens="2026-12-01")  # already open
    add_film(conn, 3, "https://done.example/", status="FINISHED")
    web = Web({SITE: f'<a href="/ticket/">TICKET</a><a href="/story/">STORY</a>', TICKET: CARD})
    result = await run(conn, web)
    [row] = rows(conn)
    assert (row["entry_id"], row["price"], row["sale_from"], row["bonus"], row["page"]) == ("anilist:1", 1600, "2026-12-11", "クリアファイル", TICKET)
    assert result.fetched == 1 and not any("open.example" in u or "done.example" in u or "/story/" in u for u in web.urls)
    assert db.slice_status(conn, "ticket", "anilist:1")["status"] == "done"


async def test_a_news_article_is_reached_through_the_list_and_only_if_it_names_the_tickets(conn):
    add_film(conn)
    web = Web({SITE: '<a href="/news/">NEWS</a>', f"{SITE}news/": '<a href="/news/1">前売券の発売が決定！</a><a href="/news/2">主題歌が決定！</a>',
               f"{SITE}news/1": CARD, f"{SITE}news/2": "x"})
    await run(conn, web)
    assert [r["page"] for r in rows(conn)] == [f"{SITE}news/1"] and f"{SITE}news/2" not in web.urls


async def test_the_id_stays_and_a_ticket_gone_from_its_page_goes(conn):
    add_film(conn)
    pages = {SITE: '<a href="/ticket/">TICKET</a>', TICKET: CARD}
    await run(conn, Web(pages))
    [before] = rows(conn)
    await run(conn, Web({**pages, TICKET: CARD.replace("クリアファイル", "クリアファイル（A4）")}))
    [after] = rows(conn)
    assert after["id"] == before["id"] and after["bonus"] == "クリアファイル（A4）" and after["found_at"] == before["found_at"]
    await run(conn, Web({**pages, TICKET: CARD.replace("ムビチケカード", "ムビチケカード ※販売終了")}))
    assert rows(conn) == []


SECOND = "<h2>ムビチケカード</h2><p>価格：1,600円</p><p>発売日：1月22日(金)</p><p>特典：アクリルスタンド</p>"


async def test_a_second_ticket_never_takes_the_row_of_the_first(conn):
    """第2弾 under the same heading: the mark 「買った」 hangs on the row's id."""
    add_film(conn)
    pages = {SITE: '<a href="/ticket/">TICKET</a>', TICKET: CARD}
    await run(conn, Web(pages))
    [first] = rows(conn)
    for _ in range(2):  # listed above the first, and again on the next run
        await run(conn, Web({**pages, TICKET: SECOND + CARD}))
        one, two = rows(conn)
        assert (one["id"], one["bonus"], two["bonus"]) == (first["id"], "クリアファイル", "アクリルスタンド") and two["id"] != first["id"]
    await run(conn, Web({**pages, TICKET: SECOND}))  # the first is gone from the page
    assert [r["id"] for r in rows(conn)] == [two["id"]]


async def test_a_moved_sale_keeps_the_row(conn):
    add_film(conn)
    pages = {SITE: '<a href="/ticket/">TICKET</a>', TICKET: CARD}
    await run(conn, Web(pages))
    [before] = rows(conn)
    await run(conn, Web({**pages, TICKET: CARD.replace("12月11日(金)", "12月18日(金)")}))
    [after] = rows(conn)
    assert (after["id"], after["sale_from"]) == (before["id"], "2026-12-18")


async def test_a_site_that_fails_keeps_the_known_tickets(conn):
    add_film(conn)
    await run(conn, Web({SITE: '<a href="/ticket/">TICKET</a>', TICKET: CARD}))
    await run(conn, Web({}))  # 404
    assert len(rows(conn)) == 1 and db.slice_status(conn, "ticket", "anilist:1")["status"] == "error"


async def test_robots_is_obeyed(conn):
    add_film(conn)
    web = Web({SITE: '<a href="/ticket/">TICKET</a>', TICKET: CARD}, robots={"film.example": "User-agent: *\nDisallow: /ticket/"})
    await run(conn, web)
    assert rows(conn) == [] and TICKET not in web.urls


async def test_only_limits_the_films(conn):
    add_film(conn)
    add_film(conn, 2, "https://two.example/")
    web = Web({})
    await run(conn, web, only={"anilist:2"})
    assert web.urls and all("two.example" in u for u in web.urls)


@pytest.mark.parametrize("stall", ["<h2>ムビチケカード</h2><p>料金：1,900円</p>"])
async def test_an_undated_ticket_counts_on_the_ticket_page_but_not_in_the_news(conn, stall):
    add_film(conn)
    await run(conn, Web({SITE: '<a href="/ticket/">TICKET</a>', TICKET: stall}))
    assert len(rows(conn)) == 1
    conn.execute("DELETE FROM film_tickets")
    await run(conn, Web({SITE: '<a href="/news/1">前売券</a>', f"{SITE}news/1": stall}))
    assert rows(conn) == []
