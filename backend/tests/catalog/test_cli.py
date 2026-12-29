"""Tests for the catalog CLI (backend/catalog/__main__.py): `build` and its flags.

No network and no real harvesters: each source module is replaced by a fake that
records how it was called, the catalog DB is a temporary file (TRIPTYCH_CATALOG_DB),
and `link` is a stub.
"""

from __future__ import annotations

import json
import sys
import types
from typing import Any

import pytest

from backend import features
from backend.catalog import __main__ as cli
from backend.catalog import db, lock, runtime


class Harvesters:
    """Fake `backend.catalog.harvest.<source>` modules and a stub `backend.catalog.link`."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[dict[str, Any]] = []
        self.linked: list[str] = []
        self.fail: set[str] = set()
        self.fetched = 3
        for source in cli.ALL_SOURCES:  # every source, so a test can enable any of them
            self._install(monkeypatch, source)
        link = types.ModuleType("backend.catalog.link")
        link.run_link = self._run_link  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, link.__name__, link)

    def _install(self, monkeypatch: pytest.MonkeyPatch, source: str) -> None:
        module = types.ModuleType(f"backend.catalog.harvest.{source}")

        async def harvest(conn, client, *, clock, limit=None, log=print, **extra):
            self.calls.append({"source": source, "limit": limit, **extra})
            if source in self.fail:
                raise RuntimeError("boom")
            return runtime.HarvestResult(source=source, fetched=self.fetched, slices_done=2)

        module.harvest = harvest  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, module.__name__, module)

    def _run_link(self, conn, *, today) -> dict[str, Any]:
        self.linked.append(str(today))
        return {"entries": conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0], "links": 0}

    @property
    def sources(self) -> list[str]:
        return [call["source"] for call in self.calls]


@pytest.fixture(autouse=True)
def lock_dir(tmp_path, monkeypatch):
    """Own lock directory: a real build or job on this machine never meets the tests'."""
    monkeypatch.setattr(cli, "LOCAL_DIR", tmp_path / "local")
    monkeypatch.delenv(lock.HELD_ENV, raising=False)
    return tmp_path / "local"


@pytest.fixture(autouse=True)
def connection(monkeypatch):
    """Whether the internet answers, check by check (online once the list runs out). No real connection is tried."""
    answers: list[bool] = []

    async def is_online() -> bool:
        return answers.pop(0) if answers else True

    monkeypatch.setattr(runtime, "is_online", is_online)
    return answers


@pytest.fixture()
def catalog(tmp_path, monkeypatch):
    path = tmp_path / "catalog.db"
    monkeypatch.setenv(db.DB_ENV_VAR, str(path))
    return path


@pytest.fixture()
def harvesters(monkeypatch, catalog) -> Harvesters:
    return Harvesters(monkeypatch)


def meta(catalog, key: str) -> Any:
    conn = db.connect(catalog)
    try:
        return db.get_meta(conn, key)
    finally:
        conn.close()


def enabled_sources() -> list[str]:
    return list(cli.available_sources())


def test_with_every_source_installed_the_sources_start_as_before(monkeypatch):
    monkeypatch.setattr(features, "anilist_enabled", lambda: True)
    monkeypatch.setattr(features, "syoboi_enabled", lambda: True)
    monkeypatch.setattr(features, "module_installed", lambda name: True)
    assert list(cli.available_sources()) == ["anilist", "syoboi", "narou", "kakuyomu", "ndl", "jpro", "pv", "ticket", "special", "nicolive", "wikipedia"]


def test_the_public_copy_starts_with_the_sources_it_ships(monkeypatch):
    monkeypatch.delenv(features.ANILIST_ENV_VAR, raising=False)
    monkeypatch.delenv(features.SYOBOI_ENV_VAR, raising=False)
    monkeypatch.setattr(features, "module_installed", lambda name: False)
    assert list(cli.available_sources()) == ["narou", "kakuyomu", "ndl", "jpro", "pv", "ticket", "nicolive", "wikipedia"]  # pv / ticket read the AniList rows, so they find nothing there


def test_plain_build_runs_every_source_without_any_recent_flag(harvesters, catalog):
    assert cli.main(["build"]) == 0

    assert harvesters.sources == enabled_sources()
    assert all(call == {"source": call["source"], "limit": None} for call in harvesters.calls)  # no `recent` kwarg
    assert len(harvesters.linked) == 1
    assert meta(catalog, "harvest:ndl:result")["fetched"] == 3
    assert meta(catalog, "harvest:ndl:at")
    assert meta(catalog, "harvest:ndl:recent_at") is None


