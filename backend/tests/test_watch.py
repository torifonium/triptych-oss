"""Watch reminders: date rules, Mac notice timing, and `/api/watch` (the notifier's `send` is always replaced)."""

from __future__ import annotations

import plistlib
import subprocess
import sys
from datetime import datetime
from typing import Any

import pytest

from backend import timeutil
from backend.catalog import db
from backend.tests.catalog.test_api import E, add_work, catalog_path, client  # noqa: F401  (fixtures re-used)
from backend.watch import notifier, reminders, store
from backend.catalog.dto import FilmTicket
from backend.catalog.runtime import HarvestResult
from backend.watch.dto import Moment, Theater


def row(**fields: Any) -> dict[str, Any]:
    base = {"id": "anilist:1", "title": "作品", "status": None, "start_date": None, "start_precision": None,
            "end_date": None, "end_precision": None, "episodes": None, "extra": {}}
    return {**base, **fields}


def nae(date: str, episode: int, time: str | None = "24:30") -> dict[str, Any]:
    return {"nextAiringEpisode": {"date": date, "time": time, "episode": episode}}


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=timeutil.JST)


class FakeWatch(dict):
    """Stands in for a `watch` row."""


def watch_row(reserved: str | None = None, cleared: str | None = None) -> FakeWatch:
    return FakeWatch(reserved_at=reserved, cleared_at=cleared)


# -- dates ---------------------------------------------------------------------


def test_first_broadcast_prefers_episode_one_airing_over_the_start_date():
    r = row(status="NOT_YET_RELEASED", start_date="2027-01-01", start_precision="day", extra=nae("2027-01-10", 1))
    assert reminders.first_broadcast(r) == Moment(date="2027-01-10", time="24:30")
    r = row(status="RELEASING", start_date="2027-01-05", start_precision="day", extra=nae("2027-01-12", 2))
    assert reminders.first_broadcast(r) == Moment(date="2027-01-05")  # an episode 2 airing is not the first


def test_first_broadcast_needs_a_day_precision_start_date():
    assert reminders.first_broadcast(row(start_date="2027-01-01", start_precision="month")) is None
    assert reminders.first_broadcast(row(start_date="2027-01-01", start_precision="year")) is None
    assert reminders.first_broadcast(row()) is None
    assert reminders.first_broadcast(row(start_date="2027-01-09")) == Moment(date="2027-01-09")  # no precision, full date


def test_reserve_from_is_seven_days_before_the_broadcast_day():
    assert reminders.reserve_from(Moment(date="2027-01-10", time="24:30")) == "2027-01-03"  # the broadcast day, not the real one
    assert reminders.reserve_from(Moment(date="2027-03-03")) == "2027-02-24"
    assert reminders.reserve_from(None) is None


def test_final_episode_from_the_end_date_of_a_finished_show():
    r = row(status="FINISHED", end_date="2026-12-20", end_precision="day", episodes=12)
    final = reminders.final_episode(r)
    assert (final.date, final.episode, final.estimated) == ("2026-12-20", 12, False)


def test_final_episode_is_projected_from_the_total_and_the_next_airing():
    r = row(status="RELEASING", episodes=12, extra=nae("2026-12-12", 10))
    final = reminders.final_episode(r)
    assert (final.date, final.episode, final.estimated) == ("2026-12-26", 12, True)  # two more weeks
    r = row(status="RELEASING", episodes=12, extra=nae("2026-12-12", 12))
    assert reminders.final_episode(r).date == "2026-12-12"  # airing the last one next


def test_final_episode_unknown_without_a_total_or_an_airing():
    assert reminders.final_episode(row(status="RELEASING", extra=nae("2026-12-12", 10))) is None
    assert reminders.final_episode(row(status="RELEASING", episodes=12)) is None
    assert reminders.final_episode(row(status="RELEASING", episodes=8, extra=nae("2026-12-12", 10))) is None
    assert reminders.final_episode(row(status="FINISHED", end_date="2026-12", end_precision="month")) is None


# -- states --------------------------------------------------------------------


def item_for(r, w=None, today="2026-12-09"):
    return reminders.build_item(r, w or watch_row(), today)


