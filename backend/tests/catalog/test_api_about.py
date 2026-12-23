"""What `/api/catalog/works/{id}` and `/season` say a work is about (intros, staff, cast, songs, related works)."""

from __future__ import annotations

import sqlite3

import pytest

from backend import timeutil
from backend.catalog import db
from backend.tests.catalog.test_api import E, add_links, add_work, catalog_path, client  # noqa: F401  (fixtures are re-used)

SITE = "https://sora.example/"
W = "anilist:1"


def wiki(conn: sqlite3.Connection, entry: str, title: str, lead: str | None) -> None:
    conn.execute("INSERT INTO wiki VALUES (?, ?, ?, '2026-12-23T00:00:00+00:00')", (entry, title, lead))


@pytest.fixture()
def built(catalog_path):
    conn = db.connect(catalog_path)
    add_work(conn, W, "空の宿", [
        E("anilist", "1", "manga", "空の宿", format="MANGA", popularity=50, tags=["Food"]),
        E("anilist", "2", "anime", "空の宿", format="TV", start_date="2025-01-10", start_precision="day", popularity=90,
          extra={"staff": [["監督", "AniList の監督"]], "duration": 24, "officialSite": SITE,
                 "links": [["公式サイト", SITE], ["X", "https://twitter.com/sora"], ["Netflix", "https://netflix.example/1"]]}),
        E("anilist", "3", "anime", "空の宿 第2期", format="TV", start_date="2027-01-10", start_precision="day",
          season="WINTER", season_year=2027, popularity=80, genres=["Comedy"], tags=["Food"],
          extra={"cast": [["ソラ", "声 一郎"]]}),
        E("syoboi", "10", "anime", "空の宿", format="TV", start_date="2025-01-01", start_precision="month",
          extra={"tid": "10", "staff": [["監督", "空野 太郎"]], "cast": [["ソラ", "声 一郎"]],
                 "songs": [{"kind": "OP", "title": "そら", "credits": [["歌", "空組"]]}], "subtitles": {"1": "はじまり"},
                 "links": [["公式", "http://sora.example"], ["TOKYO MX", "https://mx.example/sora"], ["X", "https://x.com/channel"]]}),
        E("syoboi", "11", "anime", "空の宿 特番", format="TV", extra={"links": [["公式X", "https://x.com/sp"], ["公式", "https://sp.example/"]]}),
        E("narou", "n1", "web-novel", "空の宿", popularity=10, url="https://ncode.syosetu.com/n1/", extra={"story": "宿を始める話。"}),
        E("narou", "n2", "web-novel", "空の宿 番外", popularity=3, extra={"story": "番外の話。"}),
    ], origin="manga", popularity=90)
    add_links(conn, [
        ("syoboi:10", "anilist:2", "title-year", 0.95),
        ("syoboi:11", "anilist:2", "sequel", 0.9),
        ("narou:n1", "anilist:1", "title-exact", 0.9),
    ])
    wiki(conn, "anilist:2", "空の宿 (アニメ)", "アニメの記事。")
    wiki(conn, W, "空の宿 (漫画)", "漫画の記事。")
    add_work(conn, "anilist:20", "空の宿 外伝", [E("anilist", "20", "manga", "空の宿 外伝")], popularity=5, cover="https://img/20.jpg", first_year=2020)
    add_work(conn, "anilist:21", "ちび空", [E("anilist", "21", "anime", "ちび空")], popularity=7)
    add_work(conn, "anilist:22", "別の宿", [E("anilist", "22", "manga", "別の宿")], popularity=99)
    conn.executemany("INSERT INTO relations VALUES (?, ?, ?)", [
        ("anilist:1", "anilist:20", "ALTERNATIVE"), ("anilist:2", "anilist:20", "SIDE_STORY"), ("anilist:2", "anilist:21", "SPIN_OFF"),
        ("anilist:1", "anilist:22", "CHARACTER"), ("anilist:1", "anilist:2", "ADAPTATION"), ("anilist:1", "anilist:404", "SPIN_OFF"),
    ])
    conn.execute("INSERT INTO pv_sites (entry_id, site, status, checked_at, intro) VALUES ('anilist:3', 'https://two.example/', 'ok', '2026-12-23T00:00:00+00:00', '第2期の紹介。')")
    conn.commit()
    conn.close()
    return catalog_path


def detail(client, work: str = W) -> dict:
    response = client.get(f"/api/catalog/works/{work}")
    assert response.status_code == 200, response.text
    return response.json()


def test_a_season_carries_what_its_broadcast_row_knows(built, client):
    entries = {e["id"]: e for e in detail(client)["entries"]}
    season = entries["anilist:2"]["extra"]
    assert season["staff"] == [["監督", "空野 太郎"]] and season["cast"] == [["ソラ", "声 一郎"]]  # しょぼいカレンダー's own first
    assert season["songs"][0]["title"] == "そら" and season["subtitles"] == {"1": "はじまり"} and season["duration"] == 24
    assert (season["officialSite"], season["x"]) == (SITE, "https://twitter.com/sora")
    # one link per page; the official site and the X accounts are not repeated
    assert season["links"] == [["Netflix", "https://netflix.example/1"], ["TOKYO MX", "https://mx.example/sora"]]
    twin, other = entries["syoboi:10"], entries["syoboi:11"]
    assert (twin["twinOf"], twin["extra"]) == ("anilist:2", {})
    assert other["twinOf"] is None and (other["extra"]["officialSite"], other["extra"]["x"]) == ("https://sp.example/", "https://x.com/sp")  # a row of its own
    assert entries["anilist:3"]["extra"]["cast"] == [["ソラ", "声 一郎"]]  # no broadcast row yet: AniList's
    assert entries["anilist:1"]["tags"] == ["Food"]