def test_recent_build_passes_recent_to_every_source_and_then_links(harvesters, catalog, capsys):
    assert cli.main(["build", "--recent"]) == 0

    assert harvesters.sources == enabled_sources()
    assert all(call["recent"] is True and call["limit"] is None for call in harvesters.calls)
    assert len(harvesters.linked) == 1
    out = capsys.readouterr().out
    assert "recent" in out and f"== {enabled_sources()[0]} ==" in out and "-- ndl: fetched=3" in out


def test_a_build_started_offline_waits_and_then_misses_nothing(harvesters, catalog, connection, monkeypatch, capsys):
    slept: list[float] = []

    async def sleep(_self, seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr(runtime.RealClock, "sleep", sleep)
    connection[:] = [False, False, True, False, False]  # offline at the start, and once more before the second source
    assert cli.main(["build", "--recent"]) == 0

    assert harvesters.sources == enabled_sources()
    assert slept == [runtime.OFFLINE_CHECK_SECONDS] * 2
    lines = capsys.readouterr().out.splitlines()
    assert lines.count(runtime.OFFLINE_NOTE) == 2
    assert lines.index(runtime.OFFLINE_NOTE) < lines.index(f"== {enabled_sources()[0]} ==")


def test_recent_build_records_its_own_meta_and_keeps_the_full_builds_result(harvesters, catalog):
    conn = db.connect(catalog)
    full = {"source": "ndl", "fetched": 24729, "slices_done": 40, "slices_skipped": 0, "slices_error": 0, "errors": []}
    db.set_meta(conn, "harvest:ndl:result", full)
    db.set_meta(conn, "harvest:ndl:at", "2026-10-14T10:24:27+00:00")
    conn.close()

    cli.main(["build", "--recent", "--source", "ndl", "--no-link"])

    assert meta(catalog, "harvest:ndl:result") == full  # the full build's result is not overwritten
    recent = meta(catalog, "harvest:ndl:recent_result")
    assert (recent["fetched"], recent["slices_done"]) == (3, 2)
    stamp = meta(catalog, "harvest:ndl:recent_at")
    assert stamp and stamp > "2026-10-14T10:24:27+00:00"
    assert meta(catalog, "harvest:ndl:at") == stamp  # "last harvested" shown in the app moves forward


def test_recent_build_takes_source_limit_and_no_link(harvesters, catalog):
    cli.main(["build", "--recent", "--source", "ndl,narou", "--limit", "5", "--no-link"])

    assert harvesters.calls == [
        {"source": "ndl", "limit": 5, "recent": True},
        {"source": "narou", "limit": 5, "recent": True},
    ]
    assert harvesters.linked == []


def test_upcoming_build_leaves_the_weekly_sources_alone_then_links(harvesters, catalog):
    assert cli.main(["build", "--upcoming"]) == 0

    expected = [s for s in ("anilist", "pv", "ticket", "special", "nicolive") if s in enabled_sources()]
    assert harvesters.calls == [{"source": s, "limit": None, "upcoming": True} for s in expected]
    assert harvesters.linked
    assert meta(catalog, "harvest:pv:upcoming_result")["fetched"] == 3
    assert meta(catalog, "harvest:pv:upcoming_at") and meta(catalog, "harvest:pv:recent_result") is None


@pytest.mark.parametrize(
    "argv", [["--upcoming", "--source", "pv,ndl"], ["--upcoming", "--recent"], ["--upcoming", "--fresh"]]
)
def test_upcoming_refuses_the_weekly_sources_and_the_other_modes(harvesters, catalog, argv):
    with pytest.raises(SystemExit) as stop:
        cli.main(["build", *argv])
    assert stop.value.code == 2 and harvesters.calls == []


def test_recent_and_fresh_are_exclusive(harvesters, catalog, capsys):
    with pytest.raises(SystemExit) as stop:
        cli.main(["build", "--recent", "--fresh"])

    assert stop.value.code == 2
    assert harvesters.calls == []
    assert "--recent" in capsys.readouterr().err


def test_fresh_forgets_the_resume_state_and_recent_keeps_it(harvesters, catalog):
    conn = db.connect(catalog)
    db.mark_slice(conn, "ndl", "913.6:2026-10", "done", fetched=9)
    conn.close()

    cli.main(["build", "--recent", "--source", "ndl", "--no-link"])
    conn = db.connect(catalog)
    assert db.is_slice_done(conn, "ndl", "913.6:2026-10")  # recent: the records stay (the harvester decides)
    conn.close()

    cli.main(["build", "--fresh", "--source", "ndl", "--no-link"])
    conn = db.connect(catalog)
    assert not db.is_slice_done(conn, "ndl", "913.6:2026-10")
    conn.close()


def test_a_source_that_raises_does_not_stop_the_others(harvesters, catalog, capsys):
    harvesters.fail = {"narou"}

    cli.main(["build", "--recent", "--no-link"])

    assert harvesters.sources == enabled_sources()
    failed = meta(catalog, "harvest:narou:recent_result")
    assert failed["fetched"] == 0 and "RuntimeError: boom" in failed["errors"][0]
    assert meta(catalog, "harvest:ndl:recent_result")["fetched"] == 3
    assert "! RuntimeError: boom" in capsys.readouterr().out


@pytest.mark.parametrize("argv, told", [
    (["build"], True),
    (["build", "--fresh"], True),
    (["build", "--recent"], False),  # asks for its whole range again next time anyway
])
def test_a_full_build_that_missed_something_ends_by_saying_how_to_fetch_it(harvesters, catalog, capsys, argv, told):
    cli.main(argv)
    assert "run `python -m backend.catalog build` again" not in capsys.readouterr().out

    harvesters.fail = {"ndl"}
    cli.main(argv)
    assert ("run `python -m backend.catalog build` again" in capsys.readouterr().out.splitlines()[-1]) is told


def test_unknown_source_is_rejected(harvesters, catalog):
    with pytest.raises(SystemExit) as stop:
        cli.main(["build", "--recent", "--source", "ndl,nope"])
    assert stop.value.code == 2
    assert harvesters.calls == []


# -- one writer at a time (the lock shared with the collector's job API) ----------------------


def test_build_and_link_refuse_while_another_writer_holds_the_lock(harvesters, catalog, lock_dir, capsys):
    held = lock.acquire(lock_dir)
    assert held is not None
    try:
        assert cli.main(["build", "--recent"]) == 2
        assert cli.main(["link"]) == 2
    finally:
        import os

        os.close(held)
    assert harvesters.calls == [] and harvesters.linked == []
    assert "already running" in capsys.readouterr().out


def test_a_job_child_runs_under_the_lock_it_inherited(harvesters, catalog, lock_dir, monkeypatch):
    held = lock.acquire(lock_dir)
    monkeypatch.setenv(lock.HELD_ENV, "1")
    try:
        assert cli.main(["build", "--source", "narou"]) == 0
    finally:
        import os

        os.close(held)
    assert harvesters.sources == ["narou"]


def test_the_lock_is_released_when_the_command_ends(harvesters, catalog, lock_dir):
    assert cli.main(["build", "--source", "narou"]) == 0
    again = lock.acquire(lock_dir)
    assert again is not None
    import os

    os.close(again)


def test_reading_commands_do_not_take_the_lock(catalog, lock_dir):
    held = lock.acquire(lock_dir)
    try:
        assert cli.main(["stats"]) == 0
    finally:
        import os

        os.close(held)


# -- AniList switched off ---------------------------------------------------------------------


def test_disabled_anilist_drops_out_of_the_sources_and_is_rejected_by_name(monkeypatch, harvesters, catalog):
    monkeypatch.setattr(features, "anilist_enabled", lambda: False)
    monkeypatch.setattr(features, "syoboi_enabled", lambda: True)  # the stub harvester stands in for its module
    assert list(cli.available_sources()) == ["syoboi", "narou", "kakuyomu", "ndl", "jpro", "pv", "ticket", "special", "nicolive", "wikipedia"]

    assert cli.main(["build", "--no-link"]) == 0
    assert harvesters.sources == ["syoboi", "narou", "kakuyomu", "ndl", "jpro", "pv", "ticket", "special", "nicolive", "wikipedia"]
    with pytest.raises(SystemExit) as stop:
        cli.main(["build", "--source", "anilist"])
    assert stop.value.code == 2


@pytest.mark.parametrize(
    ("source", "env_var"),
    [("anilist", features.ANILIST_ENV_VAR), ("syoboi", features.SYOBOI_ENV_VAR)],
)
def test_the_env_switch_and_a_missing_harvester_both_drop_an_optional_source(monkeypatch, source, env_var):
    monkeypatch.setattr(features, "module_installed", lambda name: True)
    monkeypatch.setenv(env_var, "0")
    assert source not in cli.available_sources()

    monkeypatch.delenv(env_var)
    monkeypatch.setattr(features, "module_installed", lambda name: name != f"backend.catalog.harvest.{source}")
    assert source not in cli.available_sources()
    monkeypatch.setattr(features, "module_installed", lambda name: True)
    assert source in cli.available_sources()


def test_disabled_syoboi_is_rejected_by_name(monkeypatch, harvesters, catalog):
    monkeypatch.setattr(features, "syoboi_enabled", lambda: False)
    with pytest.raises(SystemExit) as stop:
        cli.main(["build", "--source", "syoboi"])
    assert stop.value.code == 2
    assert harvesters.calls == []


def test_a_source_whose_module_cannot_be_imported_does_not_stop_the_others(monkeypatch, harvesters, catalog, capsys):
    monkeypatch.setattr(features, "anilist_enabled", lambda: True)
    monkeypatch.setattr(features, "module_installed", lambda name: True)
    monkeypatch.setitem(sys.modules, "backend.catalog.harvest.anilist", None)  # import raises ImportError

    assert cli.main(["build", "--no-link"]) == 0

    assert harvesters.sources == ["syoboi", "narou", "kakuyomu", "ndl", "jpro", "pv", "ticket", "special", "nicolive", "wikipedia"]
    failed = meta(catalog, "harvest:anilist:result")
    assert failed["fetched"] == 0 and "ModuleNotFoundError" in failed["errors"][0]
    assert meta(catalog, "harvest:ndl:result")["fetched"] == 3


# -- import-pv -----------------------------------------------------------------------------------


def test_import_pv_writes_manual_rows_and_site_status(catalog, lock_dir, tmp_path):
    works = [
        {"anilist": 1, "official": "https://a.example/", "site": {"status": "ok"},
         "videos": [{"id": "AAAAAAAAAAA", "title": "PV第1弾", "channel": "ch", "kind": "pv", "page": "https://a.example/movie"}]},
        {"anilist": 2, "official": None, "site": None, "videos": []},
    ]
    path = tmp_path / "works.json"
    path.write_text(json.dumps(works), encoding="utf-8")

    assert cli.main(["import-pv", str(path)]) == 0

    conn = db.connect(catalog)
    video = conn.execute("SELECT * FROM pv_videos").fetchall()
    # the kind is read again from the title ("pv" in the file becomes "PV")
    assert [(r["entry_id"], r["video_id"], r["kind"], r["origin"]) for r in video] == [("anilist:1", "AAAAAAAAAAA", "PV", "manual")]
    sites = {r["entry_id"]: (r["site"], r["status"]) for r in conn.execute("SELECT * FROM pv_sites")}
    assert sites == {"anilist:1": ("https://a.example/", "ok")}  # no official site: no row (not "can't collect")
    assert conn.execute("SELECT manual_at, checked_at FROM pv_sites").fetchone()["manual_at"] == conn.execute("SELECT checked_at FROM pv_sites").fetchone()[0]
    conn.close()


def test_import_pv_refuses_while_another_writer_holds_the_lock(catalog, lock_dir, tmp_path):
    path = tmp_path / "works.json"
    path.write_text("[]", encoding="utf-8")
    held = lock.acquire(lock_dir)
    try:
        assert cli.main(["import-pv", str(path)]) == 2
    finally:
        import os

        os.close(held)


def test_import_pv_keeps_the_status_an_automatic_run_gave(catalog, lock_dir, tmp_path):
    conn = db.connect(catalog)
    conn.execute(
        "INSERT INTO pv_sites (entry_id, site, status, checked_at, message) VALUES ('anilist:1', 'https://a.example/', 'ok', 't0', NULL)"
    )
    conn.commit()
    conn.close()
    path = tmp_path / "works.json"
    path.write_text(json.dumps([{"anilist": 1, "official": "https://a.example/", "site": {"status": "ok(browser)"}, "videos": []}]), encoding="utf-8")

    assert cli.main(["import-pv", str(path)]) == 0

    conn = db.connect(catalog)
    row = conn.execute("SELECT status, checked_at, manual_at FROM pv_sites WHERE entry_id = 'anilist:1'").fetchone()
    assert (row["status"], row["checked_at"]) == ("ok", "t0") and row["manual_at"]
    conn.close()