def test_reserve_state_upcoming_due_done():
    r = row(status="NOT_YET_RELEASED", extra=nae("2027-01-10", 1))
    reserve = lambda today, w=None: item_for(r, w, today).reminders[0]  # noqa: E731
    assert (reserve("2026-12-09").state, reserve("2026-12-09").from_) == ("upcoming", "2027-01-03")
    assert reserve("2027-01-03").state == "due"
    assert reserve("2027-01-20").state == "due"  # past the first broadcast it stays until pressed
    assert reserve("2027-01-03", watch_row(reserved="x")).state == "done"
    assert reserve("2027-01-03").until == Moment(date="2027-01-10", time="24:30")


def test_next_episode_is_the_harvested_airing_until_the_show_ends():
    airing = item_for(row(status="RELEASING", extra=nae("2026-12-16", 11))).nextEpisode
    assert (airing.date, airing.time, airing.episode) == ("2026-12-16", "24:30", 11)
    assert item_for(row(status="FINISHED", extra=nae("2026-12-16", 11))).nextEpisode is None
    assert item_for(row(status="NOT_YET_RELEASED", start_date="2027-01-01", start_precision="day")).nextEpisode is None


def test_a_film_has_an_opening_day_and_nothing_to_record():
    film = item_for(row(format="MOVIE", status="NOT_YET_RELEASED", start_date="2027-03-26", start_precision="day",
                        episodes=1, extra=nae("2027-03-25", 1, "24:00")), today="2027-03-27")
    assert (film.releaseDate, film.reminders, film.reserveFrom, film.nextEpisode) == ("2027-03-26", [], None, None)


# -- films: advance tickets and seats ------------------------------------------------


def ticket(id="t1", **fields) -> FilmTicket:
    base = {"name": "ムビチケカード", "price": 1600, "saleFrom": "2026-12-11", "hasBonus": True, "bonus": "クリアファイル",
            "foundAt": "2026-12-07T00:00:00+00:00"}
    return FilmTicket(id=id, **{**base, **fields})


def film_item(*tickets, today="2026-12-10", opens="2027-03-05", marks=None, reserved=None, theaters=()):
    r = row(format="MOVIE", status="NOT_YET_RELEASED", start_date=opens, start_precision="day" if opens else None)
    return reminders.build_item(r, watch_row(reserved), today, tickets=tickets, marks=marks or {}, theaters=theaters)


def ticket_state(*args, **kw):
    return [(r.ticketId, r.state, r.quiet) for r in film_item(*args, **kw).reminders if r.kind == "ticket"]


def test_a_ticket_is_due_from_its_sale_day_until_bought_or_skipped():
    assert ticket_state(ticket(), today="2026-12-10") == [("t1", "upcoming", False)]
    assert ticket_state(ticket(), today="2026-12-11") == [("t1", "due", False)]
    assert ticket_state(ticket(), today="2027-03-04") == [("t1", "due", False)]
    assert ticket_state(ticket(), today="2027-03-05") == []  # advance tickets end the day before the opening
    assert ticket_state(ticket(saleUntil="2026-12-20"), today="2026-12-21") == []
    for mark in ("bought", "skipped"):
        assert ticket_state(ticket(), today="2026-12-11", marks={"t1": mark}) == [("t1", "done", False)]


def test_a_ticket_without_a_bonus_is_quiet_and_done_once_any_ticket_is_bought():
    plain, second = ticket("t2", hasBonus=False, bonus=None), ticket("t3", saleFrom="2026-12-01", bonus="色紙")
    assert ticket_state(plain, today="2026-12-12") == [("t2", "due", True)]
    # the second bonus is still worth telling, the plain ticket is not
    assert ticket_state(ticket(), plain, second, today="2026-12-12", marks={"t1": "bought"}) == [
        ("t1", "done", False), ("t2", "done", True), ("t3", "due", False)]
    assert ticket_state(ticket(), plain, today="2026-12-12", marks={"t1": "skipped"})[1] == ("t2", "due", True)


MEMBER = Theater(name="イオンシネマ テスト館", daysBefore=3, opensAt="18:00")  # ワタシアタープラス会員
TOHO = Theater(name="TOHOシネマズ", daysBefore=2, opensAt="00:00")


