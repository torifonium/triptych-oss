"""The stations of the user's prefecture: the table, and what the season, the calendar and the must-watch list say with it."""

from __future__ import annotations

import json
from datetime import datetime

import pytest

from backend import timeutil
from backend.catalog import db, stations
from backend.tests.catalog.test_api import E, add_work, catalog_path, client  # noqa: F401  (fixtures are re-used)
from backend.watch import notifier, reminders


def test_the_number_to_press_depends_on_the_prefecture():
    tokyo = stations.all_numbers("東京都")
    assert {n: tokyo[n] for n in ("NHK総合", "NHK Eテレ", "日本テレビ", "テレビ朝日", "TBS", "テレビ東京", "フジテレビ", "TOKYO MX")} == {
        "NHK総合": "1ch", "NHK Eテレ": "2ch", "日本テレビ": "4ch", "テレビ朝日": "5ch", "TBS": "6ch", "テレビ東京": "7ch", "フジテレビ": "8ch", "TOKYO MX": "9ch"}
    assert (tokyo["TOKYO MX2"], tokyo["BS11"], tokyo["AT-X"]) == ("093ch", "BS211", "CS333")
    assert stations.number("NHK総合", "福岡県") == "3ch" and stations.number("福岡放送", "福岡県") == "5ch"
    assert not stations.receives("MBS毎日放送", "東京都") and "MBS毎日放送" in stations.elsewhere("東京都")
    assert stations.receives("TOKYO MX", "神奈川県") and not stations.receives("TOKYO MX2", "大阪府")
    assert stations.receives("新しいBS局", "東京都") and stations.number("新しいBS局", "東京都") is None  # shown, without a number


def test_the_table_is_whole():
    assert len(stations.AREAS) == 47 and stations.DEFAULT_AREA in stations.AREAS
    assert stations._NHK_ON_3 | stations.COVERED <= set(stations.AREAS)
    for area, names in stations.AREAS.items():
        keys = [*names.values(), 2, 3 if area in stations._NHK_ON_3 else 1]
        assert len(keys) == len(set(keys)), area  # no key twice in one prefecture


def add_tv(conn, ident, entry, kind, label, airings):
    day, clock = airings[0][1].split()
    conn.execute(
        "INSERT INTO tv_specials (id, entry_id, kind, title, label, date, time, channels, airings, found_at) VALUES (?, ?, ?, '宿', ?, ?, ?, '', ?, 'x')",
        (ident, entry, kind, label, day, clock, json.dumps(airings, ensure_ascii=False)),
    )


@pytest.fixture()
def api(catalog_path, monkeypatch, client):
    for module in (timeutil, reminders):
        monkeypatch.setattr(module, "today_jst", lambda: "2026-12-29")
    conn = db.connect(catalog_path)
    season = {"season": "WINTER", "season_year": 2027, "start_precision": "day", "format": "TV", "status": "NOT_YET_RELEASED"}
    tv = lambda ext: E("syoboi", ext, "anime", "宿", start_date="2027-01-01", start_precision="month")  # noqa: E731
    add_work(conn, "anilist:1", "海の宿", [
        # AniList has the day a stream shows it early
        E("anilist", "1", "anime", "海の宿", start_date="2026-12-31", extra={"nextAiringEpisode": {"date": "2026-12-31", "time": "23:30", "episode": 1}}, **season),
        tv("901"),
    ])
    add_work(conn, "anilist:2", "山の宿", [E("anilist", "2", "anime", "山の宿", start_date="2027-01-10", **season), tv("902")])
    conn.executemany("INSERT INTO links (a_id, b_id, method, confidence) VALUES (?, ?, 'title-year', 0.95)", [("syoboi:901", "anilist:1"), ("syoboi:902", "anilist:2")])
    add_tv(conn, "syoboi:1", "syoboi:901", "first", "テレビ放送開始", [
        ["TOKYO MX", "2027-01-05 00:30"], ["BS11", "2027-01-05 23:00"], ["AT-X", "2027-01-03 22:00"], ["サンテレビジョン", "2027-01-08 01:00"]])
    add_tv(conn, "syoboi:2", "syoboi:902", "first", "テレビ放送開始", [["テレビ愛知", "2027-01-10 22:48"]])
    add_tv(conn, "syoboi:3", "syoboi:901", "special", "放送直前スペシャル", [["TOKYO MX", "2027-01-02 21:00"]])
    add_tv(conn, "syoboi:4", "syoboi:901", "special", "関西だけの特番", [["サンテレビジョン", "2027-01-03 21:00"]])
    add_tv(conn, "syoboi:5", "syoboi:901", "special", "もう終わった特番", [["TOKYO MX", "2026-12-28 21:00"]])
    add_tv(conn, "syoboi:6", "syoboi:901", "special", "始まった後の特番", [["TOKYO MX", "2027-01-11 21:00"]])
    conn.commit()
    conn.close()
    return client


