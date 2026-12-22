"""`GET /api/catalog/season` against a synthetic catalog DB."""

from __future__ import annotations

import sqlite3
from typing import Any

import pytest

from backend import timeutil
from backend.catalog import db
from backend.tests.catalog.test_api import E, add_work, catalog_path, client  # noqa: F401  (fixtures are re-used)

URL = "/api/catalog/season"


def anime(ext: str, title: str, date: str | None = "2027-01-10", season="WINTER", year=2027, **fields: Any) -> db.Entry:
    return E("anilist", ext, "anime", title, format="TV", start_date=date, start_precision="day", season=season, season_year=year, **fields)


def video(conn: sqlite3.Connection, entry: str, vid: str, title: str | None, kind: str, origin="auto", found="2026-12-07T05:00:00+00:00"):
    conn.execute("INSERT INTO pv_videos VALUES (?, ?, ?, 'ch', ?, 'https://x/', ?, ?)", (entry, vid, title, kind, origin, found))


@pytest.fixture()
def built(catalog_path):
    conn = db.connect(catalog_path)
    add_work(
        conn, "anilist:1", "作品A",
        [anime("1", "作品A", popularity=500, studios=["S"], source_material="MANGA", cover="https://img/1.jpg",
               extra={"officialSite": "https://a.example/", "streaming": ["Netflix"],
                      "nextAiringEpisode": {"date": "2027-01-10", "time": "23:30", "episode": 1}})],
    )
    add_work(conn, "anilist:2", "作品B", [anime("2", "作品B", "2027-01-05", extra={"trailer": "TTTTTTTTTTT"}, popularity=10)])
    conn.execute("INSERT INTO pv_sites (entry_id, site, status, checked_at, message) VALUES ('anilist:2', 'https://b.example/', 'robots', '2026-12-07T05:00:00+00:00', NULL)")
    add_work(conn, "anilist:3", "作品C", [anime("3", "作品C", "2027-04-01", season="SPRING")])
    conn.execute("INSERT INTO pv_sites (entry_id, site, status, checked_at, message) VALUES ('anilist:3', NULL, 'none', '2026-12-07T06:00:00+00:00', 'manual')")
    conn.executemany(
        "INSERT INTO entries (id, source, external_id, kind, title, fetched_at) VALUES (?, 'syoboi', ?, 'anime', 'しょぼい', 'x')",
        [("syoboi:9", "9")],
    )
    video(conn, "anilist:1", "AAAAAAAAAAA", "作品A PV第1弾", "PV")
    video(conn, "anilist:1", "BBBBBBBBBBB", "2026年公開 PV", "PV")
    video(conn, "anilist:1", "CCCCCCCCCCC", "劇場上映 予告", "PV", origin="manual", found="2026-12-07T09:00:00+00:00")
    video(conn, "anilist:1", "DDDDDDDDDDD", "ただの動画", "other")
    video(conn, "anilist:1", "EEEEEEEEEEE", "TVシリーズCM", "CM")
    conn.execute("INSERT INTO pv_sites (entry_id, site, status, checked_at, message) VALUES ('anilist:1', 'https://a.example/', 'ok', '2026-12-07T05:00:00+00:00', NULL)")
    db.set_meta(conn, "harvest:pv:at", "2026-12-07T05:20:00+00:00")
    conn.commit()
    conn.close()
    return catalog_path


@pytest.fixture()
def dec(monkeypatch):
    monkeypatch.setattr(timeutil, "today_jst", lambda: "2026-12-07")


def test_default_is_the_next_season(built, client, dec):
    body = client.get(URL).json()
    assert (body["year"], body["season"]) == (2027, "WINTER")
    assert [i["entryId"] for i in body["items"]] == ["anilist:2", "anilist:1"]  # by start date; not syoboi, not SPRING
    assert body["collectedAt"] == "2026-12-07T05:20:00+00:00"


def test_an_item_has_its_catalog_facts(built, client, dec):
    item = client.get(URL).json()["items"][1]
    assert item["clusterId"] == "anilist:1" and item["title"] == "作品A" and item["format"] == "TV"
    assert item["broadcast"] == {"date": "2027-01-10", "time": "23:30"}
    assert (item["studios"], item["sourceMaterial"], item["popularity"]) == (["S"], "MANGA", 500)
    assert (item["officialSite"], item["streaming"]) == ("https://a.example/", ["Netflix"])
    assert item["site"] == {"status": "ok", "checkedAt": "2026-12-07T05:00:00+00:00", "manualAt": "2026-12-07T09:00:00+00:00"}