def test_seats_open_by_the_rule_of_each_registered_theater():
    seat = lambda **kw: next(r for r in film_item(**kw).reminders if r.kind == "seat")  # noqa: E731
    assert (seat().from_, seat().fromTime, seat().state) == ("2027-03-03", "00:00", "upcoming")
    assert seat().theater is None
    both = [(r.theater, r.from_, r.fromTime) for r in film_item(theaters=[MEMBER, TOHO]).reminders if r.kind == "seat"]
    assert both == [(MEMBER.name, "2027-03-02", "18:00"), (TOHO.name, "2027-03-03", "00:00")]
    assert seat(today="2027-03-03").state == "due" and seat(today="2027-03-03", reserved="x").state == "done"
    assert [r.kind for r in film_item(today="2027-03-06").reminders] == []
    assert film_item(opens=None).reminders == []


def test_ticket_notices_the_evening_before_at_the_sale_and_before_the_last_day():
    item = film_item(ticket(saleFromTime="10:00", saleUntil="2026-12-20"))
    due = lambda text, it=item: [k for k in reminders.due_notices(it, at(text))]  # noqa: E731
    assert due("2026-12-10T19:59") == []
    assert due("2026-12-10T20:00") == ["ticket-eve:t1"]
    assert due("2026-12-11T09:49") == ["ticket-eve:t1"]
    assert due("2026-12-11T09:50") == ["ticket-open:t1"]  # ten minutes before the sale
    assert due("2026-12-15T03:00") == []  # joined late: not in the middle of the night
    assert due("2026-12-15T08:00") == ["ticket-open:t1"]
    assert due("2026-12-19T20:00") == ["ticket-last:t1"]
    assert due("2026-12-21T00:00") == []
    midnight = film_item(ticket(saleFromTime="00:00"))
    assert due("2026-12-10T23:50", midnight) == ["ticket-open:t1"] and due("2026-12-11T00:10", midnight) == ["ticket-open:t1"]
    no_clock, undated = film_item(ticket()), film_item(ticket(saleFrom=None))
    assert due("2026-12-11T07:59", no_clock) == ["ticket-eve:t1"] and due("2026-12-11T08:00", no_clock) == ["ticket-open:t1"]
    assert due("2026-12-07T07:00", undated) == [] and due("2026-12-07T08:00", undated) == ["ticket-found:t1"]  # its own kind: the sale is told later
    assert due("2026-12-11T12:00", film_item(ticket(hasBonus=False, bonus=None))) == []
    one_day = film_item(ticket(saleFrom="2026-12-20", saleUntil="2026-12-20"))
    assert due("2026-12-20T09:00", one_day) == ["ticket-open:t1"]


def test_late_notices_say_what_is_true_then():
    def words(kind, text, **fields):
        item = film_item(ticket(**fields))
        return notifier._ticket_message(kind, item, item.tickets, at(text))[0]

    assert words("ticket-eve", "2026-12-11T07:30") == "前売り券 今日発売（12/11）"  # the Mac slept through the evening
    assert words("ticket-open", "2026-12-11T23:50", saleFrom="2026-12-12", saleFromTime="00:00") == "前売り券 明日発売（12/12 00:00）"
    assert words("ticket-last", "2026-12-19T20:00", saleUntil="2026-12-20").startswith("前売り券は明日まで")
    assert words("ticket-last", "2026-12-20T09:00", saleUntil="2026-12-20").startswith("前売り券は今日まで")
    seat = lambda text, of=None, **kw: notifier.message("seat-open", film_item(**kw), at(text), of)[1]  # noqa: E731
    assert "今夜 0:00 から" in seat("2027-03-02T20:00")
    assert "イオンシネマ テスト館" in (text := seat("2027-03-02T17:50", MEMBER.name, theaters=[TOHO, MEMBER])) and "今日 18:00 から" in text
    assert "もう予約できます" in seat("2027-03-04T15:00")


def test_seat_notice_just_before_the_seats_open():
    due = lambda text, **kw: reminders.due_notices(film_item(**kw), at(text))  # noqa: E731
    assert due("2027-03-02T19:59") == [] and due("2027-03-02T20:00") == ["seat-open"]  # tonight at 0:00
    member = f"seat-open:{MEMBER.name}"
    assert due("2027-03-02T17:49", theaters=[MEMBER]) == [] and due("2027-03-02T17:50", theaters=[MEMBER]) == [member]
    assert due("2027-03-02T20:00", theaters=[MEMBER, TOHO]) == [member, f"seat-open:{TOHO.name}"]
    assert due("2027-03-06T00:00") == [] and due("2027-03-03T12:00", reserved="x") == []