def season(api):
    return {i["title"]: i for i in api.get("/api/catalog/season?year=2027&season=WINTER").json()["items"]}


def test_the_season_starts_on_the_day_of_the_area(api):
    sea = season(api)["海の宿"]
    assert sea["broadcast"] == {"date": "2027-01-04", "time": "24:30"} and sea["reserveFrom"] == "2026-12-28"  # not AniList's 12/31
    assert [(s["name"], s["number"], s["date"], s["time"]) for s in sea["stations"]] == [
        ("TOKYO MX", "9ch", "2027-01-04", "24:30"), ("BS11", "BS211", "2027-01-05", "23:00"),
        ("AT-X", "CS333", "2027-01-03", "22:00"),  # earlier, but it needs a contract
    ]
    assert [(p["label"], p["stations"][0]["number"]) for p in sea["specials"]] == [("放送直前スペシャル", "9ch")]
    mountain = season(api)["山の宿"]
    assert (mountain["stations"], mountain["broadcast"], mountain["reserveFrom"]) == ([], None, "2027-01-03")  # AniList's day stays

    assert api.put("/api/stations", json={"area": "兵庫県"}).json()["area"] == "兵庫県"
    sea = season(api)["海の宿"]
    assert [s["name"] for s in sea["stations"]] == ["BS11", "サンテレビジョン", "AT-X"] and sea["stations"][1]["number"] == "3ch"
    assert [p["label"] for p in sea["specials"]] == ["関西だけの特番"]


def events(api, first="2027-01-01", last="2027-01-31"):
    items = api.get(f"/api/catalog/events?from={first}&to={last}&kinds=anime").json()["items"]
    return [(i["date"], i["time"], i["label"]) for i in items if i["time"]]


def test_the_calendar_follows_the_area(api):
    assert events(api) == [
        ("2027-01-02", "21:00", "放送直前スペシャル（TOKYO MX 9ch）"),
        ("2027-01-05", "00:30", "テレビ放送開始（TOKYO MX 9ch・BS11 BS211 1/5 23:00・AT-X CS333 1/3 22:00）"),
        ("2027-01-10", "22:48", "放送開始（ほかの地域：テレビ愛知）"),
        ("2027-01-11", "21:00", "始まった後の特番（TOKYO MX 9ch）"),
    ]
    api.put("/api/stations", json={"area": "愛知県"})
    assert ("2027-01-10", "22:48", "放送開始（テレビ愛知 10ch）") in events(api)
    assert not any("スペシャル" in label for _, _, label in events(api))
    # the day in the area may lie outside the period although the row's own day is in it, and the other way round
    assert events(api, "2027-01-05", "2027-01-05") == [("2027-01-05", "23:00", "テレビ放送開始（BS11 BS211・AT-X CS333 1/3 22:00）")]


def test_the_must_watch_list_and_its_notice(api):
    item = api.put("/api/watch/anilist:1").json()
    assert item["firstBroadcast"] == {"date": "2027-01-04", "time": "24:30"} and item["reminders"][0]["state"] == "due"
    assert [s["number"] for s in item["stations"]] == ["9ch", "BS211", "CS333"] and [p["label"] for p in item["specials"]] == ["放送直前スペシャル"]
    title, body = notifier.message("reserve-open", reminders.load_items("2026-12-29")[0], datetime(2026, 12, 29, tzinfo=timeutil.JST))
    assert body == "海の宿（初回 1/4 24:30 TOKYO MX 9ch）"


def test_the_area_is_tokyo_until_it_is_chosen(client):
    page = client.get("/api/stations").json()
    assert page["area"] == "東京都" and len(page["areas"]) == 47 and "AT-X" in page["pay"] and "BS11" not in page["pay"]
    assert page["local"] == ["NHK総合", "NHK Eテレ", "日本テレビ", "テレビ朝日", "TBS", "テレビ東京", "フジテレビ", "TOKYO MX"]
    assert client.put("/api/stations", json={"area": "火星"}).status_code == 422
    client.put("/api/stations", json={"area": "大阪府"})
    page = client.get("/api/stations").json()
    assert (page["area"], page["numbers"]["読売テレビ"], "TBS" in page["elsewhere"]) == ("大阪府", "10ch", True)
