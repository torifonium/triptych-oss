"""Catalog CLI.

    python -m backend.catalog build [--source narou,ndl,...] [--limit N] [--fresh | --recent | --upcoming] [--no-link]
    python -m backend.catalog link
    python -m backend.catalog export [--format csv|json|both] [--out local/catalog]
    python -m backend.catalog import-pv <json>
    python -m backend.catalog stats

Sources run in order; `jpro` (NDL's 近刊 records from JPRO) comes after `ndl` and writes into
the same `ndl:<isbn>` rows; `pv` (YouTube PVs on the official sites of the next two seasons' anime)
and `ticket` (advance tickets on the official sites of the coming films) read the AniList rows, and so does
`wikipedia` (the opening of the works' Japanese articles).
`--upcoming` (the announcement months, between the weekly runs) runs only three: AniList's anime of the
next two seasons, then `pv` and `ticket`.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import os
import sys
import time
from datetime import date
from pathlib import Path

import httpx

from .. import features
from . import db, lock
from .runtime import DEFAULT_TIMEOUT, HarvestResult, RealClock, wait_online

ALL_SOURCES = ("anilist", "syoboi", "narou", "kakuyomu", "ndl", "jpro", "pv", "ticket", "special", "nicolive", "wikipedia")
UPCOMING_SOURCES = ("anilist", "pv", "ticket", "special", "nicolive")  # the only sources an --upcoming run may touch (the others stay weekly)
# each needs features.<switch>_enabled() and its harvester module
OPTIONAL_SOURCES = {"anilist": "anilist", "syoboi": "syoboi", "special": "syoboi"}
REPO_DIR = Path(__file__).resolve().parents[2]
LOCAL_DIR = REPO_DIR / "local"  # the lock shared with the job API; read at call time so tests can point it elsewhere


def _optional_source_ready(source: str) -> bool:
    enabled = getattr(features, f"{OPTIONAL_SOURCES[source]}_enabled")  # looked up per call so tests can patch the switch
    return enabled() and features.module_installed(f"backend.catalog.harvest.{source}")


def available_sources() -> tuple[str, ...]:
    """Sources that are installed and enabled (anilist / syoboi drop out when disabled or their harvester is absent)."""
    return tuple(s for s in ALL_SOURCES if s not in OPTIONAL_SOURCES or _optional_source_ready(s))


SOURCES = available_sources()  # import-time snapshot; main() re-reads available_sources()


def _log(message: str) -> None:
    print(message, flush=True)


def _duration(seconds: float) -> str:
    minutes, rest = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h{minutes:02d}m{rest:02d}s" if hours else f"{minutes}m{rest:02d}s"


async def _build(
    sources: list[str], limit: int | None, fresh: bool, recent: bool = False, upcoming: bool = False
) -> list[HarvestResult]:
    """Harvests each source in turn. `recent` runs the light update (each harvester's `recent=True`),
    `upcoming` the next two seasons only (`upcoming=True`)."""
    conn = db.connect()
    clock = RealClock()
    results: list[HarvestResult] = []
    mode = "recent" if recent else "upcoming" if upcoming else None
    extra = {mode: True} if mode else {}  # a harvester is only told about the flag it is given
    started = time.monotonic()
    if mode:
        _log(f"{mode} update: {', '.join(sources)}")
    async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT, http2=False) as client:
        for source in sources:
            await wait_online(clock, _log)
            began = time.monotonic()
            if fresh:
                db.reset_source(conn, source)
            _log(f"== {source} ==")
            try:
                module = importlib.import_module(f"backend.catalog.harvest.{source}")
                result = await module.harvest(conn, client, clock=clock, limit=limit, log=_log, **extra)
            except Exception as exc:  # one source must not stop the others
                result = HarvestResult(source=source, errors=[f"{type(exc).__name__}: {exc}"])
            now = db.utc_now()
            db.set_meta(conn, f"harvest:{source}:at", now)  # "last harvested", shown in the app
            if mode:  # the full build's own result stays as it was
                db.set_meta(conn, f"harvest:{source}:{mode}_at", now)
                db.set_meta(conn, f"harvest:{source}:{mode}_result", result.__dict__)
            else:
                db.set_meta(conn, f"harvest:{source}:result", result.__dict__)
            results.append(result)
            _log(
                f"-- {source}: fetched={result.fetched} done={result.slices_done} "
                f"skipped={result.slices_skipped} error={result.slices_error} "
                f"({_duration(time.monotonic() - began)})"
            )
            for err in result.errors[:10]:
                _log(f"   ! {err}")
    conn.close()
    _log(f"harvest finished in {_duration(time.monotonic() - started)}")
    return results


def _link() -> None:
    from .link import run_link

    conn = db.connect()
    summary = run_link(conn, today=date.today())
    db.set_meta(conn, "link:at", db.utc_now())
    db.set_meta(conn, "link:summary", summary)
    conn.close()
    _log(f"link: {json.dumps(summary, ensure_ascii=False)}")


def _import_pv(path: Path) -> None:
    """Writes a hand-collected PV list (JSON list of works) as origin='manual' rows."""
    from .harvest.pv import video_kind  # one classifier for hand-collected and collected videos

    works = json.loads(path.read_text(encoding="utf-8"))
    conn = db.connect()
    now = db.utc_now()
    count = 0
    for work in works:
        entry_id = f"anilist:{work['anilist']}"
        for video in work.get("videos") or []:
            conn.execute(
                "INSERT OR REPLACE INTO pv_videos (entry_id, video_id, title, channel, kind, page, origin, found_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 'manual', ?)",
                (entry_id, video["id"], video.get("title"), video.get("channel"), video_kind(video.get("title")), video.get("page"), now),
            )
            count += 1
        if not work.get("official"):
            continue  # no official site: nothing to collect automatically, so no pv_sites row
        status = "ok" if (work.get("site") or {}).get("status") == "ok" else "none"
        conn.execute(
            "INSERT INTO pv_sites (entry_id, site, status, checked_at, message, manual_at) "
            "VALUES (?, ?, ?, ?, 'manual', ?) "
            # a site the automatic run has already judged keeps its status: only the manual date is added
            "ON CONFLICT(entry_id) DO UPDATE SET manual_at = excluded.manual_at, site = COALESCE(pv_sites.site, excluded.site)",
            (entry_id, work.get("official"), status, now, now),
        )
    conn.commit()
    conn.close()
    _log(f"import-pv: {len(works)} works, {count} videos")


def _export(fmt: str, out: Path) -> None:
    from .export import write_files

    conn = db.connect(create=False)
    paths = write_files(conn, out, formats=("csv", "json") if fmt == "both" else (fmt,))
    conn.close()
    for path in paths:
        _log(f"wrote {path}")


def _stats() -> None:
    try:
        conn = db.connect(create=False)
    except FileNotFoundError:
        _log("catalog not built (run: python -m backend.catalog build)")
        return
    for row in conn.execute("SELECT source, kind, COUNT(*) AS n FROM entries GROUP BY source, kind ORDER BY source, kind"):
        _log(f"{row['source']:9} {row['kind']:10} {row['n']:>7}")
    upcoming = conn.execute(
        "SELECT COUNT(*) FROM entries WHERE source = 'ndl' AND json_extract(extra, '$.via') = 'jpro'"
    ).fetchone()[0]
    _log(f"  (ndl rows from JPRO, not catalogued yet: {upcoming})")
    works = conn.execute("SELECT COUNT(*) FROM cluster_summary").fetchone()[0]
    links = conn.execute("SELECT COUNT(*) FROM links").fetchone()[0]
    errors = conn.execute("SELECT source, COUNT(*) FROM harvest_state WHERE status = 'error' GROUP BY source").fetchall()
    _log(f"works={works} links={links} error_slices={dict((r[0], r[1]) for r in errors)}")
    conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.catalog")
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="harvest sources into backend/catalog.db")
    sources = available_sources()
    build.add_argument("--source", default=None, help="comma separated: " + ",".join(sources) + " (default: all, or anilist,pv,ticket,special,nicolive with --upcoming)")
    build.add_argument("--limit", type=int, default=None, help="max rows per source (trial run)")
    build.add_argument("--fresh", action="store_true", help="forget resume state and re-fetch every slice")
    build.add_argument(
        "--recent",
        action="store_true",
        help="light update (15-30 min): upcoming books, this year on and airing anime, top web novels",
    )
    build.add_argument(
        "--upcoming",
        action="store_true",
        help="next two seasons only (a few minutes): AniList's anime of those seasons, then the PVs and advance tickets of their official sites",
    )
    build.add_argument("--no-link", action="store_true", help="skip linking after harvest")

    sub.add_parser("link", help="rebuild cross-source links, works and search index")

    export = sub.add_parser("export", help="write the whole catalog as CSV / JSON")
    export.add_argument("--format", choices=("csv", "json", "both"), default="both")
    export.add_argument("--out", type=Path, default=REPO_DIR / "local" / "catalog")

    import_pv = sub.add_parser("import-pv", help="write a hand-collected PV list into pv_videos / pv_sites")
    import_pv.add_argument("file", type=Path)

    sub.add_parser("stats", help="print counts")

    args = parser.parse_args(argv)
    held: int | None = None
    if args.command in ("build", "link", "import-pv") and os.environ.get(lock.HELD_ENV) != "1":
        held = lock.acquire(LOCAL_DIR)
        if held is None:
            pid = lock.holder(LOCAL_DIR)
            _log(f"already running: another catalog build/link holds {LOCAL_DIR / lock.LOCK_NAME}" + (f" (pid {pid})" if pid else ""))
            return 2
        os.ftruncate(held, 0)
        os.pwrite(held, f"{os.getpid()}\n".encode(), 0)
    try:
        return _run(args, parser)
    finally:
        if held is not None:
            os.close(held)


def _run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    if args.command == "build":
        available = available_sources()
        default = [s for s in UPCOMING_SOURCES if s in available] if args.upcoming else available
        sources = [s.strip() for s in args.source.split(",") if s.strip()] if args.source else list(default)
        unknown = [s for s in sources if s not in available]
        if unknown:
            parser.error(f"unknown source: {', '.join(unknown)}")
        if args.recent and args.fresh:
            parser.error("--recent and --fresh cannot be combined (--fresh re-fetches everything)")
        if args.upcoming and (args.recent or args.fresh):
            parser.error("--upcoming cannot be combined with --recent or --fresh")
        if args.upcoming and set(sources) - set(UPCOMING_SOURCES):
            parser.error("--upcoming runs only " + ",".join(UPCOMING_SOURCES) + " (the other sources stay weekly)")
        results = asyncio.run(_build(sources, args.limit, args.fresh, args.recent, args.upcoming))
        if not args.no_link:
            _link()
        # --recent asks for its whole range every time; a full build is the only one that leaves holes behind
        if not (args.recent or args.upcoming) and any(r.errors for r in results):
            _log("some of it could not be fetched (the ! lines): run `python -m backend.catalog build` again, it skips what is done")
    elif args.command == "link":
        _link()
    elif args.command == "import-pv":
        _import_pv(args.file)
    elif args.command == "export":
        _export(args.format, args.out)
    elif args.command == "stats":
        _stats()
    return 0


if __name__ == "__main__":
    sys.exit(main())