def test_clear_state_starts_the_day_after_the_final_episode():
    r = row(status="FINISHED", end_date="2026-12-20", end_precision="day", episodes=12, start_date="2026-10-01", start_precision="day")
    clear = lambda today, w=None: [x for x in item_for(r, w, today).reminders if x.kind == "clear"][0]  # noqa: E731
    assert (clear("2026-12-20").state, clear("2026-12-20").from_) == ("upcoming", "2026-12-21")
    assert clear("2026-12-21").state == "due"
    assert clear("2026-12-21", watch_row(cleared="x")).state == "done"


# -- Mac notice times -------------------------------------------------------------


def notice_item(**kw):
    r = row(status="NOT_YET_RELEASED", extra=nae("2027-01-10", 1, "24:30"))
    return item_for(r, watch_row(**kw))


def test_reserve_open_goes_out_at_20_jst_on_the_reserve_from_day():
    item = notice_item()  # reserveFrom 2027-01-03
    assert reminders.due_notices(item, at("2027-01-03T19:59")) == []
    assert reminders.due_notices(item, at("2027-01-03T20:00")) == ["reserve-open"]
    assert reminders.due_notices(item, at("2027-01-08T12:00")) == ["reserve-open"]  # the Mac slept: caught up later


def test_reserve_last_is_the_evening_before_the_first_broadcast_day():
    item = notice_item()
    assert reminders.due_notices(item, at("2027-01-08T19:59")) == ["reserve-open"]
    assert reminders.due_notices(item, at("2027-01-09T20:00")) == ["reserve-last"]


def test_reserve_notices_stop_at_the_first_broadcast_and_once_reserved():
    item = notice_item()
    assert reminders.due_notices(item, at("2027-01-11T00:29")) == ["reserve-last"]  # 24:30 on the 10th is 00:30 on the 11th
    assert reminders.due_notices(item, at("2027-01-11T00:30")) == []
    assert reminders.due_notices(item, at("2027-01-12T20:00")) == []
    assert reminders.due_notices(notice_item(reserved="x"), at("2027-01-09T20:00")) == []


def test_clear_notice_the_evening_after_the_final_episode_until_cleared():
    r = row(status="FINISHED", end_date="2026-12-20", end_precision="day", episodes=12)
    assert reminders.due_notices(item_for(r), at("2026-12-21T19:59")) == []
    assert reminders.due_notices(item_for(r), at("2026-12-21T20:00")) == ["clear"]
    assert reminders.due_notices(item_for(r, watch_row(cleared="x")), at("2026-12-22T20:00")) == []


# -- API ---------------------------------------------------------------------------


@pytest.fixture()
def api(catalog_path, tmp_path, monkeypatch, client):
    monkeypatch.setattr(store, "LOCAL_DIR", tmp_path / "local")
    monkeypatch.setattr(timeutil, "today_jst", lambda: "2026-12-09")
    monkeypatch.setattr(reminders, "today_jst", lambda: "2026-12-09")
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(notifier, "send", lambda title, body: sent.append((title, body)))
    conn = db.connect(catalog_path)
    add_work(conn, "anilist:1", "来期", [E("anilist", "1", "anime", "来期", status="NOT_YET_RELEASED", start_date="2027-01-10",
                                         start_precision="day", episodes=12, extra=nae("2027-01-10", 1, "24:30"))])
    add_work(conn, "anilist:2", "終了", [E("anilist", "2", "anime", "終了", status="FINISHED", start_date="2026-10-01", start_precision="day",
                                         end_date="2026-12-20", end_precision="day", episodes=12)])
    add_work(conn, "ndl:1", "本", [E("ndl", "1", "book", "本")])
    conn.commit()
    conn.close()
    client.sent = sent
    return client