def test_intros_are_the_authors_words_then_the_article_of_the_original(built, client):
    body = detail(client)
    assert [(i["source"], i["text"], i["entryId"], i["title"]) for i in body["intros"]] == [
        ("author", "宿を始める話。", "narou:n1", "空の宿"),
        ("wikipedia", "漫画の記事。", W, "空の宿 (漫画)"),
    ]
    assert body["intros"][0]["url"] == "https://ncode.syosetu.com/n1/"
    assert body["intros"][1]["url"] == "https://ja.wikipedia.org/wiki/%E7%A9%BA%E3%81%AE%E5%AE%BF_(%E6%BC%AB%E7%94%BB)"
    # what the site of a later season says gives the earlier ones away: it stays with that season
    assert next(e for e in body["entries"] if e["id"] == "anilist:3")["extra"]["intro"] == "第2期の紹介。"


def test_the_official_site_introduces_a_work_by_its_first_anime(built, client):
    conn = db.connect(built)
    conn.execute("INSERT INTO pv_sites (entry_id, site, status, checked_at, intro) VALUES ('anilist:2', ?, 'ok', 'x', '宿屋の物語。')", (SITE,))
    conn.commit()
    conn.close()
    assert [(i["source"], i["url"]) for i in detail(client)["intros"]][:2] == [("author", "https://ncode.syosetu.com/n1/"), ("official", SITE)]


def test_related_works_are_other_works_named_by_what_they_are(built, client):
    related = detail(client)["related"]
    assert [(r["id"], r["title"], r["relation"]) for r in related] == [
        ("anilist:21", "ちび空", "SPIN_OFF"),  # the more popular first
        ("anilist:20", "空の宿 外伝", "SIDE_STORY"),  # one row per work, by its closest relation
    ]
    assert (related[1]["cover"], related[1]["firstYear"]) == ("https://img/20.jpg", 2020)


def test_any_entry_opens_its_work(built, client):
    """A work's id is its smallest entry's: one that joined another work since still opens (結界師の一輪華)."""
    assert detail(client, "anilist:3")["id"] == W
    assert detail(client, "syoboi:10")["id"] == W


def test_a_season_item_says_what_it_is_about(built, client, monkeypatch):
    monkeypatch.setattr(timeutil, "today_jst", lambda: "2026-12-23")
    conn = db.connect(built)
    db.upsert_entries(conn, [E("syoboi", "12", "anime", "空の宿 第2期", format="TV", extra={
        "staff": [["監督", "空野 太郎"]], "links": [["公式", "https://two.example/tv"], ["X", "https://x.com/sora2"]]})])
    add_links(conn, [("syoboi:12", "anilist:3", "title-date", 0.85)])
    conn.close()
    item = client.get("/api/catalog/season").json()["items"][0]
    assert (item["entryId"], item["intro"]) == ("anilist:3", "第2期の紹介。")
    assert (item["staff"], item["cast"]) == ([["監督", "空野 太郎"]], [["ソラ", "声 一郎"]])
    assert (item["genres"], item["tags"]) == (["Comedy"], ["Food"])
    assert (item["officialSite"], item["x"]) == ("https://two.example/tv", "https://x.com/sora2")


def test_a_catalog_older_than_these_facts_still_answers(built, client, monkeypatch):
    monkeypatch.setattr(timeutil, "today_jst", lambda: "2026-12-23")
    conn = sqlite3.connect(built)
    conn.executescript("DROP TABLE wiki; ALTER TABLE pv_sites DROP COLUMN intro;")
    conn.close()
    assert [i["source"] for i in detail(client)["intros"]] == ["author"]
    assert client.get("/api/catalog/season").json()["items"][0]["intro"] is None


@pytest.mark.parametrize("today, shown", [("2027-01-31", ("2027-01-01", "month", "3巻")), ("2027-02-01", (None, None, None))])
def test_what_comes_next_until_it_has_passed(built, client, monkeypatch, today, shown):
    monkeypatch.setattr(timeutil, "today_jst", lambda: today)
    conn = db.connect(built)
    conn.execute("UPDATE cluster_summary SET next_date = '2027-01-01', next_precision = 'month', next_label = '3巻' WHERE cluster_id = ?", (W,))
    conn.commit()
    conn.close()
    body = detail(client)
    assert (body["nextDate"], body["nextPrecision"], body["nextLabel"]) == shown


def test_a_book_says_its_volume_as_it_is_shown(built, client):
    conn = db.connect(built)
    add_work(conn, "ndl:1", "本", [
        E("ndl", "1", "book", "本(2)", extra={"volume": "(2)"}),
        E("ndl", "2", "book", "本", extra={"volume": None}),
    ])
    conn.close()
    assert [e["extra"]["volumeLabel"] for e in detail(client, "ndl:1")["entries"]] == ["2巻", None]


def test_stats_count_the_articles_beside_the_entries(built, client):
    conn = db.connect(built)
    wiki(conn, "anilist:3", "空の宿 第2期", None)  # looked for, none
    conn.commit()
    conn.close()
    stats = client.get("/api/catalog/stats").json()
    assert {s["source"]: s["entries"] for s in stats["sources"]}["wikipedia"] == 2
    assert stats["entries"] == 10  # the works' own rows


def test_studios_as_they_are_written_in_japan(built, client):
    conn = db.connect(built)
    add_work(conn, "anilist:31", "鐘の音", [E("anilist", "31", "anime", "鐘の音", format="TV", studios=["Kyoto Animation", "MAPPA"])])
    conn.close()
    assert detail(client, "anilist:31")["entries"][0]["studios"] == ["京都アニメーション", "MAPPA"]