def test_videos_skip_other_and_mark_old_or_theatrical_ones_not_current(built, client, dec):
    videos = client.get(URL).json()["items"][1]["videos"]
    assert [(v["id"], v["kind"], v["origin"], v["current"]) for v in videos] == [
        ("AAAAAAAAAAA", "PV", "auto", True),
        ("BBBBBBBBBBB", "PV", "auto", False),  # 2026年 in a 2027 season
        ("CCCCCCCCCCC", "PV", "manual", False),  # 劇場上映
        ("EEEEEEEEEEE", "CM", "auto", True),
    ]


def test_anilist_trailer_when_there_is_no_official_video_and_not_auto_count(built, client, dec):
    body = client.get(URL).json()
    first = body["items"][0]
    assert first["videos"] == [{"id": "TTTTTTTTTTT", "title": None, "channel": None, "kind": "PV", "origin": "anilist", "current": True}]
    assert first["site"]["status"] == "robots" and first["site"]["manualAt"] is None
    assert body["notAuto"] == 1  # robots; the other one is ok


def test_explicit_season_and_manual_site_date(built, client):
    body = client.get(URL, params={"year": 2027, "season": "spring"}).json()
    item = body["items"][0]
    assert (body["season"], item["entryId"], item["clusterId"]) == ("SPRING", "anilist:3", "anilist:3")
    assert item["site"] == {"status": "none", "checkedAt": "2026-12-07T06:00:00+00:00", "manualAt": "2026-12-07T06:00:00+00:00"}
    assert body["notAuto"] == 1


def test_bad_parameters(built, client):
    assert client.get(URL, params={"year": 2027}).status_code == 422
    assert client.get(URL, params={"year": 2027, "season": "MONSOON"}).status_code == 422


def test_an_entry_outside_any_cluster_has_a_null_cluster_id(built, client, dec):
    conn = db.connect(built)
    db.upsert_entry(conn, anime("7", "作品G"))
    conn.commit()
    conn.close()
    items = {i["entryId"]: i for i in client.get(URL).json()["items"]}
    assert items["anilist:7"]["clusterId"] is None


def test_an_older_catalog_without_the_pv_tables(built, client, dec):
    conn = sqlite3.connect(built)
    conn.executescript("DROP TABLE pv_videos; DROP TABLE pv_sites;")
    conn.close()
    body = client.get(URL).json()
    assert [i["site"] for i in body["items"]] == [None, None]
    assert body["items"][0]["videos"][0]["origin"] == "anilist"  # the AniList trailer is still there
    assert body["items"][1]["videos"] == [] and body["items"][1]["officialSite"] == "https://a.example/"
    assert body["notAuto"] == 0  # nothing is known about the sites until pv has run


def test_not_built(catalog_path, client, dec):
    assert client.get(URL).status_code == 404


def test_a_movies_own_trailer_stays_current_and_a_series_theatrical_one_does_not(built, client, dec):
    conn = db.connect(built)
    add_work(conn, "anilist:8", "映画H", [E("anilist", "8", "anime", "映画H", format="MOVIE", start_date="2027-01-20",
                                             start_precision="day", season="WINTER", season_year=2027)])
    video(conn, "anilist:8", "HHHHHHHHHHH", "映画H 全国公開 予告", "PV")
    video(conn, "anilist:8", "IIIIIIIIIII", "2026年公開 PV", "PV")
    conn.commit()
    conn.close()
    items = {i["entryId"]: i for i in client.get(URL).json()["items"]}
    assert [(v["id"], v["current"]) for v in items["anilist:8"]["videos"]] == [("HHHHHHHHHHH", True), ("IIIIIIIIIII", False)]


def test_manual_at_survives_in_pv_sites_and_old_rows_fall_back_to_the_message(built, client, dec):
    conn = db.connect(built)
    assert "manual_at" in {r[1] for r in conn.execute("PRAGMA table_info(pv_sites)")}
    conn.execute("UPDATE pv_sites SET manual_at = '2026-12-01T00:00:00+00:00' WHERE entry_id = 'anilist:2'")
    conn.commit()
    conn.close()
    items = {i["entryId"]: i for i in client.get(URL).json()["items"]}
    assert items["anilist:2"]["site"]["manualAt"] == "2026-12-01T00:00:00+00:00"
    assert items["anilist:1"]["site"]["manualAt"] == "2026-12-07T09:00:00+00:00"  # the manual video wins