def test_add_list_patch_delete(api):
    body = api.put("/api/watch/anilist:1").json()
    assert body["entryId"] == "anilist:1" and body["clusterId"] == "anilist:1" and body["title"] == "来期"
    assert body["firstBroadcast"] == {"date": "2027-01-10", "time": "24:30"} and body["reserveFrom"] == "2027-01-03"
    assert body["episodes"] == 12 and body["reminders"][0].items() >= {
        "kind": "reserve", "state": "upcoming", "from": "2027-01-03", "until": {"date": "2027-01-10", "time": "24:30"}}.items()
    assert body["finalEpisode"] is None or body["finalEpisode"]["estimated"]
    api.put("/api/watch/anilist:2")
    page = api.get("/api/watch").json()
    assert [i["entryId"] for i in page["items"]] == ["anilist:2", "anilist:1"]  # the due clear reminder (12/21) is not due yet: by date
    assert page["settings"]["macNotify"] is True and isinstance(page["settings"]["notifier"], bool)

    done = api.patch("/api/watch/anilist:1", json={"reserved": True}).json()
    assert done["reservedAt"] and done["reminders"][0]["state"] == "done"
    assert api.patch("/api/watch/anilist:1", json={"reserved": False}).json()["reservedAt"] is None
    assert api.delete("/api/watch/anilist:1").status_code == 204
    assert [i["entryId"] for i in api.get("/api/watch").json()["items"]] == ["anilist:2"]


def test_not_found_cases(api):
    assert api.put("/api/watch/anilist:99").status_code == 404
    assert api.put("/api/watch/ndl:1").status_code == 404  # not an anime
    assert api.patch("/api/watch/anilist:1", json={"reserved": True}).status_code == 404  # not on the list


def test_due_items_come_first(api, monkeypatch):
    monkeypatch.setattr(reminders, "today_jst", lambda: "2026-12-21")
    api.put("/api/watch/anilist:1")
    api.put("/api/watch/anilist:2")
    items = api.get("/api/watch").json()["items"]
    assert [i["entryId"] for i in items] == ["anilist:2", "anilist:1"]
    assert items[0]["reminders"][0]["state"] == "due"


def test_settings_and_test_notification(api):
    assert api.put("/api/watch/settings", json={"macNotify": False}).json()["macNotify"] is False
    assert api.get("/api/watch").json()["settings"]["macNotify"] is False
    assert api.put("/api/watch/settings", json={"macNotify": True}).json()["macNotify"] is True
    assert api.post("/api/watch/test-notification").json() == {"ok": True, "detail": None}
    assert len(api.sent) == 1


def test_discounts_and_their_uses_are_kept_apart_from_the_other_settings(api):
    api.put("/api/watch/settings", json={"theaters": [MEMBER.model_dump()]})
    assert api.put("/api/watch/settings", json={"discounts": ["aeon-card", "aeon-card-thanks"]}).json()["discounts"] == ["aeon-card", "aeon-card-thanks"]
    uses = [{"discount": "aeon-card", "boughtOn": "2026-12-18", "tickets": 2}, {"discount": "aeon-card", "boughtOn": "2026-12-22", "tickets": 1}]
    assert api.put("/api/watch/settings", json={"discountUses": uses}).json()["discountUses"] == uses
    settings = api.get("/api/watch").json()["settings"]
    assert settings["discountUses"] == uses and settings["discounts"] == ["aeon-card", "aeon-card-thanks"] and settings["theaters"] == [MEMBER.model_dump()]
    use = uses[0]
    bad = [[{**use, "tickets": 0}], [{**use, "boughtOn": "2026-13-01"}], [{**use, "discount": "Aeon Card"}]]
    assert [api.put("/api/watch/settings", json={"discountUses": u}).status_code for u in bad] == [422] * 3
    assert api.put("/api/watch/settings", json={"discounts": ["../x"]}).status_code == 422
    assert api.put("/api/watch/settings", json={"discountUses": []}).json()["discountUses"] == []


def test_test_notification_reports_the_failure(api, monkeypatch):
    monkeypatch.setattr(notifier, "send", lambda title, body: "not allowed")
    assert api.post("/api/watch/test-notification").json() == {"ok": False, "detail": "not allowed"}


def test_real_send_never_runs_under_pytest():
    assert notifier.send("t", "b") == "notifications are off under pytest"


