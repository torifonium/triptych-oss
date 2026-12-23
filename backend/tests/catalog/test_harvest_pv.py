"""PV harvester (`backend.catalog.harvest.pv`). No network: httpx.MockTransport and a fake clock."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import httpx
import pytest

from backend.catalog import db
from backend.catalog.harvest import pv as P
from backend.timeutil import upcoming_seasons

from .clock import FakeClock


class Clock(FakeClock):
    def now(self) -> datetime:  # 2026-12-07 JST: next = 2027 WINTER, after = 2027 SPRING
        return datetime(2026, 12, 7, 3, 0, tzinfo=timezone.utc) + timedelta(seconds=self.elapsed)


VID1, VID2, VID3 = "AAAAAAAAAAA", "BBBBBBBBBBB", "CCCCCCCCCCC"
TITLES = {VID1: "TVアニメ「作品」PV第1弾", VID2: "TVシリーズCM", VID3: "ノンクレジットOP映像"}


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "catalog.db")
    yield c
    c.close()


def add_anime(conn, i: int, site: str | None, season="WINTER", year=2027) -> str:
    extra = {"officialSite": site} if site else {}
    db.upsert_entry(
        conn,
        db.Entry(source="anilist", external_id=str(i), kind="anime", title=f"作品{i}", season=season, season_year=year, extra=extra),
    )
    conn.commit()
    return f"anilist:{i}"


class Web:
    """pages: url -> html; robots: host -> text (missing = 404)."""

    def __init__(self, pages: dict[str, str], robots: dict[str, str] | None = None, oembed_fails: bool = False,
                 redirects: dict[str, str] | None = None, robots_status: dict[str, int] | None = None):
        self.pages, self.robots, self.oembed_fails = pages, robots or {}, oembed_fails
        self.redirects, self.robots_status = redirects or {}, robots_status or {}
        self.urls: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.urls.append(url)
        if request.url.path == "/robots.txt":
            if request.url.host in self.robots_status:
                return httpx.Response(self.robots_status[request.url.host])
            text = self.robots.get(request.url.host)
            return httpx.Response(200, text=text) if text is not None else httpx.Response(404)
        if request.url.host == "www.youtube.com" and request.url.path == "/oembed":
            if self.oembed_fails:
                return httpx.Response(500)
            vid = request.url.params["url"].split("v=")[1]
            return httpx.Response(200, json={"title": TITLES.get(vid, "x"), "author_name": "公式"})
        if url in self.redirects:
            return httpx.Response(302, headers={"location": self.redirects[url]})
        if url in self.pages:
            return httpx.Response(200, text=self.pages[url], headers={"content-type": "text/html; charset=utf-8"})
        return httpx.Response(404)


async def run(conn, web: Web, **kw):
    async with httpx.AsyncClient(transport=httpx.MockTransport(web)) as client:
        return await P.harvest(conn, client, clock=Clock(), log=lambda m: None, **kw)


def embed(vid: str) -> str:
    return f'<iframe src="https://www.youtube.com/embed/{vid}"></iframe>'


def site(conn, entry_id):
    return conn.execute("SELECT * FROM pv_sites WHERE entry_id = ?", (entry_id,)).fetchone()


def test_seasons_follow_the_jst_month():
    assert upcoming_seasons(date(2026, 12, 7)) == [(2027, "WINTER"), (2027, "SPRING")]
    assert upcoming_seasons(date(2027, 1, 1)) == [(2027, "SPRING"), (2027, "SUMMER")]
    assert upcoming_seasons(date(2027, 5, 1)) == [(2027, "SUMMER"), (2027, "FALL")]
    assert upcoming_seasons(date(2027, 8, 1)) == [(2027, "FALL"), (2028, "WINTER")]


async def test_videos_on_the_top_page(conn):
    eid = add_anime(conn, 1, "https://a.example/")
    web = Web({"https://a.example/": embed(VID1) + embed(VID2)})
    result = await run(conn, web)

    rows = {r["video_id"]: r for r in conn.execute("SELECT * FROM pv_videos WHERE entry_id = ?", (eid,))}
    assert set(rows) == {VID1, VID2}
    assert (rows[VID1]["kind"], rows[VID1]["origin"], rows[VID1]["channel"]) == ("PV", "auto", "公式")
    assert rows[VID2]["kind"] == "CM" and rows[VID2]["page"] == "https://a.example/"
    assert site(conn, eid)["status"] == "ok"
    assert (result.fetched, result.slices_done) == (2, 1)


async def test_videos_on_a_sub_page(conn):
    add_anime(conn, 1, "https://a.example/")
    top = '<a href="/movie/">MOVIE</a><a href="/news/">news</a><a href="https://other.example/movie">x</a>'
    web = Web({"https://a.example/": top, "https://a.example/movie/": embed(VID3)})
    await run(conn, web)

    row = conn.execute("SELECT * FROM pv_videos").fetchone()
    assert (row["video_id"], row["kind"], row["page"]) == (VID3, "OP/ED", "https://a.example/movie/")
    assert not any("news" in u or "other.example" in u for u in web.urls)


async def test_a_portal_page_never_climbs_to_the_portals_top_or_lists(conn):
    portal = add_anime(conn, 1, "https://p.example/lineup/work")
    top = '<a href="/">PV</a><a href="/lineup/">MOVIE</a><a href="/lineup/work/movie/">MOVIE</a><a href="/movie">PV</a>'
    web = Web({
        "https://p.example/lineup/work": top,
        "https://p.example/": embed(VID1),  # the portal's top: other works
        "https://p.example/lineup/": embed(VID1),
        "https://p.example/lineup/work/movie/": embed(VID2),
        "https://p.example/movie": embed(VID3),  # a sibling page of the franchise: still followed
    })
    await run(conn, web)
    assert {r["video_id"] for r in conn.execute("SELECT video_id FROM pv_videos WHERE entry_id = ?", (portal,))} == {VID2, VID3}
    assert "https://p.example/" not in web.urls and "https://p.example/lineup/" not in web.urls

    moved = add_anime(conn, 2, "https://q.example/lineup/gone")  # the page now redirects to the portal's top
    await run(conn, Web({"https://q.example/": embed(VID1)}, redirects={"https://q.example/lineup/gone": "https://q.example/"}))
    assert site(conn, moved)["status"] == "none"
    assert conn.execute("SELECT COUNT(*) FROM pv_videos WHERE entry_id = ?", (moved,)).fetchone()[0] == 0


async def test_no_videos_is_none(conn):
    eid = add_anime(conn, 1, "https://a.example/")
    await run(conn, Web({"https://a.example/": "<p>coming soon</p>"}))
    assert site(conn, eid)["status"] == "none"
    assert conn.execute("SELECT COUNT(*) FROM pv_videos").fetchone()[0] == 0


async def test_robots_disallow_stops_before_the_top_page(conn):
    eid = add_anime(conn, 1, "https://a.example/")
    web = Web({"https://a.example/": embed(VID1)}, robots={"a.example": "User-agent: *\nDisallow: /"})
    await run(conn, web)
    assert site(conn, eid)["status"] == "robots"
    assert "https://a.example/" not in web.urls and conn.execute("SELECT COUNT(*) FROM pv_videos").fetchone()[0] == 0


async def test_a_failing_top_page_is_error(conn):
    eid = add_anime(conn, 1, "https://a.example/")
    result = await run(conn, Web({}))
    assert site(conn, eid)["status"] == "error" and result.slices_error == 1


async def test_oembed_failure_leaves_the_title_null(conn):
    eid = add_anime(conn, 1, "https://a.example/")
    await run(conn, Web({"https://a.example/": embed(VID1)}, oembed_fails=True))
    row = conn.execute("SELECT title, kind FROM pv_videos WHERE entry_id = ?", (eid,)).fetchone()
    assert (row["title"], row["kind"]) == (None, "other")
    assert site(conn, eid)["status"] == "ok"


async def test_manual_rows_are_never_overwritten(conn):
    eid = add_anime(conn, 1, "https://a.example/")
    conn.execute(
        "INSERT INTO pv_videos VALUES (?, ?, '手の題名', 'me', 'PV', 'p', 'manual', '2026-12-07T00:00:00+00:00')", (eid, VID1)
    )
    conn.commit()
    await run(conn, Web({"https://a.example/": embed(VID1)}))
    row = conn.execute("SELECT * FROM pv_videos").fetchone()
    assert (row["title"], row["origin"], row["page"]) == ("手の題名", "manual", "p")


async def test_missing_titles_are_asked_again_even_on_manual_rows(conn):
    eid = add_anime(conn, 1, None)  # no site: never visited, only the title pass reaches it
    old = add_anime(conn, 2, None, season="FALL", year=2026)  # current season: left alone
    for entry_id in (eid, old):
        conn.execute(
            "INSERT INTO pv_videos VALUES (?, ?, NULL, NULL, 'other', 'p', 'manual', '2026-12-07T00:00:00+00:00')", (entry_id, VID1)
        )
    conn.commit()
    await run(conn, Web({}))
    rows = {r["entry_id"]: r for r in conn.execute("SELECT * FROM pv_videos")}
    assert (rows[eid]["title"], rows[eid]["kind"], rows[eid]["origin"], rows[eid]["page"]) == (TITLES[VID1], "PV", "manual", "p")
    assert rows[old]["title"] is None


async def test_targets_are_the_next_two_seasons_and_the_site_falls_back_to_pv_sites(conn):
    add_anime(conn, 1, "https://a.example/")  # next
    add_anime(conn, 2, "https://b.example/", season="SPRING")  # after next
    add_anime(conn, 3, "https://c.example/", season="FALL", year=2026)  # current: skipped
    add_anime(conn, 4, "https://d.example/", season="SUMMER", year=2027)  # too far: skipped
    eid5 = add_anime(conn, 5, None)  # no AniList site; a hand-collected one in pv_sites
    conn.execute("INSERT INTO pv_sites (entry_id, site, status, checked_at, message) VALUES (?, 'https://e.example/', 'none', '2026-12-07T00:00:00+00:00', 'manual')", (eid5,))
    conn.commit()
    web = Web({})
    result = await run(conn, web)

    tops = {u for u in web.urls if not u.endswith("/robots.txt")}
    assert tops == {"https://a.example/", "https://b.example/", "https://e.example/"}
    assert result.slices_done == 3


def test_ids_and_kinds():
    page = (
        '<a href="https://youtu.be/AAAAAAAAAAA">x</a> data-youtube-id="BBBBBBBBBBB" '
        '{videoId: "CCCCCCCCCCC"} https://www.youtube.com/watch?feature=x&amp;v=DDDDDDDDDDD'
    )
    assert P.video_ids(page) == ["AAAAAAAAAAA", "DDDDDDDDDDD", "BBBBBBBBBBB", "CCCCCCCCCCC"]
    assert [P.video_kind(t) for t in ("PV第1弾", "TVシリーズCM", "ノンクレジットED", "本編映像", None)] == [
        "PV", "CM", "OP/ED", "other", "other",
    ]


def test_op_and_ed_next_to_japanese_text_but_not_inside_words():
    for title in ("OP映像", "EDテーマ", "第3期OP主題歌", "OPムービー", "作品 ED"):
        assert P.video_kind(title) == "OP/ED", title
    for title in ("EDITION 紹介", "STOP MOTION", "TOPIC", "REDなし"):
        assert P.video_kind(title) == "other", title


async def test_robots_5xx_or_unreachable_disallows_but_4xx_does_not(conn):
    a = add_anime(conn, 1, "https://a.example/")
    b = add_anime(conn, 2, "https://b.example/")
    c = add_anime(conn, 3, "https://c.example/")
    web = Web({u: embed(VID1) for u in ("https://a.example/", "https://b.example/", "https://c.example/")},
              robots_status={"a.example": 503, "b.example": 403})

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "c.example" and request.url.path == "/robots.txt":
            raise httpx.ConnectError("down")
        return web(request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await P.harvest(conn, client, clock=Clock(), log=lambda m: None)
    assert (site(conn, a)["status"], site(conn, a)["message"]) == ("robots", "robots.txt could not be read")
    assert site(conn, b)["status"] == "ok"
    assert site(conn, c)["status"] == "robots" and "https://c.example/" not in web.urls


async def test_a_redirect_to_another_host_checks_that_hosts_robots(conn):
    eid = add_anime(conn, 1, "https://a.example/")
    web = Web({"https://b.example/top": embed(VID1)}, redirects={"https://a.example/": "https://b.example/top"},
              robots={"b.example": "User-agent: *\nDisallow: /"})
    await run(conn, web)
    assert site(conn, eid)["status"] == "robots"
    assert "https://b.example/top" not in web.urls


async def test_a_redirect_is_followed_and_links_resolve_against_the_final_url(conn):
    eid = add_anime(conn, 1, "https://a.example/")
    web = Web(
        {"https://b.example/top": '<a href="/movie">PV</a>' , "https://b.example/movie": embed(VID3)},
        redirects={"https://a.example/": "https://b.example/top"},
    )
    await run(conn, web)
    assert site(conn, eid)["status"] == "ok"
    assert conn.execute("SELECT page FROM pv_videos").fetchone()[0] == "https://b.example/movie"


async def test_too_many_redirects_is_error(conn):
    eid = add_anime(conn, 1, "https://a.example/")
    loop = {f"https://a.example/{n}": f"https://a.example/{n + 1}" for n in range(10)}
    loop["https://a.example/"] = "https://a.example/0"
    await run(conn, Web({}, redirects=loop))
    assert site(conn, eid)["status"] == "error"


async def test_an_automatic_run_keeps_manual_at(conn):
    eid = add_anime(conn, 1, "https://a.example/")
    conn.execute(
        "INSERT INTO pv_sites (entry_id, site, status, checked_at, message, manual_at) VALUES (?, 'https://a.example/', 'none', 'x', 'manual', '2026-12-01T00:00:00+00:00')",
        (eid,),
    )
    conn.commit()
    await run(conn, Web({"https://a.example/": "<p>soon</p>"}))
    row = site(conn, eid)
    assert (row["status"], row["message"], row["manual_at"]) == ("none", None, "2026-12-01T00:00:00+00:00")


# -- the story ------------------------------------------------------------------------------------

STORY = "見本の町に暮らす主人公は、ある日ふしぎな扉を見つける。" * 5


async def test_the_story_comes_from_the_top_page_or_its_story_page_and_survives_a_visit_without_one(conn):
    a, b = add_anime(conn, 1, "https://a.example/"), add_anime(conn, 2, "https://b.example/")
    web = Web({
        "https://a.example/": f"<h2>INTRODUCTION</h2><p>{STORY}</p><h2>STAFF</h2><p>監督 見本</p>",
        "https://b.example/": '<a href="/story/">STORY</a><a href="/news/">NEWS</a>',
        "https://b.example/story/": f"<h1>STORY</h1><p>{STORY}</p>",
    })
    await run(conn, web)
    assert {r["entry_id"]: r["intro"] for r in conn.execute("SELECT entry_id, intro FROM pv_sites")} == {a: STORY, b: STORY}
    assert "https://b.example/news/" not in web.urls

    web.pages["https://a.example/"] = "<p>準備中</p>"
    await run(conn, web)
    assert conn.execute("SELECT intro FROM pv_sites WHERE entry_id = ?", (a,)).fetchone()[0] == STORY