def test_a_pv_sites_table_without_manual_at_still_serves(built, client, dec):
    conn = sqlite3.connect(built)
    conn.execute("ALTER TABLE pv_sites DROP COLUMN manual_at")
    conn.commit()
    conn.close()
    items = {i["entryId"]: i for i in client.get(URL, params={"year": 2027, "season": "SPRING"}).json()["items"]}
    assert items["anilist:3"]["site"]["manualAt"] == "2026-12-07T06:00:00+00:00"  # message == 'manual'


def test_official_site_is_only_http_or_https(built, client, dec):
    conn = db.connect(built)
    db.upsert_entry(conn, anime("5", "作品E", extra={"officialSite": "javascript:alert(1)"}))
    db.upsert_entry(conn, anime("6", "作品F", extra={"officialSite": "https://f.example/"}))
    conn.commit()
    conn.close()
    items = {i["entryId"]: i for i in client.get(URL).json()["items"]}
    assert items["anilist:5"]["officialSite"] is None
    assert items["anilist:6"]["officialSite"] == "https://f.example/"


def test_a_film_trailer_on_a_tv_work_is_folded():
    from backend.api import catalog as catalog_api

    assert catalog_api._video_current("『劇場版 X』最終予告映像", 2027, "TV") is False
    assert catalog_api._video_current("『劇場版 X』最終予告映像", 2027, "MOVIE") is True  # the film's own page keeps it
    assert catalog_api._video_current("TVアニメ『X』第3期 PV", 2027, "TV") is True


def test_on_a_later_season_videos_of_earlier_seasons_are_folded_even_without_a_year():
    from backend.api import catalog as catalog_api

    def current(title: str, work: str) -> bool:
        return catalog_api._video_current(title, 2027, "TV", work)

    assert current("『ワンパンマン』第2期 PV第1弾", "ワンパンマン 第3期第2クール") is False
    assert current("TVアニメ『ゆるキャン△ SEASON３』予告篇", "ゆるキャン△ SEASON４") is False
    assert current("TVアニメ「ゆるキャン△」予告編映像", "ゆるキャン△ SEASON４") is False  # names neither a season nor a year
    assert current("アニメ『ワンパンマン』第3期第2クールPV第2弾", "ワンパンマン 第3期第2クール") is True
    assert current("One-Punch Man Season 3 Part 2 PV1", "ワンパンマン 第3期第2クール") is True
    assert current("TVアニメ『X』ティザーPV｜2027年4月放送開始", "X 2nd season") is True  # no season named, but this year
    assert current("TVアニメ『X』PV第1弾", "X") is True  # a first season: nothing to compare with
    assert current("TVアニメ「真･侍伝 YAIBA」メインPV｜4月5日（土）放送開始！", "真•侍伝 YAIBA 第二期") is False
    assert current("『真・侍伝 YAIBA』第2期\"かぐや編\"制作決定PVを公開！", "真•侍伝 YAIBA 第二期") is True
    assert current("『狼と香辛料』／第11幕 予告映像", "狼と香辛料 MERCHANT MEETS THE WISE WOLF 2期") is False
    assert catalog_api._season_no("アイドル1期生のPV") is None


def test_a_dotted_earlier_date_is_folded():
    from backend.api import catalog as catalog_api

    assert catalog_api._video_current("【2026.10.2 ON AIR】TVアニメ『X』PV", 2027, "TV") is False
    assert catalog_api._video_current("【2027.4.3 ON AIR】TVアニメ『X』PV", 2027, "TV") is True
    assert catalog_api._video_current("TVアニメ『X』PV 2026/10/2", 2027, "TV") is False
    assert catalog_api._video_current("TVアニメ『X SEASON３』ティザーPV│ 2024 ONAIR", 2027, "TV") is False
    assert catalog_api._video_current("TVアニメ『X SEASON２』特報 │ 2021.1 ONAIR", 2027, "TV") is False
    assert catalog_api._video_current("TVアニメ『X』PV 2000万回再生記念", 2027, "TV") is True


def test_item_carries_episodes_and_reserve_from(built, client, dec):
    conn = db.connect(built)
    add_work(conn, "anilist:5", "作品E", [anime("5", "作品E", "2027-01-20", episodes=12)])
    conn.commit()
    conn.close()
    by_id = {i["entryId"]: i for i in client.get(URL).json()["items"]}
    assert by_id["anilist:5"]["episodes"] == 12 and by_id["anilist:5"]["reserveFrom"] == "2027-01-13"  # start date, a week before
    assert by_id["anilist:1"]["episodes"] is None and by_id["anilist:1"]["reserveFrom"] == "2027-01-03"  # the next airing wins
    assert by_id["anilist:2"]["reserveFrom"] == "2026-12-29"