@pytest.mark.skipif(sys.platform != "darwin", reason="built with macOS's own tools")
def test_the_notice_app_is_built_once_under_our_name(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "LOCAL_DIR", tmp_path / "local")
    app = notifier._app()
    info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    assert (info["CFBundleName"], info["CFBundleIdentifier"], "CFBundleIconName" in info) == ("triptych", "dev.torifo.triptych.notify", False)
    assert subprocess.run(["codesign", "--verify", "--deep", str(app)]).returncode == 0
    monkeypatch.setattr(notifier, "build_app", lambda *_: pytest.fail("built again"))
    assert notifier._app() == app
    assert notifier.should_run() is False


def test_check_once_sends_each_notice_once_and_not_after_the_first_broadcast(api):
    api.put("/api/watch/anilist:1")
    api.put("/api/watch/anilist:2")
    assert notifier.check_once(at("2026-12-20T20:00")) == 0  # nothing due yet
    assert notifier.check_once(at("2026-12-21T20:00")) == 1  # the clear notice
    assert notifier.check_once(at("2026-12-21T20:10")) == 0  # once only
    assert api.sent[-1][0].startswith("最終話まで")
    assert notifier.check_once(at("2027-01-03T20:00")) == 1
    assert api.sent[-1][0] == "予約できるようになりました" and "初回 1/10 24:30" in api.sent[-1][1]
    assert notifier.check_once(at("2027-01-09T20:00")) == 1  # reserve-last is its own notice
    assert notifier.check_once(at("2027-01-12T20:00")) == 0  # reserve notices end at the first broadcast
    assert len(api.sent) == 3


def test_check_once_respects_the_mac_notify_setting(api):
    api.put("/api/watch/anilist:2")
    api.put("/api/watch/settings", json={"macNotify": False})
    assert notifier.check_once(at("2026-12-22T20:00")) == 0 and api.sent == []


def test_a_failed_send_is_retried_next_time(api, monkeypatch):
    api.put("/api/watch/anilist:2")
    monkeypatch.setattr(notifier, "send", lambda title, body: "denied")
    assert notifier.check_once(at("2026-12-22T20:00")) == 0
    monkeypatch.setattr(notifier, "send", lambda title, body: None)
    assert notifier.check_once(at("2026-12-22T20:10")) == 1


@pytest.fixture()
def films(api, catalog_path):
    conn = db.connect(catalog_path)
    coming = dict(status="NOT_YET_RELEASED", start_precision="day")
    add_work(conn, "anilist:10", "作品", [
        E("anilist", "10", "anime", "作品 第1期", status="FINISHED"),
        E("anilist", "11", "anime", "劇場版 作品", format="MOVIE", start_date="2027-03-05", **coming),
        E("anilist", "12", "anime", "劇場版 作品 前作", format="MOVIE", status="FINISHED", start_date="2025-03-05", start_precision="day"),
    ])
    for key, price, sale, until, bonus in (("a", 1500, "2026-12-11", None, "シール"), ("b", 1600, "2026-12-11", None, None),
                                           ("c", 1500, "2026-10-01", "2026-12-01", "終わった特典")):
        conn.execute(
            "INSERT INTO film_tickets (id, entry_id, name, price, sale_from, sale_from_time, sale_until, has_bonus, bonus, limited, page, excerpt, found_at) "
            "VALUES (?, 'anilist:11', '前売券', ?, ?, '10:00', ?, ?, ?, 1, 'https://a.example/ticket', '', '2026-12-07T00:00:00+00:00')",
            (key, price, sale, until, bonus is not None, bonus),
        )
    conn.commit()
    conn.close()
    return api


def test_watching_a_film_lists_its_tickets_and_marks_them(films):
    body = films.put("/api/watch/anilist:11").json()
    assert [(t["id"], t["bonus"], t["mark"]) for t in body["tickets"]] == [("a", "シール", None), ("b", None, None)]  # c is over
    body = films.patch("/api/watch/anilist:11", json={"ticket": {"id": "a", "mark": "bought"}}).json()
    assert body["tickets"][0]["mark"] == "bought"
    assert [r["state"] for r in body["reminders"] if r["kind"] == "ticket"] == ["done", "done"]
    body = films.patch("/api/watch/anilist:11", json={"ticket": {"id": "a", "mark": None}}).json()
    assert body["tickets"][0]["mark"] is None
    assert films.patch("/api/watch/anilist:11", json={"ticket": {"id": "nope", "mark": "bought"}}).status_code == 404


