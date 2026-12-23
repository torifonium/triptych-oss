"""Wikipedia harvester (`backend.catalog.harvest.wikipedia`). No network: httpx.MockTransport and a fake clock."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from urllib.parse import parse_qs

import httpx
import pytest

from backend.catalog import db
from backend.catalog.harvest import wikipedia as W
from backend.catalog.link import run_link

from .clock import FakeClock


class Clock(FakeClock):
    start = datetime(2026, 12, 23, 3, 0, tzinfo=timezone.utc)

    def now(self) -> datetime:
        return self.start + timedelta(seconds=self.elapsed)


class Wiki:
    """ids: property -> {id: article}; pages: article -> extract; redirects: title -> article."""

    def __init__(self, ids=None, pages=None, redirects=None, lists=(), broken=()):
        self.ids, self.pages, self.redirects = ids or {}, pages or {}, redirects or {}
        self.lists, self.broken = lists, broken
        self.asked: list[list[str]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        if request.url.host == "query.wikidata.org":
            prop = next(p for p, *_ in W.ID_PROPERTIES if f"wdt:{p} " in form["query"])
            rows = [{"id": {"value": i}, "name": {"value": n}} for i, n in self.ids.get(prop, {}).items()]
            return httpx.Response(200, json={"results": {"bindings": rows}})
        titles = form["titles"].split("|")
        self.asked.append(titles)
        assert form["exintro"] == "1" and len(titles) <= W.BATCH
        if set(titles) & set(self.broken):
            return httpx.Response(200, json={"error": {"code": "internal"}})
        pages = []
        for title in {self.redirects.get(t, t) for t in titles}:
            page = {"title": title, "extract": self.pages[title]} if title in self.pages else {"title": title, "missing": True}
            pages.append({**page, "pageprops": {"disambiguation": ""}} if title in self.lists else page)
        moved = [{"from": t, "to": self.redirects[t]} for t in titles if t in self.redirects]
        return httpx.Response(200, json={"query": {"redirects": moved, "pages": pages}})


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "catalog.db")
    yield c
    c.close()


def add(conn, i: int, kind: str, title: str, **fields) -> None:
    db.upsert_entry(conn, db.Entry(source="anilist", external_id=str(i), kind=kind, title=title, **fields))
    conn.commit()


async def run(conn, wiki: Wiki, clock=None, **kw):
    async with httpx.AsyncClient(transport=httpx.MockTransport(wiki)) as client:
        return await W.harvest(conn, client, clock=clock or Clock(), log=lambda m: None, **kw)


def leads(conn) -> dict[str, tuple[str | None, str | None]]:
    return {r["entry_id"]: (r["title"], r["lead"]) for r in conn.execute("SELECT * FROM wiki")}


async def test_openings_of_the_articles_wikidata_ties_by_either_id(conn):
    add(conn, 1, "anime", "甲", extra={"idMal": 11})
    add(conn, 2, "manga", "甲", extra={"idMal": 22})
    add(conn, 22, "anime", "別物")  # a manga's MyAnimeList id does not name an anime
    wiki = Wiki(ids={"P8729": {"1": "甲 (漫画)"}, "P4087": {"22": "甲 (漫画)"}}, pages={"甲 (漫画)": "『甲』は見本の漫画。\n\n\n二段落目。"})
    result = await run(conn, wiki)
    assert leads(conn) == {"anilist:1": ("甲 (漫画)", "『甲』は見本の漫画。\n二段落目。"), "anilist:2": ("甲 (漫画)", "『甲』は見本の漫画。\n二段落目。")}
    assert wiki.asked == [["甲 (漫画)"]] and (result.fetched, result.slices_error) == (2, 0)


async def test_a_known_work_is_looked_up_by_title_and_checked_by_author_or_year(conn):
    add(conn, 1, "manga", "拳の人", popularity=90000, creators=["見本 太郎"], start_date="2012-06-14")
    add(conn, 2, "anime", "同名の駅 第2期", popularity=5000, start_date="2019-04-01")  # the article is about a station
    add(conn, 3, "anime", "年で分かる", popularity=5000, start_date="2019-04-01")
    add(conn, 4, "manga", "誰も知らない", popularity=10)
    add(conn, 5, "anime", "来期の新作", popularity=10, season="WINTER", season_year=2027, start_date="2027-01-08")
    run_link(conn, today=date(2026, 12, 23))
    wiki = Wiki(redirects={"拳の人": "拳の人 (漫画)"}, pages={
        "拳の人 (漫画)": "『拳の人』は、見本太郎による漫画。", "同名の駅": "同名の駅は、2019年に開業した駅。",
        "年で分かる": "『年で分かる』は、2019年4月から放送されたテレビアニメ。",
    })
    await run(conn, wiki)
    assert leads(conn) == {
        "anilist:1": ("拳の人 (漫画)", "『拳の人』は、見本太郎による漫画。"),
        "anilist:2": (None, None), "anilist:3": ("年で分かる", "『年で分かる』は、2019年4月から放送されたテレビアニメ。"),
        "anilist:5": (None, None),
    }
    assert "誰も知らない" not in wiki.asked[0] and "同名の駅" in wiki.asked[0]


async def test_the_authors_own_article_is_not_the_works(conn):
    add(conn, 1, "novel", "宿の幸福", popularity=9000, creators=["見本 太郎"])
    add(conn, 2, "manga", "宿の不幸", popularity=9000, creators=["花子手本"])  # given name first
    wiki = Wiki(ids={"P8731": {"1": "宿の幸福", "2": "宿の不幸"}}, redirects={"宿の幸福": "見本太郎", "宿の不幸": "手本花子"},
                pages={"見本太郎": "見本 太郎は、日本の小説家。", "手本花子": "手本 花子は、日本の漫画家。"})
    await run(conn, wiki)
    assert leads(conn) == {"anilist:1": (None, None), "anilist:2": (None, None)}


async def test_a_list_of_namesakes_is_not_an_article_and_a_failed_batch_is_asked_again(conn):
    add(conn, 1, "manga", "同名", popularity=9000, creators=["甲"])
    add(conn, 2, "manga", "こわれ", popularity=10)
    wiki = Wiki(ids={"P8731": {"1": "同名", "2": "こわれ"}}, pages={"同名": "同名は、次のものを指す。", "こわれ": "x"}, lists=["同名"], broken=["こわれ"])
    result = await run(conn, wiki)
    assert leads(conn) == {} and result.slices_error == 1  # both were in the failed batch
    wiki.broken = ()
    await run(conn, wiki)
    assert leads(conn) == {"anilist:1": (None, None), "anilist:2": ("こわれ", "x")}


async def test_fresh_rows_are_left_alone_until_they_are_old(conn):
    add(conn, 1, "manga", "甲")
    wiki = Wiki(ids={"P8731": {"1": "甲"}}, pages={"甲": "古い冒頭"})
    clock = Clock()
    await run(conn, wiki, clock)
    wiki.pages["甲"] = "新しい冒頭"
    await run(conn, wiki, clock, recent=True)
    assert leads(conn)["anilist:1"][1] == "古い冒頭" and len(wiki.asked) == 1
    clock.elapsed += (W.REFRESH_DAYS + 1) * 86400
    await run(conn, wiki, clock, recent=True)
    assert leads(conn)["anilist:1"][1] == "新しい冒頭"


async def test_without_anilist_rows_nothing_is_requested(conn):
    result = await run(conn, lambda request: pytest.fail("no request expected"))
    assert result.fetched == 0


def test_the_opening_stops_at_a_paragraph_before_the_limit():
    assert W._opening("一" * 400 + "\n" + "二" * 400) == "一" * 400
    assert len(W._opening("長" * 5000)) == W.MAX_LEAD