def test_a_ticket_notice_says_the_bonus(films):
    films.put("/api/watch/anilist:11")
    assert notifier.check_once(at("2026-12-10T20:00")) == 1
    assert films.sent[-1] == ("前売り券 明日発売（12/11 10:00）", "劇場版 作品　特典：シール（数量限定）・1,500円")
    assert notifier.check_once(at("2026-12-11T09:50")) == 1 and films.sent[-1][0] == "前売り券 今日発売（12/11 10:00）"
    assert notifier.check_once(at("2026-12-11T10:00")) == 0


def test_related_films_of_watched_and_given_entries(films):
    assert films.get("/api/watch/films").json() == []
    found = films.get("/api/watch/films", params={"entry": ["anilist:10"]}).json()
    assert [(f["entryId"], f["releaseDate"], len(f["tickets"])) for f in found] == [("anilist:11", "2027-03-05", 2)]
    films.put("/api/watch/anilist:11")
    assert films.get("/api/watch/films", params={"entry": ["anilist:10"]}).json() == []  # already on the list


def test_registered_theaters_decide_the_seat_day_and_its_notice(films):
    films.put("/api/watch/anilist:11")
    seats = lambda: [(r["theater"], r["from"], r["fromTime"]) for r in films.get("/api/watch").json()["items"][0]["reminders"] if r["kind"] == "seat"]  # noqa: E731
    assert seats() == [(None, "2027-03-03", "00:00")]
    member = MEMBER.model_dump()
    assert films.put("/api/watch/settings", json={"theaters": [member]}).json()["theaters"] == [member]
    assert seats() == [(MEMBER.name, "2027-03-02", "18:00")]
    assert films.get("/api/watch").json()["settings"]["macNotify"] is True  # the other setting stays
    films.put("/api/watch/settings", json={"macNotify": True})
    assert seats() == [(MEMBER.name, "2027-03-02", "18:00")]
    for ticket_id in ("a", "b"):
        films.patch("/api/watch/anilist:11", json={"ticket": {"id": ticket_id, "mark": "skipped"}})
    assert notifier.check_once(at("2027-03-02T17:50")) == 1 and notifier.check_once(at("2027-03-02T18:00")) == 0
    assert films.sent[-1] == ("映画の座席の予約が始まります", "劇場版 作品（3/5 公開）　イオンシネマ テスト館の初日の席は今日 18:00 から予約できます（目安。対象外の作品もあります）")
    bad = [[member, member], [{**member, "opensAt": "25:00"}], [{**member, "name": ""}], [{**member, "daysBefore": 30}]]
    assert [films.put("/api/watch/settings", json={"theaters": t}).status_code for t in bad] == [422] * 4
    assert films.put("/api/watch/settings", json={"theaters": []}).json()["theaters"] == [] and seats() == [(None, "2027-03-03", "00:00")]


async def test_watched_films_are_looked_at_once_a_day(films, monkeypatch):
    asked: list[set[str]] = []

    failing = False

    async def harvest(conn, client, **kw):
        asked.append(kw["only"])
        return HarvestResult(source="ticket", slices_done=1, slices_error=int(failing))

    monkeypatch.setattr(notifier.ticket_harvest, "harvest", harvest)
    assert await notifier.check_tickets(at("2026-12-10T07:00")) is False  # nothing watched
    films.put("/api/watch/anilist:11")
    assert await notifier.check_tickets(at("2026-12-10T05:59")) is False
    assert await notifier.check_tickets(at("2026-12-10T06:00")) is True
    assert await notifier.check_tickets(at("2026-12-10T12:00")) is False
    assert await notifier.check_tickets(at("2026-12-11T06:00")) is True
    assert asked == [{"anilist:11"}, {"anilist:11"}]
    failing = True  # no network yet: again an hour later, not in ten minutes and not tomorrow
    assert await notifier.check_tickets(at("2026-12-12T07:00")) is True
    assert await notifier.check_tickets(at("2026-12-12T07:10")) is False
    assert await notifier.check_tickets(at("2026-12-12T08:00")) is True


def test_films_page_lists_the_coming_films_with_tickets(films):
    page = films.get("/api/catalog/films").json()
    assert [(i["entryId"], [t["id"] for t in i["tickets"]]) for i in page["items"]] == [("anilist:11", ["a", "b"])]
